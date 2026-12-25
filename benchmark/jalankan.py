"""Jalankan ujian ke semua model dan effort lewat Claude Code (`claude -p`), memakai login Claude di komputer ini.

    python benchmark/jalankan.py --rencana                       # lihat yang belum jalan, tanpa memanggil model
    python benchmark/jalankan.py --maks 20                       # jalankan paling banyak 20 panggilan, lalu berhenti
    python benchmark/jalankan.py --model claude-sonnet-5-6 --effort high --kasus weekly

Bisa dihentikan dan dilanjutkan: yang sudah tersimpan di benchmark/hasil/mentah.jsonl tidak diulang.
Setiap panggilan memakai pesan yang sama persis, tanpa alat, tanpa CLAUDE.md, dan dari folder kosong.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import akun
import soal
from laporan import EFFORT, HARGA, HASIL, MENTAH, baca

KUNCI_TULIS = threading.Lock()


def panggil(model: str, effort: str, kasus: str, ulangan: int, batas_detik: int) -> dict:
    k = soal.buat(kasus)
    env = akun.lingkungan()
    dasar = {"model": model, "effort": effort, "kasus": kasus, "ulangan": ulangan}
    mulai = time.time()
    with tempfile.TemporaryDirectory() as kosong:
        try:
            p = subprocess.run(["claude", "-p", "--model", model, "--effort", effort, "--output-format", "json", "--tools", "",
                                "--safe-mode", "--strict-mcp-config", "--no-session-persistence", "--system-prompt", soal.SISTEM],
                               input=k["prompt"], capture_output=True, encoding="utf-8", cwd=kosong, env=env, timeout=batas_detik)
            d = json.loads(p.stdout)
        except subprocess.TimeoutExpired:
            return {**dasar, "galat": f"lebih dari {batas_detik} detik"}
        except json.JSONDecodeError:
            return {**dasar, "galat": f"keluaran tidak terbaca: {(p.stdout or p.stderr)[:200]}"}
    if d.get("is_error"):
        return {**dasar, "galat": str(d.get("result"))[:200]}
    dipakai = list(d.get("modelUsage") or {})
    if dipakai != [model]:
        return {**dasar, "galat": f"model yang menjawab: {dipakai}"}
    u = d["modelUsage"][model]
    n = soal.nilai(k, d["result"])
    return {**dasar, **n, "token_masuk": u["inputTokens"] + u["cacheCreationInputTokens"] + u["cacheReadInputTokens"],
            "token_keluar": u["outputTokens"], "token_berpikir": u.get("thinkingTokens"), "detik": round(time.time() - mulai, 1), "jawaban": d["result"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", nargs="+", default=list(HARGA), choices=list(HARGA))
    ap.add_argument("--effort", nargs="+", default=EFFORT, choices=EFFORT)
    ap.add_argument("--kasus", nargs="+", default=soal.KASUS, choices=soal.KASUS)
    ap.add_argument("--ulangan", type=int, default=2)
    ap.add_argument("--maks", type=int, help="berhenti setelah sekian panggilan")
    ap.add_argument("--paralel", type=int, default=4)
    ap.add_argument("--batas-detik", type=int, default=1200)
    ap.add_argument("--paket", default="pro", help="paket Claude yang boleh dipakai; berhenti kalau login-nya lain")
    ap.add_argument("--rencana", action="store_true")
    a = ap.parse_args()
    sudah = {(r["model"], r["effort"], r["kasus"], r["ulangan"]) for r in baca()}
    antre = [(m, e, k, u) for u in range(1, a.ulangan + 1) for k in a.kasus for e in a.effort for m in a.model if (m, e, k, u) not in sudah]
    print(f"{len(sudah)} sudah tersimpan, {len(antre)} belum")
    if a.rencana:
        return
    akun.pastikan(a.paket)
    HASIL.mkdir(exist_ok=True)
    gagal = threading.Event()

    def kerja(x):
        if gagal.is_set():
            return
        r = panggil(*x, a.batas_detik)
        if "galat" in r:
            print(f"GAGAL {x}: {r['galat']}", flush=True)
            if "limit" in r["galat"].lower():
                gagal.set()  # kuota habis: jangan coba terus
            return
        with KUNCI_TULIS, open(MENTAH, "a", encoding="utf-8") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"{x[0]:18} {x[1]:6} {x[2]:8} #{x[3]} skor {sum(r['cek'].values()) / len(r['cek']) * 100:5.1f} jebakan {len(r['kena_jebakan'])} "
              f"token {r['token_masuk']}/{r['token_keluar']} {r['detik']} dtk", flush=True)

    with ThreadPoolExecutor(a.paralel) as pool:
        list(pool.map(kerja, antre[: a.maks]))


if __name__ == "__main__":
    main()

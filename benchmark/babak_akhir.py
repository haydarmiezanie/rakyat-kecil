"""Babak akhir: jalankan perintah sungguhan (dengan pencarian berita) di salinan proyek, lalu ukur token dan periksa hasilnya.

    python benchmark/babak_akhir.py claude-sonnet-5-6:medium claude-sonnet-5-6:low:evaluate [--simpan=folder di luar repo]

Salinannya dibuat di folder sementara, jadi jurnal dan data asli tidak tersentuh. Yang disimpan ke benchmark/hasil/babak_akhir.jsonl
hanya angka pemakaian, pick, skor sentimen, dan masalah yang ditemukan. Isi jurnal, kas, dan posisi tidak ikut disimpan.
"""
from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import akun
from laporan import HASIL, biaya

AKAR = Path(__file__).resolve().parents[1]
ALAT = ["Bash(python trader/*)", "PowerShell(python trader/*)", "Read", "Write", "Edit", "Glob", "Grep", "WebSearch", "WebFetch"]
UMUR_BERITA = {"daily": 7, "weekly": 30, "monthly": 30}  # hari; di atas ini basi menurut WORKFLOW


def baca_kombo(teks: str) -> tuple[str, str, str]:
    model, effort, *perintah = teks.split(":")
    return model, effort, perintah[0] if perintah else "weekly"


def periksa(run: dict, picks: dict | None, tercatat: int, hari_ini: str, maks_umur: int = 30) -> list[str]:
    """Aturan WORKFLOW yang bisa diperiksa tanpa menilai pendapat modelnya."""
    if picks is None:
        return ["file picks tidak dibuat"]
    masalah, ada = [], {}
    for p in picks.get("picks", []) + picks.get("considered", []):
        ada[p["ticker"].upper()] = p.get("sentiment")
    kurang = [c["ticker"] for c in run["candidates"] if ada.get(c["ticker"]) is None]
    if kurang:
        masalah.append(f"tanpa skor sentimen: {', '.join(kurang)}")
    for p in picks.get("picks", []):
        t = p["ticker"].upper()
        kandidat = {c["ticker"]: c for c in run["candidates"]}
        if t not in kandidat:
            masalah.append(f"{t}: tidak ada di daftar kandidat")
        elif not p.get("plan") and (kandidat[t].get("plan") or {}).get("rr_ok") is False:
            masalah.append(f"{t}: R/R di bawah batas tapi tetap dipilih")
        if (p.get("sentiment") or 0) < 0:
            masalah.append(f"{t}: sentimen negatif tapi tetap dipilih")
        if p.get("sentiment") and not (p.get("news_url") and p.get("news_quote")):
            masalah.append(f"{p['ticker']}: berita tanpa sumber atau kutipan")
        if p.get("news_date") and (date.fromisoformat(hari_ini) - date.fromisoformat(p["news_date"])).days > maks_umur:
            masalah.append(f"{p['ticker']}: berita lebih dari {maks_umur} hari")
    if tercatat != len(picks.get("picks", [])):
        masalah.append(f"tercatat di jurnal {tercatat} dari {len(picks.get('picks', []))} pick")
    return masalah


def jalankan(model: str, effort: str, perintah: str) -> dict:
    hari_ini = date.today().isoformat()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        proyek = Path(tmp) / "trade"
        shutil.copytree(AKAR, proyek, ignore=shutil.ignore_patterns(".git", "cache", "__pycache__", ".pytest_cache", "benchmark", "tests"))
        env = akun.lingkungan()
        mulai = time.time()
        p = subprocess.run(["claude", "-p", f"/{perintah}", "--model", model, "--effort", effort, "--output-format", "json", "--setting-sources", "project",
                            "--strict-mcp-config", "--no-session-persistence", "--allowedTools", *ALAT],
                           capture_output=True, encoding="utf-8", cwd=proyek, env=env, stdin=subprocess.DEVNULL, timeout=2400)
        detik = round(time.time() - mulai)
        d = json.loads(p.stdout)
        if d.get("is_error"):
            return {"model": model, "effort": effort, "perintah": f"/{perintah}", "galat": str(d.get("result"))[:300]}
        baca = lambda f: json.loads(f.read_text(encoding="utf-8")) if f.exists() else None  # noqa: E731
        run = baca(proyek / f"data/runs/{hari_ini}_{perintah}.json")
        picks = baca(proyek / f"data/picks/{hari_ini}_{perintah}.json")
        jurnal = proyek / "data/journal.csv"
        tercatat = sum(r["created"] == hari_ini and r["mode"] == perintah for r in csv.DictReader(open(jurnal, encoding="utf-8"))) if jurnal.exists() else 0
    if perintah == "evaluate":  # tidak membuat pick, jadi yang diukur hanya pemakaiannya
        masalah = []
    else:
        masalah = periksa(run, picks, tercatat, hari_ini, UMUR_BERITA[perintah]) if run else ["file run tidak dibuat"]
    pakai = d["modelUsage"]
    masuk = {m: u["inputTokens"] + u["cacheCreationInputTokens"] + u["cacheReadInputTokens"] for m, u in pakai.items()}
    return {"model": model, "effort": effort, "perintah": f"/{perintah}", "tanggal": hari_ini, "detik": detik, "langkah": d.get("num_turns"),
            "pencarian": sum(u.get("webSearchRequests", 0) for u in pakai.values()),
            "token_masuk": masuk, "token_dari_cache": {m: u["cacheReadInputTokens"] for m, u in pakai.items()},
            "token_keluar": {m: u["outputTokens"] for m, u in pakai.items()}, "biaya_usd_dengan_cache": round(d["total_cost_usd"], 3),
            "biaya_usd_tanpa_cache": round(sum(biaya(m, masuk[m], u["outputTokens"]) for m, u in pakai.items()), 3),
            "ditolak": len(d.get("permission_denials") or []),
            "pick": [{"ticker": x["ticker"], "sentimen": x.get("sentiment")} for x in (picks or {}).get("picks", [])],
            "sumber_berita": sum(bool(x.get("news_url")) for x in (picks or {}).get("picks", [])), "_picks": picks,
            "sentimen": {x["ticker"]: x.get("sentiment") for x in (picks or {}).get("picks", []) + (picks or {}).get("considered", [])},
            "masalah": masalah, "jawaban": d["result"]}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    simpan = next((Path(x.split("=")[1]) for x in sys.argv[1:] if x.startswith("--simpan=")), None)
    paket = next((x.split("=")[1] for x in sys.argv[1:] if x.startswith("--paket=")), "pro")
    kombo = [baca_kombo(x) for x in sys.argv[1:] if not x.startswith("--")]
    akun.pastikan(paket)
    HASIL.mkdir(exist_ok=True)
    with ThreadPoolExecutor(3) as pool:
        for r in pool.map(lambda k: jalankan(*k), kombo):
            if simpan and "jawaban" in r:  # jawaban lengkap bisa memuat kutipan berita dan posisi: simpan di luar repo
                (simpan / f"{r['model']}_{r['effort']}_{r['perintah'][1:]}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
            r.pop("_picks", None)
            with open(HASIL / "babak_akhir.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({k: v for k, v in r.items() if k != "jawaban"}, ensure_ascii=False) + "\n")
            print(json.dumps({k: v for k, v in r.items() if k != "jawaban"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

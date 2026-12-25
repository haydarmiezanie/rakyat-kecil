"""Ringkas benchmark/hasil/mentah.jsonl jadi tabel.

    python benchmark/laporan.py            # cetak tabel
    python benchmark/laporan.py --tulis    # simpan juga ke benchmark/hasil/ringkasan.csv
    python benchmark/laporan.py --semua-butir    # termasuk butir yang dikecualikan karena ambigu
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HASIL = Path(__file__).resolve().parent / "hasil"
MENTAH = HASIL / "mentah.jsonl"
HARGA = {"claude-fable-5-2": (8, 40), "claude-opus-5-6": (4, 20), "claude-sonnet-5-6": (2, 10), "claude-haiku-5-5": (0.10, 0.50)}
EFFORT = ["low", "medium", "high", "xhigh", "max"]
# Butir yang kalimatnya ternyata bisa dibaca dua arah. Ditemukan saat ronde 2, dikeluarkan untuk semua model; mentah.jsonl tidak diubah.
# P32: "... walaupun mode itu belum tentu boleh memakai uang riil", padahal datanya sudah memenuhi syarat uang riil.
DIKECUALIKAN = {("evaluate", "pernyataan:P32")}


def biaya(model: str, masuk: float, keluar: float) -> float:
    """Dolar per harga daftar API (Des 2026), tanpa diskon cache supaya semua model dibandingkan sama."""
    return (masuk * HARGA[model][0] + keluar * HARGA[model][1]) / 1e6


def baca() -> list[dict]:
    if not MENTAH.exists():
        return []
    return [json.loads(x) for x in MENTAH.read_text(encoding="utf-8").splitlines() if x.strip()]


def tanpa_ambigu(runs: list[dict]) -> list[dict]:
    sah = lambda r, c: (r["kasus"], c) not in DIKECUALIKAN  # noqa: E731
    return [{**r, "cek": {c: v for c, v in r["cek"].items() if sah(r, c)}, "kena_jebakan": [c for c in r["kena_jebakan"] if sah(r, c)]} for r in runs]


def tabel(runs: list[dict], n_boot: int = 4000) -> pd.DataFrame:
    """Satu baris per model + effort. Rentang 95% dan "seri" dihitung dengan mengacak ulang butir soal."""
    x = pd.DataFrame([{"kombo": (r["model"], r["effort"]), "butir": f"{r['kasus']}|{c}", "ok": v} for r in runs for c, v in r["cek"].items()])
    skor = x.pivot_table(index="butir", columns="kombo", values="ok", aggfunc="mean").astype(float)
    skor.columns = pd.MultiIndex.from_tuples(skor.columns)
    kasus = skor.index.str.split("|").str[0]
    bobot = 1 / pd.Series(kasus, index=skor.index).map(pd.Series(kasus).value_counts()).to_numpy()  # tiap kasus berbobot sama
    rng = np.random.default_rng(0)
    v, isi = skor.fillna(0).to_numpy(), skor.notna().to_numpy()
    acak = np.stack([np.bincount(rng.integers(0, len(v), len(v)), minlength=len(v)) for _ in range(n_boot)]) * bobot
    rata = lambda w: (w @ v) / np.maximum(w @ isi, 1e-12) * 100  # noqa: E731
    titik, boot = rata(bobot[None, :])[0], rata(acak)
    terbaik = int(np.argmax(titik))
    rows = []
    for i, (model, effort) in enumerate(skor.columns):
        g = [r for r in runs if (r["model"], r["effort"]) == (model, effort)]
        m, k = np.mean([r["token_masuk"] for r in g]), np.mean([r["token_keluar"] for r in g])
        beda = np.percentile(boot[:, terbaik] - boot[:, i], 2.5)
        per = {f"skor_{n}": skor[(model, effort)][kasus == n].mean() * 100 for n in ["daily", "weekly", "monthly", "evaluate"] if (kasus == n).any()}
        rows.append({"model": model, "effort": effort, "n_run": len(g), "skor": titik[i], "skor_min": np.percentile(boot[:, i], 2.5),
                     "skor_maks": np.percentile(boot[:, i], 97.5), "seri_dengan_terbaik": bool(beda <= 0), **per,
                     "kena_jebakan": np.mean([len(r["kena_jebakan"]) for r in g]), "format_salah": sum(r["format_salah"] for r in g),
                     "token_masuk": m, "token_keluar": k, "biaya_usd": biaya(model, m, k), "detik": np.median([r["detik"] for r in g])})
    out = pd.DataFrame(rows)
    return out.sort_values(["skor", "biaya_usd"], ascending=[False, True]).reset_index(drop=True)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    runs = baca() if "--semua-butir" in sys.argv else tanpa_ambigu(baca())
    if not runs:
        sys.exit("belum ada hasil; jalankan python benchmark/jalankan.py")
    t = tabel(runs)
    print(t.round({"biaya_usd": 4}).round(1).to_string(index=False) if len(t) < 3 else t.assign(biaya_usd=t["biaya_usd"].round(4)).round(
        {c: 1 for c in t.columns if t[c].dtype == float and c != "biaya_usd"}).to_string(index=False))
    if "--tulis" in sys.argv:
        t.round(4).to_csv(HASIL / "ringkasan.csv", index=False)


if __name__ == "__main__":
    main()

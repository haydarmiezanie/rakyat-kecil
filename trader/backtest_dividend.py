"""Backtest efek dividen: apa yang terjadi di sekitar cum-date dan ex-date?

Usage:
    python trader/backtest_dividend.py [--years 11] [--detail BBRI]

Pertanyaan (ditulis sebelum hasilnya dilihat, 2026-12-25). Cum-date = hari bursa terakhir untuk dapat dividen:
1. Seberapa dalam harga turun di ex-date, dibanding dividennya?
2. Beli di harga buka 5 hari bursa sebelum cum-date (cum-date = hari ke-5), jual di penutupan cum-date: untung?
3. Sudah pegang sampai penutupan cum-date: lebih baik dijual saat itu, atau ditahan melewati ex-date (1 atau 10 hari)?
4. Beli seperti nomor 2, lalu tahan sampai 10 hari bursa sesudah cum-date.

Dividen dihitung setelah pajak 10%. Fee dihitung untuk nomor 2 dan 4; nomor 3 tanpa fee, karena saham yang sudah
dipegang kena fee jual di kedua pilihan. "vs IHSG" = dikurangi gerak IHSG di hari yang sama. t dihitung dari
rata-rata per bulan, karena banyak saham membagi dividen di minggu yang sama.
"""
from __future__ import annotations

import argparse
import warnings

import numpy as np
import pandas as pd

from backtest_monthly import TRAIN_END, load_panels, total_return
from backtest_plan import monthly_t
from common import load_config

warnings.filterwarnings("ignore")
TAX, BEFORE, AFTER = 0.10, 5, 10
MEASURES = {"beli_h5_jual_cum": "Beli 5 hari sebelumnya, jual di cum-date (sesudah fee)",
            "beli_h5_vs_ihsg": "  sama, vs IHSG",
            "pegang_1h": "Tahan lewat ex-date 1 hari + dividen, vs IHSG",
            "pegang_10h": "Tahan 10 hari + dividen, vs IHSG",
            "beli_h5_tahan_10h": "Beli 5 hari sebelumnya, tahan 10 hari + dividen (sesudah fee), vs IHSG"}


def events(d: dict, fees: dict, min_value: float, min_price: float) -> pd.DataFrame:
    """Satu baris per dividen, semua angka dalam persen harga penutupan cum-date."""
    close, ihsg = d["close"].ffill(), d["ihsg"].to_numpy(float)
    pr = total_return(d["close"], d["div"] * 0)
    buy, sell = 1 + fees["buy_pct"] / 100, 1 - fees["sell_pct"] / 100
    rows = []
    for t in close:
        c, px, o = close[t].to_numpy(float), pr[t].to_numpy(float), d["open"][t].to_numpy(float)
        div, value = d["div"][t].to_numpy(float), d["value20"][t].to_numpy(float)
        for ex in np.flatnonzero(div > 0):
            cum, start = ex - 1, ex - BEFORE
            if start < 1 or cum + AFTER >= len(c) or not c[cum] >= min_price or not value[start - 1] >= min_value:
                continue
            if not (o[start] > 0 and np.isfinite(px[start - 1]) and d["vol"][t].iloc[ex] > 0):
                continue
            move = lambda a, b: (px[b] / px[a] - 1) * 100  # noqa: E731
            market = lambda a, b: (ihsg[b] / ihsg[a] - 1) * 100  # noqa: E731
            y = div[ex] / c[cum] * 100
            to_cum = c[start] / o[start] * px[cum] / px[start]  # dari harga buka hari beli
            net_div = y * (1 - TAX)
            rows.append({
                "ticker": t, "cum": close.index[cum], "ex": close.index[ex], "dividen": div[ex], "tutup_cum": c[cum], "yield": y,
                "turun_buka": -(o[ex] / c[cum] - 1) * 100, "turun_tutup": -(move(cum, ex) - market(cum, ex)),
                "turun_2h": -(move(cum, ex + 1) - market(cum, ex + 1)),
                "beli_h5_jual_cum": (to_cum * sell / buy - 1) * 100,
                "beli_h5_vs_ihsg": (to_cum * sell / buy - 1) * 100 - market(start - 1, cum),
                "pegang_1h": move(cum, ex) + net_div - market(cum, ex),
                "pegang_10h": move(cum, cum + AFTER) + net_div - market(cum, cum + AFTER),
                "beli_h5_tahan_10h": (to_cum * (px[cum + AFTER] / px[cum] * sell + net_div / 100) / buy - 1) * 100
                - market(start - 1, cum + AFTER),
            })
    return pd.DataFrame(rows)


def report(ev: pd.DataFrame, label: str) -> None:
    dates = pd.DatetimeIndex(ev["cum"])
    print(f"\n--- {label}: {len(ev)} dividen, {dates.to_period('M').nunique()} bulan, rata-rata {ev['yield'].mean():.2f}% dari harga")
    print(f"  Turun di ex-date: {ev['turun_buka'].mean():.2f}% saat buka, {ev['turun_tutup'].mean():.2f}% saat tutup (vs IHSG) "
          f"= {ev['turun_tutup'].mean() / ev['yield'].mean() * 100:.0f}% dari dividennya, "
          f"{ev['turun_2h'].mean() / ev['yield'].mean() * 100:.0f}% sampai besoknya")
    a = dates.year <= TRAIN_END
    for k, text in MEASURES.items():
        mean, t = monthly_t(ev[k].to_numpy(), dates)
        print(f"  {text:75} {mean:+.2f}% (t {t:+.1f}) | median {ev[k].median():+.2f}% | untung {(ev[k] > 0).mean() * 100:.0f}% | "
              f"A {ev[k][a].mean():+.2f}% B {ev[k][~a].mean():+.2f}%")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, default=11)
    ap.add_argument("--detail", nargs="*", default=["BBRI"], help="tampilkan tiap dividen saham ini")
    args = ap.parse_args()
    cfg = load_config()
    ev = events(load_panels(args.years), cfg["fees"], cfg["min_avg_value_idr"]["monthly"], cfg["min_price"])
    print(f"{ev['cum'].min().date()} s/d {ev['cum'].max().date()} | A = s/d {TRAIN_END}, B = sesudahnya")
    report(ev, "Semua")
    for label, lo, hi in [("Dividen kecil <1%", 0, 1), ("Sedang 1-3%", 1, 3), ("Besar >=3%", 3, np.inf)]:
        report(ev[(ev["yield"] >= lo) & (ev["yield"] < hi)], label)
    for t in args.detail:
        x = ev[ev["ticker"] == t]
        if len(x):
            report(x, t)
            print(x[["cum", "dividen", "tutup_cum", "yield", "turun_buka", "turun_tutup", "beli_h5_vs_ihsg", "pegang_1h", "pegang_10h"]]
                  .round(2).to_string(index=False))


if __name__ == "__main__":
    main()

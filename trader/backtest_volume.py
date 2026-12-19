"""Backtest sinyal volume: lama (1 hari vs 20 hari) vs baru (5 hari vs 50 hari sebelumnya).

Usage:
    python trader/backtest_volume.py [--years 3] [--per-year]

Cara uji, untuk setiap hari bursa terakhir tiap minggu (t):
- Saham layak: harga >= min_price, nilai transaksi rata-rata 20 hari >= batas weekly, ada transaksi di t.
- Sinyal dihitung hanya dari data sampai t.
- Beli di open t+1, jual di close t+5 (horizon weekly) atau t+20 (horizon ~1 bulan), harga disesuaikan
  dividen/split, dikurangi fee beli + jual dari config.
- Excess return = return saham - rata-rata return semua saham layak di tanggal yang sama
  (menghilangkan naik-turun pasar).
- Statistik dihitung per tanggal lalu dirata-rata antar tanggal (saham di tanggal yang sama saling
  berkorelasi). Horizon 20 hari memakai sampel tiap 4 minggu supaya tidak tumpang tindih.

Keterbatasan: memakai daftar saham saat ini (saham yang dulu delisting tidak ikut), hanya menguji
sinyal volume (bukan seluruh sistem), dan backtest bisa membuang ide jelek tapi tidak membuktikan ide bagus.
"""
from __future__ import annotations

import argparse
import warnings
from datetime import date, timedelta

import numpy as np
import pandas as pd
import yfinance as yf

from common import VOL_REF_DAYS, VOL_SHORT_DAYS, load_config, load_universe

warnings.filterwarnings("ignore")
BUCKETS = [("tinggi >=2x", 2.0, np.inf), ("sedang 1.3-2x", 1.3, 2.0), ("biasa <1.3x", -np.inf, 1.3)]
HORIZONS = [(5, 1), (20, 4)]  # (hari bursa, langkah sampel dalam minggu)


def load_data(years: int) -> dict:
    cfg = load_config()
    tickers = load_universe()
    end = date.today() + timedelta(days=1)
    start_sample = end - timedelta(days=365 * years)
    start_data = start_sample - timedelta(days=200)  # pemanasan rolling 55 hari bursa
    raw = yf.download([f"{t}.JK" for t in tickers], start=start_data.isoformat(), end=end.isoformat(),
                      interval="1d", group_by="ticker", auto_adjust=False, progress=False, threads=True)
    have = set(raw.columns.get_level_values(0))

    def panel(field: str) -> pd.DataFrame:
        return pd.DataFrame({t: raw[f"{t}.JK"][field] for t in tickers if f"{t}.JK" in have})

    close, adj, opn, vol = panel("Close"), panel("Adj Close"), panel("Open"), panel("Volume")
    keep = close.notna().any(axis=1)
    close, adj, opn, vol = close[keep], adj[keep], opn[keep], vol[keep]
    vol = vol.where(vol > 0)  # volume 0 = tidak ada transaksi / suspensi

    buy, sell = cfg["fees"]["buy_pct"] / 100, cfg["fees"]["sell_pct"] / 100
    entry = (opn * adj / close).shift(-1)
    weekly_last = close.index.to_series().groupby(close.index.to_period("W-FRI")).max()
    return {
        "close": close, "vol": vol,
        "value20": (close * vol).rolling(20, min_periods=15).mean(),
        "fwd": {h: (adj.shift(-h) * (1 - sell)) / (entry * (1 + buy)) - 1 for h, _ in HORIZONS},
        "dates": [d for d in weekly_last if d >= pd.Timestamp(start_sample)],
        "min_value": cfg["min_avg_value_idr"]["weekly"],
        "min_price": cfg["min_price"],
        "signals": {
            "LAMA 1h/20h": vol / vol.rolling(20, min_periods=15).mean(),
            "BARU 5h/50h": vol.rolling(VOL_SHORT_DAYS, min_periods=VOL_SHORT_DAYS).mean()
            / vol.shift(VOL_SHORT_DAYS).rolling(VOL_REF_DAYS, min_periods=int(VOL_REF_DAYS * 0.8)).mean(),
        },
    }


def evaluate(d: dict, sig: pd.DataFrame, h: int, step: int, dates: list) -> dict:
    per_date = {b[0]: [] for b in BUCKETS}
    obs = {b[0]: 0 for b in BUCKETS}
    hits = {b[0]: [] for b in BUCKETS}
    ics = []
    for t in dates[::step]:
        r, s = d["fwd"][h].loc[t], sig.loc[t]
        ok = ((d["close"].loc[t] >= d["min_price"]) & (d["value20"].loc[t] >= d["min_value"])
              & d["vol"].loc[t].notna() & s.notna() & r.notna())
        if ok.sum() < 15:
            continue
        r, s = r[ok], s[ok]
        ex = r - r.mean()
        ics.append(s.rank().corr(ex.rank()))
        for name, lo, hi in BUCKETS:
            m = (s >= lo) & (s < hi)
            if m.any():
                per_date[name].append(ex[m].mean())
                obs[name] += int(m.sum())
                hits[name].extend((ex[m] > 0).tolist())
    ic = np.array(ics)
    out = {"tanggal": len(ic),
           "ic": ic.mean() if len(ic) else np.nan,
           "ic_t": ic.mean() / (ic.std(ddof=1) / np.sqrt(len(ic))) if len(ic) > 1 else np.nan}
    for name, *_ in BUCKETS:
        x = np.array(per_date[name])
        mean = x.mean() * 100 if len(x) else np.nan
        se = x.std(ddof=1) / np.sqrt(len(x)) * 100 if len(x) > 1 else np.nan
        out[name] = {"obs": obs[name], "excess_pct": mean, "ci95": (mean - 1.96 * se, mean + 1.96 * se),
                     "hit_pct": np.mean(hits[name]) * 100 if hits[name] else np.nan}
    return out


def report(d: dict, dates: list) -> None:
    for h, step in HORIZONS:
        print(f"\n=== Horizon {h} hari bursa (sampel tiap {step} minggu, tanpa tumpang tindih) ===")
        for label, sig in d["signals"].items():
            res = evaluate(d, sig, h, step, dates)
            print(f"{label}: {res['tanggal']} tanggal | korelasi sinyal vs hasil (IC) {res['ic']:+.3f} "
                  f"(t = {res['ic_t']:+.2f})")
            for name, *_ in BUCKETS:
                b = res[name]
                print(f"   {name:14} obs {b['obs']:5} | excess {b['excess_pct']:+6.2f}% "
                      f"[95%: {b['ci95'][0]:+.2f} s/d {b['ci95'][1]:+.2f}] | "
                      f"menang vs rata-rata {b['hit_pct']:5.1f}%")
            if step > 1:
                # Hasil bisa bergantung pada minggu mana sampel dimulai; tampilkan semua pergeseran.
                phases = [evaluate(d, sig, h, step, dates[k:]) for k in range(step)]
                ics = ", ".join(f"{p['ic']:+.3f} (t {p['ic_t']:+.2f})" for p in phases)
                hi = ", ".join(f"{p['tinggi >=2x']['excess_pct']:+.2f}%" for p in phases)
                avg_ic = np.nanmean([p["ic"] for p in phases])
                avg_hi = np.nanmean([p["tinggi >=2x"]["excess_pct"] for p in phases])
                print(f"   cek {step} titik mulai sampel -> IC: {ics} | rata-rata {avg_ic:+.3f}")
                print(f"   {'':22}-> excess tinggi >=2x: {hi} | rata-rata {avg_hi:+.2f}%")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, default=3)
    ap.add_argument("--per-year", action="store_true", help="tampilkan juga hasil per tahun")
    args = ap.parse_args()
    d = load_data(args.years)
    dates = d["dates"]
    print(f"saham: {d['close'].shape[1]} | tanggal sampel mingguan: {len(dates)} "
          f"({dates[0].date()} s/d {dates[-1].date()})")
    report(d, dates)
    if args.per_year:
        for year in sorted({t.year for t in dates}):
            sub = [t for t in dates if t.year == year]
            print(f"\n##### {year} ({len(sub)} minggu)")
            report(d, sub)
    print("\nt di atas ~2 baru meyakinkan. Excess = selisih dengan rata-rata semua saham di tanggal yang sama.")


if __name__ == "__main__":
    main()

"""Backtest aturan buang: apakah saham yang lolos sebuah aturan memang lebih baik daripada yang dibuang?

Usage:
    python trader/backtest_aturan.py [--mode weekly] [--years 3] [--top 10]

Untuk menguji aturan baru, tambahkan SATU baris di ATURAN, lalu jalankan. Tulis aturannya sebelum melihat hasil,
dan jangan diutak-atik sesudahnya. Kolom yang tersedia untuk tiap sinyal: ticker, date, close, atr, rank (0 = skor
teknikal tertinggi), order, sl, tp1, res60 (harga tertinggi 60 hari), ihsg, ihsg_ma20, ihsg_ma50.

Cara uji: sinyal, harga antre, SL, TP1, dan simulasinya sama dengan backtest_plan.py (candle per jam, sesudah fee).
Yang dibandingkan rata-rata R trade yang terisi. Aturan per saham dibandingkan di bulan yang sama, supaya naik-turun
pasar tidak ikut terhitung. Aturan pasar (semua saham di satu tanggal bernasib sama) dibandingkan antar bulan.

Vonis, A = 2/3 waktu pertama, B = 1/3 terakhir:
- LOLOS            : yang lolos lebih baik di A dan B, dan t >= batas (1,96 untuk satu aturan, naik kalau aturannya banyak)
- BELUM MEYAKINKAN : lebih baik di A dan B, tapi t di bawah batas
- GAGAL            : tidak lebih baik di salah satu periode
LOLOS hanya berarti aturan itu memilah. Kalau R-nya tetap minus, sistemnya tetap rugi.
"""
from __future__ import annotations

import argparse
from statistics import NormalDist

import numpy as np
import pandas as pd
import yfinance as yf

import backtest_plan as bp
from common import load_config

ATURAN = {  # nama: fungsi yang mengembalikan True untuk sinyal yang LOLOS (tidak dibuang)
    "TP1 di bawah harga tertinggi 60 hari": lambda q: q["tp1"] <= q["res60"],  # diuji 2026-12-23
    "IHSG di atas MA20 dan MA50": lambda q: (q["ihsg"] > q["ihsg_ma20"]) & (q["ihsg"] > q["ihsg_ma50"]),  # diuji 2026-12-23
    "SL paling jauh 8%": lambda q: q["sl"] / q["order"] >= 0.92,  # diuji 2026-12-25
}


def batas_t(n_aturan: int) -> float:
    """Batas t dua sisi 5%, dibagi jumlah aturan yang dicoba (Bonferroni)."""
    return NormalDist().inv_cdf(1 - 0.05 / 2 / n_aturan)


def bandingkan(r: np.ndarray, lolos: np.ndarray, dates: pd.DatetimeIndex) -> dict:
    d = pd.DataFrame({"r": r, "lolos": np.asarray(lolos, bool), "tgl": dates, "bulan": dates.to_period("M").astype(str)}).dropna(subset=["r"])
    ya, tidak = (d[d["lolos"] == k].groupby("bulan")["r"].mean() for k in (True, False))
    out = {"n_lolos": int(d["lolos"].sum()), "n_buang": int((~d["lolos"]).sum()), "r_lolos": d.loc[d["lolos"], "r"].mean(), "r_buang": d.loc[~d["lolos"], "r"].mean()}
    if (d.groupby("tgl")["lolos"].nunique() == 1).all():  # aturan pasar
        beda, se, n = ya.mean() - tidak.mean(), np.sqrt(ya.var(ddof=1) / max(len(ya), 1) + tidak.var(ddof=1) / max(len(tidak), 1)), min(len(ya), len(tidak))
    else:
        x = (ya - tidak).dropna()
        beda, se, n = x.mean(), x.std(ddof=1) / np.sqrt(max(len(x), 1)), len(x)
    return {**out, "selisih": float(beda), "t": float(beda / se) if se and se > 0 else np.nan, "n_bulan": n}


def vonis(selisih_a: float, selisih_b: float, t: float, n_aturan: int) -> str:
    if not (selisih_a > 0 and selisih_b > 0):
        return "GAGAL"
    return "LOLOS" if t >= batas_t(n_aturan) else "BELUM MEYAKINKAN"


def sinyal(mode: str, years: int, top: int, cfg: dict) -> tuple[pd.DataFrame, np.ndarray]:
    m = cfg["modes"][mode]
    rule = bp.Rule(m["entry_atr_below"], m["sl_atr"], m["tp1_atr"], m["horizon_days"], m["entry_valid_days"])
    prices = bp.load_prices(years)
    sig = bp.build_signals(prices, bp.load_hourly(list(prices)), mode, cfg, years, rule.horizon + rule.valid + 1)
    t = bp.Tester(bp.subset(sig, (sig["meta"]["rank"] < top).to_numpy()), cfg["fees"])
    q, x = t.sig["meta"].copy(), t.run(rule)
    q["order"], q["sl"], q["tp1"] = bp.levels(q["close"].to_numpy(), q["atr"].to_numpy(), rule)
    tinggi = {k: d["High"].rolling(60).max() for k, d in prices.items()}
    q["res60"] = [tinggi[k].get(d, np.nan) for k, d in zip(q["ticker"], q["date"])]
    ihsg = yf.download("^JKSE", period=f"{years + 1}y", auto_adjust=False, progress=False)["Close"].squeeze().dropna()
    for nama, s in {"ihsg": ihsg, "ihsg_ma20": ihsg.rolling(20).mean(), "ihsg_ma50": ihsg.rolling(50).mean()}.items():
        q[nama] = s.reindex(q["date"], method="ffill").to_numpy()
    return q, np.where(x["status"] != "not_filled", x["r"], np.nan)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["daily", "weekly"], default="weekly")
    ap.add_argument("--years", type=int, default=3)
    ap.add_argument("--top", type=int, default=10, help="jumlah saham skor teknikal tertinggi per tanggal")
    a = ap.parse_args()
    q, r = sinyal(a.mode, a.years, a.top, load_config())
    dates = pd.DatetimeIndex(q["date"])
    batas = dates.min() + (dates.max() - dates.min()) * 2 / 3
    print(f"{a.mode}: {len(q)} sinyal, {np.isfinite(r).sum()} terisi, {dates.min():%Y-%m-%d} s/d {dates.max():%Y-%m-%d}. B mulai {batas:%Y-%m-%d}. "
          f"Batas t untuk {len(ATURAN)} aturan: {batas_t(len(ATURAN)):.2f}")
    for nama, f in ATURAN.items():
        lolos = f(q).to_numpy(bool)
        semua, pa, pb = (bandingkan(r[k], lolos[k], dates[k]) for k in (np.ones(len(q), bool), dates <= batas, dates > batas))
        print(f"\n{nama}: {vonis(pa['selisih'], pb['selisih'], semua['t'], len(ATURAN))}\n"
              f"  lolos {semua['n_lolos']} trade {semua['r_lolos']:+.3f}R | dibuang {semua['n_buang']} trade {semua['r_buang']:+.3f}R | "
              f"selisih {semua['selisih']:+.3f}R (t {semua['t']:+.1f}, {semua['n_bulan']} bulan) | A {pa['selisih']:+.3f} B {pb['selisih']:+.3f}")


if __name__ == "__main__":
    main()

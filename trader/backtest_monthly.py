"""Backtest mode monthly: apakah ada cara memilih saham yang untung untuk pegang ~1 bulan?

Usage:
    python trader/backtest_monthly.py [--years 11] [--top 10]

Aturan uji ini ditulis SEBELUM hasilnya dilihat (2026-12-25), supaya tidak memilih yang kebetulan bagus.

Bagian 1, aturan sekarang: 10 saham dengan skor teknikal tertinggi tiap akhir bulan, dengan harga antre, SL, TP1,
dan lama pegang mode monthly dari config.json. Skor fundamental tidak ikut, karena tidak ada data historisnya.

Bagian 2, tiga ide pemilihan saham (hanya tiga, tidak ditambah setelah melihat hasil):
- Kuat 12 bulan : return dari 252 sampai 21 hari bursa lalu (bulan terakhir dilewati)
- Tenang        : naik-turun harian terkecil selama 252 hari bursa
- Dividen tinggi: dividen 365 hari terakhir dibagi harga
Tiap akhir bulan pegang `top` saham teratas, porsi sama. Saham baru dibeli di harga buka besoknya, saham yang
keluar dijual di penutupan akhir bulan. Fee hanya untuk saham yang berganti. Dividen dihitung.

Pembanding: rata-rata semua saham layak, dan IHSG. IHSG tidak menghitung dividen, jadi lawan IHSG dividen
saham juga tidak dihitung. Kedua pembanding tanpa fee.

Periode: A = sampai 2022, B = 2023 dan sesudahnya.
- LOLOS            : lebih baik dari rata-rata saham DAN dari IHSG di periode A dan B, dan t >= 2,4
                     (batas t lebih tinggi dari 2 karena ada tiga ide yang dicoba)
- BELUM MEYAKINKAN : sama, tapi t < 2,4
- GAGAL            : kalah dari salah satu pembanding di salah satu periode

Keterbatasan: daftar saham adalah daftar sekarang. Saham yang delisting tidak ikut dan saham yang dulu kecil lalu
meroket justru ikut, jadi hasilnya cenderung terlalu bagus, terutama untuk "Kuat 12 bulan".
"""
from __future__ import annotations

import argparse
import warnings
from datetime import date, timedelta

import numpy as np
import pandas as pd

from common import DATA_DIR, load_config, load_universe

warnings.filterwarnings("ignore")
MOMENTUM, CALM, DIVIDEND = "Kuat 12 bulan", "Tenang", "Dividen tinggi"
TRAIN_END, MIN_T, YEAR_BARS = 2022, 2.4, 252
MAX_MOVE = 0.40  # batas auto rejection BEI paling lebar 35%, jadi di atas ini galat data


# ---------------------------------------------------------------- data
def load_raw(years: int) -> pd.DataFrame:
    """Harga harian + dividen. Disimpan di data/cache supaya backtest di hari yang sama tidak mengunduh ulang."""
    path = DATA_DIR / "cache" / f"harian_{years}y.pkl"
    if path.exists() and date.fromtimestamp(path.stat().st_mtime) == date.today():
        return pd.read_pickle(path)
    import yfinance as yf
    end = date.today() + timedelta(days=1)
    raw = yf.download([f"{t}.JK" for t in load_universe()] + ["^JKSE"], start=(end - timedelta(days=366 * years)).isoformat(),
                      end=end.isoformat(), interval="1d", group_by="ticker", auto_adjust=False, actions=True,
                      progress=False, threads=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw.to_pickle(path)
    return raw


def clean_close(close: pd.DataFrame) -> pd.DataFrame:
    """Kosongkan harga yang melompat mustahil lalu kembali lagi dalam 10 hari bursa (galat data)."""
    out = close.copy()
    for t in close:
        s = close[t].dropna()
        ratio = (s / s.shift()).to_numpy()
        jumps = np.flatnonzero(np.abs(ratio - 1) > MAX_MOVE)
        done = -1
        for a, i in enumerate(jumps):
            back = [j for j in jumps[a + 1:] if j - i <= 10 and 0.8 <= ratio[i] * ratio[j] <= 1.25]
            if i >= done and back:
                out.loc[s.index[i: back[0]], t] = np.nan
                done = back[0] + 1
    return out


def total_return(close: pd.DataFrame, div: pd.DataFrame) -> pd.DataFrame:
    """Indeks nilai (mulai 1) termasuk dividen. Lompatan mustahil yang tersisa dianggap 0%."""
    c = close.ffill()
    r = (c + div.fillna(0)) / c.shift() - 1
    r = r.where((c / c.shift() - 1).abs() <= MAX_MOVE, 0.0)
    return (1 + r.fillna(0)).cumprod().where(c.notna())


def load_panels(years: int) -> dict:
    raw = load_raw(years)
    f = {k: raw.xs(k, axis=1, level=1).rename(columns=lambda c: c.removesuffix(".JK"))
         for k in ["Open", "High", "Low", "Close", "Volume", "Dividends"]}
    traded = (f["Volume"].drop(columns="^JKSE") > 0).sum(axis=1)
    f = {k: v[traded >= 30] for k, v in f.items()}  # buang hari libur yang ikut terisi
    ihsg = f["Close"]["^JKSE"].ffill()
    f = {k: v.drop(columns="^JKSE") for k, v in f.items()}
    close = clean_close(f["Close"])
    ok = close.notna()
    vol = f["Volume"].where(ok & (f["Volume"] > 0))
    div = f["Dividends"].fillna(0)
    return {"open": f["Open"].where(ok), "high": f["High"].where(ok), "low": f["Low"].where(ok), "close": close,
            "vol": vol, "div": div, "ihsg": ihsg, "tr": total_return(close, div), "pr": total_return(close, div * 0),
            "value20": (close * vol).rolling(20, min_periods=15).mean()}


# ---------------------------------------------------------------- sinyal & portofolio
def signals(close: pd.DataFrame, div: pd.DataFrame, tr: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Makin besar makin dipilih. Hanya memakai data sampai tanggal itu."""
    old = tr.shift(YEAR_BARS).notna()
    daily = tr / tr.shift() - 1
    return {MOMENTUM: tr.shift(21) / tr.shift(YEAR_BARS) - 1,
            CALM: -daily.rolling(YEAR_BARS).std().where(old),
            DIVIDEND: (div.fillna(0).rolling("365D").sum() / close.ffill()).where(old)}


def forward(opn: pd.DataFrame, close: pd.DataFrame, index: pd.DataFrame, t0, t1) -> tuple[pd.Series, pd.Series]:
    """Return sampai penutupan t1: (beli di harga buka sesudah t0, sudah dipegang sejak penutupan t0)."""
    nxt = index.index[index.index.get_loc(t0) + 1]
    new = close.loc[nxt] / opn.loc[nxt] * index.loc[t1] / index.loc[nxt] - 1
    return new, index.loc[t1] / index.loc[t0] - 1


def trading_cost(holdings: list[set], fees: dict) -> list[float]:
    """Fee per periode sebagai porsi portofolio: beli yang baru masuk, jual yang tidak dipegang lagi."""
    out = []
    for i, now in enumerate(holdings):
        before = holdings[i - 1] if i else set()
        after = holdings[i + 1] if i + 1 < len(holdings) else set()
        out.append(len(now - before) / len(now) * fees["buy_pct"] / 100
                   + len(now - after) / len(now) * fees["sell_pct"] / 100)
    return out


def rebalance_dates(index: pd.DatetimeIndex, offset: int = 0) -> list:
    """Hari bursa terakhir tiap bulan, digeser `offset` hari bursa. Bulan yang belum selesai tidak dipakai."""
    last = index.to_series().groupby(index.to_period("M")).max()[:-1]
    pos = index.get_indexer(last) + offset
    return [index[p] for p in pos if YEAR_BARS < p < len(index)]


def run(p: dict, sig: pd.DataFrame, cfg: dict, top: int, offset: int = 0, drop: tuple = ()) -> pd.DataFrame:
    dates = rebalance_dates(p["close"].index, offset)
    rows, held = [], []
    for t0, t1 in zip(dates[:-1], dates[1:]):
        ok = ((p["close"].loc[t0] >= cfg["min_price"]) & (p["value20"].loc[t0] >= cfg["min_avg_value_idr"]["monthly"])
              & p["vol"].loc[t0].notna() & p["tr"].shift(YEAR_BARS).loc[t0].notna() & ~p["close"].columns.isin(drop))
        new, old = forward(p["open"], p["close"], p["tr"], t0, t1)
        new_pr, old_pr = forward(p["open"], p["close"], p["pr"], t0, t1)
        s = sig.loc[t0][ok & sig.loc[t0].notna() & new.notna()].sort_values(ascending=False, kind="stable")
        pick = set(s.index[:top])
        before = held[-1] if held else set()
        ret = lambda a, b: np.mean([b[x] if x in before else a[x] for x in pick])  # noqa: E731
        rows.append({"date": t0, "gross": ret(new, old), "gross_harga": ret(new_pr, old_pr), "semua": old[ok].mean(),
                     "ihsg": p["ihsg"].loc[t1] / p["ihsg"].loc[t0] - 1, "n_layak": int(ok.sum())})
        held.append(pick)
    df = pd.DataFrame(rows).set_index("date")
    cost = np.array(trading_cost(held, cfg["fees"]))
    return df.assign(biaya=cost, net=df["gross"] - cost, net_harga=df["gross_harga"] - cost)


# ---------------------------------------------------------------- penilaian
def t_stat(x: pd.Series) -> float:
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x))))


def edges(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({"vs_semua": df["net"] - df["semua"], "vs_ihsg": df["net_harga"] - df["ihsg"]})


def verdict(df: pd.DataFrame) -> str:
    e = edges(df)
    a = e.index.year <= TRAIN_END
    if not ((e[a].mean() > 0).all() and (e[~a].mean() > 0).all()):
        return "GAGAL"
    return "LOLOS" if t_stat(e["vs_semua"]) >= MIN_T else "BELUM MEYAKINKAN"


def per_year(x: pd.Series) -> float:
    return ((1 + x).prod() ** (12 / len(x)) - 1) * 100


def drawdown(x: pd.Series) -> float:
    v = np.r_[1.0, (1 + x).cumprod()]
    return (v / np.maximum.accumulate(v) - 1).min() * 100


def loss_chance(x: pd.Series, months: int = 12, limit: float = 10) -> float:
    """Persen bulan mulai yang nilainya sempat turun >= limit% dari modal awal dalam `months` bulan."""
    v = x.to_numpy()
    return float(np.mean([np.cumprod(1 + v[i: i + months]).min() <= 1 - limit / 100
                          for i in range(len(v) - months + 1)]) * 100)


def current_rule(p: dict, cfg: dict, top: int) -> pd.DataFrame:
    """Bagian 1: aturan monthly di config, candle harian (TP di hari terisi tidak dihitung)."""
    from backtest_plan import Rule, score_history, simulate, windows
    m = cfg["modes"]["monthly"]
    rule = Rule(m["entry_atr_below"], m["sl_atr"], m["tp1_atr"], m["horizon_days"], m["entry_valid_days"])
    days = rule.horizon + rule.valid
    dates = rebalance_dates(p["close"].index)
    out = []
    for t in p["close"]:
        df = pd.DataFrame({"Open": p["open"][t], "High": p["high"][t], "Low": p["low"][t], "Close": p["close"][t],
                           "Volume": p["vol"][t]}).dropna()
        s = score_history(df) if len(df) >= 60 else None
        if s is None:
            continue
        at = np.flatnonzero((df.index.isin(dates) & s["score"].notna() & (df["Close"] >= cfg["min_price"])
                             & (s["value20"] >= cfg["min_avg_value_idr"]["monthly"])).to_numpy())
        if not len(at):
            continue
        win = windows(df, at, days)
        full = win.pop("complete")
        at, win = at[full], {k: v[full] for k, v in win.items()}
        if not len(at):
            continue
        res = simulate(win, df["Close"].to_numpy()[at], s["atr"].to_numpy()[at], rule, cfg["fees"], tp_in_fill_bar=False)
        end = df.index[np.minimum(at + 1 + res["exit_day"].astype(int), len(df) - 1)]
        out.append(pd.DataFrame({"date": df.index[at], "ticker": t, "score": s["score"].to_numpy()[at], "end": end,
                                 "status": res["status"], "r": res["r"], "pct": res["pct"]}))
    d = pd.concat(out).sort_values(["date", "score"], ascending=[True, False])
    d["rank"] = d.groupby("date").cumcount()
    d["ihsg_pct"] = (p["ihsg"].reindex(d["end"]).to_numpy() / p["ihsg"].reindex(d["date"]).to_numpy() - 1) * 100
    return d[d["rank"] < top].assign(n=lambda x: x.groupby("date")["ticker"].transform("size"))


def report_current(d: pd.DataFrame) -> None:
    print("\n=== 1. Aturan monthly sekarang (skor teknikal tertinggi + antre/SL/TP dari config) ===")
    year = d["date"].dt.year
    for label, g in [("semua", d), (f"A s/d {TRAIN_END}", d[year <= TRAIN_END]), ("B sesudahnya", d[year > TRAIN_END])]:
        f = g[g["status"] != "not_filled"]
        m = f.groupby("date")["r"].mean()
        diff = (f["pct"] - f["ihsg_pct"]).groupby(f["date"]).mean()
        share = f["status"].value_counts(normalize=True) * 100
        print(f"{label:13} {len(g):5} sinyal, terisi {len(f) / len(g) * 100:3.0f}% | rata-rata {f['r'].mean():+.3f}R "
              f"(t {t_stat(m):+.1f}) = {f['pct'].mean():+.2f}% per trade | untung {(f['pct'] > 0).mean() * 100:.0f}% | "
              f"TP1 {share.get('win', 0):.0f}% SL {share.get('loss', 0):.0f}% waktu habis {share.get('expired', 0):.0f}% | "
              f"vs IHSG {diff.mean():+.2f}% (t {t_stat(diff):+.1f})")


def report_idea(name: str, df: pd.DataFrame) -> None:
    e = edges(df)
    a = df.index.year <= TRAIN_END
    print(f"\n{name}: {verdict(df)}")
    for label, m in [("semua", a | True), (f"A s/d {TRAIN_END}", a), ("B sesudahnya", ~a)]:
        g, x = df[m], e[m]
        print(f"  {label:13} {len(g):3} bulan | {per_year(g['net']):+6.1f}%/tahun sesudah fee | rata-rata saham "
              f"{per_year(g['semua']):+6.1f}% | selisih/bulan {x['vs_semua'].mean() * 100:+.2f}% (t {t_stat(x['vs_semua']):+.1f}) | "
              f"tanpa dividen {per_year(g['net_harga']):+6.1f}% vs IHSG {per_year(g['ihsg']):+5.1f}%, "
              f"selisih/bulan {x['vs_ihsg'].mean() * 100:+.2f}% (t {t_stat(x['vs_ihsg']):+.1f}) | turun terdalam {drawdown(g['net']):.0f}%")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, default=11)
    ap.add_argument("--top", type=int, default=10)
    args = ap.parse_args()
    cfg = load_config()
    p = load_panels(args.years)
    report_current(current_rule(p, cfg, args.top))

    sig = signals(p["close"], p["div"], p["tr"])
    print(f"\n=== 2. Tiga ide pemilihan saham (pegang {args.top} saham, ganti tiap bulan) ===")
    base = {name: run(p, s, cfg, args.top) for name, s in sig.items()}
    first = next(iter(base.values()))
    print(f"{first.index[0].date()} s/d {first.index[-1].date()}, {first['n_layak'].min()}-{first['n_layak'].max()} saham layak per bulan")
    for name, df in base.items():
        report_idea(name, df)
    print("\nPeluang modal sempat turun 10% dalam 12 bulan: " + ", ".join(
        f"{k} {loss_chance(x):.0f}%" for k, x in [*((n, d["net"]) for n, d in base.items()), ("IHSG", first["ihsg"])]))

    growth = p["tr"].ffill().iloc[-1] / p["tr"].bfill().iloc[0]
    rockets = tuple(growth.sort_values(ascending=False).index[:5])
    print(f"\n=== 3. Apakah hasilnya tahan? Selisih/bulan vs rata-rata saham (periode A / B) ===\nSaham paling meroket: {', '.join(rockets)}")
    checks = {"3 saham": {"top": 3}, "5 saham": {"top": 5}, "20 saham": {"top": 20}, "geser 5 hari": {"offset": 5},
              "geser 10 hari": {"offset": 10}, "geser 15 hari": {"offset": 15}, "tanpa 5 yang meroket": {"drop": rockets}}
    liquid = p["value20"].rank(axis=1, ascending=False) <= 45  # mirip LQ45 saat itu, lebih sedikit bias daftar saham
    for name, s in sig.items():
        x = edges(run(p, s.where(liquid), cfg, args.top))["vs_semua"] * 100
        a = x.index.year <= TRAIN_END
        parts = [f"45 terlikuid {x[a].mean():+.2f}/{x[~a].mean():+.2f} (t {t_stat(x):+.1f})"]
        for label, kw in checks.items():
            x = edges(run(p, s, cfg, **{"top": args.top, **kw}))["vs_semua"] * 100
            a = x.index.year <= TRAIN_END
            parts.append(f"{label} {x[a].mean():+.2f}/{x[~a].mean():+.2f}")
        print(f"{name:15} " + " | ".join(parts))


if __name__ == "__main__":
    main()

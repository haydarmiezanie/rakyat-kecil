"""Backtest aturan plan: harga antre, SL, TP1, dan lama pegang.

Usage:
    python trader/backtest_plan.py [--modes weekly daily] [--years 3] [--top 10]

Cara uji:
- Tanggal sinyal: weekly = hari bursa terakhir tiap minggu, daily = setiap hari bursa.
- Tiap tanggal ambil saham dengan skor teknikal tertinggi (rumus sama dengan analyze.py, hanya dari data
  sampai tanggal itu) yang lolos filter harga dan likuiditas.
- Level dihitung seperti plan.py; trade disimulasikan seperti journal.py (order terisi hanya kalau harga
  turun MELEWATI harga antre, SL dan TP di candle yang sama = SL, fee termasuk), tapi memakai candle per jam.
  Dengan candle harian, harga tertinggi bisa terjadi sebelum order terisi, sehingga TP dekat terlihat jauh
  lebih bagus dari kenyataan. Hari yang tidak punya data per jam memakai candle harian.
- TP di jam yang sama dengan jam terisi tidak dihitung, kecuali order terisi di harga buka jam itu.
- R per sinyal: sinyal yang tidak terisi dihitung 0. Ini yang dibandingkan, supaya aturan yang jarang
  terisi tidak terlihat bagus hanya karena sedikit trade.
- t dihitung dari rata-rata per bulan, karena trade di minggu yang sama bergerak bersama-sama.
- Pemilihan aturan: pilih yang terbaik di 2/3 waktu pertama (latih), lalu nilai di 1/3 terakhir (uji).

Keterbatasan: skor fundamental dan berita tidak ikut diuji (tidak ada data historisnya), daftar saham memakai
saham saat ini (yang delisting tidak ikut), dividen tidak dihitung, dan data per jam Yahoo hanya tersedia sekitar
3 tahun terakhir. Backtest bisa membuang ide jelek tapi tidak membuktikan ide bagus.
"""
from __future__ import annotations

import argparse
import itertools
import warnings
from datetime import date, timedelta
from typing import NamedTuple

import numpy as np
import pandas as pd

from common import VOL_REF_DAYS, VOL_SHORT_DAYS, atr, load_config, load_universe, macd, rsi

warnings.filterwarnings("ignore")
WARMUP_BARS = 60  # sama dengan technicals()


class Rule(NamedTuple):
    zone: float | None  # entry_atr_below; antre di tengah zona = close - zone/2 ATR. None = beli di harga buka
    sl: float           # jarak SL dari harga beli (ATR)
    tp: float | None    # jarak TP1 dari harga beli (ATR). None = tanpa target
    horizon: int        # hari bursa, hari terisi = hari ke-1
    valid: int          # berapa hari order antre


GRID = {  # nilai yang diuji; nilai config saat ini selalu ikut
    "weekly": {"zone": [None, 0.0, 0.75, 1.5], "sl": [1.0, 1.5, 2.0, 2.5],
               "tp": [1.0, 1.5, 2.0, 3.0, 4.5, None], "horizon": [5, 10, 15]},
    "daily": {"zone": [None, 0.0, 0.5, 1.0], "sl": [0.5, 0.8, 1.2, 1.6],
              "tp": [0.5, 0.8, 1.2, 1.6, 2.5, None], "horizon": [1, 2, 3]},
}


# ---------------------------------------------------------------- sinyal
def score_history(df: pd.DataFrame) -> pd.DataFrame:
    """technical_score() untuk setiap candle sekaligus. df hanya berisi hari yang ada transaksinya."""
    c, v = df["Close"], df["Volume"]
    ma20, ma50, ma200 = (c.rolling(n).mean() for n in (20, 50, 200))
    r = rsi(c)
    hist = macd(c)[2]
    high20 = df["High"].shift(1).rolling(20).max()
    vr = v.rolling(VOL_SHORT_DAYS).mean() / v.shift(VOL_SHORT_DAYS).rolling(
        VOL_REF_DAYS, min_periods=int(VOL_REF_DAYS * 0.8)).mean()
    dist = (c / ma20 - 1) * 100
    s = 10.0 * (c > ma20) + 10 * (ma20 > ma50) + 10 * (c > ma200) + 5 * (c > ma50)
    s += np.select([r.between(50, 68), (r > 68) & (r <= 75), r > 75, (r >= 40) & (r < 50)], [15, 7, -5, 5], 0)
    s += 8 * (hist > 0) + 7 * (hist > hist.shift(1))
    s += np.select([vr >= 2, vr >= 1.3], [12, 7], 0)
    s += np.select([c >= high20, c >= high20 * 0.97], [13, 6], 0)
    s += np.select([dist > 12, dist > 8, dist.between(0, 5)], [-10, -4, 10], 0)
    s = s.clip(0, 100)
    s.iloc[: WARMUP_BARS - 1] = np.nan
    return pd.DataFrame({"score": s, "atr": atr(df), "value20": (c * v).rolling(20).mean()})


def windows(df: pd.DataFrame, at: np.ndarray, n: int) -> dict:
    """n candle setelah tiap posisi `at`, bentuk (sinyal, hari). complete=False kalau datanya belum cukup."""
    idx = np.asarray(at)[:, None] + np.arange(1, n + 1)
    ok = idx < len(df)
    win = {k: np.where(ok, df[k].to_numpy(float)[np.minimum(idx, len(df) - 1)], np.nan)
           for k in ["Open", "High", "Low", "Close"]}
    return {**win, "complete": ok.all(axis=1)}


def hourly_windows(df: pd.DataFrame, hourly: pd.DataFrame | None, at: np.ndarray, n: int) -> dict:
    """Seperti windows(), tapi candle per jam. "Day" = hari ke berapa setelah sinyal (0 = besoknya).

    Hari tanpa data per jam, atau yang harganya tidak cocok dengan data harian, memakai satu candle harian.
    """
    cols = ["Open", "High", "Low", "Close"]
    daily = df[cols].to_numpy(float)
    per_day = [daily[i: i + 1] for i in range(len(df))]
    if hourly is not None and len(hourly):
        x = hourly[cols].dropna()
        idx = x.index if x.index.tz is None else x.index.tz_localize(None)
        days, first = np.unique(idx.normalize(), return_index=True)
        for i, part in zip(df.index.get_indexer(pd.DatetimeIndex(days)), np.split(x.to_numpy(float), first[1:])):
            if i >= 0 and abs(part[-1, 3] / daily[i, 3] - 1) <= 0.01:
                per_day[i] = part
    size = np.array([len(x) for x in per_day])
    start = np.r_[0, size.cumsum()]
    flat, day_of = np.concatenate(per_day), np.repeat(np.arange(len(df)), size)

    at = np.asarray(at)
    complete = at + n < len(df)
    first, last = start[np.minimum(at + 1, len(df))], start[np.minimum(at + 1 + n, len(df))]
    idx = first[:, None] + np.arange(max(int((last - first).max()), 1))
    ok = idx < last[:, None]
    safe = np.minimum(idx, len(flat) - 1)
    win = {k: np.where(ok, flat[safe, j], np.nan) for j, k in enumerate(cols)}
    return {**win, "Day": np.where(ok, day_of[safe] - at[:, None] - 1.0, np.nan), "complete": complete}


# ---------------------------------------------------------------- level & simulasi
def _tick(p: np.ndarray) -> np.ndarray:
    return np.select([p < 200, p < 500, p < 2000, p < 5000], [1, 2, 5, 10], 25)


def _round_tick(p: np.ndarray, down: bool = False) -> np.ndarray:
    t = _tick(p)
    return (np.floor(p / t + 1e-9) if down else np.round(p / t)) * t


def levels(close: np.ndarray, atr_val: np.ndarray, rule: Rule) -> tuple:
    """(harga antre, SL, TP1) seperti build_plan(). zone None: `close` diisi harga beli."""
    hi = _round_tick(close)
    lo = np.minimum(_round_tick(close - (rule.zone or 0) * atr_val), hi)
    entry = _round_tick((lo + hi) / 2)
    sl = _round_tick(entry - rule.sl * atr_val, down=True)
    sl = np.where(sl >= entry, entry - _tick(entry), sl)
    tp = np.full(len(entry), np.inf) if rule.tp is None else _round_tick(entry + rule.tp * atr_val, down=True)
    return entry, sl, tp


def risk_reward(close: np.ndarray, atr_val: np.ndarray, rule: Rule, fees: dict) -> np.ndarray:
    """R/R ke TP1 sesudah fee, seperti build_plan()."""
    entry, sl, tp = levels(close, atr_val, rule)
    buy, sell = 1 + fees["buy_pct"] / 100, 1 - fees["sell_pct"] / 100
    return (tp * sell - entry * buy) / (entry * buy - sl * sell)


def simulate(win: dict, close: np.ndarray, atr_val: np.ndarray, rule: Rule, fees: dict,
             touch_fills: bool = False, tp_in_fill_bar: bool = True) -> dict:
    """journal.simulate() untuk banyak sinyal sekaligus. Tanpa win["Day"], tiap candle = satu hari.

    tp_in_fill_bar=False: TP di candle tempat order terisi diabaikan (bisa saja terjadi sebelum terisi),
    kecuali order terisi di harga buka candle itu.
    """
    o, h, l, c = (win[k] for k in ["Open", "High", "Low", "Close"])
    day = win.get("Day", np.broadcast_to(np.arange(o.shape[1], dtype=float), o.shape))
    width = int((day < rule.valid + rule.horizon).any(axis=0).sum())  # candle sesudahnya tidak dipakai
    o, h, l, c, day = (x[:, :width] for x in (o, h, l, c, day))
    n, rows, bars = len(o), np.arange(len(o)), np.arange(width)
    if rule.zone is None:
        limit, sl, tp = levels(o[:, 0], atr_val, rule)
        hit = np.zeros(o.shape, bool)
        hit[:, 0] = True
    else:
        limit, sl, tp = levels(close, atr_val, rule)
        hit = (l <= limit[:, None] if touch_fills else l < limit[:, None]) & (day < rule.valid)
    filled, fill = hit.any(axis=1), hit.argmax(axis=1)
    price = np.minimum(o[rows, fill], limit)

    held = (bars >= fill[:, None]) & (day < day[rows, fill][:, None] + rule.horizon)
    stop = held & (l <= sl[:, None])
    goal = held & (h >= tp[:, None])
    if not tp_in_fill_bar:
        goal &= (bars > fill[:, None]) | (o[rows, fill] <= limit)[:, None]
    end = stop | goal
    has = end.any(axis=1)
    last = width - 1 - held[:, ::-1].argmax(axis=1)
    bar = np.where(has, end.argmax(axis=1), last)
    lost, won = has & stop[rows, bar], has & ~stop[rows, bar]
    later = np.where(bar > fill, o[rows, bar], -np.inf)  # gap di atas TP hanya mungkin setelah terisi
    out = np.where(lost, np.minimum(o[rows, bar], sl), np.where(won, np.maximum(later, tp), c[rows, bar]))

    buy, sell = 1 + fees["buy_pct"] / 100, 1 - fees["sell_pct"] / 100
    gain = out * sell - price * buy
    risk = limit * buy - sl * sell  # 1R = risiko rencana, sama dengan journal.py
    nan = np.where(filled, 0.0, np.nan)
    return {"status": np.where(~filled, "not_filled", np.where(lost, "loss", np.where(won, "win", "expired"))),
            "r": gain / risk + nan, "pct": (out * sell / (price * buy) - 1) * 100 + nan, "exit_day": day[rows, bar]}


# ---------------------------------------------------------------- statistik
def monthly_t(x: np.ndarray, dates: pd.DatetimeIndex) -> tuple[float, float]:
    """Rata-rata x dan t-stat dari rata-rata bulanan."""
    x = np.asarray(x, float)
    m = pd.Series(x).groupby(np.asarray(dates.to_period("M").astype(str))).mean().dropna()
    se = m.std(ddof=1) / np.sqrt(len(m)) if len(m) > 1 else np.nan
    return float(np.nanmean(x)), float(m.mean() / se) if se and se > 0 else np.nan


def load_prices(years: int) -> dict[str, pd.DataFrame]:
    import yfinance as yf
    end = date.today() + timedelta(days=1)
    start = end - timedelta(days=365 * years + 320)  # pemanasan MA200
    raw = yf.download([f"{t}.JK" for t in load_universe()], start=start.isoformat(), end=end.isoformat(),
                      interval="1d", group_by="ticker", auto_adjust=False, progress=False, threads=True)
    out = {}
    for sym in raw.columns.get_level_values(0).unique():
        df = raw[sym].dropna(subset=["Open", "High", "Low", "Close"])
        df = df[df["Volume"] > 0]
        if len(df) >= WARMUP_BARS:
            out[sym.removesuffix(".JK")] = df
    return out


def load_hourly(tickers: list[str]) -> dict[str, pd.DataFrame]:
    import yfinance as yf
    raw = yf.download([f"{t}.JK" for t in tickers], period="725d", interval="60m", group_by="ticker",
                      auto_adjust=False, progress=False, threads=True)
    have = set(raw.columns.get_level_values(0))
    return {t: raw[f"{t}.JK"].dropna(subset=["Close"]) for t in tickers if f"{t}.JK" in have}


def build_signals(prices: dict, hourly: dict, mode: str, cfg: dict, years: int, days: int) -> dict:
    """Semua (saham, tanggal) yang lolos filter, plus candle sesudahnya. rank 0 = skor tertinggi hari itu."""
    cal = pd.DatetimeIndex(sorted(set().union(*(df.index for df in prices.values()))))
    cal = cal[cal >= pd.Timestamp(date.today() - timedelta(days=365 * years))]
    if mode == "weekly":
        cal = pd.DatetimeIndex(cal.to_series().groupby(cal.to_period("W-FRI")).max())
    meta, wins = [], []
    for t, df in prices.items():
        s = score_history(df)
        ok = (df.index.isin(cal) & s["score"].notna() & (df["Close"] >= cfg["min_price"])
              & (s["value20"] >= cfg["min_avg_value_idr"][mode])).to_numpy()
        at = np.flatnonzero(ok)
        if not len(at):
            continue
        meta.append(s.iloc[at].assign(date=df.index[at], ticker=t, close=df["Close"].to_numpy()[at]))
        wins.append(hourly_windows(df, hourly.get(t), at, days))
    wide = max(w["Open"].shape[1] for w in wins)
    for w in wins:
        for k in ["Open", "High", "Low", "Close", "Day"]:
            w[k] = np.pad(w[k], ((0, 0), (0, wide - w[k].shape[1])), constant_values=np.nan)
    m = pd.concat(meta, ignore_index=True)
    win = {k: np.concatenate([w[k] for w in wins]) for k in wins[0]}
    keep = win.pop("complete")
    m, win = m[keep].reset_index(drop=True), {k: v[keep] for k, v in win.items()}
    order = m.sort_values(["date", "score", "value20"], ascending=[True, False, False])
    m["rank"] = order.groupby("date").cumcount()
    return {"meta": m, "win": win}


def subset(sig: dict, mask: np.ndarray) -> dict:
    return {"meta": sig["meta"][mask].reset_index(drop=True), "win": {k: v[mask] for k, v in sig["win"].items()}}


class Tester:
    def __init__(self, sig: dict, fees: dict):
        self.sig, self.fees = sig, fees
        self.dates = pd.DatetimeIndex(sig["meta"]["date"])
        self.cache: dict = {}

    def run(self, rule: Rule, **kw) -> dict:
        kw = {"tp_in_fill_bar": False, **kw}
        key = (rule, tuple(sorted(kw.items())))
        if key not in self.cache:
            m = self.sig["meta"]
            self.cache[key] = simulate(self.sig["win"], m["close"].to_numpy(), m["atr"].to_numpy(), rule, self.fees, **kw)
        return self.cache[key]

    def per_signal(self, rule: Rule, **kw) -> np.ndarray:
        return np.nan_to_num(self.run(rule, **kw)["r"])

    def versus(self, rule: Rule, ref: Rule, mask=slice(None)) -> str:
        if rule == ref:
            return "(sekarang)"
        d, t = monthly_t((self.per_signal(rule) - self.per_signal(ref))[mask], self.dates[mask])
        return f"vs sekarang {d:+.3f} (t {t:+.1f})"

    def line(self, rule: Rule, **kw) -> str:
        res = self.run(rule, **kw)
        done = res["status"] != "not_filled"
        st, r = res["status"][done], res["r"][done]
        w, ls = r[r > 0].mean(), -r[r <= 0].mean()
        mean, t = monthly_t(self.per_signal(rule, **kw), self.dates)
        share = " ".join(f"{k} {np.mean(st == v) * 100:2.0f}%" for k, v in [("TP", "win"), ("SL", "loss"), ("waktu", "expired")])
        return (f"terisi {done.mean() * 100:3.0f}% | {share} | menang {np.mean(r > 0) * 100:2.0f}% "
                f"(impas {ls / (w + ls) * 100:2.0f}%) | R/trade {r.mean():+.3f} | R/sinyal {mean:+.3f} (t {t:+.1f})")


def label(rule: Rule) -> str:
    z = "beli di open" if rule.zone is None else f"antre -{rule.zone / 2:g} ATR"
    return f"{z}, SL {rule.sl:g}, TP {'-' if rule.tp is None else format(rule.tp, 'g')}, {rule.horizon} hari"


def report_score(sig: dict, horizon: int) -> None:
    """Apakah skor teknikal tinggi memang diikuti hasil lebih baik? (beli open, jual close, tanpa fee)"""
    win, m = sig["win"], sig["meta"]
    last = win["Day"].shape[1] - 1 - (win["Day"][:, ::-1] < horizon).argmax(axis=1)
    fwd = (win["Close"][np.arange(len(m)), last] / win["Open"][:, 0] - 1) * 100
    df = pd.DataFrame({"date": m["date"], "score": m["score"], "fwd": fwd})
    df["ex"] = df["fwd"] - df.groupby("date")["fwd"].transform("mean")
    ic = df.groupby("date")[["score", "fwd"]].apply(lambda g: g["score"].rank().corr(g["fwd"].rank())).dropna()
    mean, t = monthly_t(ic.to_numpy(), pd.DatetimeIndex(ic.index))
    print(f"Skor teknikal vs hasil {horizon} hari: korelasi peringkat {mean:+.3f} (t {t:+.1f}). "
          f"Selisih dengan rata-rata semua saham per kelompok skor:")
    for iv, g in df.groupby(pd.cut(df["score"], [-1, 30, 50, 60, 70, 80, 100]), observed=True):
        print(f"    skor {max(iv.left, 0):3.0f}-{iv.right:3.0f}: {g['ex'].mean():+.2f}% ({len(g)} sinyal)")


def report(sig_all: dict, mode: str, cfg: dict, top: int) -> None:
    m = cfg["modes"][mode]
    now = Rule(m["entry_atr_below"], m["sl_atr"], m["tp1_atr"], m["horizon_days"], m["entry_valid_days"])
    grid = {k: sorted(set(v) | {getattr(now, k)}, key=lambda x: (x is None, x)) for k, v in GRID[mode].items()}
    tt = Tester(subset(sig_all, (sig_all["meta"]["rank"] < top).to_numpy()), cfg["fees"])
    d = tt.dates
    print(f"\n{'=' * 20} {mode.upper()} | {len(d)} sinyal, {d.nunique()} tanggal, {d.min().date()} s/d {d.max().date()}")
    print(f"Aturan sekarang ({label(now)}):\n  {tt.line(now)}")
    print(f"  per tahun (R/sinyal): " + ", ".join(
        f"{y} {tt.per_signal(now)[d.year == y].mean():+.3f}" for y in sorted(set(d.year))))
    ok = risk_reward(tt.sig["meta"]["close"].to_numpy(), tt.sig["meta"]["atr"].to_numpy(), now, cfg["fees"]) >= cfg["min_risk_reward"]
    print(f"  hanya R/R >= {cfg['min_risk_reward']} ({ok.mean() * 100:3.0f}%)      : {Tester(subset(tt.sig, ok), cfg['fees']).line(now)}")
    print(f"  tanpa fee (kotor)           : {Tester(tt.sig, {'buy_pct': 0, 'sell_pct': 0}).line(now)}")
    print(f"  kalau menyentuh = terisi    : {tt.line(now, touch_fills=True)}")
    print(f"  kalau TP di jam terisi sah  : {tt.line(now, tp_in_fill_bar=True)}")
    print(f"  semua saham layak, bukan top: {Tester(sig_all, cfg['fees']).line(now)}")
    report_score(sig_all, now.horizon)

    for k, name in [("zone", "Harga beli"), ("tp", "Jarak TP1"), ("sl", "Jarak SL"), ("horizon", "Lama pegang")]:
        print(f"{name} (yang lain tetap):")
        for v in grid[k]:
            rule = now._replace(**{k: v})
            print(f"  {'*' if rule == now else ' '} {label(rule):42} {tt.line(rule)} | {tt.versus(rule, now)}")

    rules = [Rule(z, s, p, h, now.valid) for z, s, p, h in itertools.product(*(grid[k] for k in ["zone", "sl", "tp", "horizon"]))]
    cut = d.min() + (d.max() - d.min()) * 2 / 3
    train = np.asarray(d <= cut)
    tab = pd.DataFrame([(r, tt.per_signal(r)[train].mean(), tt.per_signal(r)[~train].mean()) for r in rules],
                       columns=["rule", "latih", "uji"])
    print(f"Pilih di data latih (s/d {cut.date()}), nilai di data uji. {len(rules)} kombinasi, "
          f"{(tab['latih'] > 0).sum()} untung di latih, {(tab['uji'] > 0).sum()} di uji, "
          f"{((tab['latih'] > 0) & (tab['uji'] > 0)).sum()} di keduanya", end="")
    loose = [tt.per_signal(r, touch_fills=True) for r in rules]
    print(f" ({sum((x[train].mean() > 0) and (x[~train].mean() > 0) for x in loose)} kalau menyentuh = terisi):")
    for x in pd.concat([tab.nlargest(5, "latih"), tab[tab["rule"] == now]]).itertuples():
        print(f"  {'*' if x.rule == now else ' '} {label(x.rule):42} latih {x.latih:+.3f}R | uji {x.uji:+.3f}R "
              f"(peringkat {(tab['uji'] > x.uji).sum() + 1}/{len(rules)}) | uji {tt.versus(x.rule, now, ~train)}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--modes", nargs="+", choices=list(GRID), default=list(GRID))
    ap.add_argument("--years", type=int, default=3)
    ap.add_argument("--top", type=int, default=10, help="jumlah saham skor teknikal tertinggi per tanggal")
    a = ap.parse_args()
    cfg = load_config()
    prices = load_prices(a.years)
    hourly = load_hourly(list(prices))
    print(f"{len(prices)} saham, {len(hourly)} punya data per jam. * = aturan di config sekarang. Hasil dalam R, sesudah fee.")
    for mode in a.modes:
        days = max(GRID[mode]["horizon"] + [cfg["modes"][mode]["horizon_days"]]) + cfg["modes"][mode]["entry_valid_days"]
        report(build_signals(prices, hourly, mode, cfg, a.years, days), mode, cfg, a.top)
    print("\nt di atas ~2 baru meyakinkan; dengan ratusan kombinasi, beberapa pasti terlihat bagus karena kebetulan.")


if __name__ == "__main__":
    main()

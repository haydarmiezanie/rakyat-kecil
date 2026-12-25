"""Shared helpers: config, IDX tick rules, indicators, trade-plan math.

All numbers in the output are computed here, never by the LLM.
"""
from __future__ import annotations

import json
import math
import sys
from datetime import datetime, time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT.parent / "data"
LOT_SIZE = 100


def personal_or_example(name: str) -> Path:
    """trader/<name>.json kalau ada (pengaturan pribadi, tidak di-commit), selain itu <name>.example.json."""
    own = ROOT / f"{name}.json"
    if own.exists():
        return own
    print(f"[config] {own.name} belum ada, memakai {name}.example.json. "
          f"Salin jadi {own.name} lalu isi angkamu sendiri.", file=sys.stderr)
    return ROOT / f"{name}.example.json"


def read_settings(path: Path) -> dict:
    """utf-8-sig: file yang disimpan PowerShell 5 atau sebagian editor Windows diawali BOM."""
    return json.loads(path.read_text(encoding="utf-8-sig"))


def load_config() -> dict:
    return read_settings(personal_or_example("config"))


def load_universe() -> list[str]:
    tickers = []
    for line in (ROOT / "universe.txt").read_text(encoding="utf-8-sig").splitlines():
        line = line.strip().upper()
        if line and not line.startswith("#"):
            tickers.append(line)
    return list(dict.fromkeys(tickers))


# ---------------------------------------------------------------- IDX tick size
def tick_size(price: float) -> int:
    """Fraksi harga BEI."""
    if price < 200:
        return 1
    if price < 500:
        return 2
    if price < 2000:
        return 5
    if price < 5000:
        return 10
    return 25


def round_tick(price: float, how: str = "nearest") -> int:
    t = tick_size(price)
    q = price / t
    if how == "down":
        q = math.floor(q + 1e-9)
    elif how == "up":
        q = math.ceil(q - 1e-9)
    else:
        q = round(q)
    return int(q * t)


# ---------------------------------------------------------------- indicators
def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def macd(close: pd.Series, fast=12, slow=26, signal=9):
    line = close.ewm(span=fast, adjust=False).mean() - close.ewm(span=slow, adjust=False).mean()
    sig = line.ewm(span=signal, adjust=False).mean()
    return line, sig, line - sig


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev = df["Close"].shift(1)
    tr = pd.concat(
        [df["High"] - df["Low"], (df["High"] - prev).abs(), (df["Low"] - prev).abs()], axis=1
    ).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


VOL_SHORT_DAYS = 5    # periode volume pendek (Gervais, Kaniel & Mingelgrin 2001: 1 hari atau 1 minggu)
VOL_REF_DAYS = 50     # periode acuan sebelum periode pendek
DATA_COMPLETE_AT = time(16, 15)  # setelah pre-closing 16:00 + jeda data; asumsi jam komputer = WIB


def technicals(df: pd.DataFrame, now: datetime | None = None) -> dict | None:
    """Compute indicator snapshot for the last bar. df has Open/High/Low/Close/Volume.

    now: waktu analisis. Kalau candle terakhir adalah hari ini dan bursa belum selesai, candle itu
    dianggap belum lengkap dan tidak dipakai untuk rasio volume 5 hari (volumenya masih sebagian).
    """
    df = df.dropna(subset=["Close"])
    df = df[df["Volume"] > 0]
    if len(df) < 60:
        return None
    c = df["Close"]
    ma20, ma50 = c.rolling(20).mean(), c.rolling(50).mean()
    ma200 = c.rolling(200).mean() if len(c) >= 200 else pd.Series(np.nan, index=c.index)
    r = rsi(c)
    _, _, hist = macd(c)
    a = atr(df)
    vol20 = df["Volume"].rolling(20).mean()
    value20 = (df["Close"] * df["Volume"]).rolling(20).mean()

    last = df.index[-1]
    partial = now is not None and last.date() == now.date() and now.time() < DATA_COMPLETE_AT
    close = float(c.iloc[-1])
    out = {
        "date": str(last.date()),
        "close": close,
        "prev_close": float(c.iloc[-2]),
        "change_1d_pct": (close / c.iloc[-2] - 1) * 100,
        "change_5d_pct": (close / c.iloc[-6] - 1) * 100,
        "change_20d_pct": (close / c.iloc[-21] - 1) * 100,
        "ma20": float(ma20.iloc[-1]),
        "ma50": float(ma50.iloc[-1]),
        "ma200": None if pd.isna(ma200.iloc[-1]) else float(ma200.iloc[-1]),
        "rsi14": float(r.iloc[-1]),
        "macd_hist": float(hist.iloc[-1]),
        "macd_hist_prev": float(hist.iloc[-2]),
        "atr14": float(a.iloc[-1]),
        "atr_pct": float(a.iloc[-1] / close * 100),
        "volume": float(df["Volume"].iloc[-1]),
        "volume_ratio": float(df["Volume"].iloc[-1] / vol20.iloc[-1]) if vol20.iloc[-1] else 0.0,
        **volume_ratio_5d(df["Volume"], partial),
        "avg_value_20d_idr": float(value20.iloc[-1]),
        "high_20d": float(df["High"].iloc[-21:-1].max()),
        "low_20d": float(df["Low"].iloc[-21:-1].min()),
        "high_60d": float(df["High"].iloc[-61:-1].max()),
        "low_10d": float(df["Low"].iloc[-11:-1].min()),
    }
    out["dist_ma20_pct"] = (close / out["ma20"] - 1) * 100
    return out


def volume_ratio_5d(volume: pd.Series, last_bar_partial: bool = False) -> dict:
    """Rata-rata volume 5 hari terakhir dibanding rata-rata 50 hari sebelumnya.

    Candle yang belum lengkap (intraday) dibuang, jadi 5 hari = 5 candle lengkap terakhir.
    """
    v = volume.iloc[:-1] if last_bar_partial else volume
    short = v.iloc[-VOL_SHORT_DAYS:]
    ref = v.iloc[-(VOL_SHORT_DAYS + VOL_REF_DAYS):-VOL_SHORT_DAYS]
    ok = len(short) == VOL_SHORT_DAYS and len(ref) >= VOL_REF_DAYS * 0.8 and ref.mean() > 0
    return {
        "volume_ratio_5d": float(short.mean() / ref.mean()) if ok else None,
        "volume_last_bar_partial": bool(last_bar_partial),
    }


def technical_score(t: dict) -> tuple[float, list[str]]:
    """0-100 score for a long (buy) setup, with human-readable reasons."""
    s, why = 0.0, []
    close = t["close"]
    # Trend (max 35)
    if close > t["ma20"]:
        s += 10; why.append("harga > MA20")
    if t["ma20"] > t["ma50"]:
        s += 10; why.append("MA20 > MA50 (uptrend)")
    if t["ma200"] is not None and close > t["ma200"]:
        s += 10; why.append("di atas MA200")
    if close > t["ma50"]:
        s += 5
    # Momentum (max 30)
    r = t["rsi14"]
    if 50 <= r <= 68:
        s += 15; why.append(f"RSI sehat {r:.0f}")
    elif 68 < r <= 75:
        s += 7; why.append(f"RSI tinggi {r:.0f}")
    elif r > 75:
        s -= 5; why.append(f"RSI overbought {r:.0f}")
    elif 40 <= r < 50:
        s += 5
    if t["macd_hist"] > 0:
        s += 8; why.append("MACD positif")
    if t["macd_hist"] > t["macd_hist_prev"]:
        s += 7; why.append("momentum MACD naik")
    # Volume & breakout (max 25)
    # Volume 5 hari vs 50 hari sebelumnya (high-volume return premium; sejak workflow v3)
    vr = t.get("volume_ratio_5d")
    if vr is not None and vr >= 2:
        s += 12; why.append(f"volume 5 hari {vr:.1f}x rata-rata 50 hari")
    elif vr is not None and vr >= 1.3:
        s += 7; why.append(f"volume 5 hari {vr:.1f}x rata-rata 50 hari")
    if close >= t["high_20d"]:
        s += 13; why.append("breakout high 20 hari")
    elif close >= t["high_20d"] * 0.97:
        s += 6; why.append("dekat high 20 hari")
    # Extension penalty (max 10)
    d = t["dist_ma20_pct"]
    if d > 12:
        s -= 10; why.append(f"terlalu jauh dari MA20 (+{d:.0f}%)")
    elif d > 8:
        s -= 4
    elif 0 <= d <= 5:
        s += 10
    return max(0.0, min(100.0, s)), why


def fundamental_score(info: dict) -> tuple[float, list[str], dict]:
    """0-100 score from yfinance info. Missing data scores neutral (half points)."""
    f = {
        "name": info.get("longName") or info.get("shortName"),
        "sector": info.get("sector"),
        "pe": info.get("trailingPE"),
        "pbv": info.get("priceToBook"),
        "roe_pct": info["returnOnEquity"] * 100 if info.get("returnOnEquity") is not None else None,
        "der_pct": info.get("debtToEquity"),
        "profit_margin_pct": info["profitMargins"] * 100 if info.get("profitMargins") is not None else None,
        "earnings_growth_pct": info["earningsGrowth"] * 100 if info.get("earningsGrowth") is not None else None,
        "revenue_growth_pct": info["revenueGrowth"] * 100 if info.get("revenueGrowth") is not None else None,
        "dividend_yield_pct": info.get("dividendYield"),
        "market_cap_idr": info.get("marketCap"),
    }
    s, why = 0.0, []

    def part(val, pts, good, ok, label_good, label_bad=None):
        nonlocal s
        if val is None:
            s += pts / 2
            return
        if good(val):
            s += pts; why.append(label_good)
        elif ok(val):
            s += pts / 2
        elif label_bad:
            why.append(label_bad)

    pe = f["pe"]
    part(pe, 20, lambda v: 0 < v <= 15, lambda v: 15 < v <= 25,
         f"PE murah ({pe:.1f}x)" if pe else "", f"PE mahal/negatif ({pe:.1f}x)" if pe else None)
    pbv = f["pbv"]
    part(pbv, 15, lambda v: 0 < v <= 2, lambda v: 2 < v <= 4,
         f"PBV rendah ({pbv:.1f}x)" if pbv else "", None)
    roe = f["roe_pct"]
    part(roe, 25, lambda v: v >= 15, lambda v: 8 <= v < 15,
         f"ROE tinggi ({roe:.0f}%)" if roe is not None else "", f"ROE lemah ({roe:.0f}%)" if roe is not None else None)
    eg = f["earnings_growth_pct"]
    part(eg, 20, lambda v: v >= 10, lambda v: 0 <= v < 10,
         f"laba tumbuh {eg:.0f}%" if eg is not None else "", f"laba turun {eg:.0f}%" if eg is not None else None)
    der = f["der_pct"]
    part(der, 10, lambda v: v <= 100, lambda v: v <= 200, "utang rendah", "utang tinggi")
    pm = f["profit_margin_pct"]
    part(pm, 10, lambda v: v >= 10, lambda v: v > 0, "margin sehat", "rugi bersih" if pm is not None and pm <= 0 else None)
    return max(0.0, min(100.0, s)), why, f


# ---------------------------------------------------------------- financial statement red flags
FIN_ROWS = {
    "rev": ["Total Revenue", "Operating Revenue", "Revenue"],
    "gp": ["Gross Profit"],
    "op": ["Operating Income"],
    "ni": ["Net Income", "Net Income Common Stockholders"],
    "fcf": ["Free Cash Flow"],
    "buyback": ["Repurchase Of Capital Stock"],
    "ar": ["Accounts Receivable", "Receivables"],
    "inv": ["Inventory"],
    "debt": ["Total Debt"],
    "cash": ["Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents"],
}
FIN_GAP_PTS = 10  # piutang/persediaan dianggap "lebih cepat" kalau tumbuh > penjualan + 10 poin
FIN_CASH_RATIO = 0.8  # laba dianggap "mengalahkan kas" kalau free cash flow < 80% laba bersih


def _fin_row(df: pd.DataFrame | None, names: list[str]) -> pd.Series | None:
    if df is None or df.empty:
        return None
    for n in names:
        if n in df.index:
            return pd.to_numeric(df.loc[n], errors="coerce")
    return None


def financial_flags(inc: pd.DataFrame | None, bs: pd.DataFrame | None, cf: pd.DataFrame | None,
                    sector: str | None = None) -> tuple[list[str], dict]:
    """Ringkasan 5 angka + 4 tanda bahaya dari laporan keuangan tahunan (yfinance).

    Tanda bahaya adalah pertanyaan, bukan vonis, dan tidak masuk ke skor.
    """
    if sector == "Financial Services":
        return [], {"dicek": False, "alasan": "bank/keuangan: dinilai dengan NIM, NPL, CASA; tidak dicek di sini"}
    src = {"rev": inc, "gp": inc, "op": inc, "ni": inc, "fcf": cf, "buyback": cf,
           "ar": bs, "inv": bs, "debt": bs, "cash": bs}
    series = {k: _fin_row(src[k], names) for k, names in FIN_ROWS.items()}
    series = {k: v for k, v in series.items() if v is not None}
    if "rev" not in series or "ni" not in series:
        return [], {"dicek": False, "alasan": "data laporan keuangan tidak lengkap"}
    d = pd.DataFrame(series).sort_index(ascending=False).dropna(how="all")
    d = d[d["rev"].notna()]
    if len(d) < 2:
        return [], {"dicek": False, "alasan": "laporan tahunan kurang dari 2 tahun"}

    def val(k, i=0):
        return float(d[k].iloc[i]) if k in d and i < len(d) and pd.notna(d[k].iloc[i]) else None

    def growth(k, i=0):
        a, b = val(k, i), val(k, i + 1)
        return (a / b - 1) * 100 if a is not None and b is not None and b > 0 else None

    def margin(k, i=0):
        a, r = val(k, i), val("rev", i)
        return a / r * 100 if a is not None and r else None

    flags = []
    g_rev = growth("rev")
    for k, label in [("ar", "piutang"), ("inv", "persediaan")]:
        g = growth(k)
        if g is not None and g_rev is not None and g > g_rev + FIN_GAP_PTS:
            flags.append(f"{label} naik {g:.0f}% vs penjualan {g_rev:+.0f}%")
    pairs = [(val("ni", i), val("fcf", i)) for i in range(min(3, len(d)))]
    pairs = [(n, f) for n, f in pairs if n is not None and f is not None and n > 0]
    if len(pairs) >= 2 and all(f < FIN_CASH_RATIO * n for n, f in pairs):
        flags.append(f"free cash flow < {FIN_CASH_RATIO:.0%} laba bersih {len(pairs)} tahun berturut-turut")
    g_debt, bb = growth("debt"), val("buyback")
    if g_debt is not None and g_debt > 0 and bb is not None and bb < 0:
        flags.append(f"utang naik {g_debt:.0f}% sambil buyback")

    cash, debt, op = val("cash"), val("debt"), val("op")
    net_cash = cash - debt if cash is not None and debt is not None else None
    summary = {
        "dicek": True,
        "tahun_laporan": str(d.index[0].date()),
        "pertumbuhan_penjualan_pct": g_rev,
        "gross_margin_pct": margin("gp"),
        "gross_margin_tahun_lalu_pct": margin("gp", 1),
        "operating_margin_pct": margin("op"),
        "fcf_per_laba_bersih": (val("fcf") / val("ni")) if val("fcf") is not None and val("ni") else None,
        "kas_bersih_positif": None if net_cash is None else net_cash > 0,
        "utang_bersih_per_laba_operasi": (-net_cash / op) if net_cash is not None and net_cash < 0 and op and op > 0
        else None,
    }
    summary = {k: round(v, 2) if isinstance(v, float) else v for k, v in summary.items()}
    return flags, summary


# ---------------------------------------------------------------- trade plan
def build_plan(close: float, atr_val: float, mode: str, cfg: dict,
               entry_low: float | None = None, entry_high: float | None = None,
               sl: float | None = None, tp1: float | None = None, tp2: float | None = None,
               reserved_idr: float = 0.0, lots_override: int | None = None) -> dict:
    """Order price, SL, TP, lot sizing and P&L incl. fees. Any level can be overridden.

    order_price (tengah entry_low-entry_high) adalah satu-satunya harga antre beli. Lot, R/R dan
    P&L dihitung dari harga itu, dan jurnal memakai harga yang sama. Batas zona hanya informasi.

    reserved_idr: modal yang sedang terpakai posisi lain; lot dibatasi oleh sisa kas.
    Budget risiko tetap dihitung dari total modal.
    """
    m = cfg["modes"][mode]
    eh = round_tick(entry_high if entry_high is not None else close)
    el = round_tick(entry_low if entry_low is not None else close - m["entry_atr_below"] * atr_val)
    el = min(el, eh)
    entry = round_tick((el + eh) / 2)
    sl = round_tick(sl if sl is not None else entry - m["sl_atr"] * atr_val, "down")
    tp1 = round_tick(tp1 if tp1 is not None else entry + m["tp1_atr"] * atr_val, "down")
    tp2 = round_tick(tp2 if tp2 is not None else entry + m["tp2_atr"] * atr_val, "down")
    if sl >= entry:
        sl = entry - tick_size(entry)

    buy_fee = cfg["fees"]["buy_pct"] / 100
    sell_fee = cfg["fees"]["sell_pct"] / 100
    cost_per_share = entry * (1 + buy_fee)
    loss_per_share = cost_per_share - sl * (1 - sell_fee)

    capital = cfg["capital_idr"]
    risk_budget = capital * cfg["risk_per_trade_pct"] / 100
    lots_by_risk = math.floor(risk_budget / (loss_per_share * LOT_SIZE)) if loss_per_share > 0 else 0
    lots_by_cap = math.floor(capital * cfg["max_position_pct"] / 100 / (cost_per_share * LOT_SIZE))
    cash_available = max(0.0, capital - reserved_idr)
    lots_by_cash = math.floor(cash_available / (cost_per_share * LOT_SIZE))
    lots = max(0, min(lots_by_risk, lots_by_cap, lots_by_cash))
    if lots_by_cash < min(lots_by_risk, lots_by_cap):
        limited_by = "sisa kas (modal terpakai posisi lain)"
    elif lots_by_cap < lots_by_risk:
        limited_by = "modal (max_position_pct)"
    else:
        limited_by = "risiko per trade"
    if lots_override is not None:  # posisi yang sudah dipegang: pakai lot aktual
        lots = lots_override
        limited_by = "lot aktual (--lots)"
    shares = lots * LOT_SIZE

    def pnl(exit_price):
        return shares * (exit_price * (1 - sell_fee) - cost_per_share)

    gain1 = tp1 * (1 - sell_fee) - cost_per_share
    rr = gain1 / loss_per_share if loss_per_share > 0 else None
    return {
        "mode": mode,
        "order_price": entry,
        "entry_low": el,
        "entry_high": eh,
        "entry_ref": entry,
        "stop_loss": sl,
        "tp1": tp1,
        "tp2": tp2,
        "sl_pct": (sl / entry - 1) * 100,
        "tp1_pct": (tp1 / entry - 1) * 100,
        "tp2_pct": (tp2 / entry - 1) * 100,
        "risk_reward_tp1": rr,
        "rr_ok": rr is not None and rr >= cfg.get("min_risk_reward", 1.3),
        "lots": lots,
        "lot_limited_by": limited_by,
        "cash_available_idr": cash_available,
        "position_value_idr": shares * cost_per_share,
        "pnl_tp1_idr": pnl(tp1),
        "pnl_tp2_idr": pnl(tp2),
        "pnl_sl_idr": pnl(sl),
        "breakeven_price": round_tick(cost_per_share / (1 - sell_fee), "up"),
        "horizon_days": m["horizon_days"],
        "entry_valid_days": m["entry_valid_days"],
    }


def to_jsonable(obj):
    if isinstance(obj, dict):
        return {k: to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    if isinstance(obj, (np.floating, float)):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return round(float(obj), 2)
    if isinstance(obj, np.integer):
        return int(obj)
    return obj

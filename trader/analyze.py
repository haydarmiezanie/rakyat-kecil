"""Screen the universe and build trade plans for the top candidates.

Usage:
    python trader/analyze.py --mode daily [--top 10] [--tickers BBCA,TLKM]

Writes data/runs/<date>_<mode>.json and prints the same JSON to stdout.
"""
from __future__ import annotations

import argparse
import json
import sys
import warnings
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pandas as pd
import yfinance as yf

from common import (DATA_DIR, LOT_SIZE, build_plan, financial_flags, fundamental_score, load_config,
                    load_universe, technical_score, technicals, to_jsonable)

warnings.filterwarnings("ignore")


def market_context() -> dict:
    ctx = {}
    for name, sym in [("ihsg", "^JKSE"), ("usd_idr", "IDR=X")]:
        try:
            df = yf.download(sym, period="1y", interval="1d", progress=False, auto_adjust=False)
            if hasattr(df.columns, "levels"):
                df.columns = df.columns.get_level_values(0)
            c = df["Close"].dropna()
            ctx[name] = {
                "date": str(c.index[-1].date()),
                "close": float(c.iloc[-1]),
                "change_1d_pct": (c.iloc[-1] / c.iloc[-2] - 1) * 100,
                "change_5d_pct": (c.iloc[-1] / c.iloc[-6] - 1) * 100,
                "change_20d_pct": (c.iloc[-1] / c.iloc[-21] - 1) * 100,
                "above_ma20": bool(c.iloc[-1] > c.rolling(20).mean().iloc[-1]),
                "above_ma50": bool(c.iloc[-1] > c.rolling(50).mean().iloc[-1]),
            }
        except Exception as e:  # noqa: BLE001
            ctx[name] = {"error": str(e)}
    ihsg = ctx.get("ihsg", {})
    if "above_ma20" in ihsg:
        if ihsg["above_ma20"] and ihsg["above_ma50"]:
            ctx["ihsg_trend"] = "uptrend"
        elif not ihsg["above_ma20"] and not ihsg["above_ma50"]:
            ctx["ihsg_trend"] = "downtrend"
        else:
            ctx["ihsg_trend"] = "sideways/transisi"
    return ctx


def fetch_info(ticker: str) -> dict:
    try:
        return yf.Ticker(f"{ticker}.JK").info or {}
    except Exception:  # noqa: BLE001
        return {}


def fetch_statements(ticker: str) -> tuple:
    try:
        tk = yf.Ticker(f"{ticker}.JK")
        return tk.income_stmt, tk.balance_sheet, tk.cashflow
    except Exception:  # noqa: BLE001
        return None, None, None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["daily", "weekly", "monthly"], default="daily")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--tickers", help="comma-separated list to analyze instead of universe.txt")
    args = ap.parse_args()

    cfg = load_config()
    mode_cfg = cfg["modes"][args.mode]
    tickers = [t.strip().upper() for t in args.tickers.split(",")] if args.tickers else load_universe()
    print(f"[analyze] mode={args.mode} universe={len(tickers)} tickers, downloading...", file=sys.stderr)

    period = "2y" if args.mode == "monthly" else "1y"
    raw = yf.download([f"{t}.JK" for t in tickers], period=period, interval="1d",
                      group_by="ticker", progress=False, auto_adjust=False, threads=True)

    # 1) Technical screen + liquidity filter
    now = datetime.now()
    stage1, skipped = [], {"no_data": [], "illiquid": [], "low_price": [], "unaffordable": []}
    min_value = cfg["min_avg_value_idr"][args.mode]
    max_lot_cost = cfg["capital_idr"] * cfg["max_position_pct"] / 100
    for t in tickers:
        sym = f"{t}.JK"
        try:
            df = raw[sym] if isinstance(raw.columns, pd.MultiIndex) else raw
            tech = technicals(df, now)
        except Exception:  # noqa: BLE001
            tech = None
        if tech is None:
            skipped["no_data"].append(t); continue
        if tech["close"] < cfg["min_price"]:
            skipped["low_price"].append(t); continue
        if tech["avg_value_20d_idr"] < min_value:
            skipped["illiquid"].append(t); continue
        if tech["close"] * LOT_SIZE * (1 + cfg["fees"]["buy_pct"] / 100) > max_lot_cost:
            skipped["unaffordable"].append(t); continue
        ts, twhy = technical_score(tech)
        stage1.append({"ticker": t, "tech": tech, "tech_score": ts, "tech_reasons": twhy})

    # 2) Fundamentals for the better technical half (keeps API calls low)
    stage1.sort(key=lambda x: x["tech_score"], reverse=True)
    pool = stage1[: max(args.top * 3, 25)]
    print(f"[analyze] {len(stage1)} lolos filter likuiditas; ambil fundamental {len(pool)} saham...",
          file=sys.stderr)
    with ThreadPoolExecutor(max_workers=8) as ex:
        infos = list(ex.map(fetch_info, [c["ticker"] for c in pool]))

    for c, info in zip(pool, infos):
        fs, fwhy, fdata = fundamental_score(info)
        c["fund_score"], c["fund_reasons"], c["fundamental"] = fs, fwhy, fdata
        c["quant_score"] = (mode_cfg["weight_technical"] * c["tech_score"]
                            + mode_cfg["weight_fundamental"] * fs)

    pool.sort(key=lambda x: x["quant_score"], reverse=True)
    top = pool[: args.top]

    # 3) Tanda bahaya laporan keuangan (info + filter monthly; tidak masuk skor)
    print(f"[analyze] cek laporan keuangan {len(top)} kandidat...", file=sys.stderr)
    with ThreadPoolExecutor(max_workers=8) as ex:
        stmts = list(ex.map(fetch_statements, [c["ticker"] for c in top]))
    for c, (inc, bs, cf) in zip(top, stmts):
        try:
            c["fin_flags"], c["fin_summary"] = financial_flags(inc, bs, cf, c["fundamental"].get("sector"))
        except Exception as e:  # noqa: BLE001
            c["fin_flags"], c["fin_summary"] = [], {"dicek": False, "alasan": f"gagal dihitung: {e}"}

    # 4) Trade plans
    for c in top:
        c["plan"] = build_plan(c["tech"]["close"], c["tech"]["atr14"], args.mode, cfg)
        c["resistance_60d"] = c["tech"]["high_60d"]
        c["support_10d"] = c["tech"]["low_10d"]

    last_dates = sorted({c["tech"]["date"] for c in stage1})
    result = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": args.mode,
        "data_as_of": last_dates[-1] if last_dates else None,
        "config": {
            "capital_idr": cfg["capital_idr"],
            "risk_per_trade_pct": cfg["risk_per_trade_pct"],
            "fees": cfg["fees"],
            "weights": {"technical": mode_cfg["weight_technical"],
                        "fundamental": mode_cfg["weight_fundamental"]},
            "horizon_days": mode_cfg["horizon_days"],
        },
        "market": market_context(),
        "screened": len(tickers),
        "passed_filters": len(stage1),
        "skipped": skipped,
        "candidates": top,
    }
    result = to_jsonable(result)

    out_dir = DATA_DIR / "runs"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{datetime.now():%Y-%m-%d}_{args.mode}.json"
    out_file.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[analyze] saved {out_file}", file=sys.stderr)
    print(json.dumps(result, separators=(",", ":"), ensure_ascii=False))  # rapat supaya hemat token; file run tetap rapi


if __name__ == "__main__":
    main()

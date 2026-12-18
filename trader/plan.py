"""Recompute a trade plan with custom levels (tick rounding, lots, fees, P&L).

Use this whenever a level is changed by hand instead of doing the math yourself.

Usage:
    python trader/plan.py --mode daily --close 1250 --atr 40
    python trader/plan.py --mode daily --close 1250 --atr 40 --entry-low 1235 --entry-high 1250 --sl 1205 --tp1 1300 --tp2 1340
"""
import argparse
import json

from common import build_plan, load_config, to_jsonable


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["daily", "weekly", "monthly"], default="daily")
    ap.add_argument("--close", type=float, required=True)
    ap.add_argument("--atr", type=float, required=True)
    for k in ["entry-low", "entry-high", "sl", "tp1", "tp2"]:
        ap.add_argument(f"--{k}", type=float)
    ap.add_argument("--reserved", type=float, nargs="*", default=[],
                    help="nilai posisi lain yang masih dipegang (Rp), lot dibatasi sisa kas")
    ap.add_argument("--lots", type=int,
                    help="pakai jumlah lot ini (untuk posisi yang sudah dibeli)")
    a = ap.parse_args()
    plan = build_plan(a.close, a.atr, a.mode, load_config(),
                      entry_low=a.entry_low, entry_high=a.entry_high,
                      sl=a.sl, tp1=a.tp1, tp2=a.tp2,
                      reserved_idr=sum(a.reserved), lots_override=a.lots)
    print(json.dumps(to_jsonable(plan), indent=1))


if __name__ == "__main__":
    main()

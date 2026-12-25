"""Batas berhenti (kill switch) untuk uang riil. Angkanya ditetapkan user di trader/limits.json.

Usage:
    python trader/limits.py                              # cek sistem (jurnal) + saldo dari catatan real.py
    python trader/limits.py --cash 1000000 --pos ABCD:10 # saldo riil diketik langsung
    python trader/limits.py --cash 1500000 --resume      # kembali ke uang riil jika syarat terpenuhi

Aturan:
1. Saldo riil = kas + nilai jual posisi di harga penutupan terakhir (setelah fee jual).
   Saldo <= modal acuan x (1 - max_drawdown_pct%) -> status PAPER, disimpan di data/limits_state.json.
   Posisi yang sudah terbuka tetap mengikuti SL/TP-nya; yang dilarang adalah membuka posisi riil baru.
2. Per mode: kalau sudah ada >= system_check_min_trades trade selesai dan rata-rata R dari
   trade terakhir sebanyak itu <= system_check_min_avg_r -> mode itu tidak boleh pakai uang riil.
   Mode di daftar paper_until_proven (opsional) sudah diblokir sejak awal, sampai lolos cek yang sama.
3. Status PAPER baru boleh kembali ke RIIL setelah >= resume_min_paper_trades pick yang dibuat
   setelah tanggal berhenti selesai dengan rata-rata R > resume_min_avg_r, lewat --resume.
   Modal acuan di-reset ke saldo saat itu.
"""
from __future__ import annotations

import argparse
import json
import sys
import warnings
from datetime import date
from pathlib import Path

import pandas as pd
import yfinance as yf

from common import DATA_DIR, LOT_SIZE, load_config, personal_or_example
from journal import DONE, read_rows, to_frame
from real import read_trades, replay

warnings.filterwarnings("ignore")
LIMITS = personal_or_example("limits")
STATE = DATA_DIR / "limits_state.json"
MODES = ["daily", "weekly", "monthly"]


def rp(x: float) -> str:
    return f"Rp {x:,.0f}".replace(",", ".")


def load_state(limits: dict) -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"status": "riil", "since": None, "reason": None,
            "ref_capital_idr": limits["start_capital_idr"], "history": []}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False), encoding="utf-8")


def parse_pos(items: list[str] | None) -> dict[str, int]:
    out: dict[str, int] = {}
    for it in items or []:
        t, _, n = it.partition(":")
        if not n:
            sys.exit(f"--pos harus TICKER:LOT, contoh ABCD:10 (dapat {it!r})")
        out[t.upper()] = out.get(t.upper(), 0) + int(n)
    return out


def balance_inputs(cash: float | None, pos: list[str] | None, book: dict) -> tuple[float | None, dict[str, int], str]:
    """Kas dan posisi untuk cek saldo: yang diketik user, kalau tidak ada dari catatan real.py."""
    if cash is not None:
        return cash, parse_pos(pos), ""
    held = {t: p["lots"] for t, p in book["pos"].items()}
    if book["cash"] is not None:
        return book["cash"], held, f"dari catatan real.py, terakhir {book['last']}"
    if held:
        return None, held, ("Posisi tercatat: " + ", ".join(f"{t} {n} lot" for t, n in held.items())
                            + ". Kas belum dicatat, jadi saldo belum bisa dicek (python trader/real.py kas <sisa kas>).")
    return None, {}, "Saldo riil belum dicek (python trader/real.py kas <sisa kas>, atau --cash <kas> --pos TICKER:LOT ...)."


def last_closes(tickers: list[str]) -> dict[str, tuple[float, str]]:
    if not tickers:
        return {}
    raw = yf.download([f"{t}.JK" for t in tickers], period="10d", interval="1d",
                      group_by="ticker", progress=False, auto_adjust=False)
    out = {}
    for t in tickers:
        df = raw[f"{t}.JK"] if isinstance(raw.columns, pd.MultiIndex) else raw
        s = df["Close"].dropna()
        if s.empty:
            sys.exit(f"[limits] harga {t} tidak ditemukan")
        out[t] = (float(s.iloc[-1]), str(s.index[-1].date()))
    return out


def equity(cash: float, pos: dict[str, int], cfg: dict) -> tuple[float, list[str]]:
    closes = last_closes(sorted(pos))
    sell = cfg["fees"]["sell_pct"] / 100
    total, lines = cash, [f"  Kas: {rp(cash)}"]
    for t, lots in pos.items():
        px, d = closes[t]
        v = px * lots * LOT_SIZE * (1 - sell)
        total += v
        lines.append(f"  {t} {lots} lot x {px:g} (tutup {d}) = {rp(v)} setelah fee jual")
    return total, lines


def system_check(df: pd.DataFrame, limits: dict) -> dict[str, tuple[bool, str]]:
    n_min, min_r = limits["system_check_min_trades"], limits["system_check_min_avg_r"]
    paper = limits.get("paper_until_proven", [])
    if unknown := set(paper) - set(MODES):
        sys.exit(f"[limits] mode tidak dikenal di paper_until_proven: {', '.join(sorted(unknown))}")
    closed = df[df["status"].isin(DONE)].sort_values(["exit_date", "created"])
    res = {}
    for mode in MODES:
        g = closed[closed["mode"] == mode]
        if len(g) < n_min:
            txt = (f"PAPER SAJA sampai {n_min} trade selesai dengan rata-rata R > {min_r}" if mode in paper
                   else "belum dinilai")
            res[mode] = (mode not in paper, f"{len(g)}/{n_min} trade selesai, {txt}")
            continue
        avg = g.tail(n_min)["r_multiple"].mean()
        ok = avg > min_r
        res[mode] = (ok, f"rata-rata R {n_min} trade terakhir = {avg:.2f} -> {'lolos' if ok else 'DIBLOKIR'}")
    return res


def resume_progress(df: pd.DataFrame, state: dict, limits: dict) -> tuple[bool, str]:
    g = df[(df["created"] > state["since"]) & df["status"].isin(DONE)]
    n, avg = len(g), g["r_multiple"].mean()
    need = limits["resume_min_paper_trades"]
    ok = n >= need and pd.notna(avg) and avg > limits["resume_min_avg_r"]
    avg_txt = f"{avg:.2f}" if pd.notna(avg) else "-"
    return ok, f"{n}/{need} pick paper selesai sejak {state['since']}, rata-rata R {avg_txt}"


def decision(status: str, blocked: list[str], n_modes: int) -> str:
    if status == "paper" or len(blocked) == n_modes:
        return "KEPUTUSAN: PAPER SAJA. Jangan buka posisi baru pakai uang riil; posisi yang ada ikuti SL/TP."
    if blocked:
        return f"KEPUTUSAN: uang riil boleh, KECUALI mode {', '.join(blocked)} (paper saja)."
    return "KEPUTUSAN: uang riil boleh (selama saldo di atas batas)."


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cash", type=float, help="kas riil di rekening saham (Rupiah)")
    ap.add_argument("--pos", nargs="*", help="posisi riil, format TICKER:LOT, contoh ABCD:10")
    ap.add_argument("--resume", action="store_true", help="kembali ke uang riil jika syarat terpenuhi")
    args = ap.parse_args()

    limits = json.loads(LIMITS.read_text(encoding="utf-8"))
    cfg = load_config()
    state = load_state(limits)
    df = to_frame(read_rows())
    today = date.today().isoformat()
    ref = state["ref_capital_idr"]
    floor = ref * (1 - limits["max_drawdown_pct"] / 100)

    print(f"Status sekarang : {state['status'].upper()}" + (f" (sejak {state['since']}: {state['reason']})"
                                                          if state["status"] == "paper" else ""))
    print(f"Modal acuan     : {rp(ref)} | batas berhenti {limits['max_drawdown_pct']}% = saldo <= {rp(floor)}")

    total = None
    cash, pos, note = balance_inputs(args.cash, args.pos, replay(read_trades(), cfg["fees"]))
    if cash is not None:
        total, lines = equity(cash, pos, cfg)
        print(f"\nSaldo riil{f' ({note})' if note else ''}:")
        print("\n".join(lines))
        print(f"  Total: {rp(total)} ({(total / ref - 1) * 100:+.2f}% dari modal acuan), "
              f"jarak ke batas {rp(total - floor)}")
        if state["status"] == "riil" and total <= floor:
            reason = f"saldo {rp(total)} <= batas {rp(floor)}"
            state.update(status="paper", since=today, reason=reason)
            state["history"].append({"date": today, "event": "berhenti", "reason": reason})
            print(f"\n!!! BATAS KENA: {reason}. Status diubah ke PAPER.")
    else:
        print(f"\n{note}")

    print("\nCek sistem per mode:")
    sys_res = system_check(df, limits)
    for mode, (ok, txt) in sys_res.items():
        print(f"  {mode:<8}: {txt}")

    if state["status"] == "paper":
        ok, txt = resume_progress(df, state, limits)
        print(f"\nSyarat kembali ke riil: {txt} -> {'TERPENUHI' if ok else 'belum'}")
        if args.resume:
            if not ok:
                print("--resume ditolak: syarat belum terpenuhi.")
            elif total is None:
                print("--resume butuh --cash (dan --pos) untuk menetapkan modal acuan baru.")
            else:
                state.update(status="riil", since=None, reason=None, ref_capital_idr=round(total))
                state["history"].append({"date": today, "event": "lanjut riil", "ref_capital_idr": round(total)})
                print(f"Status kembali RIIL. Modal acuan baru {rp(total)}.")
    elif args.resume:
        print("\n--resume tidak perlu: status sudah RIIL.")

    save_state(state)
    blocked = [m for m, (ok, _) in sys_res.items() if not ok]
    print()
    print(decision(state["status"], blocked, len(sys_res)))


if __name__ == "__main__":
    main()

"""Trading journal: record picks, auto-evaluate them against real prices, show stats.

Usage:
    python trader/journal.py add --run data/runs/2026-12-06_daily.json --picks data/picks/2026-12-06_daily.json
    python trader/journal.py evaluate [--all]     (--all: hitung ulang pick yang sudah selesai juga)
    python trader/journal.py stats
    python trader/journal.py list [--status open] [--baseline]

Picks file (written after news review):
{
  "picks": [
    {"ticker": "INDF", "sentiment": 1, "note": "alasan singkat",
     "news_quote": "satu kalimat persis dari sumber", "news_url": "https://...", "news_date": "2026-12-18",
     "plan": { ...optional: output of plan.py if levels were changed... }}
  ]
}
workflow_version is read from trader/WORKFLOW.md ("Versi workflow: vN") at add time.

Evaluation rules (daily candles, so intraday order is unknown — conservative):
- Only prices after the analysis count. A pick made during market hours starts with the rest of that day
  (5-minute candles after run_at), and that day is the first queue day. Finished days are kept in
  data/sisa_hari.json because Yahoo drops 5-minute data after 60 days. No 5-minute data -> starts the next day.
- Only finished days count (after 16:30 WIB), so the result does not depend on when evaluate is run.
- Filled only if a candle within entry_valid_days trades BELOW order_price (since 2026-12-22).
  Low == order_price is a touch: other orders are queued at that price, so ours may not be served.
  Fill price = min(open, order_price).
  Rows without order_price (picks up to 2026-12-15) keep the old rule: entry_high.
- After fill: low <= stop_loss -> loss (gap below SL exits at open, also on the fill day);
  else high >= tp1 -> win at tp1 (gap above exits at open).
  Both in the same candle -> counted as loss.
- No hit after horizon_days candles -> exit at that close ("expired").

Comparisons (filled in by evaluate, shown by stats):
- ihsg_pct: IHSG change over the same holding window (close before fill day -> close on exit day),
  with the same fees, i.e. "what if the money had bought the index instead".
- data/baseline_quant.csv: for every run file, the top quant_score candidate with rr_ok and >= 1 lot,
  using the script's raw plan and no news. Evaluated with the same rules as real picks.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
import warnings
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import pandas as pd
import yfinance as yf

from common import DATA_DIR, LOT_SIZE, load_config

warnings.filterwarnings("ignore")
JOURNAL = DATA_DIR / "journal.csv"
BASELINE = DATA_DIR / "baseline_quant.csv"
RUNS_DIR = DATA_DIR / "runs"
REST_OF_DAY = DATA_DIR / "sisa_hari.json"
WORKFLOW_MD = Path(__file__).with_name("WORKFLOW.md")
IHSG = "^JKSE"
WIB = timezone(timedelta(hours=7))
OPEN, CLOSE = time(9, 0), time(16, 0)
DATA_FINAL = time(16, 30)  # sesudah jam ini candle hari itu dianggap lengkap
OHLC = ["Open", "High", "Low", "Close"]
FIELDS = ["id", "created", "run_at", "data_as_of", "mode", "ticker", "entry_low", "entry_high", "entry_ref",
          "order_price", "stop_loss", "tp1", "tp2", "lots", "horizon_days", "entry_valid_days", "quant_score",
          "sentiment", "note", "status", "fill_date", "fill_price", "exit_date", "exit_price",
          "exit_reason", "pnl_idr", "pnl_pct", "r_multiple",
          "workflow_version", "news_quote", "news_url", "news_date", "ihsg_pct"]
PLAN_KEYS = ["entry_low", "entry_high", "entry_ref", "stop_loss", "tp1", "tp2", "lots", "horizon_days",
             "entry_valid_days"]
CLOSED = {"win", "loss", "expired", "not_filled"}
DONE = ["win", "loss", "expired"]
RESULT_FIELDS = ["fill_date", "fill_price", "exit_date", "exit_price", "exit_reason", "pnl_idr", "pnl_pct",
                 "r_multiple"]


def read_rows(path: Path = JOURNAL) -> list[dict]:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_rows(rows: list[dict], path: Path = JOURNAL) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})


def workflow_version() -> str:
    m = re.search(r"Versi workflow:\**\s*(v\d+)", WORKFLOW_MD.read_text(encoding="utf-8"))
    if not m:
        sys.exit(f"[journal] baris 'Versi workflow: vN' tidak ditemukan di {WORKFLOW_MD}")
    return m.group(1)


# ---------------------------------------------------------------- waktu analisis dan sisa hari itu
def now_wib() -> datetime:
    return datetime.now(WIB)


def last_finished_day() -> pd.Timestamp:
    now = now_wib()
    return pd.Timestamp(now.date() if now.time() >= DATA_FINAL else now.date() - timedelta(days=1))


def run_time(run: dict) -> str:
    """Waktu analisis dibuat, dalam WIB. Kosong kalau run file tidak mencatatnya."""
    t = run.get("generated_at")
    return datetime.fromisoformat(t).astimezone(WIB).isoformat(timespec="seconds") if t else ""


def fill_run_at(rows: list[dict]) -> None:
    """Pick lama belum punya run_at; ambil dari run file-nya."""
    for r in rows:
        if r.get("run_at"):
            continue
        f = RUNS_DIR / f"{r['created']}_{r['mode']}.json"
        t = run_time(json.loads(f.read_text(encoding="utf-8"))) if f.exists() else ""
        r["run_at"] = t if t.startswith(r["created"]) else ""


def made_in_session(r: dict) -> bool:
    if not r.get("run_at"):
        return False
    t = datetime.fromisoformat(r["run_at"])
    return t.weekday() < 5 and OPEN <= t.time() < CLOSE


def rest_of_day(five_min: pd.DataFrame, run_at: str) -> pd.DataFrame | None:
    """Satu candle dari harga sesudah analisis. None kalau sudah tidak ada perdagangan lagi hari itu."""
    d = five_min[five_min.index >= pd.Timestamp(run_at)]  # candle yang sedang berjalan waktu analisis tidak ikut
    if d.empty:
        return None
    return pd.DataFrame({"Open": d["Open"].iloc[0], "High": d["High"].max(), "Low": d["Low"].min(), "Close": d["Close"].iloc[-1],
                         "Volume": d["Volume"].sum()}, index=[pd.Timestamp(run_at[:10])])


def load_rest_of_day(rows: list[dict], trading_days: pd.DatetimeIndex) -> dict[tuple[str, str], pd.DataFrame | None]:
    """Sisa hari untuk pick yang dibuat saat bursa buka. Kunci: (ticker, run_at)."""
    need = {(r["ticker"], r["run_at"]) for r in rows if made_in_session(r) and pd.Timestamp(r["run_at"][:10]) in trading_days}
    saved = json.loads(REST_OF_DAY.read_text(encoding="utf-8")) if REST_OF_DAY.exists() else {}
    out, new = {}, {}
    for t, run_at in sorted(need):
        if (v := saved.get(f"{t}|{run_at}")):
            out[t, run_at] = pd.DataFrame([v], index=[pd.Timestamp(run_at[:10])])
    for day in sorted({run_at[:10] for t, run_at in need - out.keys()}):
        todo = sorted(k for k in need - out.keys() if k[1][:10] == day)
        raw = yf.download(sorted({f"{t}.JK" for t, _ in todo}), start=day, end=(date.fromisoformat(day) + timedelta(days=1)).isoformat(),
                          interval="5m", group_by="ticker", progress=False, auto_adjust=False)
        for t, run_at in todo:
            try:
                five = frame(raw, f"{t}.JK")
            except KeyError:
                five = pd.DataFrame()
            if five.empty:
                print(f"[journal] peringatan {t} {day}: harga 5 menit tidak tersedia, pick dihitung mulai hari bursa berikutnya", file=sys.stderr)
                continue
            rest = out[t, run_at] = rest_of_day(five, run_at)
            if rest is not None and now_wib() >= datetime.combine(date.fromisoformat(day), DATA_FINAL, WIB):
                new[f"{t}|{run_at}"] = {k: float(v) for k, v in rest.iloc[0].items()}
    if new:
        REST_OF_DAY.parent.mkdir(parents=True, exist_ok=True)
        REST_OF_DAY.write_text(json.dumps({**saved, **new}, indent=1), encoding="utf-8")
    return out


def pick_bars(r: dict, df: pd.DataFrame, rest: pd.DataFrame | None = None) -> pd.DataFrame:
    """Candle harian yang dihitung untuk pick ini: hanya harga sesudah analisis dibuat."""
    bars = df[df.index > pd.Timestamp(r["data_as_of"])]
    if rest is None:
        return bars
    day, rest = rest.index[0], rest.copy()
    if day in df.index:  # harga penutupan resmi (lelang penutupan) sering tidak ada di candle 5 menit
        close = float(df.at[day, "Close"])
        rest["Close"], rest["High"], rest["Low"] = close, max(rest["High"].iloc[0], close), min(rest["Low"].iloc[0], close)
    return pd.concat([rest[OHLC], bars.loc[bars.index > day, OHLC]])


# ---------------------------------------------------------------- add
def cmd_add(args) -> None:
    run = json.loads(open(args.run, encoding="utf-8").read())
    picks = json.loads(open(args.picks, encoding="utf-8").read())["picks"]
    by_ticker = {c["ticker"]: c for c in run["candidates"]}
    version = workflow_version()
    rows = read_rows()
    existing = {(r["created"], r["mode"], r["ticker"]) for r in rows}
    today = date.today().isoformat()
    added = 0
    for p in picks:
        t = p["ticker"].upper()
        cand = by_ticker.get(t)
        plan = p.get("plan") or (cand or {}).get("plan")
        if plan is None:
            print(f"[journal] skip {t}: tidak ada di run file dan tidak ada plan", file=sys.stderr)
            continue
        if (today, run["mode"], t) in existing:
            print(f"[journal] skip {t}: sudah tercatat hari ini", file=sys.stderr)
            continue
        missing = [k for k in ["news_quote", "news_url", "news_date"] if not p.get(k)]
        if missing:
            print(f"[journal] peringatan {t}: {', '.join(missing)} kosong", file=sys.stderr)
        rows.append({
            "id": f"{today}-{run['mode']}-{t}",
            "created": today,
            "run_at": run_time(run),
            "data_as_of": run["data_as_of"],
            "mode": run["mode"],
            "ticker": t,
            **{k: plan[k] for k in PLAN_KEYS},
            "order_price": plan.get("order_price", plan["entry_ref"]),
            "quant_score": round(cand["quant_score"], 1) if cand else "",
            "sentiment": p.get("sentiment", ""),
            "note": p.get("note", ""),
            "status": "open",
            "workflow_version": version,
            "news_quote": p.get("news_quote", ""),
            "news_url": p.get("news_url", ""),
            "news_date": p.get("news_date", ""),
        })
        added += 1
    write_rows(rows)
    print(f"[journal] {added} pick ditambahkan ({version}) -> {JOURNAL}")


# ---------------------------------------------------------------- baseline
def sync_baseline() -> int:
    """Add one baseline row per run file: top quant_score with rr_ok and >= 1 lot, raw plan, no news."""
    rows = read_rows(BASELINE)
    have = {(r["created"], r["mode"]) for r in rows}
    added = 0
    for f in sorted(RUNS_DIR.glob("*.json")):
        created = f.stem.split("_")[0]
        run = json.loads(f.read_text(encoding="utf-8"))
        if (created, run["mode"]) in have:
            continue
        ok = [c for c in run["candidates"]
              if c.get("plan") and c["plan"].get("rr_ok") and int(c["plan"].get("lots", 0)) >= 1]
        if not ok:
            continue
        best = max(ok, key=lambda c: c["quant_score"])
        p = best["plan"]
        rows.append({
            "id": f"{created}-{run['mode']}-{best['ticker']}",
            "created": created,
            "run_at": run_time(run),
            "data_as_of": run["data_as_of"],
            "mode": run["mode"],
            "ticker": best["ticker"],
            **{k: p[k] for k in PLAN_KEYS},
            "order_price": p.get("order_price", ""),  # run lama tanpa order_price = aturan lama, sama dgn jurnal
            "quant_score": round(best["quant_score"], 1),
            "note": "baseline: skor kuant tertinggi, plan mentah, tanpa berita",
            "status": "open",
        })
        added += 1
    write_rows(rows, BASELINE)
    return added


# ---------------------------------------------------------------- evaluate
def simulate(r: dict, bars: pd.DataFrame, cfg: dict) -> dict:
    """Return updated fields for one journal row, given the daily bars from pick_bars()."""
    limit = float(r.get("order_price") or r["entry_high"])  # kosong = pick lama, aturan batas atas
    sl, tp1 = float(r["stop_loss"]), float(r["tp1"])
    lots, horizon, valid = int(float(r["lots"])), int(float(r["horizon_days"])), int(float(r["entry_valid_days"]))
    buy_fee, sell_fee = cfg["fees"]["buy_pct"] / 100, cfg["fees"]["sell_pct"] / 100

    fill_i = None
    for i in range(min(valid, len(bars))):
        if bars["Low"].iloc[i] < limit:  # menyentuh saja belum tentu kebagian antrean
            fill_i = i
            break
    if fill_i is None:
        return {"status": "not_filled" if len(bars) >= valid else "open"}

    fill_price = min(float(bars["Open"].iloc[fill_i]), limit)
    out = {"status": "filled", "fill_date": str(bars.index[fill_i].date()), "fill_price": fill_price}
    exit_price = exit_reason = exit_i = None
    last_i = fill_i + horizon - 1
    for i in range(fill_i, min(last_i + 1, len(bars))):
        o, h, l = (float(bars[k].iloc[i]) for k in ["Open", "High", "Low"])
        if l <= sl:
            exit_price, exit_reason = min(o, sl), "stop_loss"
        elif h >= tp1:
            exit_price, exit_reason = (o if (i > fill_i and o > tp1) else tp1), "tp1"
        if exit_price is not None:
            exit_i = i
            break
    if exit_price is None:
        if len(bars) > last_i:
            exit_i, exit_price, exit_reason = last_i, float(bars["Close"].iloc[last_i]), "horizon_close"
        else:
            return out  # still running

    shares = lots * LOT_SIZE
    cost = fill_price * (1 + buy_fee)
    pnl = shares * (exit_price * (1 - sell_fee) - cost)
    risk = shares * (limit * (1 + buy_fee) - sl * (1 - sell_fee))  # 1R = risiko rencana, dasar hitungan lot
    status = {"tp1": "win", "stop_loss": "loss"}.get(exit_reason, "expired")
    out.update({
        "status": status,
        "exit_date": str(bars.index[exit_i].date()),
        "exit_price": exit_price,
        "exit_reason": exit_reason,
        "pnl_idr": round(pnl),
        "pnl_pct": round((exit_price * (1 - sell_fee) / cost - 1) * 100, 2),
        "r_multiple": round(pnl / risk, 2),
    })
    return out


def frame(raw: pd.DataFrame, sym: str) -> pd.DataFrame:
    df = raw[sym] if isinstance(raw.columns, pd.MultiIndex) else raw
    return df.dropna(subset=["Close"])


def evaluate_rows(rows: list[dict], raw: pd.DataFrame, cfg: dict, tag: str, rest: dict | None = None) -> int:
    """rest: hasil load_rest_of_day() untuk pick yang dibuat saat bursa buka."""
    changed = 0
    for r in rows:
        try:
            df = frame(raw, f"{r['ticker']}.JK")
            df = df[df["Volume"] > 0]
            bars = pick_bars(r, df, (rest or {}).get((r["ticker"], r.get("run_at"))))
            bars = bars[bars.index <= last_finished_day()]
        except Exception as e:  # noqa: BLE001
            print(f"[{tag}] gagal ambil data {r['ticker']}: {e}", file=sys.stderr)
            continue
        before = (r["status"], r.get("fill_date"), r.get("exit_date"))
        # Kosongkan hasil lama dulu, supaya pick yang batal terisi tidak menyimpan harga/P&L lama.
        r.update({**dict.fromkeys(RESULT_FIELDS, ""), **simulate(r, bars, cfg)})
        after = (r["status"], r.get("fill_date"), r.get("exit_date"))
        if after[1:] != before[1:]:
            r["ihsg_pct"] = ""  # periode pegang berubah, pembanding dihitung ulang
        changed += after != before
    return changed


def rows_to_evaluate(rows: list[dict], recheck: bool = False) -> list[dict]:
    """Pick yang belum selesai; recheck=True untuk semua pick (dipakai setelah aturan simulasi berubah)."""
    return [r for r in rows if recheck or r["status"] not in CLOSED]


def ihsg_change(ihsg: pd.Series, fill_date: str, exit_date: str, cfg: dict) -> float | None:
    """IHSG % over the same window as the trade, same fees. None if IHSG data is not there yet."""
    before = ihsg[ihsg.index < pd.Timestamp(fill_date)]
    if before.empty or ihsg.index[-1] < pd.Timestamp(exit_date):
        return None
    entry = float(before.iloc[-1]) * (1 + cfg["fees"]["buy_pct"] / 100)
    exit_ = float(ihsg[ihsg.index <= pd.Timestamp(exit_date)].iloc[-1]) * (1 - cfg["fees"]["sell_pct"] / 100)
    return round((exit_ / entry - 1) * 100, 2)


def cmd_evaluate(args) -> None:
    cfg = load_config()
    rows = read_rows()
    base_added = sync_baseline()
    base = read_rows(BASELINE)
    fill_run_at(rows)
    fill_run_at(base)
    pending = rows_to_evaluate(rows, args.all)
    base_pending = rows_to_evaluate(base, args.all)
    need_ihsg = [r for r in rows if r["status"] in DONE and not r.get("ihsg_pct")]
    if not (pending or base_pending or need_ihsg):
        print("[journal] tidak ada pick yang perlu dievaluasi")
        return
    tickers = sorted({r["ticker"] for r in pending + base_pending})
    starts = [r["data_as_of"] for r in pending + base_pending] + [r["fill_date"] for r in need_ihsg]
    start = (pd.Timestamp(min(starts)) - pd.Timedelta(days=10)).date().isoformat()
    raw = yf.download([f"{t}.JK" for t in tickers] + [IHSG], start=start,
                      end=(date.today() + timedelta(days=1)).isoformat(), interval="1d",
                      group_by="ticker", progress=False, auto_adjust=False)

    rest = load_rest_of_day(pending + base_pending, raw.index)
    changed = evaluate_rows(pending, raw, cfg, "journal", rest)
    base_changed = evaluate_rows(base_pending, raw, cfg, "baseline", rest)

    try:
        ihsg = frame(raw, IHSG)["Close"]
    except Exception as e:  # noqa: BLE001
        ihsg = None
        print(f"[journal] gagal ambil data IHSG: {e}", file=sys.stderr)
    ihsg_filled = 0
    if ihsg is not None and not ihsg.empty:
        for r in rows:
            if r["status"] in DONE and not r.get("ihsg_pct") and r.get("fill_date") and r.get("exit_date"):
                v = ihsg_change(ihsg, r["fill_date"], r["exit_date"], cfg)
                if v is not None:
                    r["ihsg_pct"] = v
                    ihsg_filled += 1

    write_rows(rows)
    write_rows(base, BASELINE)
    print(f"[journal] dievaluasi {len(pending)} pick, {changed} berubah status, "
          f"{ihsg_filled} pembanding IHSG diisi")
    print(f"[baseline] {base_added} baris baru, dievaluasi {len(base_pending)}, {base_changed} berubah status")
    if raw.index[-1] > last_finished_day():
        print(f"[journal] harga hari ini belum lengkap, jadi belum dihitung. Jalankan lagi sesudah {DATA_FINAL:%H:%M} WIB.")
    if pending:
        cmd_list(argparse.Namespace(status=None, last=len(pending), baseline=False))


# ---------------------------------------------------------------- stats / list
def to_frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=FIELDS)  # jurnal kosong: kolom tetap teks, bukan angka
    for col in ["pnl_idr", "pnl_pct", "r_multiple", "ihsg_pct"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    """Rentang 95% win rate (Wilson; tetap masuk akal untuk sampel kecil dan win rate 0%/100%)."""
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h) * 100, 1), round(min(1.0, c + h) * 100, 1)]


def basic(closed: pd.DataFrame) -> dict:
    n = len(closed)
    k = int((closed["pnl_idr"] > 0).sum())
    return {
        "n": n,
        "win_rate_pct": round(k / n * 100, 1) if n else None,
        "win_rate_rentang_95_pct": wilson(k, n),
        "avg_r": round(closed["r_multiple"].mean(), 2) if n else None,
    }


def summarize(g: pd.DataFrame, base: pd.DataFrame) -> dict:
    closed = g[g["status"].isin(DONE)]
    win_r = closed.loc[closed["pnl_idr"] > 0, "r_multiple"].mean()
    loss_r = closed.loc[closed["pnl_idr"] <= 0, "r_multiple"].mean()
    # win rate impas = L / (W + L), W dan L dalam R yang sudah termasuk fee
    impas = round(abs(loss_r) / (win_r + abs(loss_r)) * 100, 1) if pd.notna(win_r) and pd.notna(loss_r) else None
    vs = closed.dropna(subset=["ihsg_pct"])
    b = basic(base[base["status"].isin(DONE)])
    me = basic(closed)
    return {
        "total_pick": len(g),
        "open/berjalan": int(g["status"].isin(["open", "filled"]).sum()),
        "tidak_terisi": int((g["status"] == "not_filled").sum()),
        "selesai": len(closed),
        "tp1": int((closed["status"] == "win").sum()),
        "stop_loss": int((closed["status"] == "loss").sum()),
        "habis_waktu": int((closed["status"] == "expired").sum()),
        "win_rate_pct": me["win_rate_pct"],
        "win_rate_rentang_95_pct": me["win_rate_rentang_95_pct"],
        "avg_r": me["avg_r"],
        "total_pnl_idr": int(closed["pnl_idr"].sum()) if len(closed) else 0,
        "avg_r_saat_untung": round(win_r, 2) if pd.notna(win_r) else None,
        "avg_r_saat_rugi": round(loss_r, 2) if pd.notna(loss_r) else None,
        "win_rate_impas_pct": impas,
        "vs_ihsg": {
            "n": len(vs),
            "rata2_pick_pct": round(vs["pnl_pct"].mean(), 2) if len(vs) else None,
            "rata2_ihsg_pct": round(vs["ihsg_pct"].mean(), 2) if len(vs) else None,
            "selisih_pct": round(vs["pnl_pct"].mean() - vs["ihsg_pct"].mean(), 2) if len(vs) else None,
        },
        "baseline_skor_kuant": {
            **b,
            "selisih_avg_r": round(me["avg_r"] - b["avg_r"], 2) if me["avg_r"] is not None and b["avg_r"] is not None
            else None,
        },
    }


def breakdown(closed: pd.DataFrame, col: str) -> dict:
    keys = closed[col].fillna("").astype(str).replace("", "(kosong)")
    return {k: basic(g) for k, g in closed.groupby(keys)}


def cmd_stats(_args) -> None:
    rows = read_rows()
    if not rows:
        print("[journal] jurnal masih kosong")
        return
    df = to_frame(rows)
    base = to_frame(read_rows(BASELINE))
    out = {}
    for mode, g in list(df.groupby("mode")) + [("ALL", df)]:
        out[mode] = summarize(g, base if mode == "ALL" else base[base["mode"] == mode])
    closed = df[df["status"].isin(DONE)]
    out["per_sentimen"] = breakdown(closed, "sentiment")
    out["per_versi_workflow"] = breakdown(closed, "workflow_version")
    print(json.dumps(out, indent=1, ensure_ascii=False))
    print("\nwin_rate_rentang_95_pct: win rate sebenarnya kemungkinan besar ada di rentang ini; makin sedikit trade, makin lebar.")
    print("win_rate_impas_pct: win rate minimum supaya tidak rugi, dari rata-rata R untung & rugi (sudah termasuk fee).")
    print("vs_ihsg: rata-rata % pick vs IHSG di periode pegang yang sama (fee sama). selisih > 0 = pick lebih baik.")
    print("baseline_skor_kuant: tiap run ambil skor kuant tertinggi tanpa berita. selisih_avg_r > 0 = seleksi kita lebih baik.")
    if len(closed) < 30:
        print("\nCatatan: sampel < 30 trade selesai. Statistik belum bisa dipercaya.")


def cmd_list(args) -> None:
    rows = read_rows(BASELINE if args.baseline else JOURNAL)
    if args.status:
        rows = [r for r in rows if r["status"] == args.status]
    rows = rows[-args.last:]
    cols = ["id", "status", "order_price", "entry_low", "entry_high", "stop_loss", "tp1", "fill_price",
            "exit_price", "exit_reason", "pnl_idr", "r_multiple"]
    if not args.baseline:
        cols.append("ihsg_pct")
    if not rows:
        print("(kosong)")
        return
    print(pd.DataFrame(rows).reindex(columns=cols).fillna("").to_string(index=False))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add"); a.add_argument("--run", required=True); a.add_argument("--picks", required=True)
    e = sub.add_parser("evaluate")
    e.add_argument("--all", action="store_true", help="hitung ulang semua pick, termasuk yang sudah selesai")
    sub.add_parser("stats")
    l = sub.add_parser("list"); l.add_argument("--status"); l.add_argument("--last", type=int, default=30)
    l.add_argument("--baseline", action="store_true", help="tampilkan baseline skor kuant, bukan jurnal")
    args = ap.parse_args()
    {"add": cmd_add, "evaluate": cmd_evaluate, "stats": cmd_stats, "list": cmd_list}[args.cmd](args)


if __name__ == "__main__":
    main()

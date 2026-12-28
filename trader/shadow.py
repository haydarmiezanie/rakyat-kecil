"""Jurnal bayangan (data/shadow.csv): SEMUA kandidat tiap run, termasuk yang dibuang.

Tujuannya menguji apakah seleksi dan skor berita memang memberi nilai tambah, tanpa menunggu puluhan pick.
Bukan sinyal beli dan tidak dihitung di jurnal maupun limits.py.

Usage:
    python trader/shadow.py            # catat run baru, evaluasi harga, tampilkan perbandingan
    python trader/shadow.py --all      # hitung ulang kandidat yang sudah selesai juga (setelah aturan simulasi berubah)

- Sumber: data/runs/<tanggal>_<mode>.json + file picks yang namanya sama. Run tanpa file picks dilewati.
- Kandidat yang dibuang ditulis di file picks: "considered": [{"ticker", "sentiment", "reason"}].
- Level dari plan asli script, 1 lot, aturan simulasi sama dengan jurnal (journal.simulate).
- decision: dipilih | dibuang | berjalan (sudah antre/dipegang dari pick sebelumnya, tidak ikut dibandingkan).
- Perbandingan dilakukan di dalam run yang sama, supaya hari pasar bagus/jelek tidak ikut terhitung. Ukuran
  sampelnya jumlah RUN, bukan jumlah saham, karena saham di hari yang sama bergerak bareng.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import warnings
from datetime import date, timedelta

import numpy as np
import pandas as pd

import journal as j
from common import DATA_DIR, load_config

warnings.filterwarnings("ignore")
SHADOW = DATA_DIR / "shadow.csv"
PICKS_DIR = DATA_DIR / "picks"
FIELDS = [f for f in j.FIELDS if not f.startswith("news_") and f not in ("note", "ihsg_pct")] + ["decision", "reason"]
MIN_RUNS = 20  # di bawah ini, selisih belum layak dipakai untuk mengambil keputusan


def is_running(ticker: str, mode: str, created: str, data_as_of: str, journal: list[dict]) -> bool:
    """Pick jurnal sebelumnya untuk saham ini masih antre atau dipegang setelah penutupan data_as_of."""
    for r in journal:
        if r["ticker"] != ticker or r["mode"] != mode or r["created"] >= created:
            continue
        if r["status"] == "not_filled":
            queued = np.busday_count(r["data_as_of"], data_as_of) + j.made_in_session(r)  # dibuat saat bursa buka: hari itu sudah hari ke-1
            if queued < int(r["entry_valid_days"]):
                return True
        elif not r.get("exit_date") or r["exit_date"] > data_as_of:
            return True
    return False


def rows_for_run(run: dict, picks: dict, created: str, journal: list[dict], version: str) -> list[dict]:
    chosen = {p["ticker"].upper(): p for p in picks["picks"]}
    considered = {p["ticker"].upper(): p for p in picks.get("considered", [])}
    out = []
    for c in run["candidates"]:
        t, plan = c["ticker"], c.get("plan")
        if not plan:
            continue
        info = chosen.get(t) or considered.get(t) or {}
        running = is_running(t, run["mode"], created, run["data_as_of"], journal)
        decision = "dipilih" if t in chosen else "berjalan" if running else "dibuang"
        out.append({
            "id": f"{created}-{run['mode']}-{t}", "created": created, "run_at": j.run_time(run), "data_as_of": run["data_as_of"],
            "mode": run["mode"], "ticker": t, **{k: plan[k] for k in j.PLAN_KEYS},
            "order_price": plan.get("order_price", ""),  # run lama tanpa order_price = aturan lama, sama dgn jurnal
            "lots": 1, "quant_score": round(c["quant_score"], 1), "sentiment": info.get("sentiment", ""),
            "status": "open", "workflow_version": version, "decision": decision, "reason": info.get("reason", ""),
        })
    return out


def missing_sentiment(rows) -> list[str]:
    return [r["ticker"] for r in rows if r["sentiment"] == "" and r["decision"] != "berjalan"]


def write_rows(rows: list[dict]) -> None:
    SHADOW.parent.mkdir(parents=True, exist_ok=True)
    with open(SHADOW, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in FIELDS} for r in rows)


def sync(rows: list[dict]) -> int:
    """Tambahkan run yang belum tercatat. Run yang sudah tercatat tidak diubah lagi."""
    have = {(r["created"], r["mode"]) for r in rows}
    journal = j.read_rows(j.JOURNAL)
    versions = {(r["created"], r["mode"]): r["workflow_version"] for r in journal}
    n = 0
    for f in sorted(j.RUNS_DIR.glob("*.json")):
        picks_file, created = PICKS_DIR / f.name, f.stem.split("_")[0]
        run = json.loads(f.read_text(encoding="utf-8"))
        if (created, run["mode"]) in have or not picks_file.exists():
            continue
        picks = json.loads(picks_file.read_text(encoding="utf-8"))
        new = rows_for_run(run, picks, created, journal, versions.get((created, run["mode"])) or j.workflow_version())
        if "considered" in picks and (miss := missing_sentiment(new)):
            print(f"[shadow] peringatan {created}_{run['mode']}: tanpa skor sentimen: {', '.join(miss)}", file=sys.stderr)
        rows += new
        n += len(new)
    return n


def evaluate(rows: list[dict], cfg: dict, recheck: bool = False) -> int:
    import yfinance as yf
    j.fill_run_at(rows)
    pending = j.rows_to_evaluate(rows, recheck)
    if not pending:
        return 0
    start = (pd.Timestamp(min(r["data_as_of"] for r in pending)) - pd.Timedelta(days=5)).date().isoformat()
    raw = yf.download([f"{t}.JK" for t in sorted({r["ticker"] for r in pending})], start=start,
                      end=(date.today() + timedelta(days=1)).isoformat(), interval="1d", group_by="ticker",
                      progress=False, auto_adjust=False)
    return j.evaluate_rows(pending, raw, cfg, "shadow", j.load_rest_of_day(pending, raw.index))


def within_run(df: pd.DataFrame, a: pd.Series, b: pd.Series) -> dict:
    """Rata-rata selisih R kelompok a dan b, dihitung per run lalu dirata-ratakan."""
    key = ["created", "mode"]
    d = (df[a].groupby(key)["r_multiple"].mean() - df[b].groupby(key)["r_multiple"].mean()).dropna()
    return {"n_run": len(d), "selisih_r": round(float(d.mean()), 2) if len(d) else None}


def compare(rows: list[dict]) -> dict:
    df = pd.DataFrame(rows, columns=None if rows else FIELDS)
    df = df[df["status"].isin(j.DONE) & (df["decision"] != "berjalan")].copy()
    for col in ["r_multiple", "sentiment", "pnl_idr"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    news = df["sentiment"].map(lambda s: "tidak dicatat" if pd.isna(s) else "positif" if s > 0 else "negatif" if s < 0 else "nol")
    return {
        "per_keputusan": {k: j.basic(g) for k, g in df.groupby("decision")},
        "per_berita": {k: j.basic(g) for k, g in df.groupby(news)},
        "dipilih_vs_dibuang": within_run(df, df["decision"] == "dipilih", df["decision"] == "dibuang"),
        "berita_positif_vs_lainnya": within_run(df, df["sentiment"] > 0, df["sentiment"] <= 0),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="hitung ulang semua kandidat, termasuk yang sudah selesai")
    args = ap.parse_args()
    rows = j.read_rows(SHADOW)
    added = sync(rows)
    changed = evaluate(rows, load_config(), args.all)
    write_rows(rows)
    status = pd.Series([r["status"] for r in rows], dtype=str)
    print(f"[shadow] {added} kandidat baru, {changed} berubah status, total {len(rows)}: {int(status.isin(j.DONE).sum())} selesai, "
          f"{int((status == 'not_filled').sum())} tidak terisi, {int(status.isin(['open', 'filled']).sum())} berjalan")
    out = compare(rows)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    print("\nselisih_r > 0 = kelompok pertama lebih baik di run yang sama. n_run = ukuran sampel sebenarnya.")
    for k in ["dipilih_vs_dibuang", "berita_positif_vs_lainnya"]:
        if out[k]["n_run"] < MIN_RUNS:
            print(f"{k}: baru {out[k]['n_run']}/{MIN_RUNS} run, belum bisa disimpulkan.")


if __name__ == "__main__":
    main()

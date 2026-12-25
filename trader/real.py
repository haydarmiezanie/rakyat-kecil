"""Catatan transaksi riil (data/real_trades.csv, tidak di-commit). Dipakai limits.py untuk cek saldo.

Usage:
    python trader/real.py                            # posisi, kas, untung/rugi
    python trader/real.py kas 1500000                # kas di rekening saham sekarang
    python trader/real.py posisi ACES 10 370         # saham yang sudah dipegang (kas tidak berubah)
    python trader/real.py beli ACES 10 376
    python trader/real.py jual ACES 20 402
    (tambahkan --date YYYY-MM-DD kalau bukan hari ini)

- Harga = harga transaksi sebelum fee; fee dihitung dari config.json.
- `kas` dan `posisi` menetapkan nilai saat itu, jadi bisa dipakai untuk membetulkan catatan.
- Transaksi yang tanggalnya sebelum catatan `kas` terakhir dianggap sudah termasuk di angka kas itu.
"""
from __future__ import annotations

import argparse
import csv
import sys
from datetime import date
from pathlib import Path

from common import DATA_DIR, LOT_SIZE, load_config

REAL = DATA_DIR / "real_trades.csv"
FIELDS = ["date", "type", "ticker", "lots", "price", "amount"]


def rp(x: float) -> str:
    return f"{'-' if x < 0 else ''}Rp {abs(x):,.0f}".replace(",", ".")


def read_trades(path: Path = None) -> list[dict]:
    path = path or REAL
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def replay(rows: list[dict], fees: dict) -> dict:
    """Kas (None kalau belum pernah dicatat), posisi, dan untung/rugi yang sudah direalisasi."""
    buy, sell = 1 + fees["buy_pct"] / 100, 1 - fees["sell_pct"] / 100
    cash, pos, realized = None, {}, []
    rows = sorted(rows, key=lambda r: r["date"])  # stabil: urutan input dipertahankan di hari yang sama
    for r in rows:
        if r["type"] == "kas":
            cash = float(r["amount"])
            continue
        t, lots, price = r["ticker"].upper(), int(r["lots"]), float(r["price"])
        if lots <= 0 or price <= 0:
            raise ValueError(f"{t}: lot dan harga harus lebih dari 0")
        held = pos.get(t, {"lots": 0, "avg": 0.0})
        value = lots * LOT_SIZE * price
        if r["type"] == "posisi":
            pos[t] = {"lots": lots, "avg": price}
        elif r["type"] == "beli":
            n = held["lots"] + lots
            pos[t] = {"lots": n, "avg": (held["lots"] * held["avg"] + lots * price) / n}
            cash = None if cash is None else cash - value * buy
        elif r["type"] == "jual":
            if lots > held["lots"]:
                raise ValueError(f"{t}: mau jual {lots} lot, padahal per {r['date']} tercatat {held['lots']} lot")
            realized.append({"date": r["date"], "ticker": t, "lots": lots,
                             "pnl": value * sell - lots * LOT_SIZE * held["avg"] * buy})
            cash = None if cash is None else cash + value * sell
            pos[t] = {**held, "lots": held["lots"] - lots}
            if not pos[t]["lots"]:
                del pos[t]
        else:
            raise ValueError(f"jenis catatan tidak dikenal: {r['type']!r}")
    return {"cash": cash, "pos": pos, "realized": realized, "last": rows[-1]["date"] if rows else None}


def record_many(new: list[dict], fees: dict, path: Path = None) -> tuple[dict, dict]:
    """Simpan beberapa catatan sekaligus. Ditolak semua (ValueError, file tidak berubah) kalau ada yang tidak masuk akal."""
    path = path or REAL
    old = read_trades(path)
    new = [{**r, "ticker": str(r.get("ticker", "")).upper()} for r in new]
    before, after = replay(old, fees), replay(old + new, fees)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in FIELDS} for r in old + new)
    return before, after


def record(row: dict, fees: dict, path: Path = None) -> tuple[dict, dict]:
    return record_many([row], fees, path)


def show(book: dict, fees: dict) -> None:
    from limits import last_closes  # limits.py juga memakai modul ini
    if not book["last"]:
        print("Belum ada catatan riil. Mulai dengan: python trader/real.py kas <sisa kas>")
        return
    print(f"Catatan riil (terakhir {book['last']}):")
    closes = last_closes(sorted(book["pos"]))
    buy, sell = 1 + fees["buy_pct"] / 100, 1 - fees["sell_pct"] / 100
    for t, p in book["pos"].items():
        n = p["lots"] * LOT_SIZE
        px, d = closes[t]
        print(f"  {t} {p['lots']} lot @ {p['avg']:g} | modal {rp(n * p['avg'] * buy)} | tutup {px:g} ({d}) | "
              f"untung/rugi kalau dijual {rp(n * px * sell - n * p['avg'] * buy)}")
    print(f"  Kas: {rp(book['cash']) if book['cash'] is not None else 'belum dicatat (python trader/real.py kas <sisa kas>)'}")
    if book["cash"] is not None and book["cash"] < 0:
        print("  PERINGATAN: kas minus, berarti ada catatan yang kurang atau salah.")
    if book["realized"]:
        print(f"  Sudah direalisasi: {rp(sum(x['pnl'] for x in book['realized']))} dari {len(book['realized'])} penjualan")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    k = sub.add_parser("kas"); k.add_argument("amount", type=float)
    for name in ["posisi", "beli", "jual"]:
        s = sub.add_parser(name)
        s.add_argument("ticker"); s.add_argument("lots", type=int); s.add_argument("price", type=float)
    for s in sub.choices.values():
        s.add_argument("--date", type=lambda x: date.fromisoformat(x).isoformat(), default=date.today().isoformat())
    a = ap.parse_args()
    fees = load_config()["fees"]
    if a.cmd is None:
        show(replay(read_trades(), fees), fees)
        return
    row = {"date": a.date, "type": a.cmd, "ticker": getattr(a, "ticker", ""), "lots": getattr(a, "lots", ""),
           "price": getattr(a, "price", ""), "amount": getattr(a, "amount", "")}
    try:
        before, after = record(row, fees)
    except ValueError as e:
        sys.exit(f"[real] tidak disimpan: {e}")
    print(f"[real] tersimpan: {a.cmd} {row['ticker']} {row['lots'] or rp(a.amount)} {row['price']}".rstrip())
    if a.cmd == "kas" and before["cash"] is not None and abs(before["cash"] - a.amount) >= 1000:
        print(f"[real] beda {rp(a.amount - before['cash'])} dari hitungan catatan. Kalau ini setoran atau penarikan, modal "
              "acuan batas berhenti ikut perlu disesuaikan (keputusan user); kalau bukan, ada transaksi yang belum dicatat.")
    show(after, fees)


if __name__ == "__main__":
    main()

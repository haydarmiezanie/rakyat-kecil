"""Cek kas (saldo RDN) dan saham yang dipegang sebelum /daily, /weekly, /monthly, lalu masukkan ke analisis.

Usage:
    python trader/kondisi.py                                              # catatan terakhir, untuk ditanyakan ke user
    python trader/kondisi.py --sama                                       # user bilang masih sama
    python trader/kondisi.py --kas 1500000 --pegang ABCD:10 WXYZ:5:2000   # isi sekarang; TICKER:LOT[:HARGA_RATA2]
    python trader/kondisi.py --kas 1500000 --pegang                       # tidak pegang saham apa pun
    python trader/kondisi.py --run data/runs/2027-03-02_weekly.json       # posisi dan kandidat dibandingkan dengan kas riil

- `--pegang` berisi SEMUA saham yang dipegang. Kalau ada yang hilang atau lotnya berkurang, tidak ada yang disimpan
  sampai penjualannya dicatat lewat real.py, karena harga jualnya dibutuhkan untuk untung/rugi.
- Catatannya sama dengan real.py (data/real_trades.csv), jadi limits.py ikut memakai angka terbaru.
- `--run` hanya membaca. Kondisi user tidak mengubah skor, pick, atau jurnal, supaya jurnal tetap menguji sistemnya.
"""
from __future__ import annotations

import argparse
import json
import sys
import warnings
from datetime import date

import pandas as pd
import yfinance as yf

import limits as lim
from common import LOT_SIZE, build_plan, load_config, technical_score, technicals
from journal import frame, last_finished_day, load_rest_of_day, pick_bars, read_rows, simulate, to_frame
from real import read_trades, record_many, replay, rp

warnings.filterwarnings("ignore")
BEDA_KAS_MIN = 1000  # selisih kas di bawah ini dianggap pembulatan


# ---------------------------------------------------------------- jawaban user vs catatan
def parse_pegang(items: list[str]) -> dict[str, tuple[int, float | None]]:
    out = {}
    for it in items:
        t, *angka = it.upper().split(":")
        try:
            lots, harga = int(angka[0]), float(angka[1]) if len(angka) > 1 else None
        except (IndexError, ValueError):
            raise ValueError(f"format posisi TICKER:LOT atau TICKER:LOT:HARGA_RATA2 (dapat {it!r})") from None
        if lots <= 0 or (harga is not None and harga <= 0):
            raise ValueError(f"{t}: lot dan harga harus lebih dari 0")
        if t in out:
            raise ValueError(f"{t} disebut dua kali; gabungkan jadi satu dengan harga rata-ratanya")
        out[t] = (lots, harga)
    return out


def cocokkan(book: dict, kas: float, pegang: dict, fees: dict, hari_ini: str) -> tuple[list[dict], list[str], float]:
    """(catatan yang perlu ditambah, yang masih harus ditanyakan, selisih kas yang belum terjelaskan)."""
    rows, masalah, modal_baru = [], [], 0.0
    for t, p in book["pos"].items():
        kurang = p["lots"] - pegang.get(t, (0, None))[0]
        if kurang > 0:
            masalah.append(f"{t} tercatat {p['lots']} lot, sekarang {p['lots'] - kurang}. Kalau sudah dijual, tanyakan harga jualnya lalu: "
                           f"python trader/real.py jual {t} {kurang} <harga jual>")
    for t, (lots, harga) in pegang.items():
        lama = book["pos"].get(t, {"lots": 0, "avg": 0.0})
        if lots > lama["lots"] and harga is None:
            masalah.append(f"{t} bertambah dari {lama['lots']} jadi {lots} lot. Tanyakan harga rata-rata sekarang, lalu tulis {t}:{lots}:<harga>")
        elif lots > lama["lots"] or (lots == lama["lots"] and harga not in (None, lama["avg"])):
            rows.append({"date": hari_ini, "type": "posisi", "ticker": t, "lots": lots, "price": harga})
            modal_baru += (lots * harga - lama["lots"] * lama["avg"]) * LOT_SIZE * (1 + fees["buy_pct"] / 100) if lots > lama["lots"] else 0
    if masalah:
        return [], masalah, 0.0
    rows.append({"date": hari_ini, "type": "kas", "amount": kas})
    beda = 0.0 if book["cash"] is None else kas - (book["cash"] - modal_baru)
    return rows, [], beda if abs(beda) >= max(BEDA_KAS_MIN, 0.005 * modal_baru) else 0.0


def simpan(rows: list[dict], fees: dict, path=None) -> dict:
    return record_many(rows, fees, path)[1]


def tanggal_konfirmasi(rows: list[dict]) -> str | None:
    return max((r["date"] for r in rows if r["type"] == "kas"), default=None)


# ---------------------------------------------------------------- posisi vs rencananya
def rencana_jurnal(rows: list[dict], ticker: str, avg: float) -> dict | None:
    """Rencana terbaru di jurnal yang cocok: harga beli user ada di antara SL dan TP1-nya."""
    cocok = [r for r in rows if r["ticker"] == ticker and r["status"] != "not_filled" and float(r["stop_loss"]) < avg < float(r["tp1"])]
    return max(cocok, key=lambda r: r["created"], default=None)


def status_posisi(row: dict, df: pd.DataFrame, cfg: dict, sisa_hari: pd.DataFrame | None = None) -> dict:
    bars = pick_bars(row, df, sisa_hari)
    s, n = simulate(row, bars, cfg), int(float(row["horizon_days"]))
    if s["status"] in ("open", "not_filled"):
        return {"kode": "belum", "teks": "menurut jurnal order ini belum terisi, jadi hari pegang belum bisa dihitung"}
    if s["status"] == "filled":
        ke = int((bars.index >= pd.Timestamp(s["fill_date"])).sum())
        return {"kode": "jalan", "teks": f"hari ke-{ke} dari {n} (terisi {s['fill_date']} menurut jurnal), sisa {n - ke} hari bursa"}
    if s["status"] == "expired" and pd.Timestamp(s["exit_date"]) > last_finished_day():  # SL/TP1 hari ini tetap dilaporkan di bawah
        return {"kode": "terakhir", "teks": f"hari ke-{n} dari {n} (terisi {s['fill_date']} menurut jurnal), HARI TERAKHIR: "
                                            "kalau SL/TP1 belum kena, keluar sebelum pre-closing (15:45)"}
    kode, apa = {"loss": ("sl", "SL SUDAH KENA"), "win": ("tp1", "TP1 SUDAH KENA"), "expired": ("waktu", "BATAS WAKTU SUDAH LEWAT")}[s["status"]]
    return {"kode": kode, "teks": f"{apa} pada {s['exit_date']}; menurut rencana seharusnya sudah keluar"}


def hasil_di(p: dict, harga: float, fees: dict) -> float:
    """Untung/rugi seluruh lot user kalau dijual di harga itu, sudah termasuk fee beli dan jual."""
    return p["lots"] * LOT_SIZE * (harga * (1 - fees["sell_pct"] / 100) - p["avg"] * (1 + fees["buy_pct"] / 100))


# ---------------------------------------------------------------- kandidat vs kas riil
def lot_riil(cand: dict, mode: str, cfg: dict, kas: float, total: float) -> dict:
    """Plan yang sama, tapi lot dibatasi kas riil. Modalnya yang lebih kecil antara config dan saldo riil."""
    modal, p = min(cfg["capital_idr"], total), cand["plan"]
    return build_plan(cand["tech"]["close"], cand["tech"]["atr14"], mode, {**cfg, "capital_idr": modal}, entry_low=p["entry_low"], entry_high=p["entry_high"],
                      sl=p["stop_loss"], tp1=p["tp1"], tp2=p["tp2"], reserved_idr=max(0.0, modal - kas))


def baris_kandidat(cand: dict, pos: dict, mode: str, cfg: dict, kas: float | None, total: float | None, boleh: bool) -> str:
    t, bagian = cand["ticker"], []
    if t in pos:
        bagian.append(f"SUDAH DIPEGANG {pos[t]['lots']} lot, jangan ditambah")
    elif not boleh:
        bagian.append("lot riil tidak dihitung (PAPER SAJA)")
    elif kas is None or not cand.get("plan"):
        bagian.append("lot riil tidak bisa dihitung (kas belum dicatat)" if kas is None else "tanpa plan")
    else:
        p = lot_riil(cand, mode, cfg, kas, total)
        bagian.append(f"maks {p['lots']} lot riil di {p['order_price']} (butuh {rp(p['position_value_idr'])}, SL {rp(p['pnl_sl_idr'])}, "
                      f"TP1 {rp(p['pnl_tp1_idr'])}), dibatasi {p['lot_limited_by']}" if p["lots"] else "kas atau batas risiko tidak cukup untuk 1 lot")
    return f"  {t}: " + " | ".join(bagian)


# ---------------------------------------------------------------- output
def tampil_catatan(rows: list[dict], book: dict) -> None:
    tgl = tanggal_konfirmasi(rows)
    if not book["last"]:
        print("Belum ada catatan riil. Tanyakan ke user: sisa saldo RDN, lalu saham, lot, dan harga rata-rata yang dipegang.")
        return
    print(f"Catatan terakhir (kas dikonfirmasi {tgl or 'belum pernah'}):")
    print(f"  Kas/RDN: {rp(book['cash']) if book['cash'] is not None else 'belum dicatat'}")
    for t, p in book["pos"].items():
        print(f"  {t}: {p['lots']} lot, harga rata-rata {p['avg']:g}")
    if not book["pos"]:
        print("  Tidak pegang saham")
    print("Tanyakan ke user apakah ini masih sama sebelum lanjut.")


def analisis(run: dict, rows: list[dict], book: dict, cfg: dict) -> None:
    mode, fees, kas = run["mode"], cfg["fees"], book["cash"]
    limits = lim.read_settings(lim.LIMITS)
    state = lim.load_state(limits)
    jurnal = read_rows()
    batas = state["ref_capital_idr"] * (1 - limits["max_drawdown_pct"] / 100)
    boleh = state["status"] == "riil" and lim.system_check(to_frame(jurnal), limits)[mode][0]

    tgl = tanggal_konfirmasi(rows)
    print(f"KONDISI RIIL (kas dikonfirmasi {tgl or 'belum pernah'})" + ("" if tgl == date.today().isoformat() else "  <- BELUM DIKONFIRMASI HARI INI"))
    raw = yf.download([f"{t}.JK" for t in book["pos"]], period="1y", interval="1d", group_by="ticker", progress=False, auto_adjust=False) if book["pos"] else None
    nilai = nilai_sl = 0.0
    detail = []
    for t, p in book["pos"].items():
        df = frame(raw, f"{t}.JK")
        df = df[df["Volume"] > 0]
        if df.empty:
            sys.exit(f"[kondisi] harga {t} tidak ditemukan")
        px, tech, row = float(df["Close"].iloc[-1]), technicals(df), rencana_jurnal(jurnal, t, p["avg"])
        if row:
            sl, tp1, judul = float(row["stop_loss"]), float(row["tp1"]), f"Rencana {row['mode']} {row['created']}"
            st = status_posisi(row, df, cfg, load_rest_of_day([row], df.index).get((t, row.get("run_at"))))["teks"]
        else:
            u = build_plan(px, tech["atr14"], mode, cfg, entry_low=p["avg"], entry_high=p["avg"], lots_override=p["lots"])
            sl, tp1, judul = u["stop_loss"], u["tp1"], f"USULAN {mode} (tidak ada rencana yang cocok di jurnal)"
            st = "harga sudah di bawah SL usulan" if px <= sl else "di antara SL dan TP1 usulan" if px < tp1 else "harga sudah di atas TP1 usulan"
        bersih = p["lots"] * LOT_SIZE * (1 - fees["sell_pct"] / 100)
        nilai, nilai_sl = nilai + px * bersih, nilai_sl + min(sl, px) * bersih
        detail += [f"  {t} {p['lots']} lot @ {p['avg']:g} | tutup {px:g} ({df.index[-1].date()}) | kalau dijual di harga itu {rp(hasil_di(p, px, fees))}",
                   f"     {judul}: SL {sl:g} ({(sl / px - 1) * 100:+.1f}% dari harga) = {rp(hasil_di(p, sl, fees))} | TP1 {tp1:g} ({(tp1 / px - 1) * 100:+.1f}%) = {rp(hasil_di(p, tp1, fees))}",
                   f"     Status: {st}", f"     Teknikal: {', '.join(technical_score(tech)[1]) or 'tidak ada sinyal positif'}"]
    total = None if kas is None else kas + nilai
    if total is None:
        print("  Kas belum dicatat, jadi saldo dan jarak ke batas berhenti tidak bisa dihitung.")
    else:
        print(f"  Kas {rp(kas)} + saham {rp(nilai)} = {rp(total)} (kas {kas / total * 100 if total else 0:.0f}%)")
        print(f"  Batas berhenti {rp(batas)}, jarak {rp(total - batas)}. Kalau semua SL kena: saldo {rp(kas + nilai_sl)}, jarak {rp(kas + nilai_sl - batas)}")
        boleh = boleh and total > batas
    print("\nPOSISI YANG DIPEGANG" if detail else "\nTidak pegang saham.")
    print("\n".join(detail))
    print(f"\nKANDIDAT {mode} (uang riil {'boleh; lot dihitung seolah semua kas dipakai untuk satu saham itu saja' if boleh else 'TIDAK boleh, PAPER SAJA'})")
    tampil = [c for c in run["candidates"] if boleh or c["ticker"] in book["pos"]]  # mode paper: cukup yang sudah dipegang
    for c in tampil:
        print(baris_kandidat(c, book["pos"], mode, cfg, kas, total, boleh))
    if not tampil:
        print("  Tidak ada kandidat yang sudah dipegang.")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--kas", type=float, help="sisa saldo RDN sekarang (Rupiah)")
    ap.add_argument("--pegang", nargs="*", help="semua saham yang dipegang, TICKER:LOT atau TICKER:LOT:HARGA_RATA2")
    ap.add_argument("--sama", action="store_true", help="kas dan posisi masih sama dengan catatan")
    ap.add_argument("--run", help="file run dari analyze.py")
    a = ap.parse_args()
    cfg = load_config()
    rows = read_trades()
    book = replay(rows, cfg["fees"])
    if a.run:
        return analisis(json.loads(open(a.run, encoding="utf-8").read()), rows, book, cfg)
    if not a.sama and a.kas is None and a.pegang is None:
        return tampil_catatan(rows, book)
    if a.sama:
        if book["cash"] is None:
            sys.exit("[kondisi] kas belum pernah dicatat, jadi harus diisi: --kas <saldo RDN>")
        a.kas, a.pegang = book["cash"], [f"{t}:{p['lots']}" for t, p in book["pos"].items()]
    if a.kas is None or a.pegang is None:
        sys.exit("[kondisi] isi --kas dan --pegang dua-duanya (--pegang tanpa isi kalau tidak pegang saham)")
    if a.kas < 0:
        sys.exit("[kondisi] saldo RDN tidak boleh minus")
    try:
        baru, masalah, beda = cocokkan(book, a.kas, parse_pegang(a.pegang), cfg["fees"], date.today().isoformat())
        if masalah:
            sys.exit("[kondisi] BELUM DISIMPAN, ada yang perlu ditanyakan ke user:\n  - " + "\n  - ".join(masalah))
        book = simpan(baru, cfg["fees"])
    except ValueError as e:
        sys.exit(f"[kondisi] tidak disimpan: {e}")
    if beda:
        print(f"[kondisi] kas beda {rp(beda)} dari hitungan catatan. Tanyakan sebabnya: transaksi yang belum dicatat, atau setoran/penarikan. "
              "Kalau setoran/penarikan, modal acuan batas berhenti perlu disesuaikan, dan itu keputusan user.")
    print("[kondisi] tersimpan. " + (", ".join(f"{t} {p['lots']} lot @ {p['avg']:g}" for t, p in book["pos"].items()) or "Tidak pegang saham") + f", kas {rp(book['cash'])}")


if __name__ == "__main__":
    main()

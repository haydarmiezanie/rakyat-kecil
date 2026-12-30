"""Cek kas & posisi sebelum analisis. Semua file ditulis ke tmp_path, tanpa unduh data."""
from datetime import datetime

import pandas as pd
import pytest

import journal
import kondisi as kd
import real

FEES = {"buy_pct": 0.15, "sell_pct": 0.25}
CFG = {"capital_idr": 5_000_000, "risk_per_trade_pct": 2.5, "max_position_pct": 50, "min_risk_reward": 1.3, "fees": FEES,
       "modes": {"weekly": {"horizon_days": 5, "entry_valid_days": 2, "entry_atr_below": 0.75, "sl_atr": 1.5, "tp1_atr": 3.0, "tp2_atr": 4.5}}}
BOOK = {"cash": 1_000_000, "pos": {"ABCD": {"lots": 10, "avg": 400.0}, "WXYZ": {"lots": 5, "avg": 2000.0}}, "realized": [], "last": "2027-03-01"}


def cocok(kas, *pegang, book=BOOK):
    return kd.cocokkan(book, kas, kd.parse_pegang(pegang), FEES, "2027-03-02")


# ---------------------------------------------------------------- mencocokkan jawaban user dengan catatan
def test_same_answer_only_renews_the_cash_confirmation():
    rows, masalah, beda = cocok(1_000_000, "ABCD:10", "WXYZ:5:2000")
    assert masalah == [] and beda == 0
    assert [(r["type"], r["date"]) for r in rows] == [("kas", "2027-03-02")]


def test_position_that_disappeared_is_not_guessed_but_asked():
    rows, masalah, _ = cocok(3_000_000, "ABCD:10")
    assert rows == []
    assert len(masalah) == 1 and "WXYZ" in masalah[0] and "real.py jual WXYZ 5" in masalah[0]


def test_fewer_lots_is_a_sale_that_needs_its_price():
    rows, masalah, _ = cocok(1_000_000, "ABCD:4", "WXYZ:5")
    assert rows == [] and "real.py jual ABCD 6" in masalah[0]


def test_new_or_bigger_position_needs_average_price():
    rows, masalah, _ = cocok(0, "ABCD:12", "WXYZ:5", "EFGH:3")
    assert rows == [] and len(masalah) == 2 and all("harga rata-rata" in m for m in masalah)


def test_purchase_explains_the_lower_cash():
    rows, masalah, beda = cocok(1_000_000 - 300 * 1000 * 1.0015, "ABCD:10", "WXYZ:5", "EFGH:3:1000")
    assert masalah == [] and beda == 0
    assert [r["type"] for r in rows] == ["posisi", "kas"]


def test_unexplained_cash_change_is_reported():
    assert cocok(1_500_000, "ABCD:10", "WXYZ:5")[2] == pytest.approx(500_000)


def test_saving_is_all_or_nothing(tmp_path):
    path = tmp_path / "real.csv"
    kd.simpan([{"date": "2027-03-02", "type": "posisi", "ticker": "ABCD", "lots": 10, "price": 400}, {"date": "2027-03-02", "type": "kas", "amount": 5}], FEES, path)
    assert real.replay(real.read_trades(path), FEES)["cash"] == 5
    before = path.read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        kd.simpan([{"date": "2027-03-03", "type": "kas", "amount": 9}, {"date": "2027-03-03", "type": "posisi", "ticker": "ABCD", "lots": 0, "price": 1}], FEES, path)
    assert path.read_text(encoding="utf-8") == before


@pytest.mark.parametrize("teks", ["ABCD", "ABCD:x", "ABCD:0", "ABCD:5:-1"])
def test_malformed_position_is_refused(teks):
    with pytest.raises(ValueError):
        kd.parse_pegang([teks])


def test_same_ticker_twice_is_refused():
    with pytest.raises(ValueError):
        kd.parse_pegang(["ABCD:5", "abcd:6"])


# ---------------------------------------------------------------- posisi terhadap rencananya
def plan_row(**kw):
    return {"created": "2027-03-01", "data_as_of": "2027-02-26", "mode": "weekly", "ticker": "ABCD", "entry_high": "402", "order_price": "400",
            "stop_loss": "380", "tp1": "440", "tp2": "460", "lots": "7", "horizon_days": "5", "entry_valid_days": "2", "status": "filled", **kw}


def bars(*ohlc, start="2027-03-01"):
    return pd.DataFrame(ohlc, columns=["Open", "High", "Low", "Close"], index=pd.bdate_range(start, periods=len(ohlc))).assign(Volume=1000)


def test_newest_plan_that_fits_the_purchase_price_is_used():
    rows = [plan_row(created="2027-02-01"), plan_row(), plan_row(created="2027-03-02", stop_loss="405", tp1="480"), plan_row(created="2027-03-03", status="not_filled"),
            plan_row(ticker="WXYZ", created="2027-03-04")]
    assert kd.rencana_jurnal(rows, "ABCD", 401)["created"] == "2027-03-01"
    assert kd.rencana_jurnal(rows, "ABCD", 900) is None


def test_running_position_counts_trading_days():
    s = kd.status_posisi(plan_row(), bars((402, 405, 396, 400), (400, 410, 398, 405)), CFG)
    assert s["kode"] == "jalan" and "hari ke-2 dari 5" in s["teks"]


@pytest.mark.parametrize("hari_dua,kode", [((390, 395, 378, 382), "sl"), ((430, 445, 428, 441), "tp1")])
def test_level_that_was_hit_is_reported_even_if_user_still_holds(hari_dua, kode):
    s = kd.status_posisi(plan_row(), bars((402, 405, 396, 400), hari_dua, (400, 402, 398, 400)), CFG)
    assert s["kode"] == kode and "2027-03-02" in s["teks"]


def test_time_limit_that_passed_is_reported(monkeypatch):
    jam(monkeypatch, "2027-03-08T09:32:00")
    assert kd.status_posisi(plan_row(), bars((402, 405, 396, 400), *[(400, 410, 398, 405)] * 5), CFG)["kode"] == "waktu"


def jam(monkeypatch, teks):
    monkeypatch.setattr(journal, "now_wib", lambda: datetime.fromisoformat(teks + "+07:00"))


LIMA_HARI = [(402, 405, 396, 400), *[(400, 410, 398, 405)] * 4]  # terisi 1 Mar, hari ke-5 = 5 Mar


def test_last_day_is_not_over_while_the_market_is_open(monkeypatch):
    jam(monkeypatch, "2027-03-05T09:32:00")
    s = kd.status_posisi(plan_row(), bars(*LIMA_HARI), CFG)
    assert s["kode"] == "terakhir" and "hari ke-5 dari 5" in s["teks"] and "15:45" in s["teks"] and "LEWAT" not in s["teks"]


def test_last_day_is_over_once_its_data_is_final(monkeypatch):
    jam(monkeypatch, "2027-03-05T16:30:00")
    assert kd.status_posisi(plan_row(), bars(*LIMA_HARI), CFG)["kode"] == "waktu"


@pytest.mark.parametrize("hari_ini,kode", [((390, 395, 378, 382), "sl"), ((430, 445, 428, 441), "tp1")])
def test_level_hit_today_is_reported_without_waiting_for_the_close(monkeypatch, hari_ini, kode):
    jam(monkeypatch, "2027-03-05T09:32:00")
    s = kd.status_posisi(plan_row(), bars(*LIMA_HARI[:4], hari_ini), CFG)
    assert s["kode"] == kode and "2027-03-05" in s["teks"]


def test_position_from_a_pick_made_in_session_counts_that_day():
    r = {**plan_row(), "data_as_of": "2027-03-01", "run_at": "2027-03-01T09:50:00+07:00"}
    s = kd.status_posisi(r, bars((402, 405, 380, 400), (400, 410, 398, 405)), CFG, bars((401, 405, 396, 400)))
    assert s["kode"] == "jalan" and "hari ke-2 dari 5" in s["teks"]


def test_result_at_a_price_uses_the_users_own_lots_and_average():
    assert kd.hasil_di({"lots": 10, "avg": 400.0}, 440, FEES) == pytest.approx(440_000 * 0.9975 - 400_000 * 1.0015)


# ---------------------------------------------------------------- lot riil untuk kandidat
CAND = {"ticker": "EFGH", "tech": {"close": 1000.0, "atr14": 20.0},
        "plan": {"entry_low": 985, "entry_high": 1000, "stop_loss": 960, "tp1": 1050, "tp2": 1080}}


def test_real_lots_are_limited_by_real_cash_not_by_config_capital():
    bebas = kd.lot_riil(CAND, "weekly", CFG, kas=5_000_000, total=5_000_000)
    sempit = kd.lot_riil(CAND, "weekly", CFG, kas=250_000, total=5_000_000)
    assert bebas["lots"] > sempit["lots"] == 2
    assert "kas" in sempit["lot_limited_by"]


def test_smaller_real_balance_shrinks_the_risk_budget():
    assert kd.lot_riil(CAND, "weekly", CFG, kas=2_000_000, total=2_000_000)["lots"] < kd.lot_riil(CAND, "weekly", CFG, kas=2_000_000, total=5_000_000)["lots"]


def test_real_lots_are_not_calculated_while_mode_is_paper_only():
    baris = kd.baris_kandidat(CAND, {"ABCD": {"lots": 10, "avg": 400.0}}, "weekly", CFG, kas=1e6, total=5e6, boleh=False)
    assert "PAPER" in baris and " lot" not in baris.replace("lot riil", "")


def test_candidate_already_held_is_flagged():
    baris = kd.baris_kandidat({**CAND, "ticker": "ABCD"}, {"ABCD": {"lots": 10, "avg": 400.0}}, "weekly", CFG, kas=1e6, total=5e6, boleh=True)
    assert "SUDAH DIPEGANG 10 lot" in baris and "maks" not in baris


def test_confirmation_date_is_the_last_cash_entry():
    rows = [{"date": "2027-03-01", "type": "kas"}, {"date": "2027-03-02", "type": "beli"}]
    assert kd.tanggal_konfirmasi(rows) == "2027-03-01" and kd.tanggal_konfirmasi([]) is None

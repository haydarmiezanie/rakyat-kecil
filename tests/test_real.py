"""Catatan transaksi riil. Semua file ditulis ke tmp_path, bukan ke data/."""
import pytest

import limits as lim
import real

FEES = {"buy_pct": 0.15, "sell_pct": 0.25}


def t(kind, ticker="", lots="", price="", amount="", date="2026-12-23"):
    return {"date": date, "type": kind, "ticker": ticker, "lots": lots, "price": price, "amount": amount}


def test_buy_takes_cost_and_fee_from_cash():
    book = real.replay([t("kas", amount=1_000_000), t("beli", "ACES", 10, 400)], FEES)
    assert book["cash"] == pytest.approx(1_000_000 - 400_000 * 1.0015)
    assert book["pos"] == {"ACES": {"lots": 10, "avg": 400}}


def test_second_buy_averages_price_by_lots():
    book = real.replay([t("beli", "ACES", 10, 400), t("beli", "ACES", 30, 360)], FEES)
    assert book["pos"]["ACES"] == {"lots": 40, "avg": pytest.approx(370)}


def test_sell_records_profit_after_both_fees_and_closes_position():
    book = real.replay([t("kas", amount=0), t("posisi", "ACES", 10, 400), t("jual", "ACES", 10, 440)], FEES)
    assert book["pos"] == {}
    assert book["cash"] == pytest.approx(440_000 * 0.9975)
    assert book["realized"][0]["pnl"] == pytest.approx(440_000 * 0.9975 - 400_000 * 1.0015)


def test_partial_sell_keeps_average_price():
    book = real.replay([t("posisi", "ACES", 60, 352.5), t("jual", "ACES", 30, 402)], FEES)
    assert book["pos"]["ACES"] == {"lots": 30, "avg": 352.5}


def test_recording_existing_position_does_not_touch_cash():
    book = real.replay([t("kas", amount=500), t("posisi", "ACES", 60, 352.5)], FEES)
    assert book["cash"] == 500


def test_cash_stays_unknown_until_it_is_recorded():
    assert real.replay([t("beli", "ACES", 10, 400)], FEES)["cash"] is None


def test_late_entry_of_trade_before_cash_check_does_not_change_cash():
    rows = [t("kas", amount=500_000, date="2026-12-23"), t("beli", "ACES", 1, 400, date="2026-12-22")]
    assert real.replay(rows, FEES)["cash"] == 500_000


def test_selling_more_than_held_is_refused_and_not_saved(tmp_path):
    path = tmp_path / "real.csv"
    real.record(t("posisi", "ACES", 3, 370), FEES, path)
    before = path.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="ACES"):
        real.record(t("jual", "ACES", 5, 400), FEES, path)
    assert path.read_text(encoding="utf-8") == before


@pytest.mark.parametrize("lots,price", [(0, 400), (-1, 400), (5, 0)])
def test_nonsense_lots_or_price_is_refused(tmp_path, lots, price):
    with pytest.raises(ValueError):
        real.record(t("beli", "ACES", lots, price), FEES, tmp_path / "real.csv")


def test_saved_trades_are_read_back(tmp_path):
    path = tmp_path / "real.csv"
    real.record(t("kas", amount=1_000_000), FEES, path)
    real.record(t("beli", "aces", 10, 400), FEES, path)
    assert real.replay(real.read_trades(path), FEES)["pos"]["ACES"]["lots"] == 10


BOOK = {"cash": 2_000_000.0, "pos": {"ACES": {"lots": 60, "avg": 352.5}}, "realized": [], "last": "2026-12-23"}


def test_limits_uses_recorded_cash_and_positions():
    assert lim.balance_inputs(None, None, BOOK)[:2] == (2_000_000.0, {"ACES": 60})


def test_limits_prefers_numbers_typed_by_user():
    assert lim.balance_inputs(100.0, ["BBRI:1"], BOOK)[:2] == (100.0, {"BBRI": 1})


def test_limits_does_not_check_balance_when_cash_is_unknown():
    cash, _, note = lim.balance_inputs(None, None, {**BOOK, "cash": None})
    assert cash is None and "ACES 60 lot" in note

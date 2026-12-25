"""Uji efek dividen. Semua data buatan."""
import pandas as pd
import pytest

import backtest_dividend as bd

DAYS = pd.bdate_range("2020-01-01", periods=30)
FEES = {"buy_pct": 0.0, "sell_pct": 0.0}


def data(before=100.0, after=96.0, div=5.0, ex=15):
    close = pd.DataFrame({"A": [before] * ex + [after] * (30 - ex)}, index=DAYS)
    d = close * 0
    d.iloc[ex] = div
    return {"open": close.copy(), "close": close, "div": d, "vol": close * 0 + 1000, "value20": close * 0 + 1e12,
            "ihsg": pd.Series(1000.0, index=DAYS)}


def test_drop_is_measured_from_cum_date_close_as_share_of_dividend():
    ev = bd.events(data(), FEES, min_value=0, min_price=0).iloc[0]
    assert ev["cum"] == DAYS[14] and ev["yield"] == pytest.approx(5)
    assert ev["turun_tutup"] == pytest.approx(4)


def test_holding_through_ex_date_counts_dividend_after_tax():
    ev = bd.events(data(), FEES, min_value=0, min_price=0).iloc[0]
    assert ev["pegang_1h"] == pytest.approx(-4 + 5 * 0.9)


def test_buying_before_cum_date_and_selling_at_cum_close_gets_no_dividend():
    d = data()
    d["open"].iloc[10] = 98.0  # beli di harga buka, 5 hari bursa sampai cum-date
    ev = bd.events(d, FEES, min_value=0, min_price=0).iloc[0]
    assert ev["beli_h5_jual_cum"] == pytest.approx((100 / 98 - 1) * 100)


def test_market_move_is_subtracted():
    d = data()
    d["ihsg"].iloc[15:] = 990.0  # pasar turun 1% di ex-date
    ev = bd.events(d, FEES, min_value=0, min_price=0).iloc[0]
    assert ev["turun_tutup"] == pytest.approx(3)


def test_illiquid_stocks_and_incomplete_windows_are_skipped():
    assert bd.events(data(), FEES, min_value=1e13, min_price=0).empty
    assert bd.events(data(ex=27), FEES, min_value=0, min_price=0).empty


def test_second_day_drop_is_cumulative():
    d = data()
    d["close"].iloc[16:] = 95.0  # turun lagi sehari sesudah ex-date
    ev = bd.events(d, FEES, min_value=0, min_price=0).iloc[0]
    assert (ev["turun_tutup"], ev["turun_2h"]) == (pytest.approx(4), pytest.approx(5))

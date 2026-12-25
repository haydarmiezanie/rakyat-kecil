"""Uji mode monthly. Semua data buatan."""
import numpy as np
import pandas as pd
import pytest

import backtest_monthly as bm

DAYS = pd.bdate_range("2020-01-01", periods=300)


def frame(**cols):
    n = len(next(iter(cols.values())))
    return pd.DataFrame(cols, index=DAYS[:n], dtype=float)


def test_price_glitch_that_reverts_is_removed():
    out = bm.clean_close(frame(A=[100, 101, 10, 10, 102, 103]))["A"]
    assert out.isna().tolist() == [False, False, True, True, False, False]


def test_real_large_moves_are_kept():
    assert bm.clean_close(frame(A=[100, 130, 165, 200, 160])).notna().all().all()


def test_total_return_includes_dividend_and_ignores_impossible_jump():
    close, div = frame(A=[100, 95, 38, 38]), frame(A=[0, 5, 0, 0])
    assert bm.total_return(close, div)["A"].tolist() == pytest.approx([1, 1, 1, 1])


def test_buying_at_open_on_ex_date_does_not_earn_that_dividend():
    close, div = frame(A=[100, 95, 95]), frame(A=[0, 5, 0])
    opn = frame(A=[100, 95, 95])
    new, held = bm.forward(opn, close, bm.total_return(close, div), DAYS[0], DAYS[2])
    assert (new["A"], held["A"]) == (pytest.approx(0), pytest.approx(0))
    new, held = bm.forward(frame(A=[100, 100, 95]), frame(A=[100, 100, 95]),
                           bm.total_return(frame(A=[100, 100, 95]), frame(A=[0, 0, 5])), DAYS[0], DAYS[2])
    assert new["A"] == pytest.approx(0)


def test_signals_do_not_change_when_future_prices_change():
    rng = np.random.default_rng(0)
    close = pd.DataFrame(100 * np.exp(rng.normal(0, .02, (300, 3)).cumsum(0)), index=DAYS, columns=list("ABC"))
    div = close * 0
    div.iloc[200] = 2.0
    later = close.copy()
    later.iloc[281:] *= 3
    a, b = (bm.signals(c, div, bm.total_return(c, div)) for c in (close, later))
    for name in a:
        assert a[name].iloc[280].notna().all()
        pd.testing.assert_series_equal(a[name].iloc[280], b[name].iloc[280])


def test_momentum_skips_the_latest_month():
    up = np.r_[np.linspace(100, 200, 270), np.linspace(200, 100, 30)]
    sig = bm.signals(frame(A=up), frame(A=up * 0), frame(A=up / 100))
    assert sig[bm.MOMENTUM]["A"].iloc[-1] > 0.3


def test_fees_are_paid_only_for_stocks_that_change():
    fees = {"buy_pct": 0.1, "sell_pct": 0.2}
    cost = bm.trading_cost([{"A", "B"}, {"A", "C"}], fees)
    assert cost == pytest.approx([0.001 * 1 + 0.002 * 0.5, 0.001 * 0.5 + 0.002 * 1])


def table(excess_a, excess_b, ihsg=0.0, noise=0.001):
    dates = pd.date_range("2017-01-31", "2026-10-31", freq="ME")
    wiggle = np.where(np.arange(len(dates)) % 2, noise, -noise)
    net = np.where(dates.year <= bm.TRAIN_END, excess_a, excess_b) + wiggle
    return pd.DataFrame({"net": net, "semua": 0.0, "net_harga": net, "ihsg": ihsg}, index=dates)


@pytest.mark.parametrize("a,b,ihsg,noise,expected", [
    (.01, .01, 0, .001, "LOLOS"),
    (.01, .01, 0, .2, "BELUM MEYAKINKAN"),
    (.01, -.01, 0, .001, "GAGAL"),
    (.01, .01, .02, .001, "GAGAL"),
])
def test_verdict_needs_both_periods_ihsg_and_significance(a, b, ihsg, noise, expected):
    assert bm.verdict(table(a, b, ihsg, noise)) == expected


def test_loss_chance_counts_start_months_that_ever_fall_below_the_limit():
    x = pd.Series([0.0, -0.06, -0.06, 0.5, 0.0])  # mulai bulan 0 dan 1 sempat turun > 10%, bulan 2 dan 3 tidak
    assert bm.loss_chance(x, months=2, limit=10) == pytest.approx(25)
    assert bm.loss_chance(x, months=3, limit=10) == pytest.approx(200 / 3)

"""Backtest harus memberi angka yang sama dengan rumus yang dipakai sistem sehari-hari."""
import copy

import numpy as np
import pandas as pd
import pytest

import backtest_plan as b
import common as c
import journal as j

CFG = {"capital_idr": 1e9, "risk_per_trade_pct": 1, "max_position_pct": 100, "min_risk_reward": 1.3,
       "fees": {"buy_pct": 0.15, "sell_pct": 0.25},
       "modes": {"weekly": {"horizon_days": 5, "entry_valid_days": 2, "entry_atr_below": 0.75,
                            "sl_atr": 1.5, "tp1_atr": 3.0, "tp2_atr": 4.5}}}


def ohlc(seed, n=320, start=1500.0, vol=0.02):
    rng = np.random.default_rng(seed)
    close = start * np.exp(np.cumsum(rng.normal(0.0003, vol, n)))
    opn = np.r_[start, close[:-1]] * np.exp(rng.normal(0, vol / 2, n))
    hi = np.maximum(opn, close) * np.exp(np.abs(rng.normal(0, vol / 2, n)))
    lo = np.minimum(opn, close) * np.exp(-np.abs(rng.normal(0, vol / 2, n)))
    t = c.tick_size(start)
    df = pd.DataFrame({"Open": opn, "High": hi, "Low": lo, "Close": close}, index=pd.bdate_range("2025-01-01", periods=n))
    return ((df / t).round() * t).assign(Volume=rng.lognormal(15, 0.8, n).round())


@pytest.mark.parametrize("seed", range(4))
def test_scores_match_daily_system(seed):
    df = ohlc(seed)
    got = b.score_history(df)
    for i in [60, 120, 205, 260, 319]:
        t = c.technicals(df.iloc[: i + 1])
        assert got["score"].iloc[i] == pytest.approx(c.technical_score(t)[0]), i
        assert got["atr"].iloc[i] == pytest.approx(t["atr14"])
        assert got["value20"].iloc[i] == pytest.approx(t["avg_value_20d_idr"])


def test_scores_ignore_future_bars():
    df = ohlc(9)
    pd.testing.assert_series_equal(b.score_history(df)["score"].iloc[:250], b.score_history(df.iloc[:250])["score"])


@pytest.mark.parametrize("zone,sl,tp", [(0.75, 1.5, 3.0), (0.0, 1.0, 1.5), (1.5, 2.5, 5.0)])
def test_levels_match_build_plan(zone, sl, tp):
    cfg = copy.deepcopy(CFG)
    cfg["modes"]["weekly"].update(entry_atr_below=zone, sl_atr=sl, tp1_atr=tp)
    close = np.array([130.0, 199, 214, 498, 505, 1040, 1995, 2170, 4990, 5650, 25050])
    atr = close * np.linspace(0.012, 0.08, len(close))
    entry, stop, tp1 = b.levels(close, atr, b.Rule(zone, sl, tp, 5, 2))
    for k in range(len(close)):
        p = c.build_plan(close[k], atr[k], "weekly", cfg)
        assert (entry[k], stop[k], tp1[k]) == (p["order_price"], p["stop_loss"], p["tp1"]), close[k]


@pytest.mark.parametrize("rule", [b.Rule(0.75, 1.5, 3.0, 5, 2), b.Rule(0.0, 0.8, 1.6, 1, 1), b.Rule(1.5, 2.0, 2.0, 8, 2)])
def test_trades_match_journal_simulation(rule):
    seen = set()
    for seed in range(6):
        df = ohlc(seed, vol=0.03)
        at = np.arange(60, len(df) - 15, 3)
        hist = b.score_history(df)
        close, atr = df["Close"].to_numpy()[at], hist["atr"].to_numpy()[at]
        res = b.simulate(b.windows(df, at, 15), close, atr, rule, CFG["fees"])
        entry, stop, tp1 = b.levels(close, atr, rule)
        for k, i in enumerate(at):
            r = {"order_price": entry[k], "stop_loss": stop[k], "tp1": tp1[k], "lots": 1000,
                 "horizon_days": rule.horizon, "entry_valid_days": rule.valid}
            exp = j.simulate(r, df.iloc[i + 1:], CFG)
            seen.add(exp["status"])
            assert res["status"][k] == exp["status"]
            if exp["status"] != "not_filled":
                assert round(res["r"][k], 2) == pytest.approx(exp["r_multiple"], abs=0.011)
                assert round(res["pct"][k], 2) == pytest.approx(exp["pnl_pct"], abs=0.011)
            else:
                assert np.isnan(res["r"][k])
    assert {"not_filled", "loss", "win", "expired"} <= seen


def test_risk_reward_matches_build_plan():
    close = np.array([130.0, 498, 1040, 5650, 25050])
    atr = close * np.linspace(0.012, 0.05, len(close))
    got = b.risk_reward(close, atr, b.Rule(0.75, 1.5, 3.0, 5, 2), CFG["fees"])
    assert got == pytest.approx([c.build_plan(x, y, "weekly", CFG)["risk_reward_tp1"] for x, y in zip(close, atr)])


def one(ohlc_rows, rule, close=1000.0, atr=100.0, day=None, **kw):
    win = {k: np.array([[r[i] for r in ohlc_rows]], float) for i, k in enumerate(["Open", "High", "Low", "Close"])}
    if day is not None:
        win["Day"] = np.array([day], float)
    return {k: v[0] for k, v in b.simulate(win, np.array([close]), np.array([atr]), rule,
                                           {"buy_pct": 0, "sell_pct": 0}, **kw).items()}


def test_market_entry_buys_first_open_with_levels_from_that_price():
    out = one([(1100, 1310, 1050, 1300)], b.Rule(None, 1.0, 2.0, 1, 1))
    assert (out["status"], out["r"]) == ("win", pytest.approx(2.0))


def test_no_target_holds_until_horizon():
    out = one([(1000, 5000, 990, 1000), (1000, 1100, 990, 1050)], b.Rule(0.0, 1.0, None, 2, 1))
    assert (out["status"], out["r"]) == ("expired", pytest.approx(0.5))


def test_touch_counts_as_fill_only_when_asked():
    rows = [(1010, 1020, 1000, 1010)]
    assert one(rows, b.Rule(0.0, 1.0, 2.0, 1, 1))["status"] == "not_filled"
    assert one(rows, b.Rule(0.0, 1.0, 2.0, 1, 1), touch_fills=True)["status"] == "expired"


def test_target_in_fill_bar_is_ignored_when_order_of_prices_is_unknown():
    rows = [(1010, 1300, 990, 1010), (1010, 1300, 1005, 1010)]
    rule = b.Rule(0.0, 1.0, 2.0, 2, 1)
    assert (one(rows, rule)["exit_day"], one(rows, rule, tp_in_fill_bar=False)["exit_day"]) == (0, 1)


def test_target_in_fill_bar_counts_when_filled_at_the_open():
    out = one([(990, 1300, 980, 1010)], b.Rule(0.0, 1.0, 2.0, 1, 1), tp_in_fill_bar=False)
    assert out["status"] == "win"


HOURS = [(1010, 1300, 1005, 1010), (1010, 1020, 990, 1000), (1000, 1050, 995, 1040),  # hari 0
         (1040, 1060, 1030, 1050), (1050, 1055, 1020, 1030)]                          # hari 1


@pytest.mark.parametrize("horizon,r", [(1, 0.4), (2, 0.3)])
def test_hourly_bars_expire_at_last_bar_of_horizon_day_and_ignore_high_before_fill(horizon, r):
    out = one(HOURS, b.Rule(0.0, 1.0, 2.0, horizon, 1), day=[0, 0, 0, 1, 1])
    assert (out["status"], out["r"]) == ("expired", pytest.approx(r))


def test_order_expires_after_valid_days_not_bars():
    rows = [(1010, 1020, 1005, 1010)] * 3 + [(1010, 1020, 990, 1010)] * 2
    assert one(rows, b.Rule(0.0, 1.0, 2.0, 1, 1), day=[0, 0, 0, 1, 1])["status"] == "not_filled"
    assert one(rows, b.Rule(0.0, 1.0, 2.0, 1, 2), day=[0, 0, 0, 1, 1])["status"] == "expired"


def hourly_from(df, day, *rows):
    idx = [df.index[day] + pd.Timedelta(hours=9 + k) for k in range(len(rows))]
    return pd.DataFrame(rows, columns=["Open", "High", "Low", "Close"], index=idx, dtype=float)


def test_hourly_windows_use_hourly_bars_and_fall_back_to_daily():
    df = ohlc(2, n=66)
    c62 = df["Close"].iloc[62]
    good = hourly_from(df, 62, (c62, c62 + 5, c62 - 5, c62 + 1), (c62, c62 + 2, c62 - 2, c62))
    wrong_scale = hourly_from(df, 63, (10, 11, 9, 10))
    win = b.hourly_windows(df, pd.concat([good, wrong_scale]), np.array([61]), 3)
    day, high = win["Day"][0], win["High"][0]
    assert day[~np.isnan(day)].tolist() == [0, 0, 1, 2]
    assert high[:4].tolist() == [c62 + 5, c62 + 2, df["High"].iloc[63], df["High"].iloc[64]]
    assert win["complete"].tolist() == [True]


def test_signal_without_enough_future_bars_is_dropped():
    df = ohlc(1, n=80)
    win = b.windows(df, np.array([70, 79]), 7)
    assert win["complete"].tolist() == [True, False]


def test_block_t_uses_months_not_trades():
    dates = pd.to_datetime(["2026-01-05"] * 50 + ["2026-02-05"] * 50 + ["2026-03-05"] * 50)
    x = np.repeat([1.0, 2.0, 3.0], 50)
    mean, t = b.monthly_t(x, dates)
    assert mean == pytest.approx(2.0)
    assert t == pytest.approx(2 / (1 / np.sqrt(3)))

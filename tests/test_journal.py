"""Aturan simulasi jurnal. Semua data buatan; tidak menyentuh data/journal.csv."""
import pandas as pd
import pytest

import journal as j

CFG = {"fees": {"buy_pct": 0.15, "sell_pct": 0.25}}


def bars(*ohlc, start="2026-01-05"):
    idx = pd.bdate_range(start, periods=len(ohlc))
    df = pd.DataFrame(ohlc, columns=["Open", "High", "Low", "Close"], index=idx, dtype=float)
    return df.assign(Volume=1000)


def row(**kw):
    base = {"ticker": "TEST", "data_as_of": "2026-01-02", "status": "open", "order_price": "1000", "entry_high": "1020",
            "stop_loss": "900", "tp1": "1200", "lots": "1", "horizon_days": "3", "entry_valid_days": "2"}
    return {**base, **kw}


def test_touching_order_price_is_not_a_fill():
    out = j.simulate(row(), bars((1050, 1060, 1000, 1040), (1040, 1050, 1000, 1045)), CFG)
    assert out == {"status": "not_filled"}


def test_trading_through_order_price_is_a_fill_at_order_price():
    out = j.simulate(row(), bars((1050, 1060, 995, 1040)), CFG)
    assert (out["status"], out["fill_price"]) == ("filled", 1000)


def test_open_below_order_price_fills_at_open():
    out = j.simulate(row(), bars((980, 1010, 970, 1000)), CFG)
    assert (out["status"], out["fill_price"]) == ("filled", 980)


def test_touch_on_first_day_can_still_fill_on_second_day():
    out = j.simulate(row(), bars((1050, 1060, 1000, 1040), (1040, 1050, 990, 1010)), CFG)
    assert (out["status"], out["fill_date"]) == ("filled", "2026-01-06")


def test_legacy_row_without_order_price_uses_entry_high_with_same_rule():
    r = row(order_price="")
    assert j.simulate(r, bars((1050, 1060, 1020, 1040), (1040, 1050, 1020, 1045)), CFG)["status"] == "not_filled"
    assert j.simulate(r, bars((1050, 1060, 1015, 1040)), CFG)["fill_price"] == 1020


def test_gap_open_below_stop_loss_is_a_loss_not_a_gain():
    out = j.simulate(row(), bars((850, 880, 840, 870)), CFG)
    assert (out["status"], out["fill_price"], out["exit_price"]) == ("loss", 850, 850)
    assert out["pnl_idr"] < 0
    assert -1 < out["r_multiple"] < 0  # cuma rugi fee, diukur dari risiko rencana


def test_r_is_measured_against_planned_risk_even_when_filled_lower():
    # Lot dihitung dari risiko rencana (antre 1000, SL 900), jadi 1R = risiko itu, bukan jarak dari 910 ke SL.
    cfg = {"fees": {"buy_pct": 0, "sell_pct": 0}}
    out = j.simulate(row(horizon_days="1"), bars((910, 980, 905, 960)), cfg)
    assert (out["fill_price"], out["r_multiple"]) == (910, 0.5)


def evaluated(r, *ohlc):
    raw = pd.concat({"TEST.JK": bars(*ohlc)}, axis=1)
    j.evaluate_rows([r], raw, CFG, "test")
    return r


def test_reverting_to_unfilled_clears_old_results():
    r = evaluated(row(status="expired", fill_date="2026-01-05", fill_price="1000", exit_date="2026-01-07",
                      exit_price="1010", exit_reason="horizon_close", pnl_idr="600", pnl_pct="0.6",
                      r_multiple="0.05", ihsg_pct="-1.0"),
                  (1050, 1060, 1000, 1040), (1040, 1050, 1001, 1045))
    assert r["status"] == "not_filled"
    assert all(r[k] == "" for k in ["fill_date", "fill_price", "exit_date", "exit_price", "exit_reason",
                                    "pnl_idr", "pnl_pct", "r_multiple", "ihsg_pct"])


def test_ihsg_comparison_is_kept_when_trade_window_is_unchanged():
    r = evaluated(row(status="expired", fill_date="2026-01-05", exit_date="2026-01-07", ihsg_pct="-1.0"),
                  (1050, 1060, 990, 1040), (1040, 1050, 1001, 1045), (1040, 1050, 1001, 1045))
    assert (r["status"], r["ihsg_pct"]) == ("expired", "-1.0")


@pytest.mark.parametrize("recheck,expected", [(False, ["open", "filled"]), (True, ["open", "filled", "win", "not_filled"])])
def test_rows_to_evaluate(recheck, expected):
    rows = [{"status": s} for s in ["open", "filled", "win", "not_filled"]]
    assert [r["status"] for r in j.rows_to_evaluate(rows, recheck)] == expected

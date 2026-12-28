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


# ---------------------------------------------------------------- analisis dibuat saat bursa buka
SESI = "2026-01-05T09:50:14+07:00"  # Senin, bursa buka


def candle(tgl, *ohlc):
    return bars(ohlc, start=tgl)


def five_minutes(*rows):
    """Candle 5 menit seperti dari Yahoo: jam UTC. rows = (jam WIB, open, high, low, close)."""
    idx = pd.DatetimeIndex([pd.Timestamp(f"2026-01-05 {t}", tz="Asia/Jakarta") for t, *_ in rows]).tz_convert("UTC")
    return pd.DataFrame([r[1:] for r in rows], columns=["Open", "High", "Low", "Close"], index=idx, dtype=float).assign(Volume=100)


@pytest.mark.parametrize("run_at,expected", [
    ("2026-01-05T09:00:00+07:00", True), (SESI, True), ("2026-01-05T15:59:00+07:00", True),
    ("2026-01-05T08:40:00+07:00", False), ("2026-01-05T16:00:00+07:00", False), ("2026-01-05T20:53:00+07:00", False),
    ("2026-01-04T10:00:00+07:00", False),  # Minggu
    ("", False),
])
def test_made_in_session(run_at, expected):
    assert j.made_in_session({"run_at": run_at}) is expected


def test_rest_of_day_only_uses_prices_after_the_analysis():
    got = j.rest_of_day(five_minutes(("09:00", 1050, 1060, 940, 1040), ("09:50", 1040, 1045, 980, 1030),
                                     ("09:55", 1030, 1035, 1010, 1020), ("14:00", 1020, 1025, 995, 1005)), SESI)
    assert got.index[0] == pd.Timestamp("2026-01-05")
    assert got.iloc[0][["Open", "High", "Low", "Close"]].tolist() == [1030, 1035, 995, 1005]


def test_rest_of_day_is_none_when_trading_is_already_over():
    assert j.rest_of_day(five_minutes(("09:00", 1050, 1060, 940, 1040)), SESI) is None


def in_session(rest, *daily, **kw):
    r = row(data_as_of="2026-01-05", run_at=SESI, **kw)
    raw = pd.concat({"TEST.JK": bars(*daily)}, axis=1)
    j.evaluate_rows([r], raw, CFG, "test", {("TEST", SESI): rest})
    return r


def test_pick_made_in_session_can_fill_later_that_day():
    r = in_session(candle("2026-01-05", 1030, 1035, 995, 1005), (1050, 1060, 940, 1005))
    assert (r["status"], r["fill_date"], r["fill_price"]) == ("filled", "2026-01-05", 1000)


def test_price_below_the_order_before_the_analysis_is_not_a_fill():
    r = in_session(candle("2026-01-05", 1030, 1035, 1010, 1020), (1050, 1060, 940, 1020))
    assert r["status"] == "open"


def test_the_day_of_the_analysis_is_the_first_queue_day():
    rest, quiet = candle("2026-01-05", 1030, 1035, 1010, 1020), (1050, 1060, 1010, 1020)
    assert in_session(rest, quiet, quiet, (1000, 1010, 950, 960))["status"] == "not_filled"  # antre 5-6 Jan, bukan 7 Jan


def test_closing_auction_counts_even_if_missing_from_five_minute_data():
    r = in_session(candle("2026-01-05", 1030, 1035, 1005, 1010), (1050, 1060, 990, 990))
    assert (r["status"], r["fill_date"]) == ("filled", "2026-01-05")


def test_without_five_minute_data_the_pick_starts_the_next_day():
    r = in_session(None, (1050, 1060, 940, 1005), (1040, 1050, 995, 1010))
    assert (r["status"], r["fill_date"]) == ("filled", "2026-01-06")


@pytest.fixture
def yahoo(monkeypatch, tmp_path):
    """Yahoo palsu; mencatat berapa kali dipanggil dan menyimpan ke folder sementara."""
    class Fake:
        calls, data = 0, five_minutes(("09:55", 1030, 1035, 995, 1005))

        def download(self, tickers, **kw):
            self.calls += 1
            return pd.concat({t: self.data for t in tickers}, axis=1)
    fake = Fake()
    monkeypatch.setattr(j.yf, "download", fake.download)
    monkeypatch.setattr(j, "REST_OF_DAY", tmp_path / "sisa_hari.json")
    return fake


DAYS = pd.DatetimeIndex(["2026-01-05"])


def test_finished_day_is_saved_because_yahoo_drops_five_minute_data(yahoo):
    r = row(run_at=SESI)
    first = j.load_rest_of_day([r], DAYS)[("TEST", SESI)]
    again = j.load_rest_of_day([r], DAYS)[("TEST", SESI)]
    assert yahoo.calls == 1
    assert first.iloc[0]["Low"] == again.iloc[0]["Low"] == 995 and first.index.equals(again.index)


def test_unfinished_day_is_not_saved(yahoo, monkeypatch):
    monkeypatch.setattr(j, "now_wib", lambda: pd.Timestamp("2026-01-05 11:00", tz="Asia/Jakarta").to_pydatetime())
    r = row(run_at=SESI)
    j.load_rest_of_day([r], DAYS), j.load_rest_of_day([r], DAYS)
    assert yahoo.calls == 2


def test_missing_five_minute_data_is_reported(yahoo, capsys):
    yahoo.data = yahoo.data.iloc[:0]
    assert j.load_rest_of_day([row(run_at=SESI)], DAYS) == {}
    assert "TEST" in capsys.readouterr().err


@pytest.mark.parametrize("r,days", [(row(run_at="2026-01-05T08:40:00+07:00"), DAYS), (row(run_at=SESI), pd.DatetimeIndex(["2026-01-06"]))])
def test_no_download_before_the_open_or_on_a_holiday(yahoo, r, days):
    assert j.load_rest_of_day([r], days) == {} and yahoo.calls == 0


def test_run_time_of_old_rows_is_taken_from_the_run_file(monkeypatch, tmp_path):
    monkeypatch.setattr(j, "RUNS_DIR", tmp_path)
    (tmp_path / "2026-01-05_weekly.json").write_text('{"generated_at": "2026-01-05T09:50:14+07:00"}', encoding="utf-8")
    rows = [row(created="2026-01-05", mode="weekly"), row(created="2026-01-06", mode="weekly"), row(created="2026-01-05", mode="weekly", run_at="x")]
    j.fill_run_at(rows)
    assert [r.get("run_at") for r in rows] == [SESI, "", "x"]


# ---------------------------------------------------------------- jurnal dijalankan saat bursa buka
def evaluated_at(monkeypatch, jam, *ohlc, **kw):
    monkeypatch.setattr(j, "now_wib", lambda: pd.Timestamp(jam, tz="Asia/Jakarta").to_pydatetime())
    return evaluated(row(**kw), *ohlc)


@pytest.mark.parametrize("jam,expected", [("2026-01-06 10:00", "open"), ("2026-01-06 16:30", "not_filled")])
def test_order_is_not_given_up_while_the_last_queue_day_is_still_trading(monkeypatch, jam, expected):
    assert evaluated_at(monkeypatch, jam, (1050, 1060, 1010, 1040), (1040, 1050, 1005, 1045))["status"] == expected


@pytest.mark.parametrize("jam,expected", [("2026-01-06 10:00", "filled"), ("2026-01-06 16:30", "expired")])
def test_time_limit_waits_for_the_real_close(monkeypatch, jam, expected):
    assert evaluated_at(monkeypatch, jam, (1050, 1060, 990, 1040), (1040, 1050, 1005, 1045), horizon_days="2")["status"] == expected

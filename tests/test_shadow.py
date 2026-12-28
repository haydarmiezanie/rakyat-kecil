"""Jurnal bayangan: semua kandidat per run, bukan hanya yang dipilih."""
import pytest

import shadow as sh

PLAN = {"entry_low": 990, "entry_high": 1010, "entry_ref": 1000, "order_price": 1000, "stop_loss": 900, "tp1": 1200,
        "tp2": 1300, "lots": 0, "horizon_days": 5, "entry_valid_days": 2}


def run(*tickers):
    return {"mode": "weekly", "data_as_of": "2026-12-22",
            "candidates": [{"ticker": t, "quant_score": 70.04, "plan": PLAN} for t in tickers]}


def rows(picks, journal=(), tickers=("ACES", "BBCA", "TLKM")):
    return {r["ticker"]: r for r in sh.rows_for_run(run(*tickers), picks, "2026-12-23", list(journal), "v4")}


def test_every_candidate_is_recorded_with_decision_sentiment_and_reason():
    got = rows({"picks": [{"ticker": "ACES", "sentiment": 1}],
                "considered": [{"ticker": "BBCA", "sentiment": 1, "reason": "sektor sama"},
                               {"ticker": "TLKM", "sentiment": -1, "reason": "investigasi"}]})
    assert {t: (r["decision"], r["sentiment"]) for t, r in got.items()} == {
        "ACES": ("dipilih", 1), "BBCA": ("dibuang", 1), "TLKM": ("dibuang", -1)}
    assert got["TLKM"]["reason"] == "investigasi"


def test_candidate_without_recorded_sentiment_stays_blank_not_zero():
    assert rows({"picks": []})["BBCA"]["sentiment"] == ""


def test_shadow_position_is_one_lot_so_it_can_be_simulated():
    assert rows({"picks": []})["ACES"]["lots"] == 1


@pytest.mark.parametrize("prev,expected", [
    ({"status": "filled", "exit_date": ""}, "berjalan"),
    ({"status": "win", "exit_date": "2026-12-23"}, "berjalan"),
    ({"status": "win", "exit_date": "2026-12-22"}, "dibuang"),
    ({"status": "not_filled", "exit_date": ""}, "berjalan"),                             # antrean 22-23 Des
    ({"status": "not_filled", "exit_date": "", "created": "2026-12-21", "data_as_of": "2026-12-18"}, "dibuang"),
    ({"status": "filled", "exit_date": "", "mode": "monthly"}, "dibuang"),
    ({"status": "not_filled", "exit_date": "", "data_as_of": "2026-12-22", "run_at": "2026-12-22T10:10:00+07:00"}, "berjalan"),  # antrean 22-23 Des
    ({"status": "not_filled", "exit_date": "", "created": "2026-12-21", "data_as_of": "2026-12-21", "run_at": "2026-12-21T10:10:00+07:00"},
     "dibuang"),                                                                         # antrean 21-22 Des, sudah lewat
])
def test_stock_already_queued_or_held_is_not_counted_as_rejected(prev, expected):
    old = {"created": "2026-12-22", "data_as_of": "2026-12-21", "mode": "weekly", "ticker": "BBCA",
           "entry_valid_days": "2", **prev}
    assert rows({"picks": []}, [old])["BBCA"]["decision"] == expected


def test_position_closed_before_an_evening_run_is_not_running():
    old = {"created": "2026-12-22", "data_as_of": "2026-12-21", "mode": "weekly", "ticker": "BBCA",
           "entry_valid_days": "2", "status": "loss", "exit_date": "2026-12-23"}
    evening = {**run("BBCA"), "data_as_of": "2026-12-23"}
    assert sh.rows_for_run(evening, {"picks": []}, "2026-12-23", [old], "v4")[0]["decision"] == "dibuang"


def done(created, decision, r, sentiment="", status="win"):
    return {"created": created, "mode": "weekly", "decision": decision, "sentiment": sentiment, "status": status,
            "r_multiple": r, "pnl_idr": r}


def test_comparison_is_made_within_each_run():
    # Run A pasar bagus, run B pasar jelek. Yang dipilih selalu 0,5R lebih baik daripada yang dibuang di run yang sama.
    data = [done("A", "dipilih", 1.5), done("A", "dibuang", 1.0), done("A", "dibuang", 1.0),
            done("B", "dipilih", -0.5), done("B", "dibuang", -1.0), done("C", "dibuang", 9.0)]
    out = sh.compare(data)["dipilih_vs_dibuang"]
    assert (out["n_run"], out["selisih_r"]) == (2, 0.5)


def test_unfilled_and_running_signals_are_left_out_of_the_average():
    data = [done("A", "dipilih", 1.0), done("A", "dibuang", 0.0), done("A", "dibuang", "", status="not_filled"),
            done("A", "berjalan", -9.0)]
    out = sh.compare(data)
    assert out["dipilih_vs_dibuang"]["selisih_r"] == 1.0
    assert out["per_keputusan"]["dibuang"]["n"] == 1


def test_positive_news_is_compared_with_the_other_reviewed_candidates_only():
    data = [done("A", "dibuang", 1.0, 1), done("A", "dibuang", 0.0, 0), done("A", "dibuang", -1.0, -1),
            done("A", "dibuang", 50.0, "")]
    out = sh.compare(data)["berita_positif_vs_lainnya"]
    assert (out["n_run"], out["selisih_r"]) == (1, 1.5)


def test_no_finished_signals_gives_empty_comparison():
    assert sh.compare([])["dipilih_vs_dibuang"] == {"n_run": 0, "selisih_r": None}


def test_missing_sentiments_are_reported():
    picks = {"picks": [{"ticker": "ACES", "sentiment": 1}], "considered": [{"ticker": "BBCA", "sentiment": 0}]}
    assert sh.missing_sentiment(rows(picks).values()) == ["TLKM"]

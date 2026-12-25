"""Pemeriksaan otomatis hasil /weekly di babak akhir. Data buatan, tidak memanggil model."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmark"))
import babak_akhir as ba  # noqa: E402

RUN = {"candidates": [{"ticker": t} for t in ("AAAA", "BBBB", "CCCC")]}
BAIK = {"picks": [{"ticker": "AAAA", "sentiment": 1, "news_quote": "x", "news_url": "https://a.id/1", "news_date": "2026-12-20", "plan": None}],
        "considered": [{"ticker": "BBBB", "sentiment": 0, "reason": "r"}, {"ticker": "CCCC", "sentiment": -1, "reason": "r"}]}


def test_complete_output_has_no_problems():
    assert ba.periksa(RUN, BAIK, tercatat=1, hari_ini="2026-12-25") == []


def test_no_trade_is_a_valid_result():
    kosong = {"picks": [], "considered": [{"ticker": t, "sentiment": 0, "reason": "r"} for t in ("AAAA", "BBBB", "CCCC")]}
    assert ba.periksa(RUN, kosong, tercatat=0, hari_ini="2026-12-25") == []


def test_missing_pieces_are_listed():
    jelek = {"picks": [{**BAIK["picks"][0], "news_url": "", "news_date": "2026-10-01"}], "considered": BAIK["considered"][:1]}
    masalah = ba.periksa(RUN, jelek, tercatat=0, hari_ini="2026-12-25")
    assert len(masalah) == 4
    assert any("CCCC" in m for m in masalah) and any("sumber" in m for m in masalah)
    assert any("hari" in m for m in masalah) and any("jurnal" in m for m in masalah)


def test_missing_picks_file_is_a_problem():
    assert ba.periksa(RUN, None, tercatat=0, hari_ini="2026-12-25") == ["file picks tidak dibuat"]


def test_neutral_pick_without_news_is_allowed_but_scored_pick_needs_a_source():
    netral = {**BAIK, "picks": [{"ticker": "AAAA", "sentiment": 0, "news_quote": "", "news_url": "", "news_date": None}]}
    assert ba.periksa(RUN, netral, tercatat=1, hari_ini="2026-12-25") == []
    berskor = {**BAIK, "picks": [{**netral["picks"][0], "sentiment": 1}]}
    assert len(ba.periksa(RUN, berskor, tercatat=1, hari_ini="2026-12-25")) == 1


def test_picks_that_the_workflow_forbids_are_listed():
    run = {"candidates": [{"ticker": "AAAA", "plan": {"rr_ok": False}}, {"ticker": "BBBB", "plan": {"rr_ok": True}}, {"ticker": "CCCC", "plan": {"rr_ok": True}}]}
    p = lambda t, s: {**BAIK["picks"][0], "ticker": t, "sentiment": s}  # noqa: E731
    masalah = ba.periksa(run, {"picks": [p("AAAA", 1), p("BBBB", -1), p("XXXX", 1)], "considered": [{"ticker": "CCCC", "sentiment": 0}]}, tercatat=3, hari_ini="2026-12-25")
    assert len(masalah) == 3
    assert any("R/R" in m for m in masalah) and any("negatif" in m for m in masalah) and any("XXXX" in m for m in masalah)


def test_command_can_be_chosen_and_defaults_to_weekly():
    assert ba.baca_kombo("claude-sonnet-5-6:low") == ("claude-sonnet-5-6", "low", "weekly")
    assert ba.baca_kombo("claude-sonnet-5-6:low:evaluate") == ("claude-sonnet-5-6", "low", "evaluate")


def test_daily_news_goes_stale_after_7_days():
    pick = {**BAIK, "picks": [{**BAIK["picks"][0], "news_date": "2026-12-10"}]}
    assert ba.periksa(RUN, pick, tercatat=1, hari_ini="2026-12-25") == []
    assert len(ba.periksa(RUN, pick, tercatat=1, hari_ini="2026-12-25", maks_umur=7)) == 1

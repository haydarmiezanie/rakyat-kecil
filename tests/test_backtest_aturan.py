"""Uji aturan buang: pembandingan kelompok dan vonisnya. Data buatan, tanpa unduh."""
import numpy as np
import pandas as pd
import pytest

import backtest_aturan as ba

TGL = pd.DatetimeIndex(np.repeat(pd.date_range("2024-01-05", periods=30, freq="MS"), 10))
LOLOS = np.tile([True] * 5 + [False] * 5, 30)
ACAK = np.random.default_rng(1).normal(0, 0.1, 300)


def test_better_group_is_measured_against_the_same_month():
    pasar = np.repeat(np.linspace(-1, 1, 30), 10)  # naik-turun pasar sama untuk kedua kelompok
    h = ba.bandingkan(pasar + 0.2 * LOLOS + ACAK, LOLOS, TGL)
    assert h["selisih"] == pytest.approx(0.2, abs=0.05) and h["t"] > 5 and h["n_bulan"] == 30


def test_market_rule_compares_different_months():
    naik = np.repeat(np.arange(30) % 2 == 0, 10)
    h = ba.bandingkan(0.3 * naik + ACAK, naik, TGL)
    assert h["selisih"] == pytest.approx(0.3, abs=0.05) and h["t"] > 5


def test_unfilled_signals_are_ignored():
    r = np.where(LOLOS, 0.1, 0.0) + ACAK
    r[0] = np.nan
    assert np.isfinite(ba.bandingkan(r, LOLOS, TGL)["t"])


@pytest.mark.parametrize("a,b,t,hasil", [(0.1, 0.1, 3.0, "LOLOS"), (0.1, 0.1, 1.5, "BELUM MEYAKINKAN"), (0.1, -0.1, 3.0, "GAGAL"), (-0.1, -0.1, -3.0, "GAGAL")])
def test_verdict_needs_both_periods_and_a_strong_t(a, b, t, hasil):
    assert ba.vonis(a, b, t, n_aturan=1) == hasil


def test_more_ideas_need_stronger_evidence():
    assert ba.batas_t(1) == pytest.approx(1.96, abs=0.01) and ba.batas_t(3) == pytest.approx(2.39, abs=0.01)
    assert ba.vonis(0.1, 0.1, 2.1, n_aturan=1) == "LOLOS" and ba.vonis(0.1, 0.1, 2.1, n_aturan=3) == "BELUM MEYAKINKAN"

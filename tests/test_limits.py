import pandas as pd
import pytest

import limits as lim

LIMITS = {"system_check_min_trades": 30, "system_check_min_avg_r": 0}
DAILY_PAPER = {**LIMITS, "paper_until_proven": ["daily"]}


def closed(mode, n, r):
    return pd.DataFrame([{"mode": mode, "status": "win" if r > 0 else "loss", "r_multiple": r,
                          "exit_date": f"2027-01-{i % 28 + 1:02d}", "created": "2027-01-01"} for i in range(n)],
                        columns=["mode", "status", "r_multiple", "exit_date", "created"])


def test_listed_mode_is_blocked_before_enough_trades_even_when_winning():
    ok, text = lim.system_check(closed("daily", 29, 0.5), DAILY_PAPER)["daily"]
    assert not ok
    assert "29/30" in text and "PAPER SAJA" in text


def test_other_modes_are_not_blocked_by_the_daily_rule():
    res = lim.system_check(closed("daily", 2, -0.7), DAILY_PAPER)
    assert res["weekly"][0] and res["monthly"][0]


@pytest.mark.parametrize("r,allowed", [(0.1, True), (0.0, False), (-0.1, False)])
def test_listed_mode_is_released_only_with_positive_average_r(r, allowed):
    assert bool(lim.system_check(closed("daily", 30, r), DAILY_PAPER)["daily"][0]) == allowed


def test_limits_file_without_the_setting_keeps_old_behaviour():
    assert lim.system_check(closed("daily", 2, -0.7), LIMITS)["daily"][0]


def test_unknown_mode_name_is_rejected_instead_of_silently_ignored():
    with pytest.raises(SystemExit):
        lim.system_check(closed("daily", 0, 0), {**LIMITS, "paper_until_proven": ["dayly"]})


def test_decision_is_paper_only_when_every_mode_is_blocked():
    out = lim.decision("riil", ["daily", "weekly", "monthly"], 3)
    assert out.startswith("KEPUTUSAN: PAPER SAJA") and "SL/TP" in out


def test_decision_names_only_the_blocked_modes():
    assert lim.decision("riil", ["daily"], 3) == "KEPUTUSAN: uang riil boleh, KECUALI mode daily (paper saja)."
    assert lim.decision("riil", [], 3).startswith("KEPUTUSAN: uang riil boleh (")
    assert lim.decision("paper", [], 3).startswith("KEPUTUSAN: PAPER SAJA")

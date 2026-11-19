"""Storyline odds (v2.odds): what counts as a stage, an advance, and how a daily hazard becomes P(by a horizon)."""

from datetime import UTC, datetime

from trade_risk_api.v2 import odds


def r(i, stage, day, hour=12, **kw):
    return {"id": i, "category": "policy", "stage": stage, "source": f"s{i}", "implementers": ["US"],
            "instrument": "import_barrier", "crawl_time": f"2024-09-{day:02d}T{hour:02d}:00:00+00:00", **kw}


def t(day, hour=23):
    return datetime(2024, 9, day, hour, 59, tzinfo=UTC)


def test_a_stage_counts_when_two_reports_carry_it():
    assert odds.confirmed([r(1, "proposal", 1)]) == 1
    assert odds.confirmed([r(1, "proposal", 1), r(2, "passed", 2)]) == 1          # one report alone does not lift it
    assert odds.confirmed([r(1, "proposal", 1), r(2, "passed", 2), r(3, "passed", 2)]) == 2


def test_an_advance_needs_a_second_report_after_the_snapshot():
    reps = [r(1, "proposal", 1), r(2, "proposal", 1), r(3, "passed", 2), r(4, "passed", 4)]
    assert not odds.advanced(reps, t(1), t(3), 1)
    assert odds.advanced(reps, t(3), t(4), 1)
    s = odds.state(reps, t(2))
    assert s.stage == 1 and s.x["higher_claimed"] == 1.0 and s.x["stage_1"] == 1.0


def test_a_stated_date_is_read_against_the_snapshot():
    s = odds.state([r(1, "passed", 1, effective_date="2024-09-10"), r(2, "passed", 1)], t(1))
    assert s.x["date_within_14d"] == 1.0 and s.x["date_passed"] == 0.0


def test_the_hazard_compounds_over_the_horizon_and_reports_the_move():
    m = odds.Model(coef={"higher_claimed": 2.0}, intercept=-3.0, base={"1": 0.02}, meta={})
    reps = [r(1, "proposal", 1), r(2, "proposal", 1), r(3, "passed", 2)]
    o = m.odds(reps, t(2), 14)
    h = 1 / (1 + 2.718281828 ** 1.0)
    assert abs(o["p"] - (1 - (1 - h) ** 14)) < 1e-3 and o["next"] == "passed" and o["stage"] == "proposal"
    assert o["p_day_ago"] < o["p"] and o["drivers"] == ["higher_claimed"]
    assert m.odds([r(1, "in_force", 1), r(2, "in_force", 1)], t(2), 14) is None   # nothing left to climb

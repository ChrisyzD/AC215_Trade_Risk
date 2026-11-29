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


def test_the_answer_is_a_band_against_the_usual_with_its_record_and_the_facts_behind_it():
    m = odds.Model(coef={"higher_claimed": 2.0, "log_last24h": 1.0}, intercept=-3.0, base={"1": 0.02}, meta={},
                   typical={"1": {"higher_claimed": 0.1, "log_last24h": 0.0}},
                   track={"much_more": {"n": 21, "moved": 3}, "all": {"n": 1797, "moved": 16}})
    reps = [r(1, "proposal", 1), r(2, "proposal", 1), r(3, "passed", 2, title="Senate passes the bill")]
    o = m.odds(reps, t(2), 56)                        # a caller's own horizon does not change the one that was checked
    h = 1 / (1 + 2.718281828 ** (3.0 - 2.0 - 0.6931471806))      # one report in the last 24 hours: log1p(1)
    assert o["days"] == 7 and abs(o["p"] - (1 - (1 - h) ** 7)) < 1e-3
    assert o["next"] == "passed" and o["stage"] == "proposal"
    assert abs(o["base"] - (1 - 0.98 ** 7)) < 1e-3 and o["ratio"] == round(o["p"] / o["base"], 1)
    assert o["band"] == "much_more" and o["p_day_ago"] < o["p"] and o["band_day_ago"] is not None   # it rose today
    assert o["track"] == {"n": 21, "moved": 3} and o["usual"] == {"n": 1797, "moved": 16}
    # why: the report that already says it passed, then today's coverage; each multiplies the daily odds
    assert [f["factor"] for f in o["factors"]] == ["claimed", "coverage"] and all(f["up"] for f in o["factors"])
    assert abs(o["factors"][0]["multiple"] - 2.718281828 ** 1.8) < 0.01
    assert o["facts"]["claims_next"] == 1 and o["facts"]["claim"] == "Senate passes the bill"
    assert o["facts"]["reports"] == 3 and o["facts"]["last24h"] == 1 and o["facts"]["prev24h"] == 2
    assert m.odds([r(1, "in_force", 1), r(2, "in_force", 1)], t(2)) is None   # nothing left to climb


def test_the_bands_are_cut_on_the_ratio_to_the_usual():
    assert [odds.band(x) for x in (0.2, 0.67, 1.0, 1.49, 1.5, 2.9, 3.0, 40)] == [
        "less", "usual", "usual", "usual", "more", "more", "much_more", "much_more"]


def test_a_signal_that_lowers_it_is_named_too_and_a_small_one_is_not():
    m = odds.Model(coef={"log_days_at_stage": -1.0, "log_reports": 0.1}, intercept=-4.0, base={"1": 0.02}, meta={},
                   typical={"1": {"log_days_at_stage": 0.0, "log_reports": 1.0}})
    o = m.odds([r(1, "proposal", 1), r(2, "proposal", 1)], t(9))
    assert [(f["factor"], f["up"]) for f in o["factors"]] == [("age", False)] and o["band"] == "less"
    assert o["facts"]["days_at_stage"] == 8.5 and o["track"] is None


def test_the_shipped_model_carries_what_the_display_needs():
    """seed/odds.json: every band has a record from storylines the model did not see, the bands' records rise with
    the band, and the typical signals are there for every stage."""
    m = odds.Model.load()
    tr = m.track
    rate = [tr[b]["moved"] / tr[b]["n"] for b in ("less", "usual", "more", "much_more")]
    assert all(tr[b]["n"] >= 30 for b in ("less", "usual", "more", "much_more")) and rate == sorted(rate)
    assert rate[3] >= 5 * tr["all"]["moved"] / tr["all"]["n"]          # "much more" is far above the usual
    assert set(m.typical) == {"0", "1", "2"} and all(m.typical[k] for k in m.typical)

"""Where a storyline's reports say it stands (v2.odds): what counts as a stage, and how a report's time and dates are
read. The one-week odds model that once lived there was removed in step 7 of docs/official-verification/PLAN.md."""

from datetime import UTC, date, datetime

from trade_risk_api.v2 import odds


def r(i, stage, day, hour=12, **kw):
    return {"id": i, "category": "policy", "stage": stage, "source": f"s{i}", "implementers": ["US"],
            "instrument": "import_barrier", "crawl_time": f"2024-09-{day:02d}T{hour:02d}:00:00+00:00", **kw}


def test_a_stage_counts_when_two_reports_carry_it():
    assert odds.confirmed([r(1, "proposal", 1)]) == 1
    assert odds.confirmed([r(1, "proposal", 1), r(2, "passed", 2)]) == 1          # one report alone does not lift it
    assert odds.confirmed([r(1, "proposal", 1), r(2, "passed", 2), r(3, "passed", 2)]) == 2
    assert odds.confirmed([r(1, "threatened", 1), r(2, "rumor", 2)]) == 0           # a threat is a rumour
    assert odds.confirmed([r(1, "suspended_or_lifted", 1)]) is None                 # not a rung of the ladder
    assert odds.confirmed([]) is None


def test_a_report_is_read_at_its_crawl_time_and_a_stated_date_by_its_day():
    assert odds._t(r(1, "proposal", 3, hour=5)) == datetime(2024, 9, 3, 5, tzinfo=UTC)
    assert odds._t({"crawl_time": "2024-09-03T05:00:00Z"}) == datetime(2024, 9, 3, 5, tzinfo=UTC)
    assert odds._date("2024-09-10T00:00:00") == date(2024, 9, 10)
    assert odds._date(None) is None and odds._date("next week") is None


def test_the_odds_model_and_its_file_are_gone():
    assert not hasattr(odds, "Model") and not hasattr(odds, "state")
    from trade_risk_api import config
    assert not (config.SERVICE_DIR / "seed" / "odds.json").exists()

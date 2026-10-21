from factories import d, event, settled, version

from trade_risk_api import reportcard
from trade_risk_api.store import Store


def card_store():
    return Store([
        # eligible 0.6 (hit: in force 04-01 <= horizon 04-27), eligible 0.2 rumor (miss: 04-01 > horizon 03-29)
        settled("a", [version(1, "2026-02-01", "rumor", 0.2), version(2, "2026-03-02", "proposal", 0.6),
                      version(3, "2026-03-20", "passed", 0.9)], "in_force", "2026-04-01"),
        # eligible 0.4, outcome withdrawn
        settled("b", [version(1, "2026-02-01", "proposal", 0.4)], "withdrawn", None, implementer="EU",
                instrument_group="trade_defence"),
        # excluded: issued already in force
        settled("c", [version(1, "2026-02-01", "in_force", 0.97)], "in_force", "2026-01-15"),
        # open real event: pending
        event("open", [version(1, "2026-10-14", "proposal", 0.3)]),
    ], seed="card")


def test_eligibility_hit_rate_and_lead_time():
    rc = reportcard.build_report_card(card_store(), d("2026-10-19"))
    t = rc.totals
    assert (t.issued, t.eligible, t.materialized) == (5, 3, 1)
    assert t.hit_rate == round(1 / 3, 4)
    assert t.median_lead_time_days == 30.0  # 2026-04-01 - 2026-03-02
    assert t.brier == round(((0.2 - 0) ** 2 + (0.6 - 1) ** 2 + (0.4 - 0) ** 2) / 3, 4)
    assert t.baseline_brier == round(((0.10 - 0) ** 2 + (0.35 - 1) ** 2 + (0.35 - 0) ** 2) / 3, 4)
    assert rc.demo_data is True


def test_groups_bins_and_pending():
    rc = reportcard.build_report_card(card_store(), d("2026-10-19"))
    assert [c.key for c in rc.by_market] == ["US", "EU"]
    assert sum(b.n for b in rc.calibration.model) == rc.totals.eligible
    assert sum(b.n for b in rc.calibration.baseline) == rc.totals.eligible
    assert rc.pending.events == 1 and rc.pending.eligible == 1
    assert rc.pending.earliest_settlement == d("2026-12-09")


def test_filters_and_point_in_time():
    rc = reportcard.build_report_card(card_store(), d("2026-10-19"), market="EU")
    assert rc.totals.eligible == 1 and rc.totals.materialized == 0
    early = reportcard.build_report_card(card_store(), d("2026-03-01"))
    assert early.settled_events == 0  # no settlement visible yet


def test_bins_include_the_top_edge():
    bins = reportcard.bins([(1.0, True), (0.0, False), (0.2, False)])
    assert [b.n for b in bins] == [1, 1, 0, 0, 1]


def test_seed_report_card(seed_store):
    rc = reportcard.build_report_card(seed_store, seed_store.default_as_of())
    assert rc.settled_events == 9
    assert all(b.n > 0 for b in rc.calibration.model)
    assert rc.calibration.model_brier < rc.calibration.baseline_brier

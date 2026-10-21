from datetime import date

from factories import d, event, profile, version

from trade_risk_api import alerts, brief
from trade_risk_api.store import Store


def test_brief_window_is_previous_monday_to_sunday():
    for as_of in ("2026-10-19", "2026-10-21", "2026-10-25"):
        assert brief.brief_window(d(as_of)) == (d("2026-10-19"), d("2026-10-12"), d("2026-10-18"))
    assert brief.brief_window(d("2026-10-18"))[0] == d("2026-10-12")


def test_brief_sections(small_store):
    b = brief.build_brief(small_store, profile(), d("2026-10-19"))
    new = {i.event.event_id: i for i in b.new_or_changed}
    watching = [i.event.event_id for i in b.still_watching]
    assert set(new) == {"ev-new", "ev-changed"}
    assert new["ev-new"].change.kind == "new"
    assert new["ev-changed"].change.kind == "stage_advanced"
    assert watching == ["ev-watch"]  # 0.80 -> 0.85 is below the 0.10 threshold
    assert b.counts.model_dump() == {"matched": 3, "new": 1, "changed": 1, "watching": 1}
    # not matched (GB, cars), not yet published (future), expired, settled: all absent
    ids = set(new) | set(watching)
    assert not ids & {"ev-gb", "ev-cars", "ev-future", "ev-expired", "ev-settled"}


def test_brief_is_point_in_time(small_store):
    b = brief.build_brief(small_store, profile(), d("2026-10-18"))  # brief of Monday 10-12
    assert b.brief_date == d("2026-10-12")
    ids = {i.event.event_id for i in b.new_or_changed + b.still_watching}
    assert "ev-new" not in ids  # first published 10-14
    for item in b.new_or_changed + b.still_watching:
        assert item.event.last_updated < b.brief_date


def test_probability_threshold_is_inclusive():
    v1 = version(1, "2026-10-01", "proposal", 0.30)
    assert brief.diff(v1, version(2, "2026-10-15", "proposal", 0.39)).kind == "unchanged"
    assert brief.diff(v1, version(2, "2026-10-15", "proposal", 0.40)).kind == "probability_changed"


def test_brief_item_carries_action_and_channel(small_store):
    b = brief.build_brief(small_store, profile(), d("2026-10-19"))
    item = next(i for i in b.new_or_changed if i.event.event_id == "ev-new")
    assert item.impact_channel == "landed_cost"
    assert item.action.code == "file_comment_or_exemption"
    assert [x.gkg_record_id for x in item.evidence] == ["n1"]


def test_unmatched_profile_gets_empty_brief(small_store):
    b = brief.build_brief(small_store, profile(home_market="JP"), d("2026-10-19"))
    assert b.counts.matched == 0 and b.new_or_changed == [] and b.still_watching == []


def _triggers(*versions):
    out, prev = [], None
    for v in versions:
        out.append(alerts.triggers(prev, v))
        prev = v
    return out


def test_each_trigger_fires():
    assert _triggers(version(1, "2026-10-01", "passed", 0.8)) == [["new_late_stage"]]
    assert _triggers(version(1, "2026-10-01", "rumor", 0.1), version(2, "2026-10-05", "proposal", 0.2))[1] == ["stage_advanced"]
    assert _triggers(version(1, "2026-10-01", "passed", 0.8), version(2, "2026-10-05", "proposal", 0.3))[1] == ["stage_reverted"]
    assert _triggers(version(1, "2026-10-01", "proposal", 0.3), version(2, "2026-10-05", "proposal", 0.6))[1] == ["probability_crossed"]
    near = _triggers(version(1, "2026-10-01", "passed", 0.8, eff="2026-11-30"),
                     version(2, "2026-10-20", "passed", 0.8, eff="2026-11-01"))
    assert near[1] == ["effective_date_near"]


def test_non_triggers():
    base = version(1, "2026-10-01", "proposal", 0.30, severity="low")
    assert alerts.triggers(base, version(2, "2026-10-05", "proposal", 0.30, severity="high")) == []  # severity only
    assert alerts.triggers(base, version(2, "2026-10-05", "proposal", 0.45)) == []  # below 0.5
    assert alerts.triggers(version(1, "2026-10-01", "proposal", 0.7),
                           version(2, "2026-10-05", "proposal", 0.3)) == []  # downward crossing
    assert alerts.triggers(None, version(1, "2026-10-01", "proposal", 0.3)) == []  # early first sighting
    # still near: already alerted for the previous version
    assert alerts.triggers(version(1, "2026-10-20", "passed", 0.8, eff="2026-11-01"),
                           version(2, "2026-10-25", "passed", 0.8, eff="2026-11-01")) == []


def test_alerts_are_deterministic_and_filtered(small_store):
    p = profile()
    a1 = alerts.build_alerts(small_store, p, d("2026-10-19"))
    a2 = alerts.build_alerts(small_store, p, d("2026-10-19"))
    assert [a.alert_id for a in a1.items] == [a.alert_id for a in a2.items]
    by_event = {(a.event_id, a.trigger) for a in a1.items}
    assert ("ev-changed", "stage_advanced") in by_event
    assert ("ev-watch", "new_late_stage") in by_event
    assert not any(a.event_id in ("ev-gb", "ev-cars", "ev-future") for a in a1.items)
    dates = [a.issued_at for a in a1.items]
    assert dates == sorted(dates, reverse=True)
    since = alerts.build_alerts(small_store, p, d("2026-10-19"), since=d("2026-10-10"))
    assert all(a.issued_at >= d("2026-10-10") for a in since.items)
    early = alerts.build_alerts(small_store, p, d("2026-10-10"))
    assert ("ev-changed", "stage_advanced") not in {(a.event_id, a.trigger) for a in early.items}


def test_demo_week_on_real_seed(seed_store):
    au = profile(home_market="AU", counterpart_countries=["CN"],
                 hs_codes=[{"code": "7610", "label": "", "sector": "metals"}], sectors=["metals"])
    b = brief.build_brief(seed_store, au, seed_store.default_as_of())
    assert b.counts.changed == 1
    a = alerts.build_alerts(seed_store, au, seed_store.default_as_of())
    assert {x.trigger for x in a.items} >= {"stage_advanced", "effective_date_near", "new_late_stage"}
    assert b.meta.demo_data

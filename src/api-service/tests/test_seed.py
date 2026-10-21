"""The committed seed: valid, point-in-time correct, and honest about what is synthetic."""

from datetime import timedelta

from trade_risk_api.models import start_of_day


def test_seed_loads(seed_store):
    evs = seed_store.all()
    assert len(evs) == 30
    assert len({e.event_id for e in evs}) == len(evs)
    assert sum(e.provenance.kind == "baseline" for e in evs) == 21
    assert sum(e.synthetic for e in evs) == 9


def test_versions_are_ordered_and_horizons_are_8_weeks(seed_store):
    for e in seed_store.all():
        assert [v.version_no for v in e.versions] == list(range(1, len(e.versions) + 1))
        dates = [v.as_of for v in e.versions]
        assert dates == sorted(dates) and len(set(dates)) == len(dates), e.event_id
        for v in e.versions:
            assert v.horizon_end == v.as_of + timedelta(days=56)


def test_versions_cite_only_sources_available_before_them(seed_store):
    for e in seed_store.all():
        by_id = {x.gkg_record_id: x for x in e.evidence}
        for v in e.versions:
            for rid in v.evidence_ids:
                assert by_id[rid].available_at < start_of_day(v.as_of) or e.synthetic, (e.event_id, rid)


def test_real_and_synthetic_parts_are_flagged(seed_store):
    for e in seed_store.all():
        if e.synthetic:
            assert e.settlement is not None and e.settlement.source == "synthetic"
            assert e.title.startswith("[DEMO]")
            assert all(x.synthetic for x in e.evidence)
            continue
        real = [v for v in e.versions if not v.synthetic]
        assert len(real) == 1 and real[0] is e.versions[-1], "only the latest version is real"
        assert real[0].source_alert_ids and real[0].evidence_ids
        assert all(not v.source_alert_ids for v in e.versions if v.synthetic)
        assert e.settlement is None
        assert e.gta.status == "unlinked"


def test_known_merges(seed_store):
    by_title = {e.title: e for e in seed_store.all()}
    au = next(e for t, e in by_title.items() if t.startswith("Australia: trade defence duties on aluminium"))
    assert len(au.provenance.source_alert_ids) == 3
    gb_steel = [e for t, e in by_title.items() if t.startswith("United Kingdom: trade defence duties on steel")]
    eu_steel = [e for t, e in by_title.items() if t.startswith("European Union: trade defence duties on steel")]
    assert len(gb_steel) == 1 and len(eu_steel) == 1


def test_default_as_of_is_the_monday_after_the_data(seed_store):
    assert seed_store.data_through().isoformat() == "2026-10-18"
    assert seed_store.default_as_of().isoformat() == "2026-10-19"

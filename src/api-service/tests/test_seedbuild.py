import json
from datetime import date

from trade_risk_api import seedbuild
from trade_risk_api.models import EventVersion


def alert(aid, impl, ig, product, markets, stage="in_force", prob=0.9, n_cites=1):
    return {
        "alert_id": aid, "as_of": "2026-10-18", "horizon_end": "2026-12-13", "run_index": 1, "query_id": "q",
        "implementer": impl, "affected_markets": markets, "instrument_group": ig, "direction": "restrictive",
        "stage": stage, "product_text": product, "hs_codes": [], "product_scope": "specific", "severity": "low",
        "measure_summary": f"{impl} {product}", "expected_effective_date": None, "prob_in_force_within_8w": prob,
        "probability_rationale": "r", "already_in_force_at_issue": stage == "in_force",
        "citations": [{"gkg_record_id": f"{aid}-{i}", "url": f"https://x.test/{aid}/{i}", "source": "x.test",
                       "available_at": "2026-10-10T00:00:00Z", "text_source": "full_text"} for i in range(n_cites)],
        "model": "m", "model_version": "m", "prompt_version": "v1", "embed_model": "e",
        "generated_at": "2026-10-18T12:00:00Z",
    }


ALERTS = [
    alert("a1", "AU", "trade_defence", "certain aluminium window and door imports", ["CN"], n_cites=4),
    alert("a2", "AU", "trade_defence", "aluminium windows and doors", ["CN"], stage="proposal", prob=0.2),
    alert("a3", "AU", "trade_defence", "aluminium window and door imports", ["CN"], prob=0.95),
    alert("b1", "EU", "trade_defence", "steel exports", ["other"]),
    alert("b2", "GB", "trade_defence", "steel exports", ["other"]),
    alert("b3", "GB", "trade_defence", "steel products", ["other"]),
]


def test_grouping():
    groups = seedbuild.group_alerts(ALERTS)
    ids = sorted(sorted(a["alert_id"] for a in g) for g in groups)
    assert ids == [["a1", "a2", "a3"], ["b1"], ["b2", "b3"]]


def test_group_representative_is_most_advanced_and_best_cited():
    group = seedbuild.group_alerts(ALERTS)[0]
    e = seedbuild.event_from_group(group, {}, "alerts/2026-10-18/run1.json", seedbuild.DEFAULT_BUILT_AT)
    real = e.versions[-1]
    assert real.stage == "in_force" and real.prob_in_force_within_8w == 0.9 and not real.synthetic
    assert real.source_alert_ids == ["a1", "a2", "a3"]
    assert len(e.evidence) == 6 and e.hs_codes == ["7610"] and e.provenance.hs_source == "keywords"


def _real(stage, prob=0.5, eff=None):
    return EventVersion(version_no=1, as_of=date(2026, 10, 18), horizon_end=date(2026, 12, 13), stage=stage,
                        severity="low", prob_in_force_within_8w=prob, probability_rationale="r",
                        expected_effective_date=eff, already_in_force_at_issue=stage == "in_force",
                        measure_summary="s")


def test_history_recipes():
    steps = seedbuild.history_steps(_real("in_force", eff=date(2026, 10, 15)), odd=False)
    assert [(s.as_of.isoformat(), s.stage) for s in steps] == [("2026-09-24", "passed"), ("2026-10-15", "in_force")]
    assert seedbuild.history_steps(_real("in_force"), odd=True) == []
    assert [s.stage for s in seedbuild.history_steps(_real("passed"), odd=True)] == ["proposal", "passed"]
    assert [s.stage for s in seedbuild.history_steps(_real("proposal"), odd=True)] == ["rumor"]
    assert seedbuild.history_steps(_real("rumor"), odd=True) == []
    for st in ("in_force", "passed", "proposal"):
        for odd in (True, False):
            for s in seedbuild.history_steps(_real(st, eff=date(2026, 10, 1)), odd):
                assert s.as_of < date(2026, 10, 18)


def test_titles():
    assert seedbuild.make_title("AU", "trade_defence", "certain aluminium windows", ["CN"]) == \
        "Australia: trade defence duties on aluminium windows from China"
    assert seedbuild.make_title("JP", "export_barrier", "chip tools", ["CN"]) == \
        "Japan: export restriction on chip tools to China"
    assert seedbuild.make_title("GB", "import_barrier", "x", ["IN"], "liberalising", "all_products") == \
        "United Kingdom: eased import barrier on all goods from India"


def test_build_is_deterministic(tmp_path):
    src = tmp_path / "alerts" / "2026-10-18" / "run1.json"
    src.parent.mkdir(parents=True)
    src.write_text(json.dumps(ALERTS))
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    seedbuild.write_jsonl(seedbuild.build(src), a)
    seedbuild.write_jsonl(seedbuild.build(src), b)
    assert a.read_bytes() == b.read_bytes()
    assert len(a.read_text().splitlines()) == 3 + len(seedbuild.SETTLED)

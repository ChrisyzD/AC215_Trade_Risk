"""Reference reconstruction from pairwise annotations (synthetic data only; no cache, no network)."""

import random
from pathlib import Path

import pytest

from trade_risk_processor.event_identity import refbuild


def mentions(spec, partition="validation"):
    """spec: {mention_id: article_id} or {mention_id: (article_id, event_type)}."""
    out = []
    for i, v in spec.items():
        art, et = v if isinstance(v, tuple) else (v, "policy")
        out.append({"mention_id": i, "article_id": art, "partition": partition, "event_type": et})
    return out


def L(a, b, rel, source="candidate_pass"):
    return {"mention_a": a, "mention_b": b, "relation": rel, "source": source, "reason": None}


def run(spec, labels, validity=None, **kw):
    ms = spec if isinstance(spec, list) else mentions(spec)
    ids = [m["mention_id"] for m in ms]
    v = validity if validity is not None else {i: "VALID" for i in ids}
    return refbuild.build(ms, labels, v, partition=kw.pop("partition", "validation"), annotator=kw.pop("annotator", "opus"), **kw)


def table(res):
    return res["assignments"].set_index("mention_id")


# ---------------------------------------------------------------- 1-3: merging and cannot-links


def test_simple_same_event_pair_is_merged_and_others_stay_apart():
    r = run({"a": "A1", "b": "A2", "c": "A3"}, [L("a", "b", "SAME_EVENT"), L("a", "c", "UNRELATED"), L("b", "c", "UNRELATED")])
    t = table(r)
    assert t.loc["a", "reference_event_id"] == t.loc["b", "reference_event_id"] != t.loc["c", "reference_event_id"]
    assert set(t["reference_status"]) == {"assigned"} and t["primary_eligible"].all()


def test_transitive_merge_needs_every_pair_judged_else_it_stays_unverified():
    full = [L("a", "b", "SAME_EVENT"), L("b", "c", "SAME_EVENT"), L("a", "c", "SAME_EVENT", "closure_round")]
    t = table(run({"a": "A1", "b": "A2", "c": "A3"}, full))
    assert t["reference_event_id"].nunique() == 1 and set(t["reference_status"]) == {"assigned"}
    chain = run({"a": "A1", "b": "A2", "c": "A3"}, full[:2])
    tc = table(chain)
    assert set(tc["reference_status"]) == {"unresolved_unverified"} and tc["reference_event_id"].isna().all()
    inferred = chain["constraints"].query("directness == 'inferred'")
    assert [(x, y) for x, y in zip(inferred.mention_a, inferred.mention_b)] == [("a", "c")]
    assert not inferred["in_resolved_component"].any()


@pytest.mark.parametrize("rel", ["RELATED_EVENT", "SAME_TOPIC", "UNRELATED"])
def test_non_same_relations_are_cannot_links_and_never_merge(rel):
    r = run({"a": "A1", "b": "A2"}, [L("a", "b", rel)])
    t = table(r)
    assert t.loc["a", "reference_event_id"] != t.loc["b", "reference_event_id"]
    c = r["constraints"].iloc[0]
    assert (c["constraint"], c["directness"]) == ("cannot", "direct")


# ---------------------------------------------------------------- 4: contradictions


def test_contradiction_marks_the_whole_component_unresolved_and_keeps_both_constraints():
    labels = [L("a", "b", "SAME_EVENT"), L("b", "c", "SAME_EVENT"), L("a", "c", "SAME_TOPIC"), L("c", "d", "UNRELATED")]
    r = run({"a": "A1", "b": "A2", "c": "A3", "d": "A4"}, labels)
    t = table(r)
    assert set(t.loc[["a", "b", "c"], "reference_status"]) == {"unresolved_contradiction"}
    assert t.loc[["a", "b", "c"], "reference_event_id"].isna().all()
    assert t.loc["d", "reference_status"] == "assigned"          # the clean mention is not dragged down
    conflict = r["conflicts"]
    assert [(x, y, rel) for x, y, rel in zip(conflict.mention_a, conflict.mention_b, conflict.relation)] == [("a", "c", "SAME_TOPIC")]
    kept = r["constraints"].set_index(["mention_a", "mention_b"])
    assert kept.loc[("a", "c"), "constraint"] == "cannot" and kept.loc[("a", "b"), "constraint"] == "must"
    assert r["stats"]["contradictions"]["unresolved"] == 1 and r["stats"]["contradictions"]["resolved_by_adjudication"] == 0


def test_adjudicated_pair_label_resolves_the_contradiction_with_provenance():
    labels = [L("a", "b", "SAME_EVENT"), L("b", "c", "SAME_EVENT"), L("a", "c", "SAME_TOPIC")]
    r = run({"a": "A1", "b": "A2", "c": "A3"}, labels, adjudications={("a", "c"): "SAME_EVENT"})
    assert table(r)["reference_event_id"].nunique() == 1
    row = r["constraints"].set_index(["mention_a", "mention_b"]).loc[("a", "c")]
    assert row["label_status"] == "adjudicated" and "adjudication" in row["sources"]
    assert r["stats"]["contradictions"]["resolved_by_adjudication"] == 1


# ---------------------------------------------------------------- 5-6: unknown labels and singletons


def test_uncertain_and_missing_pairs_are_unknown_never_negative():
    r = run({"a": "A1", "b": "A2", "c": "A3"}, [L("a", "b", "UNCERTAIN"), L("a", "c", "UNRELATED"), L("b", "c", "UNRELATED")])
    t = table(r)
    assert t["reference_status"].to_dict() == {"a": "assigned_boundary_uncertain", "b": "assigned_boundary_uncertain", "c": "assigned"}
    assert not t.loc[["a", "b"], "primary_eligible"].any() and t["lenient_eligible"].all()
    assert t.loc["a", "reference_event_id"] != t.loc["b", "reference_event_id"]      # uncertain is not a merge
    c = r["constraints"].set_index(["mention_a", "mention_b"])
    assert c.loc[("a", "b"), "constraint"] == "unknown"
    assert len(c) == 3                                           # nothing was invented for unjudged pairs
    assert r["stats"]["constraints"]["unknown"] == 1


def test_singleton_needs_judged_cross_article_evidence():
    spec = {"a1": "A1", "a2": "A1", "b": "A2"}
    # a2 only has a same-article pair: no evidence that it has no partner elsewhere
    r = run(spec, [L("a1", "a2", "RELATED_EVENT"), L("a1", "b", "UNRELATED")])
    t = table(r)
    assert t.loc["a2", "reference_status"] == "unsupported_singleton" and t["reference_event_id"].isna()["a2"]
    assert t.loc["a1", "reference_status"] == "assigned" and t.loc["b", "reference_status"] == "assigned"
    assert t.loc["a1", "reference_event_id"] != t.loc["b", "reference_event_id"]
    strict = run(spec, [L("a1", "a2", "RELATED_EVENT"), L("a1", "b", "UNRELATED"), L("a2", "b", "UNRELATED")])
    assert table(strict).loc["a2", "reference_status"] == "assigned"
    assert refbuild.POLICY["min_singleton_pairs"] == 1


def test_invalid_mention_is_excluded_and_cannot_join_a_component():
    r = run({"a": "A1", "b": "A2", "c": "A3"}, [L("a", "b", "SAME_EVENT"), L("b", "c", "SAME_EVENT"), L("a", "c", "UNRELATED")],
            validity={"a": "VALID", "b": "INVALID", "c": "VALID"})
    t = table(r)
    assert t.loc["b", "reference_status"] == "excluded_invalid" and pd_isna(t.loc["b", "reference_event_id"])
    assert t.loc["a", "reference_event_id"] != t.loc["c", "reference_event_id"]
    assert r["constraints"].set_index(["mention_a", "mention_b"]).loc[("a", "b"), "invalid_endpoint"]


def pd_isna(x):
    return x is None or x != x


# ---------------------------------------------------------------- 7-8: event types and multi-event articles


def test_related_policy_and_disruption_events_stay_separate_and_keep_their_type():
    spec = {"p1": ("A1", "policy"), "p2": ("A2", "policy"), "d1": ("A3", "disruption"), "d2": ("A4", "disruption")}
    labels = [L("p1", "p2", "SAME_EVENT"), L("d1", "d2", "SAME_EVENT"), L("p1", "d1", "RELATED_EVENT"), L("p1", "d2", "RELATED_EVENT"),
              L("p2", "d1", "RELATED_EVENT"), L("p2", "d2", "RELATED_EVENT")]
    r = run(spec, labels)
    t = table(r)
    assert t.loc["p1", "reference_event_id"] == t.loc["p2", "reference_event_id"] != t.loc["d1", "reference_event_id"]
    assert t.loc["d1", "reference_event_id"] == t.loc["d2", "reference_event_id"]
    assert t["event_type"].to_dict() == {"p1": "policy", "p2": "policy", "d1": "disruption", "d2": "disruption"}
    assert r["stats"]["event_type"] == {"disruption": 2, "policy": 2}


def test_one_article_can_belong_to_several_events():
    spec = {"x1": "ART", "x2": "ART", "y1": "B", "y2": "C"}
    labels = [L("x1", "x2", "RELATED_EVENT"), L("x1", "y1", "SAME_EVENT"), L("x2", "y2", "SAME_EVENT"), L("x1", "y2", "UNRELATED"),
              L("x2", "y1", "UNRELATED"), L("y1", "y2", "UNRELATED")]
    r = run(spec, labels)
    t = table(r)
    assert t.loc["x1", "reference_event_id"] == t.loc["y1", "reference_event_id"]
    assert t.loc["x2", "reference_event_id"] == t.loc["y2", "reference_event_id"]
    assert t.loc["x1", "reference_event_id"] != t.loc["x2", "reference_event_id"]
    assert t[t.article_id == "ART"]["reference_event_id"].nunique() == 2
    assert r["stats"]["multi_article_events"] == 2 and r["stats"]["multi_mention_single_article_events"] == 0


# ---------------------------------------------------------------- 9-10: annotators and partitions


def test_each_annotator_has_an_independent_reference_and_cross_answers_are_ignored():
    spec = {"a": "A1", "b": "A2", "c": "A3"}
    opus = [L("a", "b", "SAME_EVENT"), L("a", "c", "UNRELATED"), L("b", "c", "UNRELATED")]
    grok = [L("a", "b", "RELATED_EVENT"), L("a", "c", "SAME_EVENT"), L("b", "c", "UNRELATED"),
            L("a", "b", "SAME_EVENT", "cross_answer")]               # conditioned on the other annotator: never counts
    ro, rg = run(spec, opus, annotator="opus"), run(spec, grok, annotator="grok")
    to, tg = table(ro), table(rg)
    assert to.loc["a", "reference_event_id"] == to.loc["b", "reference_event_id"] != to.loc["c", "reference_event_id"]
    assert tg.loc["a", "reference_event_id"] == tg.loc["c", "reference_event_id"] != tg.loc["b", "reference_event_id"]
    assert set(to["annotator"]) == {"opus"} and set(tg["annotator"]) == {"grok"}
    assert rg["stats"]["accounting"]["ignored_cross_answer"] == 1
    assert refbuild.r2.event_id(["a", "b"]) == to.loc["a", "reference_event_id"]       # shared, deterministic id of a cluster


def test_partition_isolation_drops_foreign_labels():
    ms = mentions({"v1": "A1", "v2": "A2"}) + mentions({"t1": "B1"}, partition="train")
    labels = [L("v1", "v2", "UNRELATED"), L("v1", "t1", "SAME_EVENT"), L("v2", "t1", "UNRELATED")]
    r = run(ms, labels)
    assert set(r["assignments"]["mention_id"]) == {"v1", "v2"}
    assert r["stats"]["accounting"]["cross_partition_or_foreign_labels_dropped"] == 2
    assert table(r).loc["v1", "reference_event_id"] != table(r).loc["v2", "reference_event_id"]
    assert not r["constraints"].query("mention_a == 't1' or mention_b == 't1'").shape[0]


def test_sealed_partition_is_not_built_without_the_explicit_flag(tmp_path):
    with pytest.raises(SystemExit, match="sealed"):
        refbuild.export_reference(Path(tmp_path), "test", "x")


# ---------------------------------------------------------------- 11-13: determinism, duplicates, coverage


def test_reconstruction_is_deterministic_and_independent_of_input_order():
    spec = {f"m{i}": f"A{i % 5}" for i in range(12)}
    ids = list(spec)
    labels = []
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            same = (int(a[1:]) % 3 == int(b[1:]) % 3)
            labels.append(L(a, b, "SAME_EVENT" if same else random.Random(a + b).choice(["UNRELATED", "SAME_TOPIC", "UNCERTAIN"])))
    base = run(spec, labels)
    for seed in range(5):
        rng = random.Random(seed)
        shuffled = labels[:]
        rng.shuffle(shuffled)
        swapped = [{**x, "mention_a": x["mention_b"], "mention_b": x["mention_a"]} if rng.random() < .5 else x for x in shuffled]
        ms = mentions(spec)
        rng.shuffle(ms)
        again = run(ms, swapped)
        for name in ("assignments", "components", "constraints", "conflicts", "events"):
            a, b = base[name].sort_values(list(base[name].columns[:2])).reset_index(drop=True), \
                again[name].sort_values(list(again[name].columns[:2])).reset_index(drop=True)
            assert a.astype(str).equals(b.astype(str)), name
        assert base["stats"] == again["stats"]


def test_duplicate_agreeing_labels_collapse_and_contradictory_duplicates_become_unknown():
    spec = {"a": "A1", "b": "A2", "c": "A3"}
    r = run(spec, [L("a", "b", "SAME_EVENT"), L("b", "a", "SAME_EVENT", "closure_round"), L("a", "c", "SAME_EVENT"),
                   L("a", "c", "RELATED_EVENT", "closure_round"), L("b", "c", "UNRELATED")])
    c = r["constraints"].set_index(["mention_a", "mention_b"])
    assert c.loc[("a", "b"), "n_labels"] == 2 and c.loc[("a", "b"), "constraint"] == "must"
    assert c.loc[("a", "b"), "sources"] == "candidate_pass,closure_round"
    assert c.loc[("a", "c"), "label_status"] == "conflicting_annotation" and c.loc[("a", "c"), "constraint"] == "unknown"
    t = table(r)
    assert t.loc["a", "reference_event_id"] == t.loc["b", "reference_event_id"] != t.loc["c", "reference_event_id"]
    assert t.loc["a", "reference_status"] == "assigned_boundary_uncertain"        # the unresolved a-c pair may still merge them
    assert r["stats"]["conflicting_pair_annotations"] == 1


def test_disconnected_components_are_not_assumed_different_without_judgments():
    spec = {"a": "A1", "b": "A2", "c": "A3", "d": "A4", "e": "A5"}
    labels = [L("a", "b", "SAME_EVENT"), L("c", "d", "SAME_EVENT"), L("a", "e", "UNRELATED"), L("c", "e", "UNRELATED"),
              L("b", "e", "UNRELATED"), L("d", "e", "UNRELATED")]                # no pair between {a,b} and {c,d}
    r = run(spec, labels)
    t = table(r)
    assert t.loc["a", "reference_event_id"] != t.loc["c", "reference_event_id"]
    c = r["constraints"]
    assert not ((c.mention_a == "a") & (c.mention_b == "c")).any() and len(c) == 6
    s = r["stats"]["separation_coverage_primary"]
    assert s["cross_cluster_mention_pairs"] == 8 and s["judged_cannot_link_pairs"] == 4 and s["share_judged"] == 0.5


def test_policy_is_hashable_and_maps_every_relation():
    assert set(refbuild.POLICY["constraint"]) == {"SAME_EVENT", "RELATED_EVENT", "SAME_TOPIC", "UNRELATED", "UNCERTAIN"}
    assert refbuild.POLICY["constraint"]["SAME_EVENT"] == "must" and len(refbuild.policy_sha()) == 64
    with pytest.raises(ValueError):
        run({"a": "A1", "b": "A2"}, [L("a", "b", "MAYBE")])
    with pytest.raises(ValueError):
        run({"a": "A1", "b": "A2"}, [L("a", "b", "SAME_EVENT", "gold_oracle")])

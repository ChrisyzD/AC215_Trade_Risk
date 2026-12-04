import random

import pytest

from trade_risk_event_clustering_model import evaluate as ev

GOLD = {"a": "e1", "b": "e1", "c": "e1", "d": "e2", "e": "e2", "f": "e3"}
IDS = list(GOLD)


def ref(gold=GOLD, **validity):
    return [{"mention_id": i, "reference_event_id": g, "validity": validity.get(i, "valid")} for i, g in gold.items()]


def test_perfect_clustering():
    r = ev.bcubed({i: "x" + g for i, g in GOLD.items()}, GOLD, IDS)
    assert (r["b3_precision"], r["b3_recall"], r["b3_f1"]) == (1, 1, 1) and r["n_events"] == 3 and r["gold_singletons"] == 1


def test_over_merging_lowers_precision_only():
    r = ev.bcubed(dict.fromkeys(IDS, "one"), GOLD, IDS)
    assert r["b3_recall"] == 1 and r["b3_precision"] == pytest.approx((3 * 3 + 2 * 2 + 1) / 36)


def test_over_splitting_lowers_recall_only():
    r = ev.bcubed({i: i for i in IDS}, GOLD, IDS)
    assert r["b3_precision"] == 1 and r["b3_recall"] == pytest.approx(3 / 6)


def test_hand_computed_mixture():
    p = {"a": "1", "b": "1", "c": "2", "d": "2", "e": "3", "f": "4"}
    r = ev.bcubed(p, GOLD, IDS)
    assert r["b3_precision"] == pytest.approx((1 + 1 + .5 + .5 + 1 + 1) / 6)
    assert r["b3_recall"] == pytest.approx((2 / 3 + 2 / 3 + 1 / 3 + .5 + .5 + 1) / 6)


def test_all_singletons_count():
    g = {i: i for i in "abcd"}
    assert ev.bcubed(g, g, list(g))["b3_f1"] == 1
    assert ev.bcubed(dict.fromkeys(g, "x"), g, list(g))["b3_precision"] == pytest.approx(.25)


@pytest.mark.parametrize("drop", IDS)
def test_missing_prediction_is_refused(drop):
    with pytest.raises(ev.PopulationError, match="predictions: 1 of 6 mentions are missing"):
        ev.bcubed({i: g for i, g in GOLD.items() if i != drop}, GOLD, IDS)


def test_missing_reference_is_refused():
    with pytest.raises(ev.PopulationError, match="reference: 1 of 6"):
        ev.bcubed(GOLD, {i: g for i, g in GOLD.items() if i != "a"}, IDS)


def test_both_sides_missing_the_same_id_is_refused():
    sub = {i: g for i, g in GOLD.items() if i != "a"}      # the intersection would score this as perfect
    with pytest.raises(ev.PopulationError):
        ev.bcubed(sub, sub, IDS)


def test_unexpected_ids_are_refused():
    with pytest.raises(ev.PopulationError, match="unexpected"):
        ev.bcubed({**GOLD, "z": "e9"}, GOLD, IDS)
    with pytest.raises(ev.PopulationError, match="unexpected"):
        ev.bcubed(GOLD, {**GOLD, "z": "e9"}, IDS)


def test_duplicate_assignments_are_refused():
    rows = list(GOLD.items())
    with pytest.raises(ev.PopulationError, match="more than once"):
        ev.bcubed([*rows, ("a", "other")], GOLD, IDS)
    with pytest.raises(ev.PopulationError, match="more than once"):
        ev.bcubed([*rows, rows[0]], GOLD, IDS)
    with pytest.raises(ev.PopulationError, match="duplicate"):
        ev.bcubed(GOLD, GOLD, [*IDS, "a"])


@pytest.mark.parametrize("label", [None, "", "  ", float("nan"), 3])
def test_empty_or_non_string_labels_are_refused(label):
    with pytest.raises(ev.PopulationError, match="without a mention id or label"):
        ev.bcubed({**GOLD, "a": label}, GOLD, IDS)


def test_empty_population_is_refused():
    with pytest.raises(ev.PopulationError):
        ev.bcubed({}, {}, [])


def test_label_names_and_order_do_not_matter():
    rnd = random.Random(0)
    p = {i: str(rnd.randrange(3)) for i in IDS}
    a = ev.bcubed(p, GOLD, IDS)
    b = ev.bcubed([(i, f"z{p[i]}") for i in reversed(IDS)], GOLD, IDS[::-1])
    assert a == pytest.approx(b)


def test_validity_policy_is_the_references_and_needs_full_predictions():
    r = ev.evaluate(GOLD, ref(f="invalid", d="ambiguous"), IDS, "bge")
    assert (r["invalid"], r["ambiguous"], r["primary"]["n_mentions"], r["valid_only"]["n_mentions"]) == (1, 1, 5, 4)
    assert r["with_invalid"]["n_mentions"] == 6
    with pytest.raises(ev.PopulationError):
        ev.evaluate({i: g for i, g in GOLD.items() if i != "f"}, ref(f="invalid"), IDS, "bge")
    with pytest.raises(ev.PopulationError):
        ev.evaluate(GOLD, ref(a="unjudged"), IDS, "bge")
    with pytest.raises(ValueError):
        ev.evaluate(GOLD, ref(), IDS, "B0")


def test_methods_on_different_subsets_cannot_be_compared():
    a = ev.evaluate(GOLD, ref(), IDS, "bge")
    sub = {i: GOLD[i] for i in "abc"}
    b = ev.evaluate(sub, ref(sub), list(sub), "llm")
    assert ev.compare([a, {**a, "method": "llm"}])
    with pytest.raises(ev.PopulationError):
        ev.compare([a, b])


def test_comparison_keeps_pending_methods_and_requires_matching_scorer():
    result = {**ev.evaluate(GOLD, ref(), IDS, "bge"), "run_id": "run-a", "scorer_sha256": "scorer-a"}
    table = ev.comparison_table([result])
    assert [row["method"] for row in table] == list(ev.METHODS)
    assert [(row["method"], row["runs"][0]["run_id"]) for row in table if row["status"] == "measured"] == [
        ("bge", "run-a")]
    with pytest.raises(ev.PopulationError):
        ev.comparison_table([result, {**result, "method": "llm", "scorer_sha256": "scorer-b"}])


# ---------------------------------------------------------------- projection onto an eligible population

POP = ["a", "b", "c", "d", "e", "f", "g", "h"]
PGOLD = {"a": "e1", "b": "e1", "c": "e1", "d": "e2", "e": "e2"}           # f, g, h: unresolved in the reference
ELIG = list(PGOLD)


def test_projected_perfect_and_permuted_labels():
    pred = {i: f"zz-{PGOLD.get(i, i)[::-1]}" for i in POP}                 # arbitrary cluster names, unresolved ones alone
    r = ev.bcubed_projected(pred, PGOLD, ELIG, POP)
    assert (r["b3_precision"], r["b3_recall"], r["b3_f1"]) == (1, 1, 1)
    assert (r["population"], r["eligible"], r["excluded"]) == (8, 5, 3) and r["coverage"] == pytest.approx(5 / 8)


def test_projected_all_in_one_and_all_singletons():
    one = ev.bcubed_projected(dict.fromkeys(POP, "x"), PGOLD, ELIG, POP)
    assert one["b3_recall"] == 1 and one["b3_precision"] == pytest.approx((3 * 3 + 2 * 2) / 25)      # not diluted by f, g, h
    single = ev.bcubed_projected({i: i for i in POP}, PGOLD, ELIG, POP)
    assert single["b3_precision"] == 1 and single["b3_recall"] == pytest.approx((3 * 1 / 3 + 2 * 1 / 2) / 5)


def test_projection_ignores_ineligible_members_of_a_predicted_cluster():
    pred = {"a": "x", "b": "x", "c": "x", "d": "y", "e": "y", "f": "x", "g": "y", "h": "y"}
    assert ev.bcubed_projected(pred, PGOLD, ELIG, POP)["b3_f1"] == 1                                 # f joins x, g, h join y


def test_unresolved_mentions_are_not_treated_as_singletons():
    pred = {i: PGOLD.get(i, "x") for i in POP}                                                         # f, g, h merged with each other
    gold_as_singletons = {**PGOLD, "f": "f", "g": "g", "h": "h"}
    assert ev.bcubed_projected(pred, PGOLD, ELIG, POP)["b3_f1"] == 1
    assert ev.bcubed(pred, gold_as_singletons, POP)["b3_f1"] < 1                                       # what projection avoids


def test_projected_scores_over_merging_and_over_splitting_on_partial_coverage():
    merged = {**{i: "x" for i in "abcde"}, "f": "f", "g": "g", "h": "h"}
    split = {"a": "a", "b": "b", "c": "c", "d": "d", "e": "d", "f": "f", "g": "g", "h": "h"}
    m, s = ev.bcubed_projected(merged, PGOLD, ELIG, POP), ev.bcubed_projected(split, PGOLD, ELIG, POP)
    assert m["b3_recall"] == 1 and m["b3_precision"] < 1 and s["b3_precision"] == 1 and s["b3_recall"] < 1


def test_projected_refuses_missing_predictions_even_for_ineligible_mentions():
    pred = {i: i for i in POP if i != "h"}
    with pytest.raises(ev.PopulationError, match="missing"):
        ev.bcubed_projected(pred, PGOLD, ELIG, POP)


def test_projected_refuses_unlabelled_eligible_and_foreign_ids():
    pred = {i: i for i in POP}
    with pytest.raises(ev.PopulationError, match="without an event"):
        ev.bcubed_projected(pred, {k: v for k, v in PGOLD.items() if k != "a"}, ELIG, POP)
    with pytest.raises(ev.PopulationError, match="not in the frozen population"):
        ev.bcubed_projected(pred, PGOLD, [*ELIG, "zzz"], POP)
    with pytest.raises(ev.PopulationError, match="unexpected"):
        ev.bcubed_projected({**pred, "zzz": "q"}, PGOLD, ELIG, POP)


def test_projected_denominator_is_the_same_for_every_method():
    results = [ev.bcubed_projected(p, PGOLD, ELIG, POP) for p in ({i: i for i in POP}, dict.fromkeys(POP, "x"))]
    assert {r["n_mentions"] for r in results} == {5} and {r["population"] for r in results} == {8}


def test_projected_f1_is_computed_from_averaged_precision_and_recall():
    pred = {"a": "x", "b": "x", "c": "y", "d": "y", "e": "z", "f": "f", "g": "g", "h": "h"}
    r = ev.bcubed_projected(pred, PGOLD, ELIG, POP)
    assert r["b3_f1"] == pytest.approx(2 * r["b3_precision"] * r["b3_recall"] / (r["b3_precision"] + r["b3_recall"]))

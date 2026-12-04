"""Unit tests of the reference-derived exports (pure functions; no cache, no network)."""

from trade_risk_processor.event_identity import exports


def lab(relation, provider="grok", source="candidate_pass", origin="v2"):
    return {"pair": ("a", "b"), "relation": relation, "reason": "r", "provider": provider, "model": "m", "origin": origin,
            "source": source}


def test_category_mapping_matches_the_established_table():
    assert exports.CATEGORY == {"SAME_EVENT": "positive", "RELATED_EVENT": "hard_negative", "SAME_TOPIC": "hard_negative",
                                "UNRELATED": "easy_negative"}


def test_single_provider_label_keeps_its_category():
    c = exports.classify([lab("SAME_EVENT")])
    assert (c["training_category"], c["label_status"], c["relation"]) == ("positive", "single_provider", "SAME_EVENT")


def test_agreeing_providers_are_agreed():
    c = exports.classify([lab("SAME_TOPIC"), lab("SAME_TOPIC", provider="opus")])
    assert (c["training_category"], c["label_status"], c["n_providers"]) == ("hard_negative", "agreed", 2)


def test_relation_difference_inside_one_category_is_kept_but_marked():
    c = exports.classify([lab("SAME_TOPIC"), lab("RELATED_EVENT", provider="opus")])
    assert c["training_category"] == "hard_negative" and c["label_status"] == "relation_differs_same_category"
    assert c["relation"] is None


def test_category_conflict_is_excluded_not_resolved():
    c = exports.classify([lab("SAME_EVENT"), lab("RELATED_EVENT", provider="opus")])
    assert (c["training_category"], c["label_status"]) == ("excluded", "conflict")


def test_uncertain_is_excluded_and_conflicts_with_a_definite_label():
    assert exports.classify([lab("UNCERTAIN")])["training_category"] == "excluded"
    c = exports.classify([lab("UNCERTAIN"), lab("SAME_EVENT", provider="opus")])
    assert (c["training_category"], c["label_status"]) == ("excluded", "conflict")


def test_provenance_separates_candidate_pass_from_closure_round():
    assert exports.classify([lab("SAME_EVENT", source="closure_round")])["provenance"] == "closure_round"
    mixed = exports.classify([lab("SAME_EVENT"), lab("SAME_EVENT", provider="opus", source="closure_round")])
    assert mixed["provenance"] == "mixed"


def test_pair_id_is_stable_and_encoder_text_uses_description_then_title():
    assert exports.pair_id("a", "b") == exports.pair_id("a", "b") != exports.pair_id("b", "a")
    assert exports.encoder_text({"description": "D", "title": "T"}) == "D | T"


def test_clusters_block_a_merge_with_a_judged_non_same_pair():
    ids = ["a", "b", "c"]
    event, status = exports.clusters(ids, {("a", "b"): "SAME_EVENT", ("b", "c"): "SAME_EVENT", ("a", "c"): "SAME_TOPIC"})
    assert event["a"] == event["b"] != event["c"] and status["c"] == "uncertain"


def test_accounting_identity_and_superseded_shards():
    import pandas as pd

    P = pd.DataFrame({
        "label_status": ["single_provider", "conflict", "uncertain", "agreed"],
        "invalid_mention": [False, False, False, True],
        "include_default": [True, False, False, False],
        "in_candidate_set": [True, True, False, True]})
    U = pd.DataFrame({"mention_a": ["x"]})
    a = exports.accounting(P, {("a", "b"), ("c", "d")}, U)
    assert a["identity_holds"] and a["included_default"] == 1
    assert a["excluded_by_reason"] == {"conflict": 1, "uncertain": 1, "invalid_mention": 1}
    assert ("train-v1", "argon") in exports.SUPERSEDED_SHARDS
    assert exports.ANNOTATOR_OF["opus_cli"] == "opus"


def test_components_and_exclusion_reason():
    import pandas as pd

    comp = exports.components([("a", "b"), ("b", "c"), ("x", "y")])
    assert comp["a"] == comp["c"] != comp["x"] == comp["y"]
    P = pd.DataFrame({"label_status": ["conflict", "single_provider", "single_provider"],
                      "invalid_mention": [True, True, False], "include_default": [False, False, True]})
    assert list(exports.exclusion_reason(P)) == ["conflict", "invalid_mention", None]

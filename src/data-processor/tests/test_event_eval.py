"""event_eval (offline scoring) and the BGE-small clustering baseline: synthetic cases; no model, no network."""

import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from trade_risk_processor.event_cluster import embed_baseline as eb
from trade_risk_processor.event_eval import data, metrics
from trade_risk_processor.event_eval.matching import TAU, match_article, token_f1

# ---------------------------------------------------------------- clustering metrics

GOLD = {"a": 1, "b": 1, "c": 1, "d": 2, "e": 3}


def test_perfect_clustering_scores_one():
    s = metrics.clustering_scores(dict(GOLD), GOLD)
    assert s["pairwise"]["f1"] == 1 and s["bcubed"]["f1"] == 1 and s["ari"] == 1
    assert s["diagnostics"]["over_merge"]["impure_pred_clusters"] == 0
    assert s["diagnostics"]["over_split"]["gold_events_split"] == 0


def test_all_singletons_have_full_precision_low_recall():
    pred = {k: k for k in GOLD}
    pw, b3 = metrics.pairwise(pred, GOLD), metrics.bcubed(pred, GOLD)
    assert pw["precision"] == 1 and pw["recall"] == 0 and pw["f1"] == 0
    assert b3["precision"] == 1
    assert b3["recall"] == pytest.approx((1 / 3 * 3 + 1 + 1) / 5)


def test_over_merge_and_over_split_diagnostics():
    merged = {k: 0 for k in GOLD}
    d = metrics.diagnostics(merged, GOLD)
    assert d["over_merge"]["impure_pred_clusters"] == 1 and d["over_merge"]["largest_impure_size"] == 5
    split = {"a": 1, "b": 1, "c": 9, "d": 2, "e": 3}
    d = metrics.diagnostics(split, GOLD)
    assert d["over_split"]["gold_events_split"] == 1
    assert d["over_split"]["mean_fragments_per_gold_event"] == pytest.approx(4 / 3)
    assert metrics.pairwise(split, GOLD)["precision"] == 1
    assert metrics.pairwise(split, GOLD)["recall"] == pytest.approx(1 / 3)


def test_bcubed_known_value():
    pred = {"a": 1, "b": 1, "c": 2, "d": 2, "e": 3}
    b3 = metrics.bcubed(pred, GOLD)
    # precision: a,b 1; c 1/2; d 1/2; e 1 -> 4/5; recall: a,b 2/3; c 1/3; d 1; e 1 -> 11/15
    assert b3["precision"] == pytest.approx(4 / 5)
    assert b3["recall"] == pytest.approx(11 / 15)


# ---------------------------------------------------------------- end to end


def test_end_to_end_perfect_extraction_equals_aligned():
    pred = {"p" + k: v for k, v in GOLD.items()}
    twin = {"p" + k: k for k in GOLD}
    e = metrics.end_to_end(pred, GOLD, twin)
    assert e["E1"]["f1"] == e["E2"]["f1"] == e["E3"]["f1"] == 1


def test_end_to_end_all_missed():
    e = metrics.end_to_end({}, GOLD, {})
    assert e["E2"]["recall"] == 0 and e["n_missed"] == 5
    assert e["E1"]["precision"] == 1          # singleton credit: why E1 favours splitting


def test_end_to_end_spurious_lowers_strict_precision():
    pred = {"pa": 1, "pb": 1, "pc": 1, "pd": 2, "pe": 3, "px": 1}
    twin = {"p" + k: k for k in GOLD}
    e = metrics.end_to_end(pred, GOLD, twin)
    assert e["n_spurious"] == 1 and e["E2"]["recall"] == 1
    assert e["E2"]["precision"] == pytest.approx((3 * 3 / 4 + 1 + 1 + 0) / 6)
    assert e["E3"]["precision"] == pytest.approx(3 / 6)


# ---------------------------------------------------------------- matching


def _m(i, desc, chunks):
    return {"id": i, "description": desc, "chunks": chunks}


def test_matching_one_to_one_and_threshold():
    pred = [_m("p0", "US imposes 25% tariff on Chinese steel", ["c0"]),
            _m("p1", "China opens anti-dumping probe into EU pork", ["c2"])]
    ref = [_m("r0", "China launched an anti-dumping investigation into EU pork imports", ["c2"]),
           _m("r1", "The United States imposed a 25% tariff on steel from China", ["c0", "c1"])]
    res = match_article(pred, ref)
    assert {(m["pred"], m["ref"]) for m in res["matches"]} == {("p0", "r1"), ("p1", "r0")}


def test_no_candidate_without_shared_chunk_or_words():
    res = match_article([_m("p0", "Egypt signs agreements", ["c5"])], [_m("r0", "Tariff on lumber", ["c1"])])
    assert res["matches"] == [] and res["candidates"] == []


def test_ambiguous_match_is_flagged_not_changed():
    pred = [_m("p0", "Minister announced plans to seek a food deal", ["c0", "c1"]),
            _m("p1", "UK and EU scheduled a summit in Brussels", ["c1"])]
    ref = [_m("r0", "UK and EU scheduled a summit to seek a food deal", ["c0", "c1"])]
    res = match_article(pred, ref, {**TAU, "ambiguity": 0.5})
    assert len(res["matches"]) == 1 and len(res["ambiguous"]) == 1


def test_token_f1_counts_numbers_and_names():
    assert token_f1("EU 25% duty", "EU 25% duty") == 1
    assert token_f1("the of and", "the of and") == 0


# ---------------------------------------------------------------- retrieval and bootstrap


def test_retrieval_warm_and_cold():
    order = ["a", "b", "c", "d"]
    gold = {"a": 1, "b": 2, "c": 1, "d": 2}
    S = {("c", "a"): 0.9, ("c", "b"): 0.5, ("d", "a"): 0.8, ("d", "b"): 0.7, ("d", "c"): 0.1, ("b", "a"): 0.3}
    sim = lambda q, c: S.get((q, c), S.get((c, q), 0))  # noqa: E731
    r = metrics.retrieval(order, sim, gold, lambda q, c: order.index(c) < order.index(q), ks=(1, 2))
    assert r["warm"] == 2 and r["cold_start"] == 2
    assert r["recall@1"] == 0.5 and r["recall@2"] == 1 and r["mrr"] == pytest.approx(0.75)


def test_bootstrap_is_deterministic():
    f = lambda s: sum(s) / len(s)  # noqa: E731
    assert metrics.bootstrap([0, 1, 1, 0, 1], f, n=200) == metrics.bootstrap([0, 1, 1, 0, 1], f, n=200)


# ---------------------------------------------------------------- the Locked gate


def test_locked_paths_are_refused(tmp_path):
    p = tmp_path / "events" / "gemini_extraction" / "locked_evaluation" / "runs" / "x"
    p.mkdir(parents=True)
    with pytest.raises(SystemExit):
        data._refuse_locked(p)
    with pytest.raises(SystemExit):
        data.load_assignments(p, set())


# ---------------------------------------------------------------- embedding baseline clustering


def _toy():
    T = pd.DataFrame({"mention_id": ["a:m00", "b:m00", "b:m01", "c:m00"], "article_id": ["a", "b", "b", "c"],
                      "mention_index": [0, 0, 1, 0],
                      "crawl_time": ["2026-10-12T01:00:00Z", "2026-10-12T02:00:00Z", "2026-10-12T02:00:00Z",
                                     "2026-10-12T03:00:00Z"]})
    v = np.array([[1, 0], [0.99, 0.14], [0.98, 0.2], [0, 1]], dtype="float32")
    return T, v / np.linalg.norm(v, axis=1, keepdims=True)


def test_online_clustering_threshold_and_same_article_rule():
    T, X = _toy()
    a = eb.cluster(T, X, threshold=0.9, link="best", k=10, same_article=True)
    assert a["a:m00"] == a["b:m00"]
    assert a["b:m01"] != a["b:m00"]               # same article: never joins
    assert a["c:m00"] not in (a["a:m00"], a["b:m01"])
    a2 = eb.cluster(T, X, threshold=0.9, link="best", k=10, same_article=False)
    assert a2["b:m01"] == a2["a:m00"]


def test_canonical_ids_are_member_hashes():
    c = eb.canonical({"x:m00": 0, "y:m00": 0, "z:m00": 1})
    assert c["x:m00"] == c["y:m00"] != c["z:m00"] and c["z:m00"].startswith("ev-")


# ---------------------------------------------------------------- pinned Development data (skipped without it)

DATA = Path(os.environ.get("PROCESSOR_DATA_DIR", "data"))


R2 = DATA / data.PINS["reference_r2"]["dir"] / "runs" / data.PINS["reference_r2"]["run_id"]


@pytest.mark.skipif(not R2.exists(), reason="pinned Development reference not present")
def test_development_matching_is_reproducible():
    from trade_risk_processor.event_eval import score as sc
    P = sc.prepare(DATA)
    assert len(P["population"]) == 25 and len(P["twin"]) == 25
    assert all(a in P["ref"]["dev_articles"] for a in P["population"])

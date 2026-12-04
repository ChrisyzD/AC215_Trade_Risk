import random

import numpy as np
import pytest

from trade_risk_event_clustering import cluster
from trade_risk_event_clustering_model import evaluate
from trade_risk_event_clustering.methods import embedding, hybrid, llm


def men(i, art=None, **kw):
    return {"mention_id": f"m{i:02d}", "article_id": art or f"a{i:02d}", "mention_index": 0, "crawl_time": f"2026-10-{i + 1:02d}",
            "title": f"t{i}", "source": "s", "description": f"d{i}", "modality": "actual", "evidence": [f"e{i}"], **kw}


def blobs(sizes, noise=0.05, seed=0, dim=32):
    rng = np.random.default_rng(seed)
    X, y = [], []
    for k, n in enumerate(sizes):
        c = rng.normal(size=dim)
        c /= np.linalg.norm(c)
        for _ in range(n):
            v = c + noise * rng.normal(size=dim) / np.sqrt(dim)
            X.append(v / np.linalg.norm(v))
            y.append(k)
    return np.array(X), y


@pytest.mark.parametrize("alg", ["online_best", "online_mean", "average"])
def test_algorithms_recover_separated_groups(alg):
    X, y = blobs([5, 3, 1, 1])
    M = [men(i) for i in range(10)]
    p = embedding.run(M, X, {"algorithm": alg, "threshold": 0.8, "same_article": False})
    g = {m["mention_id"]: str(y[i]) for i, m in enumerate(M)}
    assert evaluate.bcubed(p, g, list(g))["b3_f1"] == 1


def test_thresholds_at_the_extremes():
    X, _ = blobs([4, 4])
    M = [men(i) for i in range(8)]
    for alg in ("online_best", "online_mean", "average"):
        assert len(set(embedding.run(M, X, {"algorithm": alg, "threshold": 1.5, "same_article": False}).values())) == 8
        assert len(set(embedding.run(M, X, {"algorithm": alg, "threshold": -1, "same_article": False, "k": 99}).values())) == 1


@pytest.mark.parametrize("alg", ["online_best", "online_mean", "average"])
def test_same_article_is_a_setting(alg):
    X, _ = blobs([4])
    M = [men(0, "a"), men(1, "a"), men(2, "b"), men(3, "c")]
    on = embedding.run(M, X, {"algorithm": alg, "threshold": 0.5, "same_article": True})
    off = embedding.run(M, X, {"algorithm": alg, "threshold": 0.5, "same_article": False})
    assert on["m00"] != on["m01"] and len(set(off.values())) == 1


def test_average_linkage_matches_a_direct_computation():
    rng = np.random.default_rng(3)
    X = rng.normal(size=(14, 4))
    X /= np.linalg.norm(X, axis=1, keepdims=True)
    S, G = X @ X.T, [[i] for i in range(14)]
    while len(G) > 1:
        v, a, b = max((np.mean([S[i, j] for i in G[a] for j in G[b]]), a, b) for a in range(len(G)) for b in range(a + 1, len(G)))
        if v < 0.3:
            break
        G[a] += G.pop(b)
    lab = cluster.average_linkage(X, [str(i) for i in range(14)], 0.3)
    assert sorted(sorted(g) for g in G) == sorted(sorted(i for i in range(14) if lab[i] == c) for c in set(lab))


CFG = {"k": 10, "accept_hi": 0.99, "reject_lo": 0.2, "max_clusters": 5, "members_shown": 2, "same_article": False}


def test_hybrid_follows_the_judge_and_survives_unusable_answers():
    X, y = blobs([4, 3], noise=0.6)
    M = [men(i, description=f"group{y[i]} mention{i}") for i in range(7)]

    def judge(prompt, labels):
        new = prompt.split("CANDIDATE")[0].split("group")[1][0]
        parts = prompt.split("CANDIDATE events:\n")[1]
        return {lab: "SAME_EVENT" if f"group{new}" in parts.split(f"{lab}:\n")[1].split("\nC")[0] else "RELATED_EVENT"
                for lab in labels}
    p, st = hybrid.run(M, X, CFG | {"reject_lo": -1.0}, judge)
    assert evaluate.bcubed(p, {m["mention_id"]: str(y[i]) for i, m in enumerate(M)}, list(p))["b3_f1"] == 1
    assert st["routes"]["auto_new"] == 1 and st["routes"]["judge"] == 6
    p, st = hybrid.run(M, X, CFG | {"reject_lo": -1.0}, lambda *_: None)
    assert len(set(p.values())) == 7 and st["routes"]["judge_unusable"] == 6


def test_hybrid_without_a_band_never_calls_the_judge():
    X, _ = blobs([3, 3])
    p, st = hybrid.run([men(i) for i in range(6)], X, CFG | {"accept_hi": 0.8, "reject_lo": 0.8}, None)
    assert len(set(p.values())) == 2 and st["judge_share"] == 0


def test_llm_batches_are_total_whatever_the_answers():
    M = [men(i) for i in range(23)]
    truth = {m["mention_id"]: i % 4 for i, m in enumerate(M)}

    def good(batch, registry, errors):
        key = {truth[ms[0]["mention_id"]]: k for k, ms in registry}
        return {"assignments": [{"mention_id": m["mention_id"], "cluster": key.get(truth[m["mention_id"]],
                                                                                   f"NEW{truth[m['mention_id']]}")} for m in batch]}
    p, st = llm.run(M, {"batch": 5}, good)
    assert evaluate.bcubed(p, {k: str(v) for k, v in truth.items()}, list(truth))["b3_f1"] == 1 and st["repairs"] == 0

    def drops(batch, registry, errors):
        a = good(batch, registry, errors)
        return a if errors else {"assignments": a["assignments"][1:]}
    p, st = llm.run(M, {"batch": 5}, drops)
    assert set(p) == set(truth) and st["repairs"] == 5 and st["repaired_to_singleton"] == 0
    rnd = random.Random(0)

    def junk(batch, registry, errors):
        return rnd.choice([None, {}, {"assignments": "x"}, {"assignments": [{"mention_id": "zz", "cluster": "E1"}]},
                           {"assignments": [{"mention_id": batch[0]["mention_id"], "cluster": "E999"}] * 2}])
    p, st = llm.run(M, {"batch": 5}, junk)
    assert set(p) == set(truth) and len(set(p.values())) == 23 and st["repaired_to_singleton"] == 23


def test_cluster_ids_depend_on_members_only():
    assert cluster.names(["a", "b", "c"], [7, 7, 1]) == cluster.names(["a", "b", "c"], [0, 0, 2])


def test_llm_respects_shared_same_article_rule():
    M = [men(i) for i in range(3)]
    M[1]["article_id"] = M[0]["article_id"]

    def ask(batch, registry, errors):
        key = registry[0][0] if registry else "NEW1"
        return {"assignments": [{"mention_id": m["mention_id"], "cluster": key} for m in batch]}

    permitted, _ = llm.run(M, {"batch": 1}, ask)
    constrained, stats = llm.run(M, {"batch": 1, "same_article": True}, ask)
    assert len(set(permitted.values())) == 1
    assert len(set(constrained.values())) == 2 and stats["same_article_splits"] == 1

"""The clustering methods behind run_method (BGE, Full LLM, Hybrid V1/V2 and the sequential baselines) on a five-mention
fixture with hand-placed vectors and a scripted LLM that knows the true events. No model weights, network or paid calls."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from trade_risk_event_clustering import cluster, encoder, inference, prompts_batch as P, prompts_v2
from trade_risk_event_clustering.judge import Judge
from trade_risk_event_clustering.methods import embedding, hybrid_clusters, hybrid_pairs, llm, llm_batches

# m1, m2 report event A; m3 is a different event B that BGE puts with A (cosine 0.77-0.82, the uncertain band);
# m4, m5 report event C, far from the rest.
ANGLES = {"m1": 0, "m2": 5, "m3": 40, "m4": 90, "m5": 95}
EVENT = {"m1": "A", "m2": "A", "m3": "B", "m4": "C", "m5": "C"}
TRUTH = [{"m1", "m2"}, {"m3"}, {"m4", "m5"}]


def mentions(events=EVENT, angles=ANGLES):
    M = [{"mention_id": i, "article_id": f"art{i}", "mention_index": 0, "crawl_time": f"2026-10-12T0{n}:00:00Z",
          "description": f"Report on event-{events[i]}", "title": f"Title {i}", "source": "wire", "modality": "announced",
          "event_type": "policy", "event_date": "2026-10-11" if n % 2 else None, "evidence": [f"Evidence for {i}"]}
         for n, i in enumerate(angles)]
    X = np.array([[np.cos(np.radians(a)), np.sin(np.radians(a))] for a in angles.values()], dtype="float32")
    return M, X


def partition(out: dict) -> list[set]:
    groups: dict = {}
    for m, c in out.items():
        groups.setdefault(c, set()).add(m)
    return sorted(groups.values(), key=min)


def event_of(text: str) -> str:
    return text.rsplit("event-", 1)[1].split()[0]


def scripted(events=EVENT, broken=0):
    """An LLM client that answers every prompt of the methods with the true events. The first `broken` calls answer garbage."""
    calls = []

    def client(m, system, user, schema):
        calls.append(user)
        lines = user.split("\n")
        if len(calls) <= broken:
            ans = {"nothing": []}
        elif system == P.STAGE1_SYSTEM:
            ans = {"assignments": [{"mention_id": i, "cluster": "L" + events[i]}
                                   for i in (line.split(" | ")[0] for line in lines) if i in events]}
        elif system == P.RECON_SYSTEM:
            rows, cur = [], None
            for line in lines:
                if line.startswith("C") and " | " in line:
                    cur = line.split(" | ")[0]
                elif line.startswith("  - ") and cur:
                    rows.append({"cluster": cur, "event": "E" + event_of(line)})
                    cur = None
            ans = {"assignments": rows}
        elif system.startswith("You decide, for each PAIR"):
            ans = {"decisions": [{"pair": p, "relation": "SAME_EVENT" if events[a] == events[b] else "DIFFERENT_EVENT"}
                                 for p, a, _, b in (line.replace(":", "").split(" ") for line in lines if line.startswith("P0"))]}
        elif system == prompts_v2.HYBRID_SYSTEM:
            new, cand, label = None, {}, None
            for line in lines:
                if line.startswith("C") and line.endswith(":"):
                    label = line[:-1]
                elif line.startswith("  description:"):
                    if label is None:
                        new = event_of(line)
                    else:
                        cand.setdefault(label, event_of(line))
            ans = {"decisions": [{"candidate": k, "reason": "r", "relation": "SAME_EVENT" if v == new else "DIFFERENT_EVENT"}
                                 for k, v in cand.items()]}
        else:                                                  # sequential Full LLM
            open_ev, rows, section = {}, [], None
            for line in lines:
                if line in ("OPEN EVENTS", "BATCH"):
                    section = line
                elif section == "OPEN EVENTS" and line.startswith("E"):
                    key = line.split(" ")[0]
                elif section == "OPEN EVENTS" and line.startswith("  - "):
                    open_ev.setdefault(event_of(line), key)
                elif section == "BATCH" and line.split(" | ")[0] in events:
                    i = line.split(" | ")[0]
                    rows.append({"mention_id": i, "cluster": open_ev.get(events[i], "NEW" + events[i])})
            ans = {"assignments": rows}
        return {"text": json.dumps(ans), "input_tokens": 100, "output_tokens": 20, "model_version": "scripted"}
    return client, calls


def judge(tmp_path, **kw):
    client, calls = scripted(**kw)
    return Judge(tmp_path / "cache", 5.0, client), calls


# ---- clustering primitives ---------------------------------------------------------------------------------------------

def test_online_best_and_mean_link_and_bad_link():
    M, X = mentions()
    order = cluster.stream_order([m["crawl_time"] for m in M], [m["article_id"] for m in M], [0] * 5)
    art = [m["article_id"] for m in M]
    assert cluster.online(X, order, art, 0.75, "best") == [0, 0, 0, 3, 3]
    # mean link: m3's mean over cluster A (0.79) still passes 0.75, but not 0.8
    assert cluster.online(X, order, art, 0.75, "mean") == [0, 0, 0, 3, 3]
    assert cluster.online(X, order, art, 0.8, "mean") == [0, 0, 2, 3, 3]
    with pytest.raises(ValueError):
        cluster.online(X, order, art, 0.75, "max")


def test_same_article_blocks_a_merge():
    M, X = mentions()
    art = ["a", "a", "b", "c", "d"]
    order = list(range(5))
    assert cluster.online(X, order, art, 0.75, "best", same_article=True)[1] == 1
    assert cluster.average_linkage(X, art, 0.75, same_article=True)[1] != 0


def test_average_linkage_merges_while_the_mean_passes():
    _, X = mentions()
    assert cluster.average_linkage(X, list("abcde"), 0.75) == [0, 0, 0, 3, 3]
    assert cluster.average_linkage(X, list("abcde"), 0.999) == [0, 1, 2, 3, 4]


def test_names_depend_only_on_members():
    a = cluster.names(["x", "y", "z"], [0, 0, 5])
    b = cluster.names(["y", "x", "z"], [7, 7, 1])
    assert a == b and a["x"] == a["y"] != a["z"] and a["x"].startswith("ev-")


@pytest.mark.parametrize("algorithm", ["online_best", "online_mean", "average"])
def test_embedding_method(algorithm):
    M, X = mentions()
    out = embedding.run(M, X, {"algorithm": algorithm, "threshold": 0.75, "same_article": False})
    assert partition(out) == [{"m1", "m2", "m3"}, {"m4", "m5"}]


# ---- Full LLM (batch) ----------------------------------------------------------------------------------------------------

def test_llm_batches_two_stages_reconcile_across_requests(tmp_path):
    M, _ = mentions()
    j, calls = judge(tmp_path)
    out, st = llm_batches.run(M, {"batch": 2}, j)
    assert partition(out) == TRUTH
    assert st["stage1"]["requests_logical_batches"] == 3 and st["stage1"]["local_clusters"] == 4   # m4, m5 in two requests
    assert st["stage2"]["windows"] == 1 and st["stage2"]["events_out"] == 3 and st["reconciliation_complete"]
    T = st["tables"]["local_clusters.parquet"]
    assert set(T.stage2_status) == {"answered"} and len(T) == 4


def test_llm_batches_small_window_is_reported_incomplete(tmp_path):
    M, _ = mentions()
    j, _ = judge(tmp_path)
    out, st = llm_batches.run(M, {"batch": 2, "reconcile_window": 2}, j)
    assert not st["reconciliation_complete"] and st["stage2"]["windows"] == 2


def test_llm_batches_single_local_cluster_needs_no_reconciliation(tmp_path):
    M, _ = mentions()
    j, calls = judge(tmp_path)
    out, st = llm_batches.run(M[:2], {}, j)
    assert len(set(out.values())) == 1 and len(calls) == 1 and st["reconciliation_complete"]
    assert list(st["tables"]["local_clusters.parquet"].stage2_status) == ["not_needed"]


def test_llm_batches_unanswered_mentions_become_singletons(tmp_path):
    M, _ = mentions()
    j, _ = judge(tmp_path, broken=2)                           # stage 1: the answer and its repair are both invalid
    out, st = llm_batches.run(M[:3], {}, j)
    assert st["stage1"]["unresolved_mentions"] == 3 and st["stage1"]["singleton_local_clusters"] == 3
    assert partition(out) == [{"m1", "m2"}, {"m3"}]           # stage 2 still reconciles the singletons


def test_representatives_are_first_middle_last():
    assert llm_batches.representatives([4]) == [4]
    assert llm_batches.representatives([1, 2, 3, 4, 5]) == [1, 3, 5]


# ---- Hybrid V2 (cluster-level) and the experimental mention routing ------------------------------------------------------

def test_hybrid_v2_sends_affected_clusters_to_the_llm(tmp_path):
    M, X = mentions()
    j, _ = judge(tmp_path)
    out, st = hybrid_clusters.run(M, X, {}, j)
    assert partition(out) == TRUTH
    r = st["routing"]
    assert (r["routed_mentions"], r["affected_clusters"], r["unaffected_clusters"], r["uncertain_pairs"]) == (3, 1, 1, 2)
    assert r["uncertain_pairs_inside_one_cluster"] == 2 and r["final_clusters"] == 3
    R = st["tables"]["cluster_routing.parquet"]
    assert list(R.routed) == [True, True, True, False, False] and "local_clusters.parquet" in st["tables"]


def test_hybrid_v2_without_uncertain_pairs_keeps_bge(tmp_path):
    M, X = mentions()
    j, calls = judge(tmp_path)
    out, st = hybrid_clusters.run(M, X, {"reject_lo": 0.84, "accept_hi": 0.85}, j)
    assert partition(out) == [{"m1", "m2", "m3"}, {"m4", "m5"}] and not calls and st["routing"]["routed_share"] == 0


def test_hybrid_v2_rejects_bad_settings():
    M, X = mentions()
    with pytest.raises(ValueError):
        hybrid_clusters.route(M, X, {**hybrid_clusters.DEFAULTS, "reject_lo": 0.9, "accept_hi": 0.8})
    with pytest.raises(ValueError):
        hybrid_clusters.route(M, X, {**hybrid_clusters.DEFAULTS, "routing": "pairs"})


def test_mention_routing_splits_off_a_wrong_member(tmp_path):
    M, X = mentions()
    j, _ = judge(tmp_path)
    out, st = hybrid_clusters.run(M, X, {"routing": "mention"}, j)
    assert partition(out) == TRUTH
    rec = st["routing"]["reconcile"]
    assert rec["split_off_groups"] == 1 and rec["cross_cluster_proposals"] == 0


@pytest.mark.parametrize("events, merged", [({"m1": "A", "m2": "A", "m3": "A", "m4": "A"}, 1),
                                            ({"m1": "A", "m2": "A", "m3": "B", "m4": "B"}, 0)])
def test_mention_routing_merges_two_clusters_only_when_representatives_confirm(tmp_path, events, merged):
    # Two tight BGE clusters {m1, m2} and {m3, m4} joined only by uncertain pairs.
    angles = {"m1": 0, "m2": 3, "m3": 40, "m4": 43}
    M, X = mentions(events, angles)
    j, _ = judge(tmp_path, events=events)
    out, st = hybrid_clusters.run(M, X, {"routing": "mention", "threshold": 0.9, "accept_hi": 0.95}, j)
    rec = st["routing"]["reconcile"]
    assert rec["cluster_merges_confirmed"] == merged
    assert len(set(out.values())) == 2 - merged


# ---- Hybrid V1 (pair-level, archived) ----------------------------------------------------------------------------------

def test_hybrid_pairs_cannot_link_blocks_the_bge_merge(tmp_path):
    M, X = mentions()
    j, _ = judge(tmp_path)
    out, st = hybrid_pairs.run(M, X, {"reason": True}, j)
    assert partition(out) == TRUTH
    assert st["pairs"] == 10 and st["routes"] == {"HIGH": 2, "UNCERTAIN": 2, "LOW": 6}
    assert st["relations"]["DIFFERENT_EVENT"] == 2 and st["cannot_link"] == 2 and st["merges"]["high_merged"] == 2
    D = st["tables"]["pair_decisions.parquet"]
    assert set(D[D.route == "UNCERTAIN"].status) == {"judged"}


def test_hybrid_pairs_rejects_inverted_band():
    M, X = mentions()
    with pytest.raises(ValueError):
        hybrid_pairs.run(M, X, {"reject_lo": 0.9, "accept_hi": 0.8}, None)


def test_constrained_merge_logs_every_edge():
    cid, log = hybrid_pairs.constrained_merge(4, [(0, 1), (1, 2), (0, 1), (2, 3)], [(0, 2)])
    assert [o for o, _ in log] == ["merged", "rejected_cannot_link", "already_together", "merged"]
    assert log[1][1] in ((2, 0), (0, 2)) and cid == [0, 0, 2, 2]


def test_candidate_pairs_are_global_top_k():
    M, X = mentions()
    pairs = hybrid_pairs.candidate_pairs([m["mention_id"] for m in M], X, 1)
    assert set(pairs) == {(0, 1), (1, 2), (3, 4)}
    assert hybrid_pairs.route(0.9, hybrid_pairs.DEFAULTS) == "HIGH" and hybrid_pairs.route(0.1, hybrid_pairs.DEFAULTS) == "LOW"


# ---- sequential baselines through the shared dispatcher -------------------------------------------------------------------

HYBRID_CFG = {"k": 10, "same_article": False, "accept_hi": 0.85, "reject_lo": 0.70, "max_clusters": 3, "members_shown": 2}


def test_run_method_dispatches_every_family(tmp_path):
    M, X = mentions()
    j, _ = judge(tmp_path)
    bge = {"algorithm": "online_best", "threshold": 0.75, "same_article": False}
    assert partition(inference.run_method("bge", M, bge, X)[0]) == [{"m1", "m2", "m3"}, {"m4", "m5"}]
    assert partition(inference.run_method("bge_pairs", M, {}, X, j)[0]) == TRUTH
    assert partition(inference.run_method("bge_cluster_hybrid", M, {}, X, j)[0]) == TRUTH
    assert partition(inference.run_method("llm_batch", M, {"batch": 2}, None, j)[0]) == TRUTH


def test_sequential_hybrid_asks_only_in_the_uncertain_band(tmp_path):
    M, X = mentions()
    j, calls = judge(tmp_path)
    out, st = inference.run_method("bge_hybrid", M, HYBRID_CFG, X, j)
    assert partition(out) == TRUTH and len(calls) == 1
    assert st["routes"] == {"auto_new": 2, "auto_accept": 2, "judge": 1} and st["judge_share"] == 0.2


def test_sequential_hybrid_unusable_answer_starts_a_cluster(tmp_path):
    M, X = mentions(events={**EVENT, "m3": "A"})
    j, calls = judge(tmp_path, broken=2)
    out, st = inference.run_method("bge_hybrid", M, HYBRID_CFG, X, j)
    assert len(calls) == 2 and st["routes"]["judge_unusable"] == 1 and partition(out) == TRUTH


def test_sequential_llm_against_open_events(tmp_path):
    M, _ = mentions()
    j, calls = judge(tmp_path)
    out, st = inference.run_method("llm", M, {"batch": 2}, None, j)
    assert partition(out) == TRUTH and st["requests"] == 3 and st["repairs"] == 0
    assert "E1 (2 mentions)" in calls[1]


def test_sequential_llm_repairs_then_falls_back_to_singletons():
    M, _ = mentions()
    seen = []

    def ask(batch, reg, errs):
        seen.append(errs)
        ids = [m["mention_id"] for m in batch]
        return {"assignments": [{"mention_id": ids[0], "cluster": "E99"}, {"mention_id": "zz", "cluster": "NEW1"}]}
    out, st = llm.run(M, {"batch": 5}, ask)
    assert st["requests"] == 2 and st["repairs"] == 1 and st["repaired_to_singleton"] == 5 and len(set(out.values())) == 5
    assert any("unknown clusters: E99" in e for e in seen[1]) and any("unknown mentions: zz" in e for e in seen[1])


def test_sequential_llm_same_article_split():
    M, _ = mentions()
    for m in M:
        m["article_id"] = "same"
    ask = lambda batch, reg, errs: {"assignments": [{"mention_id": m["mention_id"], "cluster": "NEW1"} for m in batch]}  # noqa: E731
    out, st = llm.run(M, {"batch": 5, "same_article": True}, ask)
    assert st["same_article_splits"] == 4 and len(set(out.values())) == 5


def test_llm_check_reports_every_contract_error():
    assert llm.check(None, ["a"], set()) == ["assignments must be a list of objects"]
    assert llm.check({"assignments": [{"mention_id": 1}]}, ["a"], set()) == ["every assignment needs a string mention id"]
    errs = llm.check({"assignments": [{"mention_id": "a", "cluster": "E1"}, {"mention_id": "a", "cluster": "X"}]},
                     ["a", "b"], {"E1"})
    assert errs == ["missing mentions: b", "a mention is assigned twice",
                    "unknown clusters: X (use an open key or NEW1, NEW2, ...)"]


# ---- prompts, judge construction, encoder helpers ------------------------------------------------------------------------

def test_prompt_renderers_show_optional_fields_only_when_present():
    M, _ = mentions()
    block = P.mention_block(M[1], 8)
    assert "event_date=2026-10-11" in block[2] and block[-1] == "  evidence: Evidence"
    assert len(P.mention_block({**M[0], "event_type": None, "modality": None, "evidence": []}, 0)) == 2
    assert "reason" in P.pair_schema(True)["properties"]["decisions"]["items"]["required"]
    assert "reason" not in P.pair_schema(False)["properties"]["decisions"]["items"]["properties"]
    assert "20 words" in P.pair_system(True) and "20 words" not in P.pair_system(False)
    assert P.pair_check({"relation": "SAME_EVENT"}) is None and P.pair_check({"relation": "X"})
    assert P.label_check("event")({"event": "E1"}) is None and P.label_check("event")({"event": "x" * 41})
    assert P.tail([]) == [] and P.tail(["bad"])[-1] == "- bad"
    reg = [("E1", M[:4])]
    text = prompts_v2.llm_user(M[4:], reg, ["missing"])
    assert text.count("  - [") == 3 and "- missing" in text


def test_hybrid_check():
    assert prompts_v2.hybrid_check(None, ["C1"]) == ["decisions must be a list"]
    ok = {"decisions": [{"candidate": "C1", "relation": "SAME_EVENT", "reason": "r"}]}
    assert prompts_v2.hybrid_check(ok, ["C1"]) == []
    assert len(prompts_v2.hybrid_check({"decisions": [{"candidate": "C2", "relation": "MAYBE"}]}, ["C1"])) == 2


def test_make_judge_is_cache_only_unless_live(tmp_path, monkeypatch):
    a = SimpleNamespace(live=False, cache=str(tmp_path), budget=1.0, seed=7)
    j = inference.make_judge(a, {"max_output_tokens": 99})
    assert j.client is None and j.m["seed"] == 7 and j.m["max_output_tokens"] == 99

    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "proj")
    made = []
    vertex = lambda project, location="global": made.append(("vertex", project, location)) or "v"  # noqa: E731
    openapi = lambda project: made.append(("openapi", project)) or "o"                             # noqa: E731
    live = SimpleNamespace(live=True, cache=str(tmp_path), budget=1.0, seed=1)
    assert inference.make_judge(live, vertex_factory=vertex).client == "v"
    assert inference.make_judge(live, vertex_factory=vertex, model_override={"location": "us-east4"}).client == "v"
    ds = inference.make_judge(SimpleNamespace(**vars(live), judge_provider="deepseek"), openapi_factory=openapi)
    assert ds.client == "o" and ds.m["model"].startswith("deepseek")
    assert made == [("vertex", "proj", "global"), ("vertex", "proj", "us-east4"), ("openapi", "proj")]


def test_checkpoint_fingerprint_and_metadata_check(tmp_path):
    cp = tmp_path / "cp"
    (cp / "sub").mkdir(parents=True)
    (cp / "weights.bin").write_bytes(b"w")
    (cp / "sub" / "cfg.json").write_text("{}")
    fp = encoder.fingerprint(str(cp))
    (cp / "training.json").write_text("{\"report\": 1}")                     # reports do not change the fingerprint
    assert encoder.fingerprint(str(cp)) == fp and encoder.fingerprint(None).startswith(encoder.BASE["name"])
    (cp / "metadata.json").write_text(json.dumps({"variant": "desc", "checkpoint": fp}))
    inference.check_checkpoint(str(cp), "desc")
    with pytest.raises(SystemExit):
        inference.check_checkpoint(str(cp), "desc_title")
    (cp / "weights.bin").write_bytes(b"changed")
    with pytest.raises(SystemExit):
        inference.check_checkpoint(str(cp), "desc")


def test_embed_and_save_vectors(tmp_path):
    M, _ = mentions()

    class Model:
        def encode(self, texts, **kw):
            assert kw["normalize_embeddings"] and texts[0] == "Report on event-A | Title m1"
            return np.ones((len(texts), 3))
    X = encoder.embed(Model(), M, "desc_title")
    encoder.save_vectors(tmp_path / "v" / "vectors.npz", M, X, {"encoder": "fake"})
    info = json.loads((tmp_path / "v" / "vectors.json").read_text())
    assert info["rows"] == 5 and info["dim"] == 3 and info["encoder"] == "fake" and len(info["vectors_sha256"]) == 64
    assert list(np.load(tmp_path / "v" / "vectors.npz")["ids"]) == [m["mention_id"] for m in M]
    with pytest.raises(ValueError):
        encoder.text(M[0], "title")

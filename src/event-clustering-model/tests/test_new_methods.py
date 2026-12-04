"""Functional tests of the pair-based Hybrid and the batch Full LLM with deterministic mocks. They check mechanics (routing,
priority, constraints, scoping, coverage, interchangeability); they say nothing about clustering quality."""
import json
import math

import numpy as np
import pandas as pd
import pytest
from test_cli_judge import data  # noqa: F401  (fixture: 12 mentions in 3 groups, vectors, reference)

from trade_risk_event_clustering import encoder, mention, represent
from trade_risk_event_clustering_model import cli, io
from trade_risk_event_clustering.judge import BudgetStop, CacheMiss, Judge
from trade_risk_event_clustering.methods import hybrid_pairs, llm_batches


def mentions(descs):
    return mention.validate([{"mention_id": f"a{i}:m0", "article_id": f"a{i}", "mention_index": 0,
                              "crawl_time": f"2026-10-{i + 1:02d}T00:00:00Z", "description": d, "title": "t", "source": "s"}
                             for i, d in enumerate(descs)])


def blocks(user, header):
    """{mention id: description} of a MENTIONS/BATCH section."""
    out, lines = {}, user.split(header)[1].split("\n\n")[0].split("\n")
    for k, line in enumerate(lines):
        if line.startswith("  description: "):
            out[lines[k - 1].split(" | ")[0]] = line[len("  description: "):]
    return out


class Fake:
    """client(model, system, user, schema) answering by the group name before ':' in a description."""
    def __init__(self, pair_rel=None, omit=(), stage1=None, recon=None, limit_over=None, sep=":"):
        self.pair_rel, self.omit, self.stage1, self.recon, self.limit_over = pair_rel or {}, set(omit), stage1, recon, limit_over
        self.sep = sep
        self.calls = []

    def __call__(self, m, system, user, schema):
        self.calls.append(user)
        g = lambda d: d.split(self.sep)[0]                                                  # noqa: E731
        if "PAIRS" in user:
            D, rows = blocks(user, "MENTIONS\n"), []
            for line in user.split("PAIRS\n")[1].split("\n\n")[0].strip().split("\n"):
                pid, rest = line.split(": ")
                a, b = rest.split(" vs ")
                if pid in self.omit:
                    continue
                rows.append({"pair": pid, "relation": self.pair_rel.get(frozenset((D[a], D[b])),
                                                                         "SAME_EVENT" if g(D[a]) == g(D[b]) else "DIFFERENT_EVENT")})
            out = {"decisions": rows}
        elif "BATCH" in user:
            D = blocks(user, "BATCH\n")
            if self.limit_over and len(D) > self.limit_over:
                e = Exception("input token count exceeds the maximum")
                e.code = 400
                raise e
            out = {"assignments": [{"mention_id": i, "cluster": self.stage1(d)} for i, d in D.items()]}
        else:
            cl, rows = None, []
            for line in user.split("LOCAL CLUSTERS\n")[1].split("\n\n")[0].strip().split("\n"):
                if not line.startswith("  - "):
                    cl = line.split(" | ")[0]
                    rows.append([cl, None])
                elif rows[-1][1] is None:
                    rows[-1][1] = line.split(": ", 1)[1]
            out = {"assignments": [{"cluster": c, "event": self.recon(d)} for c, d in rows]}
        return {"text": json.dumps(out), "input_tokens": 100, "output_tokens": 20, "model_version": "f"}


def judge(tmp_path, fake, budget=5.0):
    return Judge(tmp_path / "cache", budget, fake)


# ---- pair-based Hybrid --------------------------------------------------------------------------------------------------

def unit(*angles):
    return np.array([[math.cos(math.radians(a)), math.sin(math.radians(a))] for a in angles])


def test_candidates_are_global_deduplicated_and_routed():
    ids = [f"m{i}" for i in range(4)]
    X = unit(0, 10, 80, 90)
    pairs = hybrid_pairs.candidate_pairs(ids, X, 1)                      # each mention's single nearest neighbour
    assert set(pairs) == {(0, 1), (2, 3)}                                # (0,1) found from both sides: one pair
    cfg = {"accept_hi": 0.85, "reject_lo": 0.70}
    assert [hybrid_pairs.route(s, cfg) for s in (0.9, 0.85, 0.7, 0.69)] == ["HIGH", "HIGH", "UNCERTAIN", "LOW"]
    assert len(hybrid_pairs.candidate_pairs(ids, X, 3)) == 6             # global: also later mentions and far pairs


def triangle(tmp_path, fake):
    # A=0 deg, B=36.9 (cos A-B .80 uncertain), C=41.4 (cos A-C .75 uncertain, cos B-C .997 high)
    M = mentions(["A:x", "B:x", "C:x"])
    return M, unit(0, 36.87, 41.41), judge(tmp_path, fake)


def test_same_priority_cannot_link_and_transitivity(tmp_path):
    rel = {frozenset(("A:x", "B:x")): "SAME_EVENT", frozenset(("A:x", "C:x")): "DIFFERENT_EVENT"}
    M, X, j = triangle(tmp_path, Fake(rel))
    lab, st = hybrid_pairs.run(M, X, {"k": 2}, j)
    assert lab["a0:m0"] == lab["a1:m0"] != lab["a2:m0"]                  # LLM SAME (A-B) merged before HIGH (B-C)
    D = st["tables"]["pair_decisions.parquet"]
    bc = D[(D.mention_a == "a1:m0") & (D.mention_b == "a2:m0")].iloc[0]
    assert (bc.route, bc.role, bc.outcome, bc.blocked_by) == ("HIGH", "merge_high", "rejected_cannot_link", "a0:m0|a2:m0")
    assert st["merges"] == {"same_merged": 1, "high_merged": 0, "rejected_cannot_link": 1, "already_together": 0}
    assert st["relations"]["DIFFERENT_EVENT"] == 1 and st["cannot_link"] == 1


def test_related_is_cannot_link_and_without_llm_high_merges(tmp_path):
    rel = {frozenset(("A:x", "C:x")): "RELATED_EVENT", frozenset(("A:x", "B:x")): "RELATED_EVENT"}
    M, X, j = triangle(tmp_path, Fake(rel))
    lab, st = hybrid_pairs.run(M, X, {"k": 2}, j)
    assert lab["a1:m0"] == lab["a2:m0"] != lab["a0:m0"] and st["cannot_link"] == 2
    M2, X2, j2 = triangle(tmp_path / "2", Fake())
    lab2, _ = hybrid_pairs.run(M2, X2, {"k": 2, "reject_lo": 0.9, "accept_hi": 0.9}, j2)      # nothing uncertain: no LLM call needed
    assert lab2["a1:m0"] == lab2["a2:m0"] != lab2["a0:m0"] and not j2.client.calls


def test_unresolved_pair_creates_no_constraint_and_is_counted(tmp_path):
    # the answer omits P0001 (A-B), twice: unresolved, never DIFFERENT. B-C stays HIGH, A-C judged SAME
    rel = {frozenset(("A:x", "C:x")): "SAME_EVENT"}
    M, X, j = triangle(tmp_path, Fake(rel, omit={"P0001"}))
    lab, st = hybrid_pairs.run(M, X, {"k": 2}, j)
    D = st["tables"]["pair_decisions.parquet"]
    assert D[D.pair == "P0001"].iloc[0].status == "unresolved" and st["unresolved_pairs"] == 1
    assert st["cannot_link"] == 0 and len(set(lab.values())) == 1          # no hard constraint came from the missing answer
    assert st["batch_judge"]["repairs"] == 1 and st["batch_judge"]["items_unresolved"] == 1


def test_deterministic_and_complete(tmp_path):
    out = []
    for n in range(2):
        M, X, j = triangle(tmp_path / str(n), Fake({frozenset(("A:x", "B:x")): "SAME_EVENT"}))
        lab, st = hybrid_pairs.run(M, X, {"k": 2}, j)
        out.append((lab, st["tables"]["pair_decisions.parquet"].to_dict("records")))
        assert set(lab) == {m["mention_id"] for m in M}
    assert out[0] == out[1]


def test_reason_is_optional(tmp_path):
    M, X, j = triangle(tmp_path, Fake())
    hybrid_pairs.run(M, X, {"k": 2, "reason": True}, j)
    assert "at most 20 words" not in "".join(j.client.calls)               # the instruction lives in the system prompt
    from trade_risk_event_clustering import prompts_batch as P
    assert "reason" not in P.pair_schema(False)["properties"]["decisions"]["items"]["properties"]
    assert "reason" in P.pair_schema(True)["properties"]["decisions"]["items"]["properties"]


# ---- batch Full LLM -----------------------------------------------------------------------------------------------------

G = lambda d: d.split(":")[0]                                                  # noqa: E731


def test_independent_batches_then_reconcile(tmp_path):
    M = mentions([f"g{i % 3}:{i}" for i in range(12)])
    f = Fake(stage1=lambda d: "L" + G(d), recon=lambda d: "E" + G(d))
    lab, st = llm_batches.run(M, {"batch": 4}, judge(tmp_path, f))
    assert len(set(lab.values())) == 3 and set(lab) == {m["mention_id"] for m in M}
    assert st["stage1"]["requests_logical_batches"] == 3 and st["stage1"]["local_clusters"] == 9   # "L0" of 3 requests: 3 clusters
    assert st["stage2"]["windows"] == 1 and st["reconciliation_complete"] is True
    assert not any("OPEN EVENTS" in c for c in f.calls)                        # no sequential registry


def test_request_local_labels_never_shared_after_split(tmp_path):
    M = mentions([f"g{i}:{i}" for i in range(4)])
    f = Fake(stage1=lambda d: "L1", recon=lambda d: "E" + d, limit_over=2)      # every request calls its mentions "L1"
    lab, st = llm_batches.run(M, {"batch": 4}, judge(tmp_path, f))
    assert st["stage1"]["batch_judge"]["splits"] == 1 and st["stage1"]["local_clusters"] == 2
    assert lab["a0:m0"] == lab["a1:m0"] != lab["a2:m0"] == lab["a3:m0"]         # halves not merged by the shared name "L1"


def test_repaired_answer_uses_only_the_repair_labels(tmp_path):
    M = mentions([f"g0:{i}" for i in range(2)])
    f = Fake(stage1=lambda d: "L1", recon=lambda d: "E1")
    real = f.__call__
    state = {"n": 0}

    def flaky(m, system, user, schema):
        r = real(m, system, user, schema)
        if "BATCH" in user and state["n"] == 0:
            state["n"] = 1
            rows = json.loads(r["text"])["assignments"][:1]                       # first answer misses a mention
            r["text"] = json.dumps({"assignments": rows})
        return r
    lab, st = llm_batches.run(M, {"batch": 2}, judge(tmp_path, flaky))
    assert st["stage1"]["batch_judge"]["repairs"] == 1 and st["stage1"]["unresolved_mentions"] == 0 and len(set(lab.values())) == 1


def test_unresolved_mention_becomes_recorded_singleton(tmp_path):
    M = mentions(["g0:a", "g0:b", "g1:c"])
    real = Fake(stage1=lambda d: "L" + G(d), recon=lambda d: "E" + G(d))

    def drop(m, system, user, schema):
        r = real(m, system, user, schema)
        if "BATCH" in user:
            rows = [x for x in json.loads(r["text"])["assignments"] if x["mention_id"] != "a1:m0"]
            r["text"] = json.dumps({"assignments": rows})
        return r
    lab, st = llm_batches.run(M, {"batch": 3}, judge(tmp_path, drop))
    assert st["stage1"]["unresolved_mentions"] == 1 and set(lab) == {m["mention_id"] for m in M}
    T = st["tables"]["local_clusters.parquet"]
    assert any(str(r).startswith("unresolved") for r in T.stage1_request)
    assert lab["a1:m0"] == lab["a0:m0"]                                          # stage 2 can still merge the singleton


def test_incomplete_reconciliation_is_reported(tmp_path):
    M = mentions([f"g{i}:{i}" for i in range(6)])
    f = Fake(stage1=lambda d: "L" + G(d), recon=lambda d: "E" + G(d))
    lab, st = llm_batches.run(M, {"batch": 6, "reconcile_window": 2}, judge(tmp_path, f))
    assert st["stage2"]["windows"] == 3 and st["reconciliation_complete"] is False     # windows never compared each other
    assert len(set(lab.values())) == 6


def test_offline_and_budget_protection(tmp_path):
    M = mentions(["g0:a", "g0:b"])
    f = Fake(stage1=lambda d: "L1", recon=lambda d: "E1")
    with pytest.raises(BudgetStop):
        llm_batches.run(M, {"batch": 2}, judge(tmp_path / "b", f, budget=0.0))
    llm_batches.run(M, {"batch": 2}, judge(tmp_path / "c", f))
    off = Judge(tmp_path / "c" / "cache", 0.0, None)
    lab, _ = llm_batches.run(M, {"batch": 2}, off)                                # replays from the cache, no client
    assert len(set(lab.values())) == 1
    with pytest.raises(CacheMiss):
        llm_batches.run(mentions(["g9:z", "g9:y"]), {"batch": 2}, off)


# ---- integration through the CLI ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("method,conf", [
    ("bge_pairs", {"k": 11, "accept_hi": 2.0, "reject_lo": -1.0, "pair_batch": 7, "variant": "desc"}),
    ("llm_batch", {"batch": 5})])
def test_cli_end_to_end_unified_output(data, method, conf, monkeypatch):      # noqa: F811
    grp = lambda d: d.split(" ")[0]                                               # noqa: E731  fixture text: "group1 report 4"
    fake = Fake(stage1=lambda d: "L" + grp(d), recon=lambda d: "E" + grp(d), sep=" ")
    monkeypatch.setattr(cli, "vertex", lambda p: fake)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "p")
    (data / "c.json").write_text(json.dumps(conf))
    args = ["--data", str(data), "cluster", "--method", method, "--partition", "validation", "--config", str(data / "c.json"),
            "--out", str(data / "out"), "--cache", str(data / "cache"), "--budget", "5"]
    args += ["--vectors", str(data / "v.npz")] if method == "bge_pairs" else []
    cli.main(args + ["--live"])
    run, m = io.current(data / "out")
    A = pd.read_parquet(run / "assignments.parquet")
    assert list(A.columns)[:2] == ["mention_id", "cluster_id"] and len(A) == 12 and A.cluster_id.nunique() == 3
    assert m["method"] == method and m["prompt_version"] == "batch-cluster-v1" and m["judge"]["calls"] > 0
    assert ("pair_decisions.parquet" if method == "bge_pairs" else "local_clusters.parquet") in m["outputs"]
    if method == "llm_batch":
        assert m["stats"]["reconciliation_complete"] is True and m["config"]["max_output_tokens"] == 16384
    cli.main(["--data", str(data), "evaluate", "--run", str(data / "out"), "--partition", "validation",
              "--reference", str(data / "ref")])
    r = json.loads(next((data / "out").glob("eval.*.json")).read_text())
    assert r["primary"]["b3_f1"] == 1 and r["method"] == method                  # mechanics only, not a quality claim
    cli.main(args)                                                                # offline replay from the cache
    assert io.current(data / "out")[1]["judge"].get("calls", 0) == 0


def test_checkpoint_is_configuration_not_code(data, tmp_path, monkeypatch):      # noqa: F811
    class Enc:
        def __init__(self, shift):
            self.shift = shift

        def encode(self, texts, **kw):
            return np.array([np.eye(3)[int(t.split("group")[1][0])] for t in texts], dtype="float32")
    ckpt = tmp_path / "tuned"
    ckpt.mkdir()
    (ckpt / "weights.bin").write_bytes(b"w")
    (ckpt / "metadata.json").write_text(json.dumps({"variant": "desc", "checkpoint": encoder.fingerprint(str(ckpt))}))
    monkeypatch.setattr(encoder, "load", lambda c=None: Enc(1 if c else 0))
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "p")
    monkeypatch.setattr(cli, "vertex", lambda p: (lambda *a: (_ for _ in ()).throw(AssertionError("no LLM expected"))))
    (data / "c.json").write_text(json.dumps({"k": 11, "accept_hi": 0.9, "reject_lo": 0.9}))     # nothing uncertain: no LLM
    base = ["--data", str(data), "cluster", "--partition", "validation", "--config", str(data / "c.json"), "--live",
            "--budget", "1", "--cache", str(data / "cache"), "--vector-cache", str(data / "vec")]
    cli.main(base + ["--method", "bge_pairs", "--out", str(data / "m3")])
    cli.main(base + ["--method", "finetuned_bge_pairs", "--checkpoint", str(ckpt), "--out", str(data / "m5")])
    (_, a), (_, b) = io.current(data / "m3"), io.current(data / "m5")
    assert a["checkpoint"] != b["checkpoint"]
    assert a["clusters"] == b["clusters"] == 3 and a["stats"]["routes"] == b["stats"]["routes"]
    assert len(list((data / "vec").glob("*.npz"))) == 2                      # one content-keyed vector file per encoder identity
    cli.main(base + ["--method", "bge_pairs", "--out", str(data / "m3b")])       # cache hit: no model needed
    assert len(list((data / "vec").glob("*.npz"))) == 2


# ---- tracking and aggregate budget --------------------------------------------------------------------------------------

def _cli_args(data, method, out, extra=()):
    return ["--data", str(data), "cluster", "--method", method, "--partition", "validation", "--config", str(data / "c.json"),
            "--out", str(data / out), "--cache", str(data / "cache"), "--vectors", str(data / "v.npz"), "--live", *extra]


def test_manifest_tracking_fields_and_aggregate_ledger(data, monkeypatch):      # noqa: F811
    fake = Fake(stage1=None, recon=None, sep=" ")
    monkeypatch.setattr(cli, "vertex", lambda p: fake)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "p")
    (data / "c.json").write_text(json.dumps({"k": 11, "accept_hi": 2.0, "reject_lo": -1.0, "pair_batch": 7}))
    ledger = data / "ledger.jsonl"
    io.ledger_book(ledger, {"step": "earlier", "usd": 0.15})
    with pytest.raises(BudgetStop):                                      # cap 0.2 - 0.15 already spent < worst case of one call
        cli.main(_cli_args(data, "bge_pairs", "o1", ["--budget", "0.2", "--ledger", str(ledger)]))
    assert json.loads(ledger.read_text().splitlines()[-1])["status"] == "failed"
    cli.main(_cli_args(data, "bge_pairs", "o2", ["--budget", "1.0", "--ledger", str(ledger), "--experiment-id", "exp-1"]))
    _, m = io.current(data / "o2")
    assert m["experiment_id"] == "exp-1" and m["n_mentions"] == 12 and m["assignment_coverage"] == 1.0
    assert m["budget"]["aggregate_cap_usd"] == 1.0 and m["budget"]["spent_before_usd"] == pytest.approx(0.15)
    assert m["budget"]["run_limit_usd"] == pytest.approx(0.85)
    assert m["git"].keys() >= {"commit"} and m["representation_version"] == "mention-text-v1"
    assert m["judge"]["calls"] > 0 and m["judge"]["retries"] == 0 and m["judge"]["llm_seconds_total"] >= 0 and m["cost_method"]
    assert m["singleton_clusters"] == 0 and m["unresolved"] == {"pairs": 0} and m["stats"]["batch_judge"]["logical_batches"] >= 1
    assert io.ledger_spent(ledger) == pytest.approx(0.15 + m["judge"]["usd"])


def test_limit_makes_a_bounded_run_on_its_own_population(data, monkeypatch):      # noqa: F811
    monkeypatch.setattr(cli, "vertex", lambda p: Fake(sep=" "))
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "p")
    (data / "c.json").write_text(json.dumps({"k": 5, "accept_hi": 0.9, "reject_lo": 0.9}))
    cli.main(["--data", str(data), "cluster", "--method", "bge_pairs", "--partition", "validation", "--config", str(data / "c.json"),
              "--out", str(data / "s"), "--cache", str(data / "cache"), "--vectors", str(data / "v.npz"), "--limit", "5"])
    _, m = io.current(data / "s")
    full = io.mentions(data / "events" / "identity_v2", "validation")[1]["mention_ids_sha256"]
    assert m["smoke_limit"] == 5 and m["n_mentions"] == 5 and m["mention_ids_sha256"] != full


def test_embedding_cache_status_in_manifest(data, tmp_path, monkeypatch):      # noqa: F811
    class Enc:
        def encode(self, texts, **kw):
            return np.array([np.eye(3)[int(t.split("group")[1][0])] for t in texts], dtype="float32")
    monkeypatch.setattr(encoder, "load", lambda c=None: Enc())
    (data / "c.json").write_text(json.dumps({"algorithm": "average", "threshold": 0.5, "same_article": False}))
    base = ["--data", str(data), "cluster", "--method", "bge", "--partition", "validation", "--config", str(data / "c.json"),
            "--vector-cache", str(data / "vec")]
    cli.main(base + ["--out", str(data / "a")])
    cli.main(base + ["--out", str(data / "b")])
    ea, eb = io.current(data / "a")[1]["embedding"], io.current(data / "b")[1]["embedding"]
    assert ea["cache_hit"] is False and eb["cache_hit"] is True and eb["original_seconds"] == ea["seconds"] and eb["seconds"] == 0.0


# ---- Hybrid V2 (cluster-level) ------------------------------------------------------------------------------------------

from trade_risk_event_clustering.methods import embedding, hybrid_clusters  # noqa: E402

V2 = {"algorithm": "online_best", "threshold": 0.9, "same_article": False, "k": 10, "accept_hi": 0.85, "reject_lo": 0.70, "batch": 2}


def v2_case(tmp_path):
    """BGE puts a0(X) and a1(Y) together by mistake, a2(X) alone; a3, a4 (Z) form a confident pair far from everything."""
    M = mentions(["X:0", "Y:1", "X:2", "Z:3", "Z:4"])
    X = unit(0, 3, 40, 90, 92)
    fake = Fake(stage1=lambda d: "L" + d.split(":")[0], recon=lambda d: "E" + d.split(":")[0])
    return M, X, fake, judge(tmp_path, fake)


def test_v2_routes_whole_affected_clusters_and_llm_splits_and_merges(tmp_path):
    M, X, fake, j = v2_case(tmp_path)
    initial = embedding.run(M, X, {**V2})
    assert initial["a0:m0"] == initial["a1:m0"] != initial["a2:m0"] and initial["a3:m0"] == initial["a4:m0"]
    lab, st = hybrid_clusters.run(M, X, V2, j)
    seen = {x.split(" | ")[0] for c in fake.calls for x in c.split("\n") if x.startswith("a")}
    assert seen == {"a0:m0", "a1:m0", "a2:m0"}              # both affected clusters in full: a1 is sent although only its cluster mates are pair endpoints
    assert lab["a0:m0"] == lab["a2:m0"] != lab["a1:m0"]      # split a0 from a1, merge a2 into a0's event
    assert lab["a3:m0"] == lab["a4:m0"] == initial["a3:m0"]  # unaffected cluster unchanged, id included
    r = st["routing"]
    assert (r["routed_mentions"], r["affected_clusters"], r["unaffected_clusters"], r["initial_clusters"]) == (3, 2, 1, 3)
    assert set(lab) == {m["mention_id"] for m in M} and r["final_clusters"] == 3
    T = st["tables"]["cluster_routing.parquet"]
    assert T[T.affected].mention_id.tolist() == ["a0:m0", "a1:m0", "a2:m0"] and "local_clusters.parquet" in st["tables"]
    assert st["reconciliation_complete"] is True and st["stage1"]["unresolved_mentions"] == 0


def test_v2_uncertainty_inside_one_cluster_still_routes_it(tmp_path):
    M = mentions(["X:0", "X:1", "Y:2"])
    X = unit(0, 10, 100)                                     # a0-a1 cosine .985 (HIGH), a2 far: nothing uncertain
    fake = Fake(stage1=lambda d: "L" + d.split(":")[0], recon=lambda d: "E" + d.split(":")[0])
    lab, st = hybrid_clusters.run(M, X, {**V2, "threshold": 0.7, "accept_hi": 0.99, "reject_lo": 0.9}, judge(tmp_path, fake))
    r = st["routing"]                                        # a0-a1 cosine .985 is now uncertain AND inside one BGE cluster
    assert r["uncertain_pairs_inside_one_cluster"] == 1 and r["routed_mentions"] == 2 and r["unaffected_clusters"] == 1


def test_v2_without_uncertain_pairs_is_exactly_bge_and_calls_no_llm(tmp_path):
    M, X, fake, j = v2_case(tmp_path)
    lab, st = hybrid_clusters.run(M, X, {**V2, "reject_lo": 0.99, "accept_hi": 0.99}, j)
    assert lab == embedding.run(M, X, V2) and not fake.calls and st["routing"]["routed_mentions"] == 0


def test_v2_reuses_bge_and_full_llm_code(tmp_path, monkeypatch):
    M, X, fake, j = v2_case(tmp_path)
    calls = []
    real_e, real_l = embedding.run, llm_batches.run
    monkeypatch.setattr(embedding, "run", lambda *a, **k: calls.append("bge") or real_e(*a, **k))
    monkeypatch.setattr(llm_batches, "run", lambda *a, **k: calls.append("llm") or real_l(*a, **k))
    hybrid_clusters.run(M, X, V2, j)
    assert calls == ["bge", "llm"]


def test_v2_deterministic(tmp_path):
    out = []
    for n in range(2):
        M, X, fake, j = v2_case(tmp_path / str(n))
        lab, st = hybrid_clusters.run(M, X, V2, j)
        out.append((lab, st["routing"]))
    assert out[0] == out[1]


def test_v2_cli_pretrained_and_finetuned_checkpoint(data, tmp_path, monkeypatch):      # noqa: F811
    class Enc:
        def encode(self, texts, **kw):
            return np.array([np.eye(3)[int(t.split("group")[1][0])] for t in texts], dtype="float32")
    ckpt = tmp_path / "tuned"
    ckpt.mkdir()
    (ckpt / "w.bin").write_bytes(b"w")
    (ckpt / "metadata.json").write_text(json.dumps({"variant": "desc", "checkpoint": encoder.fingerprint(str(ckpt))}))
    monkeypatch.setattr(encoder, "load", lambda c=None: Enc())
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "p")
    fake = Fake(stage1=lambda d: "L" + d.split(" ")[0], recon=lambda d: "E" + d.split(" ")[0], sep=" ")
    monkeypatch.setattr(cli, "vertex", lambda p: fake)
    (data / "c.json").write_text(json.dumps({"algorithm": "average", "threshold": 0.5, "same_article": False, "k": 11,
                                             "accept_hi": 0.9, "reject_lo": 0.2, "batch": 4}))
    base = ["--data", str(data), "cluster", "--partition", "validation", "--config", str(data / "c.json"), "--live",
            "--budget", "1", "--cache", str(data / "cache"), "--vector-cache", str(data / "vec")]
    cli.main(base + ["--method", "bge_cluster_hybrid", "--out", str(data / "p")])
    cli.main(base + ["--method", "finetuned_bge_cluster_hybrid", "--checkpoint", str(ckpt), "--out", str(data / "f")])
    (rp, a), (rf, b) = io.current(data / "p"), io.current(data / "f")
    assert a["clusters"] == b["clusters"] == 3 and a["checkpoint"] != b["checkpoint"] and a["prompt_version"] == "batch-cluster-v1"
    assert "cluster_routing.parquet" in a["outputs"] and a["stats"]["routing"]["routed_mentions"] >= 0
    cli.main(["--data", str(data), "evaluate", "--run", str(data / "p"), "--partition", "validation", "--reference", str(data / "ref")])
    assert json.loads(next((data / "p").glob("eval.*.json")).read_text())["primary"]["b3_f1"] == 1


# ---- Hybrid V2, selective mention routing (design revision) -------------------------------------------------------------

SEL = {**V2, "routing": "mention", "threshold": 0.9}


def sel_case(tmp_path, m_desc="X:5"):
    """BGE: C1 = {a0, a1, a2'=m} (a1 is Y by mistake), C2 = {a3}. Uncertain pairs only touch a0, a1, a3; m is HIGH to a0/a1, LOW to a3."""
    M = mentions(["X:0", "Y:1", m_desc, "X:2"])
    X = unit(0, 3, -25, 40)
    fake = Fake(stage1=lambda d: "L" + d.split(":")[0], recon=lambda d: "E" + d.split(":")[0])
    return M, X, fake, judge(tmp_path, fake)


def seen_ids(fake):
    return {x.split(" | ")[0] for c in fake.calls for x in c.split("\n") if x.startswith("a")}


def test_sel_routes_only_pair_endpoints_not_their_clusters(tmp_path):
    M, X, fake, j = sel_case(tmp_path)
    initial = embedding.run(M, X, SEL)
    assert initial["a0:m0"] == initial["a1:m0"] == initial["a2:m0"] != initial["a3:m0"]
    r = hybrid_clusters.route(M, X, {**hybrid_clusters.DEFAULTS, **SEL})
    assert [m["mention_id"] for m in r["routed"]] == ["a0:m0", "a1:m0", "a3:m0"]          # a2 is a cluster mate, not an endpoint
    assert len(hybrid_clusters.route(M, X, {**hybrid_clusters.DEFAULTS, **SEL, "routing": "cluster"})["routed"]) == 4


def test_sel_llm_splits_and_a_confirmed_cluster_merge_needs_representatives(tmp_path):
    M, X, fake, j = sel_case(tmp_path)
    lab, st = hybrid_clusters.run(M, X, SEL, j)
    assert set(lab) == {m["mention_id"] for m in M} and len(lab) == 4                        # one assignment per mention
    assert lab["a0:m0"] == lab["a2:m0"] == lab["a3:m0"] != lab["a1:m0"]                       # a1 split off; unrouted a2 stays with its cluster
    r = st["routing"]["reconcile"]
    assert (r["cross_cluster_proposals"], r["cluster_merges_confirmed"], r["split_off_groups"]) == (1, 1, 1)
    assert "a2:m0" in seen_ids(fake)                                                         # the representatives include an unrouted member
    assert st["routing"]["routed_mentions"] == 3 and st["routing"]["routing"] == "mention"


def test_sel_a_local_same_alone_does_not_merge_two_whole_clusters(tmp_path):
    M, X, fake, j = sel_case(tmp_path, m_desc="W:5")                                         # the cluster's representatives disagree
    lab, st = hybrid_clusters.run(M, X, SEL, j)
    assert lab["a3:m0"] != lab["a0:m0"] and lab["a0:m0"] == lab["a2:m0"] != lab["a1:m0"]
    assert st["routing"]["reconcile"]["cluster_merges_confirmed"] == 0


def test_sel_unrouted_clusters_keep_their_ids_and_no_confirmation_round_without_proposals(tmp_path, monkeypatch):
    M = mentions(["X:0", "Y:1", "Z:3", "Z:4"])
    X = unit(0, 3, 90, 92)                                                                   # a0-a1 HIGH, Z pair far away: nothing uncertain
    fake = Fake(stage1=lambda d: "L" + d.split(":")[0], recon=lambda d: "E" + d.split(":")[0])
    lab, st = hybrid_clusters.run(M, X, {**SEL, "reject_lo": 0.99, "accept_hi": 0.99}, judge(tmp_path, fake))
    assert lab == embedding.run(M, X, SEL) and not fake.calls
    calls = []
    real = llm_batches.run
    monkeypatch.setattr(llm_batches, "run", lambda *a, **k: calls.append(1) or real(*a, **k))
    M, X, fake, j = sel_case(tmp_path / "x")
    hybrid_clusters.run(M, X, SEL, j)
    assert len(calls) == 2                                                                   # selective LLM clustering + ONE confirmation round, no loop


def test_sel_deterministic_and_default_is_the_original_cluster_routing(tmp_path):
    out = []
    for n in range(2):
        M, X, fake, j = sel_case(tmp_path / str(n))
        lab, st = hybrid_clusters.run(M, X, SEL, j)
        out.append((lab, st["routing"]))
    assert out[0] == out[1] and hybrid_clusters.DEFAULTS["routing"] == "cluster"

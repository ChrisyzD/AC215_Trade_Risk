"""Sharded annotation of one partition (the Policy Test reference), offline with fake annotators: the split assigns every required
pair and anchor exactly once, a fallback takes over exactly what a shard left unanswered, diagnostics and closure work on the merged
global labels, and the unified reference keeps the provenance of every label."""

import pandas as pd
import pytest
from test_event_identity_extension import PCFG, Oracle, men

from trade_risk_processor.event_identity import config as cfg
from trade_risk_processor.event_identity import reconcile, refbuild, reference, shards

DAY = "20261116"                                           # a test day
NAMES = ("a1", "a2")


class Counting(Oracle):
    """Oracle that records which request (anchor + candidate descriptions) it answered."""

    def __init__(self, truth, wrong=frozenset()):
        super().__init__(truth)
        self.asked = []
        self.wrong = wrong

    def create(self, b):
        self.asked.append(b["contents"])
        return super().create(b)


@pytest.fixture
def split_root(tmp_path, monkeypatch):
    truth, M = {}, []
    for i in range(30):
        e = i % 7
        d = f"Country{e} imposes {10 + e} percent duty on product{e} report {i}"
        truth[d] = e
        M.append(men(f"a{i:02d}", 0, d, DAY, "test", title=f"Product{e} duty news {i}"))
    M.sort(key=lambda m: (m["crawl_time"], m["article_id"]))
    monkeypatch.setattr(reference.mentions, "load", lambda root=None: (M, {"run_id": "r"}))
    monkeypatch.setattr(cfg, "PROVIDERS", {"a1": PCFG | {"family": "x", "model": "m1"}, "a2": PCFG | {"family": "y", "model": "m2"}})
    monkeypatch.setattr(cfg, "SUPPLEMENTAL_PROVIDERS", {"a3": PCFG | {"family": "z", "model": "m3"}})
    monkeypatch.setattr(shards, "TAG", "t")
    ids = [m["id"] for m in M]
    plan = reference.make_plan("t", ids, ids, {"a1": {"cap_usd": 5.0, "role": "full"}, "a2": {"cap_usd": 5.0, "role": "full"}},
                               [], 0.2, "test", tmp_path, {"run_id": "r"})
    for a, c in {"a1": Oracle(truth), "a2": Oracle(truth)}.items():
        with reference.scope_budget(plan, a, tmp_path) as b:
            assert reference.make_engine(plan, a, tmp_path, True, b, c).run(reference.catalog_items(M), "catalog")["complete"]
    reference.freeze_candidates("t", tmp_path)
    return tmp_path, M, truth, plan


def run_shard(monkeypatch, root, mid, shard, client, limit=None):
    monkeypatch.setattr(shards.providers, "make", lambda name, p: client)
    return shards.run(root, mid, shard, True, 5.0, 1, limit)


def test_split_assigns_every_required_pair_and_anchor_once_and_is_deterministic(split_root):
    root, M, truth, plan = split_root
    man = shards.build_split(root, "t1", "test", NAMES, (0.5, 0.5), seed="s1")
    assert shards.build_split(root, "t1", "test", NAMES, (0.5, 0.5), seed="s1")["manifest_sha256"] == man["manifest_sha256"]
    other = shards.build_split(root, "t-other", "test", NAMES, (0.5, 0.5), seed="s2", write=False)
    assert other["manifest_sha256"] != man["manifest_sha256"]                         # the seed matters
    C = reference.candidate_table("t", root)
    req = shards.required_pairs(plan, M, C, "test")
    flat = [reconcile.key(x["anchor"], c) for s in man["shards"].values() for x in s["items"] for c in x["candidates"]]
    assert len(flat) == len(set(flat)) == len(req) == man["required_pairs"] and set(flat) == req
    anchors = {}
    for n, s in man["shards"].items():
        for x in s["items"]:
            assert anchors.setdefault(x["anchor"], n) == n                         # an anchor never spans two shards
    assert set(anchors) == set(plan["anchors"])                                      # every anchor has a request
    pairs = {n: s["pairs"] for n, s in man["shards"].items()}
    assert abs(pairs["a1"] - pairs["a2"]) <= max(pairs.values()) * 0.25 and min(pairs.values()) > 0
    for n in NAMES:                                                                  # rebuilt requests equal the manifest
        assert [i["id"] for i in shards.shard_items(plan, M, shards.load_manifest(root, "t1"), n)] == [x["id"] for x in man["shards"][n]["items"]]
    with pytest.raises(SystemExit, match="frozen"):
        shards.build_split(root, "t1", "test", NAMES, (0.9, 0.1), seed="s1")
    assert man["balance"]["page_date"] is not None


def test_a_shard_never_sees_the_mentions_it_is_denied(split_root):
    root, M, truth, plan = split_root
    deny = {"a2": {M[0]["id"], M[5]["id"]}}
    man = shards.build_split(root, "t-deny", "test", NAMES, (0.5, 0.5), seed="s1", deny=deny)
    for x in man["shards"]["a2"]["items"]:
        assert not ({x["anchor"], *x["candidates"]} & deny["a2"])
    flat = [reconcile.key(x["anchor"], c) for s in man["shards"].values() for x in s["items"] for c in x["candidates"]]
    assert len(flat) == len(set(flat)) == man["required_pairs"]                      # still every pair exactly once
    assert man["denied_mentions"] == {"a2": 2}


def test_split_refuses_a_partition_that_already_has_labels(split_root, monkeypatch):
    root, M, truth, plan = split_root
    with reference.scope_budget(plan, "a1", root) as b:                              # an answer of the plan's own annotator exists
        reference.annotate(plan, "a1", M, reference.candidate_table("t", root),
                           reference.make_engine(plan, "a1", root, True, b, Counting(truth)), part="test")
    with pytest.raises(SystemExit, match="already has"):
        shards.build_split(root, "t9", "test", NAMES, (0.5, 0.5), write=False)


def test_fallback_takes_exactly_the_unanswered_requests_and_nothing_is_asked_twice(split_root, monkeypatch):
    root, M, truth, plan = split_root
    man = shards.build_split(root, "t1", "test", NAMES, (0.5, 0.5))
    c1, c2, c3 = Counting(truth), Counting(truth), Counting(truth)
    run_shard(monkeypatch, root, "t1", "a1", c1)
    run_shard(monkeypatch, root, "t1", "a2", c2, limit=2)                           # the usage limit is reached after two requests
    before = shards.diagnostics(root, ["t1"])
    assert before["unanswered_requests"] == man["shards"]["a2"]["requests"] - 2 and before["missing_required"] > 0
    fb = shards.build_fallback(root, "t1-fb", "t1", "a2", "a3")
    done = {i["id"] for i in shards.shard_items(plan, M, man, "a2") if {r["status"] for r in shards.engine_for(
        plan, root, "t1", "a2", False, reference.NoBudget()).item(i)} == {"ok"}}
    moved = set(fb["moved_request_ids"])
    assert not moved & done and moved | done == {x["id"] for x in man["shards"]["a2"]["items"]}   # no gap, no overlap
    assert fb["base_manifest"]["manifest_sha256"] == man["manifest_sha256"] and fb["round"] == 0
    run_shard(monkeypatch, root, "t1-fb", "a3", c3)
    d = shards.diagnostics(root, ["t1", "t1-fb"])
    assert d["missing_required"] == 0 and d["unanswered_requests"] == 0 and d["pairs_answered_more_than_once"] == 0
    assert d["judged_required"] == d["required_pairs"] == man["required_pairs"] and d["labels_outside_required"] == 0
    assert d["anchors_with_validity"] == len(plan["anchors"])
    assert len(c1.asked) + len(c2.asked) + len(c3.asked) == sum(s["requests"] for s in man["shards"].values())
    assert set(c3.asked).isdisjoint(c2.asked)                                         # the fallback never repeats an answered request
    # the base manifest is untouched and the labels carry who answered them
    assert shards.load_manifest(root, "t1")["manifest_sha256"] == man["manifest_sha256"]
    mg = shards.merged(root, ["t1", "t1-fb"])
    who = {(lab["provider"], lab["manifest_id"]) for labs in mg["labels"].values() for lab in labs}
    assert who == {("a1", "t1"), ("a2", "t1"), ("a3", "t1-fb")}


def test_closure_runs_on_the_merged_labels_and_finds_contradictions(split_root, monkeypatch):
    root, M, truth, plan = split_root
    man = shards.build_split(root, "t1", "test", NAMES, (0.5, 0.5))
    run_shard(monkeypatch, root, "t1", "a1", Counting(truth))
    with pytest.raises(SystemExit, match="unanswered"):                              # no closure on a partial first pass
        shards.build_closure(root, "t1-c1", ["t1"], "test", NAMES, (0.5, 0.5))
    run_shard(monkeypatch, root, "t1", "a2", Counting(truth))
    d = shards.diagnostics(root, ["t1"])
    assert d["contradictory_components"] == 0 and d["missing_required"] == 0
    # a gap: A~B (one shard's answer) and B~C (the other's) are SAME while A~C was never asked; the closure must ask exactly that pair
    mg = shards.merged(root, ["t1"])
    labels = {k: v for k, v in mg["labels"].items()}
    ev = {}
    for m in M:
        ev.setdefault(truth[m["description"]], []).append(m["id"])
    trio = next(v for v in ev.values() if len(v) >= 3)[:3]
    a, b, c = trio
    gap = reconcile.key(a, c)
    labels.pop(gap, None)
    for k in (reconcile.key(a, b), reconcile.key(b, c)):
        labels[k] = [{**labels.get(k, [{}])[0], "relation": "SAME_EVENT", "reason": "x", "provider": "a1" if k == reconcile.key(a, b) else "a2",
                      "model": "m", "manifest_id": "t1", "prompt_version": "p", "guideline": "g", "round": 0, "source": "candidate_pass"}]
    monkeypatch.setattr(shards, "merged", lambda *x, **k: {**mg, "labels": labels})
    cl = shards.build_closure(root, "t1-c1", ["t1"], "test", NAMES, (0.5, 0.5))
    asked = [reconcile.key(x["anchor"], q) for s in cl["shards"].values() for x in s["items"] for q in x["candidates"]]
    assert gap in asked and len(asked) == len(set(asked)) == cl["closure_pairs"] and not set(asked) & set(labels)
    assert cl["round"] == 1 and cl["base"][0]["manifest_id"] == "t1" and cl["computed_on"].startswith("merged labels")
    # a contradiction: SAME on A~B, SAME on B~C, UNRELATED on A~C -> a contradictory component is reported
    labels[gap] = [{**labels[reconcile.key(a, b)][0], "relation": "UNRELATED"}]
    d = shards.diagnostics(root, ["t1"])
    assert d["contradictory_components"] >= 1 and d["contradicting_pairs"] >= 1


def test_unified_reference_keeps_provenance_and_is_never_overwritten(split_root, monkeypatch):
    root, M, truth, plan = split_root
    man = shards.build_split(root, "t1", "test", NAMES, (0.5, 0.5))
    run_shard(monkeypatch, root, "t1", "a1", Counting(truth))
    run_shard(monkeypatch, root, "t1", "a2", Counting(truth), limit=3)
    with pytest.raises(SystemExit, match="unanswered"):                              # incomplete: nothing is published
        refbuild.export_shards(root, ["t1"], "ex1", allow_test=True)
    with pytest.raises(SystemExit, match="sealed"):
        refbuild.export_shards(root, ["t1"], "ex1")
    shards.build_fallback(root, "t1-fb", "t1", "a2", "a3")
    run_shard(monkeypatch, root, "t1-fb", "a3", Counting(truth))
    out = refbuild.export_shards(root, ["t1", "t1-fb"], "ex1", allow_test=True)
    d = f"{out['path']}/runs/{out['run_id']}"
    A, P = pd.read_parquet(f"{d}/assignments.parquet"), pd.read_parquet(f"{d}/constraints.parquet")
    assert set(A["mention_id"]) == {m["id"] for m in M} and set(A["annotator"]) == {"unified"}
    direct = P[P["directness"] == "direct"]
    assert direct[refbuild.PROVENANCE].notna().all().all() and len(direct) == man["required_pairs"]
    assert set(direct["provider"]) == {"a1", "a2", "a3"} and set(direct["manifest_id"]) == {"t1", "t1-fb"}
    assert (direct["round"] == "0").all() and set(direct["model"]) == {"m1", "m2", "m3"} and direct["prompt_version"].notna().all()
    by = {m["id"]: m for m in M}                                                     # the truth is recovered
    ev = dict(zip(A["mention_id"], A["reference_event_id"]))
    for i in ev:
        for j in ev:
            if i < j and ev[i] and ev[j]:
                assert (ev[i] == ev[j]) == (truth[by[i]["description"]] == truth[by[j]["description"]])
    again = refbuild.export_shards(root, ["t1", "t1-fb"], "ex1", allow_test=True)     # same content: the same published run
    assert again["run_id"] == out["run_id"]

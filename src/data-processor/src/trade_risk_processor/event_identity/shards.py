"""Mutually exclusive provider shards for the remaining Train pairs of reference v2 (execution layer, outside the plan).

The frozen plan, its caches and ledgers are untouched. The manifest assigns every still-unlabeled Train pair (the union over
the plan's annotators of the pairs in scope) to exactly one shard, through exactly one anchor, so no two paid requests of
two providers ask for the same pair. A shard runs its own engine: its own cache, ledger scope, status and failed-items files
under <reference>/shards/<manifest id>/<shard>/. There is no closure round: closure pairs are a later, explicit step.

    python -m trade_risk_processor.event_identity.shards build --weights grok=0.3,argon=0.7
    python -m trade_risk_processor.event_identity.shards run --shard argon --cap 40 [--live] [--limit N]
    python -m trade_risk_processor.event_identity.shards status | merge
"""

import argparse
import hashlib
import json
import threading
import time
from collections import defaultdict
from pathlib import Path

import pandas as pd

from trade_risk_processor.event_identity import config as cfg
from trade_risk_processor.event_identity import cohort, engine, providers, reconcile, reference
from trade_risk_processor.event_identity import prompts
from trade_risk_processor.event_identity.budget import Budget, rows as ledger_rows

SCHEMA = "event-identity-train-shards-v1"
PART = "train"
TAG = "v2"


def shards_home(root: Path, mid: str | None = None) -> Path:
    h = reference.home(TAG, root) / "shards"
    return h / mid if mid else h


def provider_cfg(plan: dict, name: str) -> dict:
    """A shard's provider: the frozen plan's own config, else a supplemental provider outside the plan (never added to it)."""
    if name in plan["providers"]:
        return plan["providers"][name]
    if name in cfg.SUPPLEMENTAL_PROVIDERS:
        return cfg.SUPPLEMENTAL_PROVIDERS[name]
    raise SystemExit(f"no provider config for shard {name}")


def required_pairs(plan, M, C, part: str = PART) -> set[tuple[str, str]]:
    """Pairs of `part` (Train by default) some annotator of the plan must judge (canonical unordered keys). Both mentions are in
    the partition: a pair across partitions is never part of a shard, and a shard of one partition sends no other partition's text."""
    by = {m["id"]: m for m in M}
    return {reconcile.key(a, c) for a, c in zip(C["anchor"], C["candidate"])
            if by[a]["partition"] == by[c]["partition"] == part and any(reference.in_scope(plan, n, by[c], by[a]) for n in plan["annotators"])}


def labeled_pairs(plan, M, C, root, part: str = PART) -> dict[tuple[str, str], dict]:
    """Every pair of `part` any annotator has answered (valid cached answers only), with who answered what."""
    out = defaultdict(dict)
    for name, r in reference.replay(plan, M, C, root, part).items():
        for k, rel in r["rel"].items():
            out[k][name] = rel
    return out


def _est_chars(it) -> int:
    return len(it["system"]) + len(it["contents"])


def build(root: Path, weights: dict[str, float], mid: str = "train-v1", overwrite: bool = False) -> dict:
    plan = reference.load_plan(TAG, root)
    M, C = reference.get_mentions(plan, root), reference.candidate_table(TAG, root)
    by = {m["id"]: m for m in M}
    req, lab = required_pairs(plan, M, C), labeled_pairs(plan, M, C, root)
    remaining = sorted(req - set(lab))
    # one owner anchor per pair: the orientation offered by the candidate table with the smallest anchor id
    want, offered = set(remaining), defaultdict(list)
    for a, c in zip(C["anchor"], C["candidate"]):
        k = reconcile.key(a, c)
        if k in want:
            offered[k].append((a, c))
    pairs = [min(offered[k]) for k in remaining]
    items = reference.pair_items(M, pairs, [], "sh")
    cross = {i["id"]: sum(by[c]["article_id"] != by[i["anchor"]]["article_id"] for c in i["cands"]) for i in items}
    names = sorted(weights)
    load = dict.fromkeys(names, 0.0)
    shard_of = {}
    # one anchor's chunks stay together (same shard); longest-processing-time balancing by estimated request size / weight
    per_anchor = defaultdict(list)
    for i in items:
        per_anchor[i["anchor"]].append(i)
    for a, its in sorted(per_anchor.items(), key=lambda kv: (-sum(map(_est_chars, kv[1])), kv[0])):
        n = min(names, key=lambda s: (load[s] / weights[s], s))
        load[n] += sum(map(_est_chars, its))
        for i in its:
            shard_of[i["id"]] = n
    out = {n: [] for n in names}
    for i in sorted(items, key=lambda i: (cross[i["id"]] == 0, i["id"])):          # cross-article requests first
        out[shard_of[i["id"]]].append({"id": i["id"], "anchor": i["anchor"], "candidates": i["cands"],
                                       "cross_article_pairs": cross[i["id"]], "chars": _est_chars(i)})
    man = {"schema": SCHEMA, "manifest_id": mid, "plan_sha256": plan["plan_sha256"], "partition": PART,
           "guideline": plan["guideline"]["version"], "prompt_fingerprints": plan["prompts"],
           "weights": weights, "required_train_pairs": len(req), "already_labeled": len(set(req) & set(lab)),
           "pairs_assigned": len(remaining), "labeled_pairs_outside_required": len(set(lab) - req),
           "shards": {n: {"provider": n, "items": out[n], "requests": len(out[n]),
                          "pairs": sum(len(x["candidates"]) for x in out[n]), "chars": sum(x["chars"] for x in out[n]),
                          "cross_article_pairs": sum(x["cross_article_pairs"] for x in out[n])} for n in names}}
    flat = [(x["anchor"], c) for n in names for x in out[n] for c in x["candidates"]]
    assert len({reconcile.key(a, c) for a, c in flat}) == len(flat) == len(remaining), "a pair is assigned twice or lost"
    man["manifest_sha256"] = hashlib.sha256(json.dumps(man, sort_keys=True).encode()).hexdigest()
    p = shards_home(root, mid) / "manifest.json"
    if p.exists() and not overwrite:
        if json.loads(p.read_text())["manifest_sha256"] != man["manifest_sha256"]:
            raise SystemExit(f"{p} exists with other contents; the manifest is frozen once workers have started")
        return man
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(man, indent=1, ensure_ascii=False))
    p.chmod(0o444)
    return man


def answered(plan, M, man, shard, root) -> tuple[set, int]:
    """(pair keys, completed requests) a shard has answered so far (offline replay of its own cache)."""
    e = engine_for(plan, root, man["manifest_id"], shard, False, reference.NoBudget())
    res = e.run(shard_items(plan, M, man, shard), "answered")
    rel, _, _ = reference.read_pairs(res["results"])
    return set(rel), len(res["results"])


def cfg_sha(p: dict) -> str:
    return hashlib.sha256(json.dumps(p, sort_keys=True).encode()).hexdigest()


def build_v2(root: Path, mid: str = "train-v2", base: str = "train-v1", opus_share: float = 0.30, keep=("grok",),
             supersede=("argon",), new=("opus_cli", "deepseek"), overwrite: bool = False, write: bool = True) -> dict:
    """Replacement allocation. The base manifest is never edited: its `keep` shards stay attached to it (their pairs are
    referenced, not reassigned) and the pairs of its `supersede` shards, none of them answered, are re-assigned request by
    request (an anchor's requests stay together) to `new`: the first of `new` gets `opus_share` of all the pairs still
    unannotated across the split, the rest go to the other. Anchors are walked in an order that depends only on their
    cross-article share and a seeded hash (never on any label), and the first provider takes them by error diffusion, so
    both providers get a mixture of every stratum."""
    plan = reference.load_plan(TAG, root)
    M, C = reference.get_mentions(plan, root), reference.candidate_table(TAG, root)
    by = {m["id"]: m for m in M}
    bm = load_manifest(root, base)
    req, lab = required_pairs(plan, M, C), set(labeled_pairs(plan, M, C, root))
    kept, kept_answered = {}, set()
    for s in keep:
        a, n_done = answered(plan, M, bm, s, root)
        kept[s] = {"pairs": {reconcile.key(r["anchor"], c) for r in bm["shards"][s]["items"] for c in r["candidates"]},
                   "answered_pairs": len(a), "requests_done": n_done, "requests": bm["shards"][s]["requests"]}
        kept_answered |= a
    pool, pool_pairs = [], set()
    for s in supersede:
        a, n_done = answered(plan, M, bm, s, root)
        if a or n_done:
            raise SystemExit(f"shard {s} has answers; its requests cannot be re-assigned")
        for r in bm["shards"][s]["items"]:
            pool.append(r)
            pool_pairs |= {reconcile.key(r["anchor"], c) for c in r["candidates"]}
    kept_pairs = set().union(*(k["pairs"] for k in kept.values())) if kept else set()
    assert not (pool_pairs & lab) and not (pool_pairs & kept_pairs) and len(pool_pairs) == sum(len(r["candidates"]) for r in pool)
    assert req == lab & req | kept_pairs | pool_pairs and not (lab & kept_pairs), "the allocation does not cover the Train candidates once"
    unannotated = req - lab - kept_answered
    target = round(opus_share * len(unannotated))
    per_anchor = defaultdict(list)
    for r in pool:
        per_anchor[r["anchor"]].append(r)
    total = sum(len(r["candidates"]) for r in pool)
    ratio = target / total

    def key(a):
        rs = per_anchor[a]
        share = sum(r["cross_article_pairs"] for r in rs) / sum(len(r["candidates"]) for r in rs)
        return (0 if share >= 0.95 else 1, cohort.order("train-v2-alloc", a), a)
    out = {n: [] for n in new}
    debt = 0.0
    for a in sorted(per_anchor, key=key):
        n_pairs = sum(len(r["candidates"]) for r in per_anchor[a])
        debt += ratio * n_pairs
        first = debt >= n_pairs / 2
        if first:
            debt -= n_pairs
        out[new[0] if first else new[1]] += per_anchor[a]
    for n in new:
        out[n].sort(key=lambda r: (r["cross_article_pairs"] == 0, r["id"]))       # cross-article requests first
    flat = [reconcile.key(r["anchor"], c) for n in new for r in out[n] for c in r["candidates"]]
    assert len(set(flat)) == len(flat) == len(pool_pairs) and set(flat) == pool_pairs and not (set(flat) & kept_pairs)
    prov = {n: {"model": provider_cfg(plan, n)["model"], "kind": provider_cfg(plan, n)["kind"],
                "config_sha256": cfg_sha(provider_cfg(plan, n))} for n in new}
    man = {"schema": SCHEMA, "manifest_id": mid, "plan_sha256": plan["plan_sha256"], "partition": PART,
           "guideline": plan["guideline"]["version"], "prompt_fingerprints": plan["prompts"],
           "base": {"manifest_id": base, "manifest_sha256": bm["manifest_sha256"],
                    "kept_shards": {s: {"requests": k["requests"], "pairs": len(k["pairs"]),
                                        "answered_pairs_at_freeze": k["answered_pairs"],
                                        "requests_done_at_freeze": k["requests_done"]} for s, k in kept.items()},
                    "superseded_shards": {s: {"requests": bm["shards"][s]["requests"], "pairs": bm["shards"][s]["pairs"],
                                              "answered_at_freeze": 0} for s in supersede}},
           "required_train_pairs": len(req), "labeled_before": len(lab & req),
           "answered_in_kept_shards_at_freeze": len(kept_answered), "unannotated_at_freeze": len(unannotated),
           "opus_share_target": opus_share, "opus_pairs_target": target, "providers": prov,
           "shards": {n: {"provider": n, "items": out[n], "requests": len(out[n]),
                          "pairs": sum(len(x["candidates"]) for x in out[n]), "chars": sum(x["chars"] for x in out[n]),
                          "cross_article_pairs": sum(x["cross_article_pairs"] for x in out[n]),
                          "anchors": len({x["anchor"] for x in out[n]})} for n in new}}
    man["manifest_sha256"] = hashlib.sha256(json.dumps(man, sort_keys=True).encode()).hexdigest()
    p = shards_home(root, mid) / "manifest.json"
    if not write:
        return man
    if p.exists() and not overwrite:
        if json.loads(p.read_text())["manifest_sha256"] != man["manifest_sha256"]:
            raise SystemExit(f"{p} exists with other contents; the manifest is frozen once workers have started")
        return man
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(man, indent=1, ensure_ascii=False))
    p.chmod(0o444)
    return man


# ---------------------------------------------------------------- Test: two balanced shards, a fallback and a global closure
# The same machinery as Train (manifest, shard caches and ledgers, engine_for, run, status), for one partition. Only the
# workload is divided, never the partition: every candidate pair and every anchor of the partition stays in the plan.

SPLIT_SALT = "test-split-v1"


def diffuse(groups: dict[str, list], names: list[str], weights: dict[str, float], order: list[str], size,
            allowed: dict[str, set] | None = None) -> dict[str, str]:
    """anchor -> shard by error diffusion over `order`: each anchor goes to the shard furthest below its target share of the
    work so far. `order` lists the anchors stratum by stratum, so every stratum is split in the shares of `weights`.
    `allowed` (shard -> anchors it may take) excludes a shard from the anchors it must not see; a shard that cannot reach its share
    takes every anchor it may."""
    tot, got, owner, done = sum(weights.values()), dict.fromkeys(names, 0.0), {}, 0.0
    for a in order:
        n = size(groups[a])
        done += n
        pick = max([x for x in names if allowed is None or a in allowed[x]],
                   key=lambda x: (weights[x] / tot * done - got[x], -names.index(x)))
        got[pick] += n
        owner[a] = pick
    return owner


def _features(by: dict, anchor: str, its: list[dict]) -> dict:
    m = by[anchor]
    n_pairs = sum(len(i["cands"]) for i in its)
    cross = sum(by[c]["article_id"] != m["article_id"] for i in its for c in i["cands"])
    return {"page_date": m.get("page_date") or "na", "pairs": n_pairs, "cross_share": cross / n_pairs if n_pairs else 0.0,
            "actual": m["modality"] == "actual", "primary": bool(m["is_primary"])}


def _stratum(f: dict, q: tuple[float, float]) -> tuple:
    return (f["page_date"], 0 if f["pairs"] <= q[0] else 1 if f["pairs"] <= q[1] else 2, f["cross_share"] >= 0.95,
            f["actual"], f["primary"])


def _manifest(plan, part, mid, names, weights, req, items_by_shard, extra) -> dict:
    man = {"schema": SCHEMA, "manifest_id": mid, "plan_sha256": plan["plan_sha256"], "partition": part,
           "guideline": plan["guideline"]["version"], "prompt_fingerprints": plan["prompts"],
           "prompt_version": prompts.PAIR_VERSION, "item_prefix": extra.pop("item_prefix", "sh"), "weights": weights,
           "providers": {n: {"model": provider_cfg(plan, n)["model"], "kind": provider_cfg(plan, n)["kind"],
                             "config_sha256": cfg_sha(provider_cfg(plan, n))} for n in names},
           **extra, "required_pairs": len(req),
           "shards": {n: {"provider": n, "items": items_by_shard[n], "requests": len(items_by_shard[n]),
                          "pairs": sum(len(x["candidates"]) for x in items_by_shard[n]), "chars": sum(x["chars"] for x in items_by_shard[n]),
                          "cross_article_pairs": sum(x["cross_article_pairs"] for x in items_by_shard[n]),
                          "anchors": len({x["anchor"] for x in items_by_shard[n]})} for n in names}}
    man["manifest_sha256"] = hashlib.sha256(json.dumps(man, sort_keys=True).encode()).hexdigest()
    return man


def _write(root: Path, mid: str, man: dict, overwrite: bool) -> dict:
    p = shards_home(root, mid) / "manifest.json"
    if p.exists() and not overwrite:
        if json.loads(p.read_text())["manifest_sha256"] != man["manifest_sha256"]:
            raise SystemExit(f"{p} exists with other contents; the manifest is frozen once workers have started")
        return man
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(man, indent=1, ensure_ascii=False))
    p.chmod(0o444)
    return man


def _rows(items: list[dict], by: dict) -> list[dict]:
    cross = lambda i: sum(by[c]["article_id"] != by[i["anchor"]]["article_id"] for c in i["cands"])  # noqa: E731
    return [{"id": i["id"], "anchor": i["anchor"], "candidates": i["cands"], "cross_article_pairs": cross(i), "chars": _est_chars(i)}
            for i in items]


def build_split(root: Path, mid: str = "test-v1", part: str = "test", names=("grok", "opus_cli"), shares=(0.5, 0.5),
                seed: str = "ms4-test-split-1202", overwrite: bool = False, write: bool = True, unlabeled: bool = True,
                deny: dict[str, set] | None = None) -> dict:
    """First-pass workload of `part` in two shards, balanced by work and by stratum, never by a label.

    The workload is the plan's own: every within-partition candidate pair (one orientation each) plus a validity-only request for
    every anchor that has no pair, in the same requests `reference.annotate` would send. An anchor's requests stay together.
    Anchors are walked stratum by stratum (publication date, candidate-count tercile, cross-article share, modality, primary) in a
    seeded order and dealt by error diffusion, so each stratum is split in the shares asked. No label is read (the partition
    must be unannotated: a manifest over answered pairs is refused)."""
    plan = reference.load_plan(TAG, root)
    M, C = reference.get_mentions(plan, root), reference.candidate_table(TAG, root)
    by = {m["id"]: m for m in M}
    req, lab = required_pairs(plan, M, C, part), labeled_pairs(plan, M, C, root, part)
    if lab and unlabeled:
        raise SystemExit(f"{part} already has {len(lab)} answered pairs: build the split before any answer exists")
    pairs = [(a, c) for a, c in zip(C["anchor"], C["candidate"]) if reconcile.key(a, c) in req]
    assert len({reconcile.key(a, c) for a, c in pairs}) == len(pairs) == len(req), "one orientation per required pair"
    anchors = sorted(a for a in plan["anchors"] if by[a]["partition"] == part)
    used = {a for a, _ in pairs}
    lone = [a for a in anchors if a not in used and any(reference.in_scope(plan, n, by[a], by[a]) for n in plan["annotators"])]
    items = reference.pair_items(M, pairs, lone, "sh")
    per = defaultdict(list)
    for i in items:
        per[i["anchor"]].append(i)
    feats = {a: _features(by, a, per[a]) for a in per}
    ps = sorted(f["pairs"] for f in feats.values())
    q = (ps[len(ps) // 3], ps[2 * len(ps) // 3])
    order = sorted(per, key=lambda a: (_stratum(feats[a], q), cohort.order(f"{SPLIT_SALT}:{seed}", a), a))
    weights = dict(zip(names, shares))
    allowed = None
    if deny:      # a shard never sees a mention in deny[shard] (anchor or candidate): e.g. no DeepSeek on text DeepSeek extracted
        allowed = {n: {a for a in per if not (deny.get(n, set()) & ({a} | {c for i in per[a] for c in i["cands"]}))} for n in names}
        if any(not any(a in allowed[n] for n in names) for a in per):
            raise SystemExit("an anchor is allowed by no shard")
    owner = diffuse(per, list(names), weights, order, lambda its: sum(_est_chars(i) for i in its), allowed)
    out = {n: [] for n in names}
    for n, rows in out.items():
        rows += _rows([i for a in per if owner[a] == n for i in per[a]], by)
        rows.sort(key=lambda r: (r["cross_article_pairs"] == 0, r["id"]))
    flat = [reconcile.key(r["anchor"], c) for n in names for r in out[n] for c in r["candidates"]]
    assert len(set(flat)) == len(flat) == len(req) and set(flat) == req, "a pair is assigned twice or lost"
    covered = {r["anchor"] for n in names for r in out[n]}
    assert covered == set(per) and set(per) >= set(anchors) - set(), "an anchor has no request"
    man = _manifest(plan, part, mid, list(names), weights, req, out, {
        "seed": seed, "salt": SPLIT_SALT, "lone_anchors": len(lone), "anchors": len(anchors),
        "stratification": ["page_date", "candidate_count_tercile", "cross_article_share>=0.95", "modality==actual", "is_primary"],
        "balance": balance_report(per, owner, feats, q, names),
        "denied_mentions": {n: len(v) for n, v in (deny or {}).items()}, "closure": "none here: global closure runs on the merged labels "
        "(build_closure)"} | {"item_prefix": "sh"})
    return man if not write else _write(root, mid, man, overwrite)


def balance_report(per, owner, feats, q, names) -> dict:
    """Share of each shard per stratum variable (pairs, requests, anchors): the check that the split is balanced."""
    out = {}
    for var, key in (("page_date", lambda f: f["page_date"]), ("candidate_tercile", lambda f: _stratum(f, q)[1]),
                     ("cross_share_ge_95", lambda f: f["cross_share"] >= 0.95), ("actual", lambda f: f["actual"]),
                     ("primary", lambda f: f["primary"])):
        cells = defaultdict(lambda: dict.fromkeys(names, 0))
        for a, f in feats.items():
            cells[str(key(f))][owner[a]] += f["pairs"]
        out[var] = {k: dict(v) for k, v in sorted(cells.items())}
    return out


def moved_requests(root: Path, mids: list[str]) -> set[tuple[str, str]]:
    """(base manifest id, request id) that a fallback manifest of `mids` took over from its base."""
    out = set()
    for mid in mids:
        man = load_manifest(root, mid)
        if man.get("base_manifest"):
            out |= {(man["base_manifest"]["manifest_id"], i) for i in man["moved_request_ids"]}
    return out


def merged(root: Path, mids: list[str], part: str = "test") -> dict:
    """Every answered label of the manifests with its provenance (pair -> list of label rows), the validity of each anchor from its
    first-pass answer, and the requests still unanswered. Offline replay of the shard caches; a request moved to a fallback shard is
    skipped in the manifest it came from."""
    plan = reference.load_plan(TAG, root)
    M = reference.get_mentions(plan, root)
    labels, validity, missing, moved = defaultdict(list), {}, [], moved_requests(root, mids)
    for mid in mids:
        man = load_manifest(root, mid)
        if man["partition"] != part:
            raise SystemExit(f"{mid} is a {man['partition']} manifest")
        for s in man["shards"]:
            its = [i for i in shard_items(plan, M, man, s) if (mid, i["id"]) not in moved]
            res = engine_for(plan, root, mid, s, False, reference.NoBudget()).run(its, "merge")
            missing += [{"manifest": mid, "shard": s, "id": f["id"]} for f in res["failed"]]
            rel, why, val = reference.read_pairs(res["results"])
            for k, v in rel.items():
                labels[k].append({"relation": v, "reason": why[k], "provider": s, "model": provider_cfg(plan, s)["model"],
                                  "manifest_id": mid, "prompt_version": man["prompt_version"], "guideline": man["guideline"],
                                  "round": man.get("round", 0),
                                  "source": "candidate_pass" if man.get("round", 0) == 0 else "closure_round"})
            if man.get("round", 0) == 0:
                for a, v in val.items():
                    validity.setdefault(a, v)
    return {"labels": dict(labels), "validity": validity, "missing": missing, "plan": plan}


def consolidate(labels: dict) -> dict[tuple[str, str], str]:
    """pair -> relation over the merged labels; a pair answered twice with different relations is UNCERTAIN."""
    return {k: v[0]["relation"] if len({x["relation"] for x in v}) == 1 else "UNCERTAIN" for k, v in labels.items()}


def diagnostics(root: Path, mids: list[str], part: str = "test") -> dict:
    """Coverage and consistency of the merged labels: required pairs judged, missing, contradictions, UNCERTAIN."""
    plan = reference.load_plan(TAG, root)
    M, C = reference.get_mentions(plan, root), reference.candidate_table(TAG, root)
    req = required_pairs(plan, M, C, part)
    mg = merged(root, mids, part)
    rel = consolidate(mg["labels"])
    same = [k for k, v in rel.items() if v == "SAME_EVENT"]
    comp = reconcile._components(sorted({m for k in rel for m in k}), same)
    where = {m: i for i, c in enumerate(comp) for m in c}
    bad = defaultdict(int)
    for k, v in rel.items():
        if v != "SAME_EVENT" and k[0] in where and where.get(k[0]) == where.get(k[1]):
            bad[where[k[0]]] += 1
    dup = sum(1 for v in mg["labels"].values() if len(v) > 1)
    return {"required_pairs": len(req), "judged_required": len(req & set(rel)), "missing_required": len(req - set(rel)),
            "labels_outside_required": len(set(rel) - req), "pairs_answered_more_than_once": dup,
            "uncertain_pairs": sum(v == "UNCERTAIN" for v in rel.values()), "same_event_pairs": len(same),
            "contradictory_components": len(bad), "contradicting_pairs": sum(bad.values()),
            "unjudged_pairs_inside_clusters": len(reconcile.closure_pairs(sorted({m for k in rel for m in k}), rel)),
            "unanswered_requests": len(mg["missing"]), "anchors_with_validity": len(mg["validity"])}


def build_closure(root: Path, mid: str, base_mids: list[str], part: str = "test", names=("grok", "opus_cli"), shares=(0.5, 0.5),
                  seed: str = "ms4-test-split-1202", write: bool = True) -> dict:
    """One closure round over the MERGED labels of `base_mids` (every shard, every earlier round): the pairs inside the clusters of
    the merged judgments that nobody judged, in requests dealt to the shards like the first pass. Refused while first-pass
    requests are unanswered, and after `closure_rounds` rounds."""
    plan = reference.load_plan(TAG, root)
    M = reference.get_mentions(plan, root)
    by = {m["id"]: m for m in M}
    mg = merged(root, base_mids, part)
    if mg["missing"]:
        raise SystemExit(f"{len(mg['missing'])} requests of {base_mids} are unanswered: finish them before closure")
    rounds = 1 + max(load_manifest(root, b).get("round", 0) for b in base_mids)
    if rounds > plan["settings"]["closure_rounds"]:
        raise SystemExit("closure rounds are exhausted")
    rel = consolidate(mg["labels"])
    more = reconcile.closure_pairs(sorted({m for k in rel for m in k}), rel)
    stream = {m["id"]: i for i, m in enumerate(M)}
    more = [(a, b) if stream[a] > stream[b] else (b, a) for a, b in more]
    items = reference.pair_items(M, more, [], f"c{rounds}")
    per = defaultdict(list)
    for i in items:
        per[i["anchor"]].append(i)
    order = sorted(per, key=lambda a: (cohort.order(f"{SPLIT_SALT}:closure{rounds}:{seed}", a), a))
    weights = dict(zip(names, shares))
    owner = diffuse(per, list(names), weights, order, lambda its: sum(_est_chars(i) for i in its))
    out = {n: _rows([i for a in per if owner[a] == n for i in per[a]], by) for n in names}
    flat = [reconcile.key(r["anchor"], c) for n in names for r in out[n] for c in r["candidates"]]
    assert len(set(flat)) == len(flat) == len(more) and not (set(flat) & set(rel)), "closure pairs are new and assigned once"
    man = _manifest(plan, part, mid, list(names), weights, set(flat), out, {
        "round": rounds, "item_prefix": f"c{rounds}", "seed": seed,
        "base": [{"manifest_id": b, "manifest_sha256": load_manifest(root, b)["manifest_sha256"]} for b in base_mids],
        "closure_pairs": len(more), "computed_on": "merged labels of all shards of the base manifests"})
    return man if not write else _write(root, mid, man, False)


def build_fallback(root: Path, mid: str, base: str, from_shard: str = "opus_cli", to: str = "deepseek", write: bool = True) -> dict:
    """Move the requests `from_shard` has not answered (its usage limit was reached) to `to`. The base manifest is never edited:
    its answered requests stay with it, the moved ones are listed here and skipped when the base is merged. No request is asked
    twice by design; stop the base shard before starting the fallback."""
    plan = reference.load_plan(TAG, root)
    M = reference.get_mentions(plan, root)
    bm = load_manifest(root, base)
    e = engine_for(plan, root, base, from_shard, False, reference.NoBudget())
    its = shard_items(plan, M, bm, from_shard)
    left = [i["id"] for i in its if {r["status"] for r in e.item(i)} != {"ok"}]
    rows = [r for r in bm["shards"][from_shard]["items"] if r["id"] in set(left)]
    man = _manifest(plan, bm["partition"], mid, [to], {to: 1.0}, {reconcile.key(r["anchor"], c) for r in rows for c in r["candidates"]},
                    {to: rows}, {"base_manifest": {"manifest_id": base, "manifest_sha256": bm["manifest_sha256"]},
                                 "round": bm.get("round", 0), "item_prefix": bm.get("item_prefix", "sh"),
                                 "moved_from": from_shard, "moved_request_ids": sorted(left)})
    return man if not write else _write(root, mid, man, False)


def load_manifest(root: Path, mid: str) -> dict:
    man = json.loads((shards_home(root, mid) / "manifest.json").read_text())
    body = {k: v for k, v in man.items() if k != "manifest_sha256"}
    if hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest() != man["manifest_sha256"]:
        raise SystemExit("the manifest was edited")
    return man


def shard_items(plan, M, man, shard) -> list[dict]:
    rows = man["shards"][shard]["items"]
    its = reference.pair_items(M, [(r["anchor"], c) for r in rows for c in r["candidates"]],
                               [r["anchor"] for r in rows if not r["candidates"]], man.get("item_prefix", "sh"))
    want = {r["id"]: r["candidates"] for r in rows}
    if {i["id"]: i["cands"] for i in its} != want:
        raise SystemExit("requests rebuilt from the manifest differ from it (code, mentions or prompts changed)")
    order = {r["id"]: n for n, r in enumerate(rows)}
    return sorted(its, key=lambda i: order[i["id"]])


def engine_for(plan, root: Path, mid: str, shard: str, live: bool, budget, settings=None) -> engine.Engine:
    if plan["prompts"] != json.loads(json.dumps(prompts.fingerprints())):
        raise SystemExit("the prompts in this code are not the ones of the plan")
    p = provider_cfg(plan, shard)
    client = providers.make(shard, p) if live else None
    q = cfg.QUOTA.get(p["model"]) or {"rpm": p.get("rpm")}
    pace = engine.Pace(Path(root) / f"pace.{shard}.json", q["rpm"], tpm=q.get("tpm"),
                       chars_per_token=q.get("chars_per_token", 4.0)) if live and q["rpm"] else None
    home = shards_home(root, mid) / shard
    return engine.Engine(shard, home, budget, client=client, settings=settings, pcfg=p, pace=pace)


def run(root: Path, mid: str, shard: str, live: bool, cap: float, workers: int | None, limit: int | None) -> dict:
    plan = reference.load_plan(TAG, root)
    man = load_manifest(root, mid)
    if man["plan_sha256"] != plan["plan_sha256"]:
        raise SystemExit("manifest and plan differ")
    M = reference.get_mentions(plan, root)
    items = shard_items(plan, M, man, shard)[:limit]
    home = shards_home(root, mid) / shard
    home.mkdir(parents=True, exist_ok=True)
    stop = home / "STOP"
    st = {"workers": workers} if workers else None
    if not live:
        e = engine_for(plan, root, mid, shard, False, reference.NoBudget(), st)
        res = e.run(items, "shard")
        return {"shard": shard, "items": len(items), "cached_ok": len(res["results"]), "remaining": len(res["failed"])}
    with Budget(home, shard, cap) as b:
        e = engine_for(plan, root, mid, shard, True, b, st)

        def watch():
            while not (stop.exists() or (home.parent / "STOP").exists()):
                time.sleep(5)
            e._halt("stop-file")
        threading.Thread(target=watch, daemon=True).start()
        res = e.run(items, "shard", handle_signals=True)
        return {"shard": shard, "items": len(items), "ok": len(res["results"]), "failed": len(res["failed"]),
                "stop_reason": res["stop_reason"], "spent": b.spent()}


def status(root: Path, mid: str) -> dict:
    man = load_manifest(root, mid)
    plan = reference.load_plan(TAG, root)
    M = reference.get_mentions(plan, root)
    out = {}
    for s in man["shards"]:
        its = shard_items(plan, M, man, s)
        e = engine_for(plan, root, mid, s, False, reference.NoBudget())
        done = sum({r["status"] for r in e.item(i)} == {"ok"} for i in its)
        led = shards_home(root, mid) / s / "ledger" / f"{s}.jsonl"
        r = ledger_rows(led)
        op = {x["rid"] for x in r if x["event"] == "reserve"} - {x["rid"] for x in r if x["event"] == "settle"}
        out[s] = {"requests": len(its), "done": done, "remaining": len(its) - done, "open_reservations": len(op),
                  "spent_usd": round(sum(x["usd"] for x in r if x["event"] == "settle"), 4)}
    return out


WORKERS = (("train-v1", "grok"), ("train-v2", "deepseek"), ("train-v2", "opus_cli"))


def monitor(root: Path) -> dict:
    """Read-only state of every supplemental worker (offline replay of its own cache, ledger and status file)."""
    plan = reference.load_plan(TAG, root)
    M = reference.get_mentions(plan, root)
    out = {}
    for mid, s in WORKERS:
        if not (shards_home(root, mid) / "manifest.json").exists():
            continue
        man = load_manifest(root, mid)
        done_pairs, done_req = answered(plan, M, man, s, root)
        h = shards_home(root, mid) / s
        r = ledger_rows(h / "ledger" / f"{s}.jsonl")
        settled = [x for x in r if x["event"] == "settle"]
        op = {x["rid"] for x in r if x["event"] == "reserve"} - {x["rid"] for x in settled}
        st = json.loads((h / f"status.{s}.json").read_text()) if (h / f"status.{s}.json").exists() else {}
        sh = man["shards"][s]
        out[f"{mid}/{s}"] = {
            "requests": f"{done_req}/{sh['requests']}", "pairs": f"{len(done_pairs)}/{sh['pairs']}",
            "failed_requests": st.get("failed"), "http": st.get("http"), "attempts": st.get("attempts"),
            "usd_settled": round(sum(x["usd"] for x in settled), 3), "usd_open_reserved": round(
                sum(x["usd"] for x in r if x["event"] == "reserve" and x["rid"] in op), 3),
            "per_min": st.get("success_per_min"), "latency_p50_s": round((st.get("latency_p50_ms") or 0) / 1000, 1),
            "stop_reason": st.get("stop_reason"), "finished": st.get("finished"), "stop_file": (h / "STOP").exists(),
            "status_at": st.get("at")}
    return out


def merge(root: Path, mid: str) -> dict:
    """Every shard answer of the manifest as pair labels with provenance (offline replay of the shard caches)."""
    plan = reference.load_plan(TAG, root)
    man = load_manifest(root, mid)
    M = reference.get_mentions(plan, root)
    rows_, miss = [], 0
    for s in man["shards"]:
        e = engine_for(plan, root, mid, s, False, reference.NoBudget())
        res = e.run(shard_items(plan, M, man, s), "merge")
        miss += len(res["failed"])
        rel, why, val = reference.read_pairs(res["results"])
        rows_ += [{"pair": list(k), "relation": v, "reason": why[k], "provider": s, "model": provider_cfg(plan, s)["model"],
                   "manifest_id": mid, "guideline": plan["guideline"]["version"]} for k, v in sorted(rel.items())]
    p = shards_home(root, mid) / "merged_labels.jsonl"
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows_))
    return {"labels": len(rows_), "unanswered_requests": miss, "path": str(p)}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="shards")
    ap.add_argument("cmd", choices=("build", "build-v2", "run", "status", "merge", "monitor", "build-split",
                                         "build-fallback", "build-closure", "diagnostics"))
    ap.add_argument("--base-manifest-id", default="train-v1")
    ap.add_argument("--opus-share", type=float, default=0.30)
    ap.add_argument("--dry-run", action="store_true", help="build-v2: print the allocation without writing the manifest")
    ap.add_argument("--manifest-id", default="train-v1")
    ap.add_argument("--weights", default="grok=0.3,argon=0.7")
    ap.add_argument("--shard")
    ap.add_argument("--partition", default="test")
    ap.add_argument("--manifests", help="comma list: the base manifests of build-closure, the ones diagnostics merges")
    ap.add_argument("--to", default="deepseek", help="build-fallback: the shard that takes the unanswered requests")
    ap.add_argument("--cap", type=float)
    ap.add_argument("--workers", type=int)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--names", default="grok,opus_cli", help="build-split: shards")
    ap.add_argument("--shares", default="0.5,0.5", help="build-split: their shares")
    ap.add_argument("--seed", default="ms4-test-split-1202")
    ap.add_argument("--deny", help="build-split: shard=extraction model, the shard never sees mentions that model extracted")
    ap.add_argument("--tag", default="v2", help="the plan the manifests belong to (v2 Policy, v3 Disruption extension)")
    a = ap.parse_args(argv)
    global TAG
    TAG = a.tag
    root = Path(cfg.ROOT)
    if a.cmd == "build":
        w = {k: float(v) for k, v in (x.split("=") for x in a.weights.split(","))}
        m = build(root, w, a.manifest_id)
        out = {k: v for k, v in m.items() if k != "shards"} | {"shards": {
            s: {k: v for k, v in d.items() if k != "items"} for s, d in m["shards"].items()}}
    elif a.cmd == "build-v2":
        m = build_v2(root, a.manifest_id, a.base_manifest_id, a.opus_share, write=not a.dry_run)
        out = {k: v for k, v in m.items() if k != "shards"} | {"shards": {
            s: {k: v for k, v in d.items() if k != "items"} for s, d in m["shards"].items()}}
    elif a.cmd in ("build-split", "build-fallback", "build-closure"):
        if a.cmd == "build-split":
            deny = None
            if a.deny:
                shard_, model_ = a.deny.split("=", 1)
                pv = pd.read_parquet(root / "provenance" / "extraction_models_v3.parquet")
                deny = {shard_: set(pv.loc[pv.extraction_model == model_, "mention_id"])}
            m = build_split(root, a.manifest_id, a.partition, tuple(a.names.split(",")), tuple(float(x) for x in a.shares.split(",")),
                            a.seed, write=not a.dry_run, deny=deny)
        elif a.cmd == "build-fallback":
            m = build_fallback(root, a.manifest_id, a.base_manifest_id, a.shard or "opus_cli", a.to, write=not a.dry_run)
        else:
            m = build_closure(root, a.manifest_id, a.manifests.split(","), a.partition, write=not a.dry_run)
        out = {k: v for k, v in m.items() if k != "shards"} | {"shards": {
            s: {k: v for k, v in d.items() if k != "items"} for s, d in m["shards"].items()}}
    elif a.cmd == "diagnostics":
        out = diagnostics(root, a.manifests.split(","), a.partition)
    elif a.cmd == "run":
        if a.live and a.cap is None:
            raise SystemExit("--live needs --cap (USD, this shard's own ledger)")
        out = run(root, a.manifest_id, a.shard, a.live, a.cap or 0.0, a.workers, a.limit)
    elif a.cmd == "status":
        out = status(root, a.manifest_id)
    elif a.cmd == "monitor":
        out = monitor(root)
    else:
        out = merge(root, a.manifest_id)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

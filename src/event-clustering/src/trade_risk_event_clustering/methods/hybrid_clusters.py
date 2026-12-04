"""Hybrid V2, cluster-level (pretrained or fine-tuned BGE: only the vectors differ).

1. BGE clusters every mention (methods/embedding.py, the same code as the BGE baseline).
2. The global top-k pairs and the low/high thresholds of the pair Hybrid find the UNCERTAIN pairs (hybrid_pairs.candidate_pairs and
   route, reused): reject_lo <= cosine < accept_hi.
3. Every initial cluster holding either endpoint of an uncertain pair is AFFECTED (also when both endpoints are in one cluster).
   All mentions of the affected clusters, de-duplicated, go to the batch Full LLM (methods/llm_batches.py, reused unchanged):
   independent local batches, then global reconciliation. The LLM may split and merge them freely.
4. The LLM clusters replace the affected BGE clusters; every other BGE cluster is kept as it is.

Selective mention routing (config "routing": "mention", design revision 2026-12-02): EXPERIMENTAL ALTERNATIVE, NOT SELECTED.
The active Hybrid V2 is the cluster-level routing above (the default "cluster"). Offline analysis showed the variant removes only 4 to 8 of
663 mentions from the LLM workload (V2-B: 518 -> 511), so it is kept as evidence and is not to be evaluated or extended:
only the mentions that are endpoints of uncertain pairs go to the batch Full LLM, not their whole clusters. The LLM clusters
are reconciled with the BGE clusters without losing, duplicating or unconditionally reassigning any mention (reconcile()):
  - unrouted mentions keep their BGE cluster;
  - the routed mentions of one BGE cluster are grouped by their LLM label; the largest group (ties: smallest mention id) is the
    ANCHOR and stays with the cluster and its unrouted mentions, the other groups are split off;
  - an LLM label that joins groups of at most one anchor merges them (every mention involved was seen by the LLM);
  - an LLM label that would join two or more ANCHORS (two whole BGE clusters) is only a proposal: up to `rep_n` representatives of each
    such cluster (nearest to the centroid, from the whole cluster) go through one more Full LLM batch clustering, and the clusters merge
    only if the plurality of their representatives lands in the same LLM cluster. One round, no loop: a proposal that is not
    confirmed, or unresolved, leaves the clusters apart.

Limitation: an unaffected cluster is never shown to the LLM, so a wrong high-confidence BGE assignment (a cluster whose pairs are all
above accept_hi or below reject_lo) cannot be corrected. No pairwise LLM judgment and no union-find are used."""

import numpy as np
import pandas as pd

from trade_risk_event_clustering import cluster
from trade_risk_event_clustering.methods import embedding, hybrid_pairs, llm_batches

DEFAULTS = {**llm_batches.DEFAULTS, "algorithm": "online_best", "threshold": 0.75, "same_article": False, "k": 10,
            "accept_hi": 0.85, "reject_lo": 0.70, "variant": "desc", "routing": "cluster", "rep_n": 3}


def route(M: list[dict], X, cfg: dict) -> dict:
    """The label-free routing: initial BGE clusters, uncertain pairs, affected clusters and the mentions sent to the LLM."""
    if cfg["reject_lo"] > cfg["accept_hi"]:
        raise ValueError("reject_lo must not exceed accept_hi")
    ids = [m["mention_id"] for m in M]
    initial = embedding.run(M, X, cfg)
    pairs = hybrid_pairs.candidate_pairs(ids, X, cfg["k"])
    uncertain = sorted(p for p, s in pairs.items() if hybrid_pairs.route(s, cfg) == "UNCERTAIN")
    endpoints = {i for p in uncertain for i in p}
    affected = {initial[ids[i]] for i in endpoints}
    if cfg["routing"] == "mention":
        routed = [m for i, m in enumerate(M) if i in endpoints]
    elif cfg["routing"] == "cluster":
        routed = [m for m in M if initial[m["mention_id"]] in affected]
    else:
        raise ValueError("routing must be 'cluster' or 'mention'")
    cross = {tuple(sorted((initial[ids[a]], initial[ids[b]]))) for a, b in uncertain if initial[ids[a]] != initial[ids[b]]}
    return {"initial": initial, "pairs": len(pairs), "uncertain_pairs": len(uncertain), "affected": affected, "routed": routed,
            "cross_cluster_cluster_pairs": len(cross), "initial_clusters": len(set(initial.values())),
            "uncertain_pairs_inside_one_cluster": sum(initial[ids[a]] == initial[ids[b]] for a, b in uncertain)}


def reconcile(M: list[dict], X, initial: dict, routed: list[dict], sub: dict, judge, cfg: dict) -> tuple[dict, dict, dict]:
    """Selective routing: combine the LLM clusters of the routed mentions with the BGE clusters (see the module docstring).
    Returns (final cluster id per mention, statistics, confirmation tables)."""
    ids = [m["mention_id"] for m in M]
    groups: dict[tuple, list[str]] = {}
    for m in routed:
        groups.setdefault((initial[m["mention_id"]], sub[m["mention_id"]]), []).append(m["mention_id"])
    anchor = {}
    for k in sorted(groups):
        c = k[0]
        if c not in anchor or (-len(groups[k]), min(groups[k])) < (-len(groups[anchor[c]]), min(groups[anchor[c]])):
            anchor[c] = k
    gkey = {k: ("B", k[0]) if anchor[k[0]] == k else ("G", k[0], str(k[1])) for k in groups}      # the anchor keeps the BGE cluster
    by_label: dict = {}
    for k in groups:
        by_label.setdefault(k[1], []).append(k)
    target = {g: g for g in gkey.values()}
    proposals = []
    for label in sorted(by_label, key=str):
        gs = sorted(by_label[label])
        anchors, free = [k for k in gs if anchor[k[0]] == k], [k for k in gs if anchor[k[0]] != k]
        if len(anchors) <= 1:
            dest = gkey[anchors[0]] if anchors else min(gkey[k] for k in free)
            for k in gs:
                target[gkey[k]] = dest
        else:
            if free:
                dest = min(gkey[k] for k in free)
                for k in free:
                    target[gkey[k]] = dest
            proposals.append((label, [k[0] for k in anchors], [gkey[k] for k in free]))
    confirm_st, tables, merged = {}, {}, 0
    if proposals:
        members = {c: [i for i in ids if initial[i] == c] for c in sorted({c for _, cs, _ in proposals for c in cs})}
        idx = {i: n for n, i in enumerate(ids)}
        reps = []
        for c, mem in members.items():
            v = X[[idx[i] for i in mem]]
            order = np.argsort(-(v @ v.mean(axis=0)), kind="stable")[:cfg["rep_n"]]
            reps += [M[idx[mem[j]]] for j in sorted(order)]
        lab, confirm_st = llm_batches.run(reps, cfg, judge)
        tables = confirm_st.pop("tables", {})
        rep_ids, rep_label = {r["mention_id"] for r in reps}, {}
        for c, mem in members.items():
            ls = [lab[i] for i in mem if i in rep_ids]
            top = max(set(ls), key=lambda x: (ls.count(x), x)) if ls else None
            rep_label[c] = top if top is not None and ls.count(top) * 2 > len(ls) else None
        for label, cs, free in proposals:
            for lb in sorted({rep_label[c] for c in cs if rep_label[c] is not None}):
                same = [c for c in cs if rep_label[c] == lb]
                if len(same) > 1:
                    for c in same[1:]:
                        target[("B", c)] = ("B", same[0])
                    merged += len(same) - 1
                    if len(same) == len(cs):
                        for g in free:
                            target[g] = ("B", same[0])

    def find(g):
        while target.get(g, g) != g:
            g = target[g]
        return g
    seen = {i: find(gkey[(initial[i], sub[i])] if i in sub else ("B", initial[i])) for i in ids}
    keys = {g: n for n, g in enumerate(sorted(set(seen.values()), key=str))}
    final = cluster.names(ids, [keys[seen[i]] for i in ids])
    st = {"routed_groups": len(groups), "split_off_groups": len(groups) - len(anchor), "cross_cluster_proposals": len(proposals),
          "proposal_clusters": len({c for _, cs, _ in proposals for c in cs}), "cluster_merges_confirmed": merged,
          "confirmation": confirm_st}
    return final, st, tables


def run(M: list[dict], X, config: dict, judge) -> tuple[dict[str, str], dict]:
    cfg = {**DEFAULTS, **config}
    r = route(M, X, cfg)
    final, st = dict(r["initial"]), {}
    rec, rtables = {}, {}
    if r["routed"]:
        sub, st = llm_batches.run(r["routed"], cfg, judge)
        if cfg["routing"] == "mention":
            final, rec, rtables = reconcile(M, X, r["initial"], r["routed"], sub, judge, cfg)
        else:
            final |= sub
    tables = st.pop("tables", {})
    tables |= {"confirmation_" + k: v for k, v in rtables.items()}
    n = len(M)
    routed_ids = {m["mention_id"] for m in r["routed"]}
    st["routing"] = {"mentions": n, "routed_mentions": len(r["routed"]), "routed_share": len(r["routed"]) / n if n else 0.0,
                     "initial_clusters": r["initial_clusters"], "affected_clusters": len(r["affected"]),
                     "unaffected_clusters": r["initial_clusters"] - len(r["affected"]), "candidate_pairs": r["pairs"],
                     "uncertain_pairs": r["uncertain_pairs"], "uncertain_pairs_inside_one_cluster": r["uncertain_pairs_inside_one_cluster"],
                     "final_clusters": len(set(final.values())), "routing": cfg["routing"],
                     "cross_cluster_cluster_pairs": r["cross_cluster_cluster_pairs"], **({"reconcile": rec} if rec else {})}
    tables["cluster_routing.parquet"] = pd.DataFrame([{"mention_id": m["mention_id"], "initial_cluster": r["initial"][m["mention_id"]],
                                                       "affected": r["initial"][m["mention_id"]] in r["affected"],
                                                       "routed": m["mention_id"] in routed_ids,
                                                       "final_cluster": final[m["mention_id"]]} for m in M])
    st["tables"] = tables
    return final, st

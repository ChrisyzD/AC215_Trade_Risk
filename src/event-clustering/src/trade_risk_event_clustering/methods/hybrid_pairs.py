"""Hybrid V1 (pair-level Hybrid): ARCHIVED / EXPERIMENTAL, not the active Hybrid direction (see hybrid_clusters.py for V2).
Kept, with its configurations, tests, caches and results, as methods bge_pairs / finetuned_bge_pairs.

Pair-based BGE Hybrid (pretrained, or fine-tuned: only the vectors differ).

1. every mention's k most similar OTHER mentions over the whole population (global top-k), pairs de-duplicated;
2. cosine >= accept_hi: HIGH, a merge candidate without the LLM; reject_lo <= cosine < accept_hi: UNCERTAIN, sent to the LLM
   (all uncertain pairs are collected first, then judged in chunks by BatchJudge); below reject_lo: LOW, dropped;
3. merge candidates: LLM SAME_EVENT pairs first, then HIGH pairs, each group by cosine descending, ties by mention ids;
4. cannot-link: pairs the LLM judged RELATED_EVENT (a related but distinct event) or DIFFERENT_EVENT. LOW, UNCERTAIN,
   unresolved and never retrieved pairs create no constraint;
5. constrained merging: a merge is refused if any cannot-link pair would end up inside the merged cluster.
Every mention ends in exactly one cluster; no same-article rule."""

import numpy as np
import pandas as pd

from trade_risk_event_clustering import cluster, prompts_batch as P
from trade_risk_event_clustering.batch_judge import BatchJudge, Task

DEFAULTS = {"k": 10, "accept_hi": 0.85, "reject_lo": 0.70, "pair_batch": 20, "evidence_chars": 500, "reason": False,
            "variant": "desc", "workers": 1}


def candidate_pairs(ids: list[str], X, k: int) -> dict[tuple[int, int], float]:
    """(a, b) row positions with ids[a] < ids[b] -> cosine, over the global top-k of every mention (ties by mention id)."""
    S, n = X @ X.T, len(ids)
    rank = np.argsort(np.argsort(np.array(ids)))
    out = {}
    for i in range(n):
        order = np.lexsort((rank, -S[i]))
        for j in [int(x) for x in order if x != i][:k]:
            a, b = sorted((i, j), key=lambda x: ids[x])
            out[(a, b)] = float(S[a, b])
    return out


def route(s: float, cfg: dict) -> str:
    return "HIGH" if s >= cfg["accept_hi"] else "UNCERTAIN" if s >= cfg["reject_lo"] else "LOW"


def constrained_merge(n: int, edges: list[tuple], cannot: list[tuple[int, int]]):
    """edges: (a, b) in merge order. Returns (cluster label per row, [(outcome, blocking pair or None)] per edge)."""
    cid, members, cl, log = list(range(n)), {i: [i] for i in range(n)}, {}, []
    for a, b in cannot:
        cl.setdefault(a, set()).add(b)
        cl.setdefault(b, set()).add(a)
    for a, b in edges:
        ca, cb = cid[a], cid[b]
        if ca == cb:
            log.append(("already_together", None))
            continue
        small, big = (ca, cb) if len(members[ca]) <= len(members[cb]) else (cb, ca)
        block = next(((u, v) for u in members[small] for v in sorted(cl.get(u, ())) if cid[v] == big), None)
        if block:
            log.append(("rejected_cannot_link", block))
            continue
        keep, drop = min(ca, cb), max(ca, cb)
        members[keep] += members.pop(drop)
        for u in members[keep]:
            cid[u] = keep
        log.append(("merged", None))
    return cid, log


def run(M: list[dict], X, config: dict, judge) -> tuple[dict[str, str], dict]:
    cfg = {**DEFAULTS, **config}
    if cfg["reject_lo"] > cfg["accept_hi"]:
        raise ValueError("reject_lo must not exceed accept_hi")
    ids = [m["mention_id"] for m in M]
    pairs = candidate_pairs(ids, X, cfg["k"])
    ordered = sorted(pairs, key=lambda p: (ids[p[0]], ids[p[1]]))
    rows = [{"pair": f"P{n:04d}", "a": a, "b": b, "cosine": pairs[(a, b)], "route": route(pairs[(a, b)], cfg)}
            for n, (a, b) in enumerate(ordered, 1)]
    unc = [{"id": r["pair"], "a": r["a"], "b": r["b"]} for r in rows if r["route"] == "UNCERTAIN"]
    reason = bool(cfg["reason"])
    bj = BatchJudge(judge, cfg["pair_batch"], workers=cfg["workers"])
    task = Task("pairs", P.pair_system(reason), P.pair_schema(reason),
                lambda items, errs: P.pair_user(items, M, errs, cfg["evidence_chars"]), "decisions", "pair", P.pair_check)
    res = bj.run(task, unc) if unc else None
    for r in rows:
        ans = res.answers.get(r["pair"]) if res else None
        r["relation"] = ans["relation"] if ans else None
        r["reason"] = (ans or {}).get("reason", "") if ans else (res.unresolved.get(r["pair"], "") if res else "")
        r["status"] = "judged" if ans else "unresolved" if r["route"] == "UNCERTAIN" else "not_judged"
        r["role"] = ("merge_same" if r["relation"] == "SAME_EVENT" else "merge_high" if r["route"] == "HIGH" else
                     "cannot_link" if r["relation"] in ("RELATED_EVENT", "DIFFERENT_EVENT") else "none")
    key = lambda r: (-r["cosine"], ids[r["a"]], ids[r["b"]])                                   # noqa: E731
    merges = sorted((r for r in rows if r["role"] == "merge_same"), key=key) + sorted(
        (r for r in rows if r["role"] == "merge_high"), key=key)
    cid, log = constrained_merge(len(M), [(r["a"], r["b"]) for r in merges],
                                 [(r["a"], r["b"]) for r in rows if r["role"] == "cannot_link"])
    for r in rows:
        r["outcome"], r["blocked_by"] = "", ""
    for r, (outcome, block) in zip(merges, log):
        r["outcome"], r["blocked_by"] = outcome, "" if block is None else "|".join(sorted((ids[block[0]], ids[block[1]])))
    D = pd.DataFrame([{"pair": r["pair"], "mention_a": ids[r["a"]], "mention_b": ids[r["b"]], **{
        k: r[k] for k in ("cosine", "route", "relation", "status", "reason", "role", "outcome", "blocked_by")}} for r in rows])
    count = lambda col, v: int((D[col] == v).sum()) if len(D) else 0                              # noqa: E731
    st = {"pairs": len(rows), "routes": {x: count("route", x) for x in ("HIGH", "UNCERTAIN", "LOW")},
          "relations": {x: count("relation", x) for x in P.RELATIONS}, "unresolved_pairs": count("status", "unresolved"),
          "cannot_link": count("role", "cannot_link"),
          "merges": {"same_merged": int(((D.role == "merge_same") & (D.outcome == "merged")).sum()) if len(D) else 0,
                     "high_merged": int(((D.role == "merge_high") & (D.outcome == "merged")).sum()) if len(D) else 0,
                     "rejected_cannot_link": count("outcome", "rejected_cannot_link"),
                     "already_together": count("outcome", "already_together")},
          "batch_judge": {k: v for k, v in bj.stats.items() if k != "latency_ms"}, "tables": {"pair_decisions.parquet": D}}
    return cluster.names(ids, cid), st

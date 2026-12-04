"""Full LLM (M1): independent batches, then one global reconciliation. No encoder, no retrieval, no registry.

Stage 1: mentions in stream order go to the LLM in independent batches; each request partitions its own mentions into local
clusters. A label (L1, ...) only exists inside one request, so a local cluster is (request, label): BatchJudge tags every
answered row with the request that produced it, which keeps labels of different requests (also the two halves of a split batch,
or a repaired answer) from ever being read as shared. Mentions without a valid answer become singleton local clusters, counted.
Stage 2: the local clusters, each shown by its first, middle and last mention, go to the LLM to be partitioned into events. This
is ONE request when all local clusters fit `reconcile_window`. If they do not, or the request had to be split or a cluster went
unresolved, windows never compared each other: `reconciliation_complete` is false."""

import pandas as pd

from trade_risk_event_clustering import cluster, prompts_batch as P
from trade_risk_event_clustering.batch_judge import BatchJudge, Task

DEFAULTS = {"batch": 40, "reconcile_window": 400, "evidence_chars": 500, "member_chars": 300, "max_output_tokens": 16384, "workers": 1}


def representatives(ix: list[int]) -> list[int]:
    return list(dict.fromkeys([ix[0], ix[len(ix) // 2], ix[-1]]))


def run(M: list[dict], config: dict, judge) -> tuple[dict[str, str], dict]:
    cfg = {**DEFAULTS, **config}
    art = [m["article_id"] for m in M]
    order = cluster.stream_order([m["crawl_time"] for m in M], art, [m["mention_index"] for m in M])
    pos = {M[i]["mention_id"]: n for n, i in enumerate(order)}
    ids = [m["mention_id"] for m in M]
    # stage 1
    b1 = BatchJudge(judge, cfg["batch"], workers=cfg["workers"])
    t1 = Task("local", P.STAGE1_SYSTEM, P.STAGE1_SCHEMA, lambda items, e: P.stage1_user(items, e, cfg["evidence_chars"]),
              "assignments", "mention_id", P.label_check("cluster"), lambda m: m["mention_id"])
    r1 = b1.run(t1, [M[i] for i in order])
    local: dict[tuple, list[int]] = {}
    for i in order:
        a = r1.answers.get(ids[i])
        local.setdefault((a["_request"], a["cluster"]) if a else ("unresolved", ids[i]), []).append(i)
    clusters = sorted(local.items(), key=lambda kv: pos[ids[kv[1][0]]])           # members stay in stream order
    items = [{"id": f"C{n}", "size": len(ix), "articles": len({art[i] for i in ix}), "first": M[ix[0]]["crawl_time"],
              "last": M[ix[-1]]["crawl_time"], "reps": [M[i] for i in representatives(ix)]}
             for n, (_, ix) in enumerate(clusters, 1)]
    # stage 2
    b2 = BatchJudge(judge, cfg["reconcile_window"])
    t2 = Task("reconcile", P.RECON_SYSTEM, P.RECON_SCHEMA, lambda it, e: P.recon_user(it, e, cfg["member_chars"]),
              "assignments", "cluster", P.label_check("event"), lambda c: c["id"])
    r2 = b2.run(t2, items) if len(items) > 1 else None
    ev = {}
    for n, c in enumerate(items):
        a = r2.answers.get(c["id"]) if r2 else None
        ev[n] = (a["_request"], a["event"]) if a else ("single", c["id"])
    events: dict[tuple, list[int]] = {}
    for n in range(len(items)):
        events.setdefault(ev[n], []).append(n)
    label = {}
    for k, ns in events.items():
        for n in ns:
            for i in clusters[n][1]:
                label[i] = min(clusters[m][1][0] for m in ns)
    windows = len({a["_request"] for a in r2.answers.values()}) if r2 else 0
    unresolved_c = len(r2.unresolved) if r2 else 0
    complete = len(items) <= 1 or (windows == 1 and not unresolved_c)
    final = cluster.names(ids, [label[i] for i in range(len(M))])
    T = pd.DataFrame([{"local_cluster": c["id"], "stage1_request": str(k[0]), "stage1_label": str(k[1]), "n_mentions": len(ix),
                       "mention_ids": [ids[i] for i in ix], "stage2_request": str(ev[n][0]), "stage2_label": str(ev[n][1]),
                       "stage2_status": "unresolved" if r2 and c["id"] in r2.unresolved else "answered" if r2 else "not_needed",
                       "event": final[ids[ix[0]]]}
                      for n, (c, (k, ix)) in enumerate(zip(items, clusters))])
    st = {"stage1": {"requests_logical_batches": b1.stats["logical_batches"], "local_clusters": len(items),
                     "singleton_local_clusters": sum(len(ix) == 1 for _, ix in clusters),
                     "unresolved_mentions": len(r1.unresolved), "batch_judge": {k: v for k, v in b1.stats.items() if k != "latency_ms"}},
          "stage2": {"local_clusters_in": len(items), "windows": windows, "reconcile_window": cfg["reconcile_window"],
                     "events_out": len(events), "merged_local_clusters": len(items) - len(events),
                     "unresolved_clusters": unresolved_c, "batch_judge": {k: v for k, v in b2.stats.items() if k != "latency_ms"}},
          "reconciliation_complete": complete, "tables": {"local_clusters.parquet": T}}
    return final, st

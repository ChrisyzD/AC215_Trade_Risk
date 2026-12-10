"""MS5 ML quality checks of the production `bge-pretrained` profile. Read-only, $0, no provider client.

1. Over-merging on the 2026-10-12 production snapshots (Policy, Disruption): for the largest clusters, the similarity
   structure (pairwise cosine, single-link chain depth) and the judged Train-reference pairs that fall inside them.
2. Disruption (and, for comparison, Policy) Validation: B-cubed against the Opus and Grok references and judged-pair
   precision/recall at the production threshold, plus a threshold sweep that is a diagnostic only (production unchanged).

Runs in the production `event-clustering` image (same encoder and clustering code). Encoding uses the pinned BGE weights.
"""

import argparse
import glob
import json
import re
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_event_clustering import cluster, encoder, io

PROFILE = {"threshold": 0.75, "k": 10, "same_article": False, "variant": "desc"}
SWEEP = [round(x, 2) for x in np.arange(0.70, 0.905, 0.01)]
STOP = set("""a an and are as at be by for from has have in is it its of on or that the this to was were will with
after over under into their they which who been not but than also would could new said says""".split())


def one(pattern: str) -> Path:
    hits = sorted(glob.glob(pattern))
    if len(hits) != 1:
        raise SystemExit(f"expected one match for {pattern}, got {len(hits)}")
    return Path(hits[0])


def order_of(M: pd.DataFrame) -> list[int]:
    return cluster.stream_order(list(M["crawl_time"]), list(M["article_id"]), list(M["mention_index"]))


def run_online(X, M, order, threshold):
    return cluster.online(X, order, list(M["article_id"]), threshold, "best", PROFILE["k"], PROFILE["same_article"])


def parents(X, order, labels, threshold, k):
    """The earlier mention each mention linked to under online best-link (None for a cluster seed)."""
    S, out = X @ X.T, {}
    for pos, i in enumerate(order):
        top = sorted(order[:pos], key=lambda j: (-S[i, j], j))[:k]
        out[i] = next((j for j in top if S[i, j] >= threshold), None)
        assert (out[i] is None) == (labels[i] == i)
    return out


def bcubed(pred: dict, gold: dict, ids) -> dict:
    ids = list(ids)
    pc, gc = Counter(pred[i] for i in ids), Counter(gold[i] for i in ids)
    both = Counter((pred[i], gold[i]) for i in ids)
    p = np.mean([both[(pred[i], gold[i])] / pc[pred[i]] for i in ids])
    r = np.mean([both[(pred[i], gold[i])] / gc[gold[i]] for i in ids])
    return {"n": len(ids), "precision": round(p, 4), "recall": round(r, 4), "f1": round(2 * p * r / (p + r), 4)}


def pair_scores(pred: dict, pairs: pd.DataFrame) -> dict:
    """pairs: mention_a, mention_b, same (bool). Predicted same = same cluster."""
    ps = np.array([pred[a] == pred[b] for a, b in zip(pairs["mention_a"], pairs["mention_b"])])
    gs = pairs["same"].to_numpy(bool)
    tp, fp, fn = int((ps & gs).sum()), int((ps & ~gs).sum()), int((~ps & gs).sum())
    p = tp / (tp + fp) if tp + fp else float("nan")
    r = tp / (tp + fn) if tp + fn else float("nan")
    return {"pairs": len(pairs), "positives": int(gs.sum()), "pred_same": int(ps.sum()), "precision": round(p, 4),
            "recall": round(r, 4), "f1": round(2 * p * r / (p + r), 4) if p + r else 0.0}


def terms(texts, n=12):
    c = Counter(w for t in texts for w in set(re.findall(r"[a-z][a-z\-]{2,}", t.lower())) if w not in STOP)
    return [f"{w} ({k})" for w, k in c.most_common(n)]


# ---------------------------------------------------------------------------------------------------------------- 1


def overmerge(model, snap_root: Path, scope: str, constraints: pd.DataFrame, top: int, sample: int) -> dict:
    run, m = io.current(snap_root / scope / "bge-pretrained")
    A = pd.read_parquet(run / "assignments.parquet").reset_index(drop=True)
    t0 = time.monotonic()
    X = encoder.embed(model, A.to_dict("records"), PROFILE["variant"])
    enc_s = time.monotonic() - t0
    order = order_of(A)
    lab = run_online(X, A, order, PROFILE["threshold"])
    names = cluster.names(list(A["mention_id"]), lab)
    reproduced = all(names[mid] == cid for mid, cid in zip(A["mention_id"], A["cluster_id"]))
    par = parents(X, order, lab, PROFILE["threshold"], PROFILE["k"])
    depth = {}
    for i in order:
        depth[i] = 0 if par[i] is None else depth[par[i]] + 1
    S = X @ X.T
    idx = {mid: i for i, mid in enumerate(A["mention_id"])}
    C = constraints[constraints["mention_a"].isin(idx) & constraints["mention_b"].isin(idx)]
    C = C[C["constraint"].isin(("must", "cannot"))]
    same_cluster = np.array([A.at[idx[a], "cluster_id"] == A.at[idx[b], "cluster_id"]
                             for a, b in zip(C["mention_a"], C["mention_b"])])
    is_must = C["constraint"].eq("must").to_numpy()
    sizes = A["cluster_id"].value_counts()
    out = {"scope": scope, "run_id": m["run_id"], "mentions": len(A), "clusters": int(sizes.size),
           "encode_seconds_host": round(enc_s, 2), "labels_reproduced": bool(reproduced),
           "judged_pairs_in_day": {"must": int(is_must.sum()), "cannot": int((~is_must).sum())},
           "whole_day_judged_pairs": {
               "pred_same_must": int((same_cluster & is_must).sum()),
               "pred_same_cannot": int((same_cluster & ~is_must).sum()),
               "pair_precision": round((same_cluster & is_must).sum() / max(same_cluster.sum(), 1), 4),
               "pair_recall": round((same_cluster & is_must).sum() / max(is_must.sum(), 1), 4)},
           "clusters_top": []}
    for cid in sizes.index[:top]:
        mem = [i for i in order if A.at[i, "cluster_id"] == cid]
        sub = S[np.ix_(mem, mem)][np.triu_indices(len(mem), 1)]
        link = [float(S[i, par[i]]) for i in mem if par[i] is not None]
        inside = C[[A.at[idx[a], "cluster_id"] == cid and A.at[idx[b], "cluster_id"] == cid
                    for a, b in zip(C["mention_a"], C["mention_b"])]]
        rel = inside[inside["constraint"].eq("cannot")]["relation"].value_counts().to_dict()
        T = A.loc[mem]
        out["clusters_top"].append({
            "cluster_id": cid, "mentions": len(mem), "articles": int(T["article_id"].nunique()),
            "first": T["crawl_time"].min(), "last": T["crawl_time"].max(),
            "pairwise_cosine": {"mean": round(float(sub.mean()), 3), "p10": round(float(np.quantile(sub, .1)), 3),
                                "min": round(float(sub.min()), 3), "share_below_0.60": round(float((sub < .6).mean()), 3),
                                "share_below_0.75": round(float((sub < .75).mean()), 3)},
            "cosine_to_seed": {"mean": round(float(S[mem[0], mem].mean()), 3),
                               "share_below_0.60": round(float((S[mem[0], mem] < .6).mean()), 3)},
            "link_cosine": {"mean": round(float(np.mean(link)), 3) if link else None,
                            "min": round(float(np.min(link)), 3) if link else None},
            "chain_depth": {"max": int(max(depth[i] for i in mem)),
                            "mean": round(float(np.mean([depth[i] for i in mem])), 2)},
            "judged_pairs_inside": {"must": int(inside["constraint"].eq("must").sum()),
                                    "cannot": int(inside["constraint"].eq("cannot").sum()),
                                    "cannot_by_relation": rel,
                                    "pair_precision": round(inside["constraint"].eq("must").mean(), 4)
                                    if len(inside) else None},
            "top_terms": terms(T["description"]),
            "sample": [T.iloc[j]["description"] for j in np.linspace(0, len(T) - 1, min(sample, len(T))).astype(int)],
        })
    return out


# ---------------------------------------------------------------------------------------------------------------- 2


def validation(model, data: Path, val_dir: Path, unified: Path, domain: str) -> dict:
    V = pd.read_parquet(val_dir / "mentions.parquet")
    V = V[V["domain"].eq(domain)].copy()
    U = pd.read_parquet(unified, columns=["mention_id", "crawl_time", "mention_index"])
    V = V.merge(U, on="mention_id", how="left", validate="one_to_one")
    if V["crawl_time"].isna().any():
        raise SystemExit(f"{domain}: {int(V['crawl_time'].isna().sum())} validation mentions missing from unified table")
    V["crawl_time"] = pd.to_datetime(V["crawl_time"], utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    V = V.reset_index(drop=True)
    X = encoder.embed(model, V.to_dict("records"), PROFILE["variant"])
    P = pd.read_parquet(val_dir / "pairs.parquet")
    P = P[P["pair_domain"].eq(domain)]
    out = {"domain": domain, "mentions": len(V), "days": sorted(V["day"].unique().tolist()),
           "eligible": {a: int(V[f"primary_eligible_{a}"].sum()) for a in ("opus", "grok", "both")}, "modes": {}}
    for mode in ("window", "per_day"):
        res = {}
        for thr in SWEEP:
            lab = np.empty(len(V), dtype=object)
            groups = [V.index] if mode == "window" else [g.index for _, g in V.groupby("day")]
            for g in groups:
                Mg = V.loc[g].reset_index(drop=True)
                lg = run_online(X[list(g)], Mg, order_of(Mg), thr)
                lab[list(g)] = [f"{mode}-{g[0]}-{x}" for x in lg]
            pred = dict(zip(V["mention_id"], lab))
            row = {"largest_cluster": int(pd.Series(lab).value_counts().iloc[0]),
                   "clusters": int(pd.Series(lab).nunique())}
            for a in ("opus", "grok"):
                for mask in (f"primary_eligible_{a}", "primary_eligible_both"):
                    E = V[V[mask]]
                    gold = dict(zip(E["mention_id"], E[f"reference_event_id_{a}"]))
                    row[f"b3_{a}_{mask.replace('primary_eligible_', 'elig_')}"] = bcubed(pred, gold, E["mention_id"])
                Pa = P[P[f"eligible_{a}"].astype(bool)].assign(same=lambda d, a=a: d[f"label_{a}"].eq("SAME_EVENT"))
                row[f"pairs_{a}"] = pair_scores(pred, Pa)
            row["b3_mean_both_mask"] = round(np.mean([row[f"b3_{a}_elig_both"]["f1"] for a in ("opus", "grok")]), 4)
            row["pair_f1_mean"] = round(np.mean([row[f"pairs_{a}"]["f1"] for a in ("opus", "grok")]), 4)
            res[f"{thr:.2f}"] = row
        out["modes"][mode] = res
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, required=True, help="data/dev (read-only)")
    p.add_argument("--snapshots", type=Path, required=True, help="output root with <scope>/bge-pretrained")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--top", type=int, default=3)
    p.add_argument("--sample", type=int, default=12)
    a = p.parse_args()
    ref = a.data / "events/identity_v2/reference/v3/exports"
    model = encoder.load()
    # 10-12 is the Train day of both scopes: its eligible silver pair labels (train-bge-v2 = Policy + Disruption)
    train = one(str(ref / "train-bge-v2/runs/*/pairs.parquet"))
    T = pd.read_parquet(train, columns=["mention_a", "mention_b", "label", "relation", "eligible_for_training"])
    T = T[T["eligible_for_training"].astype(bool)]
    C = pd.DataFrame({"mention_a": T["mention_a"], "mention_b": T["mention_b"], "relation": T["relation"],
                      "constraint": np.where(T["label"].eq("SAME_EVENT"), "must", "cannot")})
    unified = one(str(a.data / "events/event_mentions/runs/20261203T022755060257Z-e8034c/event_mentions.parquet"))
    val_dir = one(str(ref / "validation-bge-v2/runs/*/mentions.parquet")).parent
    report = {"profile": PROFILE, "sweep": [SWEEP[0], SWEEP[-1]], "sources": {
        "train_pairs": str(train.relative_to(a.data)),
        "validation": str(val_dir.relative_to(a.data)), "unified": str(unified.relative_to(a.data))},
        "overmerge": [overmerge(model, a.snapshots, s, C, a.top, a.sample) for s in ("policy", "disruption")],
        "validation": [validation(model, a.data, val_dir, unified, d) for d in ("disruption", "policy")]}
    a.out.mkdir(parents=True, exist_ok=True)
    # article text (description samples) stays out of the numbers file, which is the one kept in the repository
    samples = {f"{o['scope']}/{c['cluster_id']}": c.pop("sample") for o in report["overmerge"] for c in o["clusters_top"]}
    (a.out / "ml_quality_samples.local.json").write_text(json.dumps(samples, indent=1))
    (a.out / "ml_quality.json").write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps({"written": str(a.out / "ml_quality.json")}))


if __name__ == "__main__":
    main()

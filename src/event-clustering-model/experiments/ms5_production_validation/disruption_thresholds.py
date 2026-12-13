"""Disruption threshold comparison for the pretrained BGE profile (analysis only; production defaults unchanged).

For thresholds 0.75 / 0.80 / 0.81 / 0.85 with everything else fixed (`online_best`, k 10, `same_article=false`, `desc`):
- Validation (20261026 + 20261109; Opus and Grok references), clustered per day as the `--day` job does and as one
  window: B-cubed F1 on the both-eligible and own masks, judged-pair precision/recall, cluster size distribution;
- the 2026-10-12 production day against its Train silver pair labels (pretrained BGE never saw them);
- the largest clusters at each threshold, with their judged pairs, reference events spanned and cannot-link relations
  (typical over-merging cases). Description samples go to a separate untracked file.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

import ml_quality as mq
from trade_risk_event_clustering import encoder, io

THRESHOLDS = (0.75, 0.80, 0.81, 0.85)
BINS = [(1, 1), (2, 4), (5, 9), (10, 19), (20, 49), (50, 10**9)]


def sizes(labels) -> dict:
    s = pd.Series(labels).value_counts()
    return {"clusters": int(s.size), "max": int(s.max()), "p90": float(np.quantile(s, .9)),
            "mentions_in_top3": int(s.head(3).sum()),
            "by_size": {f"{a}-{b}" if b < 10**9 else f"{a}+": int(((s >= a) & (s <= b)).sum()) for a, b in BINS}}


def cluster_per(V, X, thr, mode):
    lab = np.empty(len(V), dtype=object)
    groups = [V.index] if mode == "window" else [g.index for _, g in V.groupby("day")]
    for g in groups:
        Mg = V.loc[g].reset_index(drop=True)
        lab[list(g)] = [f"{mode}-{g[0]}-{x}" for x in mq.run_online(X[list(g)], Mg, mq.order_of(Mg), thr)]
    return lab


def cases(V, lab, pairs_by_ann, top=3):
    """Largest clusters: size, judged pairs inside per annotator, reference events spanned, cannot relations."""
    s = pd.Series(lab).value_counts()
    out, samples = [], {}
    for cid in s.index[:top]:
        idx = np.where(lab == cid)[0]
        mem = set(V.loc[idx, "mention_id"])
        row = {"cluster": str(cid), "mentions": len(idx), "articles": int(V.loc[idx, "article_id"].nunique()),
               "days": sorted(V.loc[idx, "day"].unique().tolist()), "top_terms": mq.terms(V.loc[idx, "description"], 10)}
        for a, P in pairs_by_ann.items():
            inside = P[P["mention_a"].isin(mem) & P["mention_b"].isin(mem)]
            refs = V.loc[idx][V.loc[idx, f"primary_eligible_{a}"]][f"reference_event_id_{a}"]
            row[a] = {"judged_same": int(inside["same"].sum()), "judged_different": int((~inside["same"]).sum()),
                      "pair_precision": round(float(inside["same"].mean()), 3) if len(inside) else None,
                      "different_by_relation": inside.loc[~inside["same"], "relation"].value_counts().to_dict(),
                      "reference_events_spanned": int(refs.nunique()), "eligible_members": int(len(refs))}
        out.append(row)
        # one description per reference event (Opus), to show what was merged
        sub = V.loc[idx]
        ex = sub[sub["primary_eligible_opus"]].drop_duplicates("reference_event_id_opus")["description"].head(6).tolist()
        samples[str(cid)] = ex or sub["description"].head(6).tolist()
    return out, samples


def validation(model, val_dir: Path, unified: Path) -> tuple[dict, dict]:
    V = pd.read_parquet(val_dir / "mentions.parquet")
    V = V[V["domain"].eq("disruption")]
    U = pd.read_parquet(unified, columns=["mention_id", "crawl_time", "mention_index"])
    V = V.merge(U, on="mention_id", how="left", validate="one_to_one").reset_index(drop=True)
    V["crawl_time"] = pd.to_datetime(V["crawl_time"], utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    X = encoder.embed(model, V.to_dict("records"), "desc")
    P = pd.read_parquet(val_dir / "pairs.parquet")
    P = P[P["pair_domain"].eq("disruption")]
    pairs = {a: P[P[f"eligible_{a}"].astype(bool)].assign(same=lambda d, a=a: d[f"label_{a}"].eq("SAME_EVENT"),
                                                          relation=lambda d, a=a: d[f"relation_{a}"])
             for a in ("opus", "grok")}
    out, samples = {}, {}
    for mode in ("per_day", "window"):
        for thr in THRESHOLDS:
            lab = cluster_per(V, X, thr, mode)
            pred = dict(zip(V["mention_id"], lab))
            row = {"sizes": sizes(lab)}
            for a in ("opus", "grok"):
                for mask in (f"primary_eligible_{a}", "primary_eligible_both"):
                    E = V[V[mask]]
                    row[f"b3_{a}_{mask.replace('primary_eligible_', 'elig_')}"] = mq.bcubed(
                        pred, dict(zip(E["mention_id"], E[f"reference_event_id_{a}"])), E["mention_id"])
                row[f"pairs_{a}"] = mq.pair_scores(pred, pairs[a])
            row["cases"], samples[f"{mode}/{thr:.2f}"] = cases(V, lab, pairs)
            out[f"{mode}/{thr:.2f}"] = row
    return out, samples


def production_day(model, snap: Path, train_pairs: Path) -> dict:
    run, _ = io.current(snap / "disruption" / "bge-pretrained")
    A = pd.read_parquet(run / "assignments.parquet").reset_index(drop=True)
    X = encoder.embed(model, A.to_dict("records"), "desc")
    T = pd.read_parquet(train_pairs, columns=["mention_a", "mention_b", "label", "eligible_for_training"])
    T = T[T["eligible_for_training"].astype(bool)]
    ids = set(A["mention_id"])
    T = T[T["mention_a"].isin(ids) & T["mention_b"].isin(ids)].assign(same=lambda d: d["label"].eq("SAME_EVENT"))
    out = {}
    for thr in THRESHOLDS:
        lab = np.array(mq.run_online(X, A, mq.order_of(A), thr))
        pred = dict(zip(A["mention_id"], lab))
        sz = sizes(lab)
        stories = pd.Series(A["story_id"].values, index=lab).groupby(level=0).nunique()
        out[f"{thr:.2f}"] = {"sizes": sz, "largest_cluster_stories": int(stories.max()),
                             "pairs_train": mq.pair_scores(pred, T)}
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--snapshots", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    ref = a.data / "events/identity_v2/reference/v3/exports"
    model = encoder.load()
    val_dir = mq.one(str(ref / "validation-bge-v2/runs/*/mentions.parquet")).parent
    unified = mq.one(str(a.data / "events/event_mentions/runs/20261203T022755060257Z-e8034c/event_mentions.parquet"))
    val, samples = validation(model, val_dir, unified)
    report = {"thresholds": THRESHOLDS, "fixed": {k: v for k, v in mq.PROFILE.items() if k != "threshold"},
              "validation": val,
              "production_20261012": production_day(model, a.snapshots,
                                                     mq.one(str(ref / "train-bge-v2/runs/*/pairs.parquet")))}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "disruption_thresholds.json").write_text(json.dumps(report, indent=1, default=str))
    (a.out / "disruption_thresholds_samples.local.json").write_text(json.dumps(samples, indent=1))
    print(json.dumps({"written": str(a.out / "disruption_thresholds.json")}))


if __name__ == "__main__":
    main()

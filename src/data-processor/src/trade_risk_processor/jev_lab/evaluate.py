"""Score a cascade (layer 1 coarse rule, then Jev score >= threshold) against a gold week.

Weighted numbers estimate the whole week (each sampled article counts as `weight` articles); unweighted numbers
count the 1,500 sampled articles. The weighted ones are noisy: one stratum (N_rest, ~250 samples standing for
~340,000 articles) carries ~1,370 per article. Report both.
"""

import numpy as np
import pandas as pd


def recall(d: pd.DataFrame, keep: pd.Series, weighted: bool = True) -> float:
    w = d["weight"] if weighted else pd.Series(1.0, index=d.index)
    den = (w * d["rel"]).sum()
    return float((w * (keep & d["rel"])).sum() / den) if den else float("nan")


def precision(d: pd.DataFrame, keep: pd.Series, weighted: bool = True) -> float:
    w = d["weight"] if weighted else pd.Series(1.0, index=d.index)
    den = (w * keep).sum()
    return float((w * (keep & d["rel"])).sum() / den) if den else float("nan")


def bootstrap_recall(d: pd.DataFrame, keep: pd.Series, n: int = 500, seed: int = 0) -> tuple[float, float]:
    """95% interval, resampling within each stratum (the sample was drawn per stratum)."""
    rng = np.random.default_rng(seed)
    d = d.assign(_keep=keep.values)
    groups = [g for _, g in d.groupby("stratum")]
    r = []
    for _ in range(n):
        b = pd.concat([g.iloc[rng.integers(0, len(g), len(g))] for g in groups])
        r.append(recall(b, b["_keep"]))
    lo, hi = np.nanpercentile(r, [2.5, 97.5])
    return float(lo), float(hi)


def kept(d: pd.DataFrame, t: float) -> pd.Series:
    return d["coarse"] & (d["score"] >= t).fillna(False)


def pick_threshold(d: pd.DataFrame, target: float, weighted: bool = True) -> float:
    """Largest threshold whose cascade recall on this (tune) week stays >= target."""
    cands = sorted(set(d.loc[d["coarse"], "score"].dropna().round(3)), reverse=True)
    for t in cands:
        if recall(d, kept(d, t), weighted) >= target:
            return float(t)
    return 0.0


def report(d: pd.DataFrame, t: float) -> dict:
    k = kept(d, t)
    lo, hi = bootstrap_recall(d, k)
    W = d["weight"]
    out = {
        "threshold": t,
        "kept_per_week": round(float((W * k).sum())),
        "coarse_kept_per_week": round(float((W * d["coarse"]).sum())),
        "share_of_coarse_kept": round(float((W * k).sum() / (W * d["coarse"]).sum()), 3),
        "recall_weighted": round(recall(d, k), 3),
        "recall_weighted_ci95": [round(lo, 2), round(hi, 2)],
        "recall_unweighted": round(recall(d, k, False), 3),
        "recall_policy_unweighted": round(recall(d[d["category"] == "policy"], k[d["category"] == "policy"], False), 3),
        "recall_disruption_unweighted": round(
            recall(d[d["category"] == "disruption"], k[d["category"] == "disruption"], False), 3),
        "precision_weighted": round(precision(d, k), 3),
        "precision_unweighted": round(precision(d, k, False), 3),
        "coarse_recall_unweighted": round(recall(d, d["coarse"], False), 3),
        "missed_relevant": d.loc[d["rel"] & ~k, "title"].head(15).tolist(),
        "n_articles": int(len(d)), "n_relevant": int(d["rel"].sum()), "n_unscored": int(d.loc[d["coarse"], "score"].isna().sum()),
    }
    rel_kept = d[d["rel"] & k]
    if "tag_category" in d and d["tag_category"].notna().any():
        out["category_tag_correct"] = round(float((rel_kept["tag_category"] == rel_kept["category"]).mean()), 3)
    if "tag_sector" in d and d["tag_sector"].notna().any():
        hit = [s in (p if isinstance(p, (list, np.ndarray)) else []) for s, p in zip(rel_kept["tag_sector"], rel_kept["products"])]
        out["sector_tag_matches_gold"] = round(float(np.mean(hit)), 3) if hit else None
    return out

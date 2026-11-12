"""The student's numbers on an evaluation week, without data-processor: point estimates only.

Recall under a retention budget is computed exactly as layer2_eval computes it (evaluate.Evaluator.at_share's point):
the threshold is the smallest score whose kept share of the pass set, post-stratified from the retention sample, is
at most the budget; recall is the label-weighted share of the relevant English layer-1-pass articles kept.
tests/test_metrics.py checks these against layer2_eval's published numbers for v2_mean. Intervals and paired
differences come from data-processor (`layer2-eval student-eval`), which runs the same code as every question set.
"""

import numpy as np
import pandas as pd

from trade_risk_training import config

LABELS = ("relevant", "borderline", "none")


def _clean(s) -> np.ndarray:
    s = np.asarray(s, dtype=float)
    return np.where(np.isnan(s), -np.inf, s)


def _scores_for(scores: pd.Series, week: str, row_ids) -> np.ndarray:
    """scores is indexed by (week, row_id); a row without a score counts as not kept, as in layer2_eval."""
    idx = pd.MultiIndex.from_arrays([np.full(len(row_ids), week), np.asarray(row_ids)])
    return _clean(scores.reindex(idx).to_numpy())


def threshold_for_share(scores: pd.Series, retention: pd.DataFrame, pass_set: dict, share: float) -> float:
    """Smallest candidate threshold whose pooled, post-stratified kept share is <= share (+inf keeps nothing)."""
    parts = []
    for w, R in retention.groupby("week", sort=True):
        s = _scores_for(scores, w, R["row_id"])
        for _, g in R.reset_index(drop=True).groupby("region", sort=True):
            parts.append((int(g["N_h"].iloc[0]), s[g.index.to_numpy()]))
    C = np.unique(np.concatenate([p[1] for p in parts] + [np.array([np.inf])]))
    kept = np.zeros(len(C))
    for N_h, s in parts:
        if len(s):
            cnt = np.bincount(np.searchsorted(C, s), minlength=len(C))
            kept += N_h * cnt[::-1].cumsum()[::-1] / len(s)
    N = sum(pass_set[w] for w in retention["week"].unique())
    ok = kept / N <= share + 1e-12
    return float(C[int(np.argmax(ok))])


def kept_share(scores: pd.Series, retention: pd.DataFrame, pass_set: dict, t: float) -> float:
    kept = 0.0
    for w, R in retention.groupby("week", sort=True):
        s = _scores_for(scores, w, R["row_id"])
        for _, g in R.reset_index(drop=True).groupby("region", sort=True):
            kept += int(g["N_h"].iloc[0]) * (s[g.index.to_numpy()] >= t).mean()
    return kept / sum(pass_set[w] for w in retention["week"].unique())


def at_share(scores: pd.Series, labels: pd.DataFrame, retention: pd.DataFrame, pass_set: dict,
             share: float = config.BUDGET) -> dict:
    """Threshold, kept share, recall overall and per category, and the kept composition at a retention budget."""
    t = threshold_for_share(scores, retention, pass_set, share)
    L = labels.reset_index(drop=True)
    idx = pd.MultiIndex.from_arrays([L["week"].astype(str).to_numpy(), L["row_id"].to_numpy()])
    kept = _clean(scores.reindex(idx).to_numpy()) >= t
    en, l1 = L["english"].to_numpy(bool), L["l1"].to_numpy(bool)
    lab, cat, w = L["llm_label"].to_numpy(), L["llm_category"].to_numpy(), L["weight"].to_numpy(float)
    rel = (lab == "relevant") & en & l1

    def recall(mask):
        d = (w * mask).sum()
        return float((w * mask * kept).sum() / d) if d else float("nan")

    en_l1_kept = (w * (en & l1 & kept)).sum()
    return {"budget": share, "threshold": t, "kept_share": kept_share(scores, retention, pass_set, t),
            "recall": recall(rel),
            "recall_by_category": {c: recall(rel & (cat == c)) for c in ("policy", "disruption")},
            "kept_share_by_label": {x: float((w * ((lab == x) & en & l1 & kept)).sum() / en_l1_kept)
                                    if en_l1_kept else float("nan") for x in LABELS}}


def agreement(student: pd.DataFrame, teacher: pd.DataFrame, retention: pd.DataFrame, pass_set: dict,
              share: float = config.BUDGET) -> dict:
    """How closely the student follows Jev where Jev answered (the labelled pass rows and the retention sample of an
    evaluation week). student and teacher: week, row_id, score, p_policy, p_disruption, p_none, trade_effect."""
    M = teacher.merge(student, on=["week", "row_id"], suffixes=("_jev", "_student"))
    out = {"rows": len(M),
           "score_mae": float(np.abs(M["score_jev"] - M["score_student"]).mean()),
           "score_spearman": float(M["score_jev"].rank().corr(M["score_student"].rank())),
           "trade_effect_mae": float(np.abs(M["trade_effect_jev"] - M["trade_effect_student"]).mean())}
    P = M[[f"p_{c}_jev" for c in config.CATEGORIES]].to_numpy(float)
    P = P / P.sum(axis=1, keepdims=True)
    Q = np.clip(M[[f"p_{c}_student" for c in config.CATEGORIES]].to_numpy(float), 1e-7, 1.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        kl = np.where(P > 0, P * (np.log(np.clip(P, 1e-12, 1)) - np.log(Q)), 0.0).sum(axis=1)
    out["category_kl"] = float(kl.mean())
    out["category_argmax_agreement"] = float((P.argmax(1) == Q.argmax(1)).mean())
    # keep decisions at the budget, each at its own threshold, on the retention sample (post-stratified)
    js = teacher.set_index(["week", "row_id"])["score"]
    ss = student.set_index(["week", "row_id"])["score"]
    tj = threshold_for_share(js, retention, pass_set, share)
    ts = threshold_for_share(ss, retention, pass_set, share)
    agree = 0.0
    for w, R in retention.groupby("week", sort=True):
        a = _scores_for(js, w, R["row_id"]) >= tj
        b = _scores_for(ss, w, R["row_id"]) >= ts
        for _, g in R.reset_index(drop=True).groupby("region", sort=True):
            i = g.index.to_numpy()
            agree += int(g["N_h"].iloc[0]) * (a[i] == b[i]).mean()
    out["keep_agreement_at_budget"] = agree / sum(pass_set[w] for w in retention["week"].unique())
    out["threshold_jev_at_budget"], out["threshold_student_at_budget"] = tj, ts
    return out


def evaluate(pred: pd.DataFrame, snap, split: str = "val", share: float = config.BUDGET) -> dict:
    """Everything the student is judged on for one split of a snapshot: its own numbers at the budget, the same for
    Jev (the teacher, v2_mean) on the same rows, and the agreement between the two."""
    weeks = snap.weeks(split)
    L = snap.labels[snap.labels["week"].isin(weeks)]
    R = snap.retention[snap.retention["week"].isin(weeks)]
    T = snap.teacher[snap.teacher["week"].isin(weeks)]
    ps = {w: snap.manifest["pass_set"][w] for w in weeks}
    s = pred.set_index(["week", "row_id"])["score"]
    j = T.set_index(["week", "row_id"])["score"]
    return {"split": split, "weeks": weeks, "budget": share,
            "student": at_share(s, L, R, ps, share), "jev": at_share(j, L, R, ps, share),
            "agreement": agreement(pred, T, R, ps, share)}

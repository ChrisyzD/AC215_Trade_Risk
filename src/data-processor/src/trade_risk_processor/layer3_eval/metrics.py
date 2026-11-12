"""Layer-3 statistics against reference labels.

Classes: policy and disruption (label relevant, by category), borderline, none; an answer that is not ok (blocked,
invalid, failed) is its own class, unjudged, and never counts as relevant. Rates come from the labelled simple random
sample of the week's kept set (srs rows), so each row weighs the same. Intervals are percentile intervals over
N_BOOT bootstrap draws of those rows, drawn once per week from SEED: every variant is scored on the same draws, so a
difference between two variants is paired.

The reference is a labeller's judgment, not the truth: every number here is agreement with it.
"""

import numpy as np
import pandas as pd

from trade_risk_processor.layer3_eval import config

CLASSES = ("policy", "disruption", "borderline", "none")


def klass(label: pd.Series, category: pd.Series, status: pd.Series | None = None) -> np.ndarray:
    lab = label.astype("string").fillna("").to_numpy(dtype=object)
    cat = category.astype("string").fillna("").to_numpy(dtype=object)
    out = np.where(lab == "relevant", cat, lab).astype(object)
    if status is not None:
        out = np.where(status.astype("string").fillna("").to_numpy(dtype=object) == "ok", out, "unjudged")
    return out


def draws(n: int, week: str) -> np.ndarray:
    rng = np.random.default_rng([config.SEED, int(week), n])
    return rng.integers(0, n, size=(config.N_BOOT, n))


def _ratio(num: np.ndarray, den: np.ndarray) -> float:
    d = den.sum()
    return float(num.sum() / d) if d else float("nan")


def rates(ref: np.ndarray, got: np.ndarray) -> dict:
    """Point rates of one variant against the reference (arrays of classes, same rows)."""
    rr, gr = np.isin(ref, ("policy", "disruption")), np.isin(got, ("policy", "disruption"))
    out = {"relevant_precision": _ratio(rr & gr, gr), "relevant_recall": _ratio(rr & gr, rr),
           "kept_share": float(gr.mean()), "accuracy": float((ref == got).mean())}
    p, r = out["relevant_precision"], out["relevant_recall"]
    out["relevant_f1"] = 2 * p * r / (p + r) if p + r else float("nan")
    for c in CLASSES:
        out[f"{c}_precision"] = _ratio((got == c) & (ref == c), got == c)
        out[f"{c}_recall"] = _ratio((got == c) & (ref == c), ref == c)
    out["relevant_lost_to_borderline"] = _ratio(rr & (got == "borderline"), rr)
    out["relevant_lost_to_none"] = _ratio(rr & np.isin(got, ("none", "unjudged")), rr)
    out["borderline_kept_as_relevant"] = _ratio((ref == "borderline") & gr, ref == "borderline")
    out["none_kept_as_relevant"] = _ratio((ref == "none") & gr, ref == "none")
    return out


def with_ci(ref: np.ndarray, got: np.ndarray, D: np.ndarray) -> dict:
    """{rate: [point, lo, hi]}: the point on all rows, the interval over the draws D."""
    point = rates(ref, got)
    boot = [rates(ref[i], got[i]) for i in D]
    out = {}
    for k, v in point.items():
        b = np.array([x[k] for x in boot], dtype=float)
        b = b[~np.isnan(b)]
        out[k] = [v, *(np.percentile(b, [2.5, 97.5]).tolist() if len(b) else [np.nan, np.nan])]
    return out


def paired(ref: np.ndarray, a: np.ndarray, b: np.ndarray, D: np.ndarray) -> dict:
    """b - a for every rate: the point and the interval over the same draws."""
    pa, pb = rates(ref, a), rates(ref, b)
    out = {}
    boot = [(rates(ref[i], a[i]), rates(ref[i], b[i])) for i in D]
    for k in pa:
        d = np.array([y[k] - x[k] for x, y in boot], dtype=float)
        d = d[~np.isnan(d)]
        out[k] = [pb[k] - pa[k], *(np.percentile(d, [2.5, 97.5]).tolist() if len(d) else [np.nan, np.nan])]
    return out


def confusion(ref: np.ndarray, got: np.ndarray) -> dict:
    cols = [*CLASSES, "unjudged"]
    t = pd.crosstab(pd.Series(ref, name="reference"), pd.Series(got, name="layer3")).reindex(
        index=list(CLASSES), columns=cols, fill_value=0)
    return {r: {c: int(t.loc[r, c]) for c in cols} for r in t.index}


def _set(v) -> frozenset:
    return frozenset(v) if isinstance(v, (list, tuple, np.ndarray)) else frozenset()


def _missing(v) -> bool:
    return v is None or (not isinstance(v, (list, tuple, np.ndarray)) and bool(pd.isna(v)))


def _eq(a, b) -> bool:
    """Equal values, or both missing (None, NaN, pd.NA)."""
    if _missing(a) or _missing(b):
        return _missing(a) and _missing(b)
    return bool(a == b)


def _share(x: list[bool]) -> float | None:
    return float(np.mean(x)) if x else None


def fields(R: pd.DataFrame, G: pd.DataFrame) -> dict:
    """Field agreement on the rows both call relevant policy (policy fields) or relevant disruption (disruption
    fields), and borderline types on rows both call borderline. R and G share their row order."""
    rc, gc = klass(R["label"], R["category"]), klass(G["label"], G["category"], G["judge_status"])
    out = {}
    pol = np.flatnonzero((rc == "policy") & (gc == "policy"))
    if len(pol):
        r, g = R.iloc[pol], G.iloc[pol]
        same = lambda c: _share([_eq(a, b) for a, b in zip(r[c], g[c])])   # noqa: E731
        sets = lambda c: _share([_set(a) == _set(b) for a, b in zip(r[c], g[c])])   # noqa: E731
        hs2 = [bool({x[:2] for x in _set(a)} & {x[:2] for x in _set(b)}) for a, b in zip(r["hs_codes"], g["hs_codes"])
               if _set(a) and _set(b)]
        hs4 = [_set(a) == _set(b) for a, b in zip(r["hs_codes"], g["hs_codes"]) if _set(a) and _set(b)]
        out["policy"] = {
            "rows": len(pol), "implementers_same": sets("implementers"),
            "implementers_overlap": _share([bool(_set(a) & _set(b)) for a, b in zip(r["implementers"],
                                                                                   g["implementers"])]),
            "affected_same": sets("affected"), "instrument": same("instrument"), "direction": same("direction"),
            "stage": same("stage"), "evidence": same("evidence"), "more_measures": same("more_measures"),
            "effective_date": same("effective_date"),
            "hs_both_given": len(hs4), "hs_neither_given": int(sum(not _set(a) and not _set(b) for a, b in
                                                                   zip(r["hs_codes"], g["hs_codes"]))),
            "hs2_overlap": _share(hs2), "hs4_same": _share(hs4),
            "stage_confusion": pd.crosstab(r["stage"].to_numpy(), g["stage"].to_numpy()).to_dict()}
    dis = np.flatnonzero((rc == "disruption") & (gc == "disruption"))
    if len(dis):
        r, g = R.iloc[dis], G.iloc[dis]
        out["disruption"] = {"rows": len(dis), **{c: _share([_eq(a, b) for a, b in zip(r[c], g[c])])
                                                  for c in ("disruption_type", "chokepoint", "disruption_status")},
                             "countries_same": _share([_set(a) == _set(b) for a, b in
                                                       zip(r["disruption_countries"], g["disruption_countries"])])}
    bl = np.flatnonzero((rc == "borderline") & (gc == "borderline"))
    if len(bl):
        out["borderline"] = {"rows": len(bl), "type": _share([_eq(a, b) for a, b in zip(R.iloc[bl]["borderline_type"],
                                                                                    G.iloc[bl]["borderline_type"])]),
                             "category": _share([_eq(a, b) for a, b in zip(R.iloc[bl]["category"],
                                                                        G.iloc[bl]["category"])])}
    both = np.flatnonzero(np.isin(rc, ("policy", "disruption", "borderline")) & np.isin(gc, ("policy", "disruption",
                                                                                         "borderline")))
    if len(both):
        out["sectors_jaccard"] = float(np.mean([len(_set(a) & _set(b)) / max(len(_set(a) | _set(b)), 1)
                                                for a, b in zip(R.iloc[both]["sectors"], G.iloc[both]["sectors"])]))
    return out


def by_source(ref: np.ndarray, got: np.ndarray, source: np.ndarray) -> dict:
    return {str(s): {"rows": int((source == s).sum()), **{k: v for k, v in rates(ref[source == s], got[source == s]).items()
                                                         if k in ("relevant_precision", "relevant_recall", "accuracy")}}
            for s in sorted(set(source))}


def human(audit: pd.DataFrame, gc: np.ndarray, rc: np.ndarray) -> dict:
    """The audited rows: agreement of the reference and of layer 3 with the human's title-only relevance (relevant =
    policy or disruption; the human audit has no borderline class; unreadable rows left out)."""
    h = audit["human_category"].to_numpy()
    keep = h != "unreadable"
    hr = np.isin(h[keep], ("policy", "disruption"))
    rr = np.isin(rc[keep], ("policy", "disruption"))
    gr = np.isin(gc[keep], ("policy", "disruption"))
    return {"rows": int(keep.sum()), "human_relevant": int(hr.sum()),
            "reference_agrees": float((rr == hr).mean()) if keep.any() else None,
            "layer3_agrees": float((gr == hr).mean()) if keep.any() else None,
            "layer3_relevant_of_human_relevant": float(gr[hr].mean()) if hr.any() else None,
            "layer3_relevant_of_human_none": float(gr[~hr].mean()) if (~hr).any() else None}

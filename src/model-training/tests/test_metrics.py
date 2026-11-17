import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from trade_risk_training import metrics, snapshot


def brute_threshold(s_by_region: dict, N_by_region: dict, N: int, share: float) -> float:
    cands = sorted(set(np.concatenate(list(s_by_region.values()))) | {np.inf})
    for t in cands:                                   # smallest candidate whose kept share is within the budget
        kept = sum(N_by_region[r] * (s >= t).mean() for r, s in s_by_region.items())
        if kept / N <= share + 1e-12:
            return t
    return np.inf


def test_threshold_and_recall_match_a_brute_force_reading():
    rng = np.random.default_rng(1)
    week = "20260119"
    R = pd.DataFrame({"week": week, "row_id": np.arange(300), "region": np.where(np.arange(300) < 200, "coarse", "dropped")})
    R["n_h"] = R.groupby("region")["row_id"].transform("size")
    R["N_h"] = np.where(R["region"] == "coarse", 5000, 900)
    s = pd.Series(np.round(rng.random(300), 2), index=pd.MultiIndex.from_arrays([R["week"], R["row_id"]]))
    N = {week: 5900}
    for share in (0.05, 0.12, 0.5):
        t = metrics.threshold_for_share(s, R, N, share)
        by = {r: s.to_numpy()[g.index] for r, g in R.groupby("region")}
        assert t == brute_threshold(by, {"coarse": 5000, "dropped": 900}, 5900, share)
        assert metrics.kept_share(s, R, N, t) <= share + 1e-12
    L = pd.DataFrame({"week": week, "row_id": [0, 1, 2, 250], "weight": [1.0, 3.0, 2.0, 4.0],
                      "llm_label": ["relevant", "relevant", "none", "relevant"],
                      "llm_category": ["policy", "disruption", "none", "policy"], "english": True, "l1": True})
    x = metrics.at_share(s, L, R, N, 0.5)
    kept = s.to_numpy()[[0, 1, 250]] >= x["threshold"]
    assert x["recall"] == pytest.approx((np.array([1.0, 3.0, 4.0]) * kept).sum() / 8.0)
    assert x["recall_by_category"]["policy"] == pytest.approx((np.array([1.0, 4.0]) * kept[[0, 2]]).sum() / 5.0)


def test_a_missing_score_is_not_kept():
    week = "w"
    R = pd.DataFrame({"week": week, "row_id": [0, 1], "region": "coarse", "n_h": 2, "N_h": 2})
    s = pd.Series([0.9], index=pd.MultiIndex.from_tuples([(week, 0)]))
    L = pd.DataFrame({"week": week, "row_id": [0, 1], "weight": 1.0, "llm_label": "relevant",
                      "llm_category": "policy", "english": True, "l1": True})
    x = metrics.at_share(s, L, R, {week: 2}, 0.5)
    assert x["recall"] == 0.5 and x["kept_share"] == 0.5


def test_agreement_is_perfect_for_the_teacher_itself(snap_dir):
    snap = snapshot.load(str(snap_dir))
    T = snap.teacher[snap.teacher["week"].isin(snap.weeks("val"))]
    res = metrics.evaluate(T[["week", "row_id", "score", "p_policy", "p_disruption", "p_none", "trade_effect"]], snap)
    a = res["agreement"]
    assert a["score_mae"] == 0 and a["keep_agreement_at_budget"] == 1 and a["category_kl"] < 1e-9
    assert res["student"] == res["jev"]


# The real validation week, when its snapshot is on this machine: v2_mean's own scores must give back the numbers
# layer2_eval published (experiments/layer2/results/v2_mean.w20261005.json).
LOCAL = Path(os.environ.get("STUDENT_LOCAL_SNAPSHOT",
                            "/home/haolin/projects/data/trade-risk/layer1/layer2/student/sdbfc578052"))


@pytest.mark.skipif(not (LOCAL / "manifest.json").exists(), reason="the real snapshot is not on this machine")
def test_parity_with_layer2_eval_on_the_validation_week():
    snap = snapshot.load(str(LOCAL))
    T = snap.teacher[snap.teacher["week"].isin(snap.weeks("val"))]
    s = T.set_index(["week", "row_id"])["score"]
    published = {0.15: (0.55, 0.149968, 0.984991, 0.97382, 0.997007),
                 0.20: (0.445, 0.198234, 0.986433, 0.976603, 0.997007)}
    for share, (t, kept, rec, pol, dis) in published.items():
        x = metrics.at_share(s, snap.labels, snap.retention, snap.manifest["pass_set"], share)
        assert x["threshold"] == pytest.approx(t)
        assert round(x["kept_share"], 6) == kept and round(x["recall"], 6) == rec
        assert round(x["recall_by_category"]["policy"], 6) == pol
        assert round(x["recall_by_category"]["disruption"], 6) == dis

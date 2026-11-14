import numpy as np
import pandas as pd

from trade_risk_forecaster import experiments as ex
from trade_risk_forecaster import tracks
from trade_risk_forecaster.baselines import build_panel


def _ev(cid, stage, date, known=None):
    return {"candidate_id": cid, "stage": stage, "date": date,
            "available_at": pd.Timestamp(known or date, tz="UTC")}


def _panel(n=40, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        start = pd.Timestamp("2018-01-01") + pd.Timedelta(weeks=int(rng.integers(0, 330)))
        cid = f"K{i}"
        rows.append(_ev(cid, "itc_instituted", start))
        rows.append(_ev(cid, "itc_prelim_aff", start + pd.Timedelta(weeks=7)))
        if i % 4:
            rows.append(_ev(cid, "scheduled_effective", start + pd.Timedelta(weeks=int(rng.integers(30, 45)))))
        else:
            rows.append(_ev(cid, "terminated", start + pd.Timedelta(weeks=20)))
    ev = pd.DataFrame(rows)
    p = build_panel(ev, ev["candidate_id"].unique().tolist(), end=pd.Timestamp("2025-01-01"),
                    doc_stages=tracks.ADCVD_STAGES)
    return p.assign(instrument="adcvd")


def test_commerce_features_see_only_what_was_published_by_t():
    panel = pd.DataFrame({"candidate_id": ["K"] * 3,
                          "t": pd.to_datetime(["2020-01-06", "2020-01-13", "2020-01-20"])})
    commerce = pd.DataFrame([{"candidate_id": "K", "stage": "doc_final_aff", "title": "X: Final Affirmative",
                              "available_at": pd.Timestamp("2020-01-08", tz="UTC")}])
    f = tracks.commerce_features(panel, commerce)
    assert f["f_doc_final_aff"].tolist() == [0.0, 1.0, 1.0]
    assert np.isnan(f["fw_since_doc_final_aff"].iloc[0])
    assert f["fw_since_doc_final_aff"].iloc[1:].tolist() == [0.0, 1.0]
    assert f["f_doc_prelim_aff"].sum() == 0


def test_rolling_oof_trains_only_on_settled_rows_and_never_scores_2025():
    p = _panel()
    oof = ex.rolling_oof(p, ex.Variant("s", ("stage", "time")))
    assert set(oof["fold"]) <= set(ex.TEST_YEARS)
    assert (oof["t"] + pd.Timedelta(days=56) <= ex.SEALED_START).all()
    for y, g in oof.groupby("fold"):
        assert (g["t"] >= pd.Timestamp(f"{y}-01-01")).all() and (g["t"] < pd.Timestamp(f"{y + 1}-01-01")).all()


def test_paired_interval_brackets_mean_and_promotion_needs_upper_bound_below_zero():
    rng = np.random.default_rng(1)
    y = (rng.random(400) < 0.1).astype(float)
    good = np.where(y == 1, 0.6, 0.05)
    bad = np.full(400, 0.1)
    groups = np.arange(400) % 40
    cmp = ex.paired(good, bad, y, groups)
    assert cmp["d_logloss_ci"][0] <= cmp["d_logloss"] <= cmp["d_logloss_ci"][1]
    assert ex.promotes(cmp)
    assert not ex.promotes(ex.paired(bad, bad, y, groups))  # a tie never promotes


def test_search_logs_every_run(tmp_path):
    p = _panel(n=60)
    res = ex.search(p, "adcvd", tmp_path, max_rounds=2)
    lines = (tmp_path / "runs.jsonl").read_text().strip().splitlines()
    assert len(lines) == len(res["history"]) >= len(ex.round_features("adcvd"))

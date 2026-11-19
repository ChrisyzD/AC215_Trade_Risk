import numpy as np
import pandas as pd
import pytest

from trade_risk_forecaster import baselines as bl
from trade_risk_forecaster import hazard as hz
from trade_risk_forecaster import path_a


def _ev(cid, stage, date, known):
    return {"candidate_id": cid, "stage": stage, "date": date, "available_at": pd.Timestamp(known, tz="UTC")}


def _synthetic_events(n=30, seed=0):
    """Half the candidates announce a date 3 weeks after their final notice and take effect then; a few end."""
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        start = pd.Timestamp("2018-03-05") + pd.Timedelta(weeks=int(rng.integers(0, 150)))
        cid = f"C{i}"
        rows.append(_ev(cid, "proposed", start, start))
        final = start + pd.Timedelta(weeks=int(rng.integers(4, 12)))
        if i % 5 == 4:
            rows.append(_ev(cid, "terminated", final, final))
            continue
        rows.append(_ev(cid, "final", final, final))
        if i % 2 == 0:
            rows.append(_ev(cid, "scheduled_effective", final + pd.Timedelta(weeks=3), final))
    return pd.DataFrame(rows)


def test_weekly_outcome_marks_effective_and_terminated_weeks():
    ev = pd.DataFrame([
        _ev("A", "proposed", "2019-01-07", "2019-01-07"),
        _ev("A", "scheduled_effective", "2019-01-24", "2019-01-07"),
        _ev("B", "proposed", "2019-01-07", "2019-01-07"),
        _ev("B", "terminated", "2019-01-16", "2019-01-16"),
    ])
    p = bl.build_panel(ev, ["A", "B"], end=pd.Timestamp("2020-01-01"))
    out = hz.weekly_outcome(p)
    a = out[p["candidate_id"] == "A"].tolist()
    b = out[p["candidate_id"] == "B"].tolist()
    assert a == [hz.NOTHING, hz.NOTHING, hz.EFFECTIVE]  # 01-07, 01-14, then 01-21 covers 01-24
    assert b == [hz.NOTHING, hz.TERMINATED]


def test_features_use_only_what_was_known_and_age_forward():
    ev = pd.DataFrame([
        _ev("A", "final", "2019-01-07", "2019-01-07"),
        _ev("A", "scheduled_effective", "2019-02-04", "2019-01-07"),  # announced 4 weeks out
    ])
    p = bl.build_panel(ev, ["A"], end=pd.Timestamp("2020-01-01"))
    x0, x3 = hz.features(p, 0).iloc[0], hz.features(p, 3).iloc[0]
    assert x0["ann_within_4w"] == 1 and x0["ann_this_week"] == 0
    assert x3["ann_this_week"] == 1  # three weeks on, the announced date is in the week asked about
    assert x3["log_weeks_in_stage"] > x0["log_weeks_in_stage"]
    assert not {"effective_date", "terminated_at"} & set(hz.features(p).columns)


def test_cumulative_incidence_is_monotone_and_bounded():
    ev = _synthetic_events()
    panel = bl.build_panel(ev, ev["candidate_id"].unique().tolist(), end=pd.Timestamp("2022-01-01"))
    m = hz.HazardModel(c=1.0).fit(panel)
    p4, p8 = m.p_effective_within(panel, 4), m.p_effective_within(panel, 8)
    assert ((p4 >= 0) & (p8 <= 1)).all()
    assert (p8 >= p4 - 1e-12).all()
    # announced dates carry the signal: rows with a date inside the horizon score higher than rows without
    ann = panel["announced_in_horizon"].to_numpy()
    assert p8[ann].mean() > p8[~ann].mean()


def test_p_effective_by_matches_fixed_horizon():
    ev = _synthetic_events()
    panel = bl.build_panel(ev, ev["candidate_id"].unique().tolist(), end=pd.Timestamp("2022-01-01"))
    m = hz.HazardModel().fit(panel)
    rows = panel[panel["t"] == panel["t"].iloc[0]]
    by = rows["t"].iloc[0] + pd.Timedelta(weeks=8)
    assert np.allclose(m.p_effective_by(rows, by), m.p_effective_within(rows, 8))
    assert (m.p_effective_by(rows, rows["t"].iloc[0]) == 0).all()


def test_scored_rows_close_their_horizon_inside_the_period():
    panel = pd.DataFrame({"t": pd.to_datetime(["2024-10-28", "2024-11-04", "2024-11-11"])})
    kept = path_a.scored(panel, pd.Timestamp("2023-07-01"), path_a.VAL_END, 56)
    assert kept["t"].max() == pd.Timestamp("2024-11-04")  # 11-11 + 56 days would settle in 2025


def test_run_refuses_a_registry_with_sealed_documents(tmp_path):
    ev = _synthetic_events(n=5)
    ev.loc[0, "available_at"] = pd.Timestamp("2025-02-03", tz="UTC")
    pd.DataFrame({"candidate_id": ev["candidate_id"].unique(), "kind": "action"}).to_parquet(
        tmp_path / "candidates.parquet")
    ev.to_parquet(tmp_path / "stage_events.parquet")
    with pytest.raises(path_a.SealedPeriodError):
        path_a.run(tmp_path, tmp_path / "out")


def test_run_writes_metrics_and_predictions(tmp_path):
    ev = _synthetic_events(n=60, seed=1)
    pd.DataFrame({"candidate_id": ev["candidate_id"].unique(), "kind": "action"}).to_parquet(
        tmp_path / "candidates.parquet")
    ev.to_parquet(tmp_path / "stage_events.parquet")
    m = path_a.run(tmp_path, tmp_path / "out")
    assert (tmp_path / "out" / "metrics.json").exists()
    preds = pd.read_parquet(tmp_path / "out" / "predictions.parquet")
    assert "effective_date" not in preds.columns and "p_hazard" in preds.columns
    assert set(m["registry_sha256"]) == {"candidates.parquet", "stage_events.parquet"}
    assert m["validation"]["rows"] == int((preds["period"] == "validation").sum())


def test_few_events_are_reported_inconclusive():
    y = np.array([0] * 50 + [1] * 3)
    p = {"hazard": np.full(53, 0.05), "stage": np.full(53, 0.05)}
    out = path_a.score(p, y, np.arange(53) % 7, 0.05)
    assert out["verdict"] == "inconclusive"


def test_duration_bins_are_per_stage_and_age_forward():
    from trade_risk_forecaster.hazard import features
    p = pd.DataFrame({"t": pd.to_datetime(["2020-01-06", "2020-01-06"]), "stage": ["a", "b"],
                      "weeks_in_stage": [2, 2], "weeks_since_first_doc": [2, 2], "n_docs_known": [1, 1],
                      "announced_date": pd.NaT})
    x0 = features(p, 0, ("dur_bins",), ["a", "b"])
    assert x0.loc[0, "dur_a_w0_3"] == 1 and x0.loc[0, "dur_b_w0_3"] == 0 and x0.loc[1, "dur_b_w0_3"] == 1
    x1 = features(p, 1, ("dur_bins",), ["a", "b"])  # 3 weeks: next bin
    assert x1.loc[0, "dur_a_w3_6"] == 1 and x1.loc[0, "dur_a_w0_3"] == 0



def test_p_effective_by_interpolates_a_part_week_instead_of_rounding_up():
    ev = _synthetic_events()
    panel = bl.build_panel(ev, ev["candidate_id"].unique().tolist(), end=pd.Timestamp("2022-01-01"))
    m = hz.HazardModel().fit(panel)
    rows = panel[panel["t"] == panel["t"].iloc[0]]
    t = rows["t"]
    p3, p4 = m.p_effective_within(rows, 3), m.p_effective_within(rows, 4)
    mid = m.p_effective_by(rows, t.iloc[0] + pd.Timedelta(days=24))  # 3 weeks and 3 days
    assert np.allclose(mid, p3 + 3 / 7 * (p4 - p3))
    assert (mid <= p4 + 1e-12).all() and (mid >= p3 - 1e-12).all()

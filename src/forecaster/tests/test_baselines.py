import pandas as pd

from trade_risk_forecaster import baselines as bl


def _ev(cid, stage, date, known):
    return {"candidate_id": cid, "stage": stage, "date": date, "available_at": pd.Timestamp(known, tz="UTC")}


def test_panel_is_point_in_time_and_settles_on_horizon():
    ev = pd.DataFrame([
        _ev("A", "proposed", "2019-01-07", "2019-01-07"),
        _ev("A", "final", "2019-03-04", "2019-03-04"),
        _ev("A", "scheduled_effective", "2019-03-25", "2019-03-04"),  # announced in the final notice
    ])
    p = bl.build_panel(ev, ["A"], end=pd.Timestamp("2020-01-01"))
    first = p.iloc[0]
    assert first["t"] == pd.Timestamp("2019-01-07") and first["stage"] == "proposed"
    assert first["y"] == 0  # effective 2019-03-25 is 77 days later, beyond 56
    before_final = p[p["t"] == pd.Timestamp("2019-02-25")].iloc[0]
    assert before_final["stage"] == "proposed" and not before_final["announced_in_horizon"]
    assert before_final["y"] == 1
    after_final = p[p["t"] == pd.Timestamp("2019-03-04")].iloc[0]
    assert after_final["stage"] == "final" and after_final["announced_in_horizon"]
    assert p["t"].max() < pd.Timestamp("2019-03-25")  # rows stop once effective


def test_terminated_candidate_stops_and_never_settles_yes():
    ev = pd.DataFrame([
        _ev("B", "proposed", "2020-01-06", "2020-01-06"),
        _ev("B", "terminated", "2020-02-03", "2020-02-03"),
    ])
    p = bl.build_panel(ev, ["B"], end=pd.Timestamp("2021-01-01"))
    assert len(p) == 4 and p["y"].sum() == 0


def test_baselines_fit_and_fall_back():
    train = pd.DataFrame({
        "stage": ["proposed"] * 4 + ["final"] * 2, "weeks_in_stage": [0, 1, 6, 7, 0, 1],
        "announced_in_horizon": [False] * 4 + [True, True], "y": [0, 0, 1, 1, 1, 1],
    })
    b = bl.Baselines(train)
    test = pd.DataFrame({"stage": ["proposed", "final", "initiated"], "weeks_in_stage": [6, 0, 0],
                         "announced_in_horizon": [False, True, False]})
    p = b.predict(test)
    assert p.loc[0, "stage"] == 0.5 and p.loc[0, "stage_duration"] == 1.0
    assert p.loc[1, "announced"] == 1.0
    assert p.loc[2, "stage"] == b.overall  # unseen stage falls back to the overall rate
    assert bl.brier(pd.Series([0.5, 0.5]), pd.Series([0, 1])) == 0.25


def test_log_loss_punishes_confident_never_more_than_brier():
    import pandas as pd

    from trade_risk_forecaster.baselines import brier, log_loss

    y = pd.Series([0] * 98 + [1] * 2)
    never, base = pd.Series([0.0] * 100), pd.Series([0.02] * 100)
    assert brier(never, y) - brier(base, y) < 0.001  # Brier barely separates them
    assert log_loss(never, y) > log_loss(base, y) + 0.03  # log loss does
    assert abs(log_loss(pd.Series([0.5, 0.5]), pd.Series([0, 1])) - 0.6931) < 1e-3

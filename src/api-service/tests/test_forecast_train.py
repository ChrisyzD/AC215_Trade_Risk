"""Fitting and scoring the news model (scripts/forecast_train.py; step 6 of docs/official-verification/PLAN.md): units
and decision events, the scores and the rule, a fit only where there are cases enough and only on a question's own
signals, Q2's model from the record's history, the validation views, and the sealed test period, which a run does not
touch unless told to."""

import importlib.util
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from test_forecast import DELAYED, GRAHAM_BILL, poly
from test_links import CARS, DAIRY, GRAHAM, PIPES, doc, measure, record, report

from trade_risk_api.v2 import forecast, news_model, official

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "forecast_train.py"
spec = importlib.util.spec_from_file_location("forecast_train", SCRIPT)
T = importlib.util.module_from_spec(spec)
spec.loader.exec_module(T)

D = date(2026, 7, 20)


def row(unit: str, y: int, model: float | None = None, base: float = 0.5, window: int | None = 30, **kw) -> dict:
    return {"day": D, "full": True, "thread": unit, "anchor": unit, "question": "q1", "window": window,
            "measure_id": None, "unit": unit, "chain": [], "fixed": {}, "outcome": "happened" if y else
            "did_not_happen", "y": y, "settled_by": [], "x": {}, "title": "", "model": model, "base": base,
            "by_model": model is not None, "new": True, "shared": False} | kw


def test_one_decision_joins_the_measures_sharing_its_document_and_the_threads_it_settles():
    data = official.prepare({"as_of": "2026-12-02T00:00:00+00:00", "measures": [DAIRY, CARS, PIPES]})
    rows = [row("t1", 1, settled_by=["s338-dairy"]), row("t2", 1, settled_by=["s338-cars"]), row("t3", 0),
            row("m:adcvd-a-570-200", 0, measure_id="adcvd-a-570-200")]
    ev = T.decision_events(rows, data)
    assert ev["t1"] == ev["t2"] == "m:s338-cars"           # the suspension both proclamations share; its first member
    assert ev["t3"] == "t3" and ev["m:adcvd-a-570-200"] == "m:adcvd-a-570-200"


def test_a_longer_window_is_never_less_likely():
    rows = [row("t1", 0, model=0.30, window=30), row("t1", 0, model=0.20, window=60), row("t1", 0, model=0.40, window=90),
            row("t2", 0, model=0.05, window=60)]
    T.widen(rows, "model")
    assert [r["model"] for r in rows] == [0.30, 0.30, 0.40, 0.05]


def test_each_unit_counts_once_and_the_interval_resamples_decision_events():
    # one storyline forecast on ten days, one on a single day: the mean is over the two, not the eleven
    rows = [row("t1", 1, model=0.9, base=0.5) for _ in range(10)] + [row("t2", 0, model=0.9, base=0.5)]
    got = T.compare(rows, ["model", "base"], {"t1": "e1", "t2": "e2"})
    assert (got["rows"], got["units"], got["events"], got["rate"]) == (11, 2, 2, 0.5)
    assert got["brier"] == {"model": 0.41, "base": 0.25}
    d = got["model_minus_base"]
    assert d["brier"] == 0.16 and d["low"] <= d["brier"] <= d["high"] and 0 <= d["model_better_share"] <= 1
    # settled by one decision, the two units are resampled together: no resample tells the model from the base rate
    one = T.compare(rows, ["model", "base"], {"t1": "e", "t2": "e"})["model_minus_base"]
    assert one["low"] == one["high"] == 0.16 and one["model_better_share"] == 0.0
    assert T.compare([], ["base"], {}) is None
    # a certain forecast that is wrong costs the log loss of 1%, not infinity
    sure = T.compare([row("t1", 1, base=0.5, official_date=0.0)], ["base", "official_date"], {"t1": "e"})
    assert sure["log_loss"]["official_date"] == pytest.approx(4.6052, abs=1e-4) and "model_minus_base" not in sure


def test_the_rule_asks_for_a_clear_win_on_new_units_and_no_loss_on_all():
    def scores(share, units=40, ll=(0.3, 0.4), brier=(0.10, 0.12)):
        return {"units": units, "brier": {"model": brier[0], "base": brier[1]},
                "log_loss": {"model": ll[0], "base": ll[1]}, "model_minus_base": {"model_better_share": share}}

    assert T.verdict(scores(0.97), scores(0.97))["use_model"]
    assert not T.verdict(scores(0.90), scores(0.97))["use_model"]                      # not clear enough
    assert not T.verdict(scores(0.97, ll=(0.5, 0.4)), scores(0.97))["use_model"]       # worse log loss
    assert not T.verdict(scores(0.97), scores(0.97, brier=(0.13, 0.12)))["use_model"]  # worse on all units
    assert T.verdict(scores(0.99, units=5), scores(0.99))["why"].startswith("only 5 new units")
    assert T.verdict({"units": 40, "brier": {"base": 0.1}}, None)["why"] == "no model was fitted"
    assert T.verdict(None, None)["why"] == "no new units to score"
    # Q2's model must also not lose to trusting the official date on all units; a tie is not a loss
    assert T.RULE_FIXED == {"q2": "official_date"}
    every = scores(0.97)
    every["brier"]["official_date"] = 0.09
    lost = T.verdict(scores(0.97), every, "official_date")
    assert not lost["use_model"] and lost["why"] == "not met: Brier score not higher than the official date's on all units"
    every["brier"]["official_date"] = 0.10
    assert T.verdict(scores(0.97), every, "official_date")["use_model"]


def test_only_q2_is_held_to_its_fixed_baseline():
    # the model beats the base rate clearly on new units, but trusting the official date does better on all units
    rows = [row(f"m:{i}", i % 2, model=0.6 if i % 2 else 0.4, base=0.5, question=q, official_date=float(i % 2),
                as_announced=float(i % 2)) for q in ("q2", "q3_date") for i in range(40)]
    got = T.summary(rows, {r["unit"]: r["unit"] for r in rows})
    assert got["q2"]["new"]["model_minus_base"]["model_better_share"] == 1.0
    assert not got["q2"]["verdict"]["use_model"] and "official date" in got["q2"]["verdict"]["why"]
    assert got["q3_date"]["verdict"]["use_model"]             # Q3 is not held to the announcement


def test_a_question_with_too_few_cases_gets_no_model():
    rows = [row(f"t{i}", int(i < 3)) for i in range(40)]              # 3 decision events that happened: fewer than 5
    got = T.fit_question("q1", rows, {r["unit"]: r["unit"] for r in rows})
    assert not got["fitted"] and (got["units"], got["events_happened"], got["events_did_not"]) == (40, 3, 37)
    assert news_model.Model("t", {"q1": got}).p("q1", {}) is None
    few = [row(f"t{i}", i % 2) for i in range(20)]                    # ten of each, but fewer than 30 units
    assert "20 units" in T.fit_question("q1", few, {r["unit"]: r["unit"] for r in few})["reason"]


def test_a_fit_reads_the_question_s_signals_weighs_units_equally_and_is_served_by_the_same_arithmetic():
    pytest.importorskip("sklearn")
    from sklearn.linear_model import LogisticRegression

    rows = []
    for i in range(60):
        hot = i % 3 == 0
        y = int(hot and i % 9 != 0) if i < 54 else int(not hot)
        rows += [row(f"t{i}", y, x={"rate_stated": float(hot), "news_rumor": float(i % 7 == 0), "window_30": 1.0,
                                    "kind_sanctions": float(y), "log_reports": float(y)})] * (1 + i % 4)
    events = {r["unit"]: r["unit"] for r in rows}
    got = T.fit_question("q1", rows, events)
    assert got["fitted"] and got["C"] == T.PENALTY["q1"] and got["units"] == 60 and "each unit once" in got["fitted_on"]
    # the kind of measure and the volume of news are not Q1's to read, however well they would fit
    assert set(got["coef"]) == {"rate_stated", "news_rumor", "window_30"}
    assert got["standardised"]["rate_stated"] > 3 * abs(got["standardised"]["news_rumor"]) > 0
    assert got["coef"]["window_30"] == 0.0                              # the same for every row: no weight
    m = news_model.Model("t", {"q1": got})
    assert m.p("q1", {"rate_stated": 1.0, "window_30": 1.0}) > m.p("q1", {"window_30": 1.0}) > 0
    # the weights written are sklearn's on the signals as they are
    X = [[r["x"]["news_rumor"], r["x"]["rate_stated"]] for r in rows]
    lr = LogisticRegression(C=1e6, max_iter=5000).fit(X, [r["y"] for r in rows], sample_weight=T._weights(rows))
    raw = T._fit([{**r, "x": {"news_rumor": r["x"]["news_rumor"], "rate_stated": r["x"]["rate_stated"]}} for r in rows],
                 "q1", 1e6)
    assert raw["coef"]["rate_stated"] == pytest.approx(float(lr.coef_[0][1]), rel=1e-2)
    assert raw["intercept"] == pytest.approx(float(lr.intercept_[0]), abs=2e-2)
    # each row once, as Q2's model is fitted on the record's measure-weeks
    flat = LogisticRegression(C=1e6, max_iter=5000).fit(X, [r["y"] for r in rows])
    assert T._fit(rows, "q1", 1e6, by_unit=False)["coef"]["rate_stated"] == pytest.approx(float(flat.coef_[0][1]), rel=1e-2)


# --- Q2's model: the record's history ---------------------------------------------------------------------------------

def case(i: int, decided: str | None, order: str | None) -> dict:
    """An antidumping case opened on 2025-03-03: decided and put in force (its order) on the days given, if at all."""
    name = f"Gadget {i} From China"
    line = [doc("2025-03-03T12:00:00+00:00", f"{name}: Initiation of Less-Than-Fair-Value Investigation", "proposal")]
    if decided:
        line.append(doc(f"{decided}T12:00:00+00:00", f"{name}: Final Affirmative Determination", "passed"))
    if order:
        line.append(doc(f"{order}T12:00:00+00:00", f"{name}: Antidumping Duty Order", "in_force"))
    for d in line:
        d["doc_id"] = f"fr:{i}:{d['stage']}"                          # each case its own documents: its own decision
    return measure(f"adcvd-a-570-{900 + i}", "adcvd", f"{name} (antidumping duty)", line, countries=["CN"],
                   passed_at=decided and f"{decided}T12:00:00+00:00", effective_at=order and f"{order}T12:00:00+00:00",
                   kind="AD")


def test_the_record_s_history_gives_q2_the_rows_a_forecast_on_that_measure_would_have():
    data = record(DELAYED, PIPES, as_of="2027-03-01T00:00:00+00:00")
    history = T.B.q2_history(data, T.midnight(T.TEST_FROM))
    rows = T.record_rows(history)
    assert rows and all(r["question"] == "q2" and r["day"] < T.TEST_FROM for r in rows)     # no week of the test period
    pipes = [r for r in rows if r["unit"] == "m:adcvd-a-570-200" and r["window"] == 84]
    assert {r["y"] for r in pipes} == {0} and all(r["x"]["case_w84"] == 1.0 for r in pipes)
    assert all(r["due"] == T.midnight(r["day"]) + timedelta(hours=12, days=84) + forecast.Q2_GRACE for r in pipes)
    assert not any(k.startswith("case_") for r in rows if r["unit"] == "m:s232-poly2" for k in r["x"])
    # the same signals as a forecast issued on the news of that measure, that week
    late = record(DELAYED, PIPES, as_of="2027-03-01T00:00:00+00:00")
    week = next(h for h in T.B.q2_history(late) if h["measure"]["measure_id"] == "s232-poly2" and h["view"].stage == "passed")
    mine = next(r for r in T.record_rows([week]) if r["window"] == 56)
    q2 = next(q for q in forecast.questions([poly(1, week["at"])], late, week["at"]) if q.window_days == 56)
    live = news_model.features([poly(1, week["at"])], week["at"], "q2", 56, q2.event, late["by_id"]["s232-poly2"])
    assert {k: v for k, v in live.items() if k in mine["x"] and not k.startswith("kind_")} == \
        {k: v for k, v in mine["x"].items() if not k.startswith("kind_")}


def test_q2_s_model_is_fitted_on_outcomes_known_before_the_cut_and_prices_only_such_cases():
    pytest.importorskip("sklearn")
    # 40 cases: the even ones decided in May 2025 with their order six weeks later, the odd ones never decided
    cases = [case(i, "2025-05-05" if i % 2 == 0 else None, "2025-06-16" if i % 2 == 0 else None) for i in range(40)]
    data = record(*cases, DELAYED, as_of="2027-03-01T00:00:00+00:00")
    d = T.past([], data, "none")
    assert not d.rows and len({r["unit"] for r in d.cases}) == 41 and d.events["m:adcvd-a-570-900"] != d.events["m:adcvd-a-570-901"]
    rates, model = T.fit(d, T.TEST_FROM)
    q2 = model.questions["q2"]
    assert q2["fitted"] and q2["only"] == "basis_adcvd" and q2["units"] == 40 and "each measure-week once" in q2["fitted_on"]
    assert all(k.startswith("case_") for k in q2["coef"]) and q2["coef"]["case_decided_w56"] > 1
    decided = model.p("q2", {"basis_adcvd": 1.0, "case_w56": 1.0, "case_decided_w56": 1.0})
    assert decided > 0.8 > 0.1 > model.p("q2", {"basis_adcvd": 1.0, "case_w56": 1.0})
    assert model.p("q2", {"basis_s232": 1.0, "case_decided_w56": 1.0}) is None
    assert not model.questions["q1"]["fitted"]
    # a fit before the orders came: no case had been seen to take effect, so there is no model yet
    early = T.fit(d, date(2025, 6, 2))[1].questions["q2"]
    assert not early["fitted"] and early["events_happened"] == 0 and early["rows"] > 0
    # a forecast the model does not price keeps its base rate, and is counted as the base rate's
    rows = [row("m:adcvd-a-570-900", 1, x={"basis_adcvd": 1.0, "case_w56": 1.0, "case_decided_w56": 1.0}, question="q2",
                window=56, chain=["q2|adcvd|passed|none|56"], fixed={"official_date": 0.0}),
            row("m:s232-poly2", 1, x={"basis_s232": 1.0}, question="q2", window=56, chain=["q2|s232|passed|due|56"],
                fixed={"official_date": 1.0})]
    T.price(rows, forecast.BaseRates(version=rates["version"], cells=rates["cells"]), model)
    assert [r["by_model"] for r in rows] == [True, False] and rows[0]["model"] == pytest.approx(decided)
    assert rows[1]["model"] == rows[1]["base"] and rows[1]["official_date"] == 1.0
    # held out, a decision is in neither the base rates nor the model
    held = frozenset({d.events["m:adcvd-a-570-900"]})
    less, without = T.fit(d, T.TEST_FROM, held)
    assert without.questions["q2"]["units"] == 39
    assert less["cells"]["q2|all|all|all|56"]["measures"] == rates["cells"]["q2|all|all|all|56"]["measures"] - 1


def test_scores_count_a_model_only_where_one_priced_a_forecast():
    rows = [row("t1", 1, model=0.5, base=0.5, by_model=False), row("t2", 0, model=0.5, base=0.5, by_model=False),
            row("m:a", 1, model=0.9, base=0.5, question="q2", official_date=1.0),
            row("m:b", 0, model=0.5, base=0.5, question="q2", by_model=False, official_date=0.0, new=False)]
    got = T.summary(rows, {r["unit"]: r["unit"] for r in rows})
    assert got["q1"]["all"]["brier"].keys() == {"base"} and got["q1"]["verdict"]["why"] == "no model was fitted"
    q2 = got["q2"]
    assert q2["all"]["brier"] == {"model": 0.13, "base": 0.25, "official_date": 0.0} and q2["units_by_model"] == 1
    assert (q2["all"]["units"], q2["new"]["units"]) == (2, 1) and got["q3_rate"]["all"] is None


# --- a whole run ------------------------------------------------------------------------------------------------------

def history(tmp_path: Path, as_of: str) -> tuple[Path, Path]:
    def bill(i: int, month: int, day: int) -> dict:
        return report(i, f"Senate moves on the Lindsey Graham bill, part {i}", datetime(2026, month, day, 12, tzinfo=UTC),
                      **GRAHAM_BILL)

    stories = tmp_path / "stories.jsonl"
    rows = [bill(1, 7, 14), bill(2, 7, 21), bill(3, 7, 29), bill(4, 8, 6), bill(5, 8, 20), bill(6, 9, 5)]
    stories.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    rec = tmp_path / "official"
    rec.mkdir()
    (rec / "measures.json").write_text(json.dumps({"built_at": as_of, "as_of": as_of,
                                                   "measures": [DAIRY, PIPES, GRAHAM]}), encoding="utf-8")
    return stories, rec


def test_a_run_leaves_the_test_period_alone_until_it_is_opened(tmp_path, capsys):
    stories, rec = history(tmp_path, "2027-03-01T00:00:00+00:00")
    work = tmp_path / "work"
    T.main(["--stories", str(stories), "--record", str(rec), "--work", str(work), "--workers", "1"])
    report_ = json.loads((work / "report.json").read_text())
    assert report_["test"] is None and not (work / "TEST_OPENED.jsonl").exists()
    replayed = sorted(p.name[:8] for p in (work / "replay").iterdir())
    assert len(replayed) == 20 and replayed[0] == "20260714" and replayed[-1] == "20260802"   # no day of the test period
    v = report_["validation"]
    assert (v["from"], v["to"]) == ("2026-07-27", "2026-08-02")                # the last of the three weeks
    q1 = v["questions"]["q1"]
    # the storyline of 21 July is still in the feed on the 27th; the one of the 29th is new in the validation week
    assert (q1["all"]["units"], q1["new"]["units"]) == (2, 1)
    assert q1["all"]["brier"].keys() == {"base"}                               # too few cases: no model, as said
    assert not report_["fit"]["q1"]["fitted"] and not q1["verdict"]["use_model"]
    model = json.loads((work / "news_model.json").read_text())
    assert model["fitted_before"] == "2026-08-03" and model["test_period"] == ["2026-08-03", "2026-09-06"]
    rates = json.loads((work / "base_rates_fit.json").read_text())
    assert rates["until"] == "2026-08-03T00:00:00+00:00" and rates["cells"]["q1|sanctions|90"]["n"] == 3
    out = capsys.readouterr().out
    assert "is sealed" in out and "Validation, decisions held out" in out and "Validation, rolling" not in out
    assert report_["validation_rolling"] is None                               # too little news before any block
    held = report_["validation_held_out"]
    # all three storylines, on the days with a full feed, each scored without its own decision
    assert (held["from"], held["to"], held["folds"]) == ("2026-07-20", "2026-08-02", 5)
    assert held["questions"]["q1"]["all"]["units"] == 3 and held["questions"]["q1"]["all"]["brier"].keys() == {"base"}

    T.main(["--stories", str(stories), "--record", str(rec), "--work", str(work), "--workers", "1", "--open-test"])
    opened = json.loads((work / "report.json").read_text())
    t1 = opened["test"]["questions"]["q1"]
    assert opened["test"]["from"] == "2026-08-03" and (t1["all"]["units"], t1["new"]["units"]) == (4, 3)
    # the action of 17 October settles storylines on both sides of the cut: counted, not left out
    assert t1["shared"] == 3
    assert len(list((work / "replay").iterdir())) == 55                        # every day to 6 September now
    assert opened["validation"] == v                                           # opening changes nothing fitted before
    assert json.loads((work / "news_model.json").read_text())["version"] == model["version"]
    log = (work / "TEST_OPENED.jsonl").read_text().splitlines()
    assert len(log) == 1 and json.loads(log[0])["model"] == model["version"]
    assert "opened 1 time" in capsys.readouterr().out


def test_the_test_period_is_not_opened_before_its_last_forecast_is_due(tmp_path):
    stories, rec = history(tmp_path, "2026-12-03T00:00:00+00:00")
    args = ["--stories", str(stories), "--record", str(rec), "--work", str(tmp_path / "w"), "--workers", "1"]
    with pytest.raises(SystemExit, match="before the test period's last forecast comes due"):
        T.main([*args, "--open-test"])
    assert not (tmp_path / "w" / "TEST_OPENED.jsonl").exists()
    T.main([*args, "--open-test", "--allow-not-due"])
    test = json.loads((tmp_path / "w" / "report.json").read_text())["test"]
    assert test["questions"]["q1"]["outcomes"].get("not_due")                  # counted, not scored

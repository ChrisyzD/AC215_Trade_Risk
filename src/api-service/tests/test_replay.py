"""Past days replayed through the live code, and the news model's features (replay.py, news_model.py; step 6 of
docs/official-verification/PLAN.md): the feed a day would have had, its storylines asked and settled as the live path
does, storylines followed from day to day, and base rates counted only on the cases before a time."""

import importlib.util
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from test_forecast import DELAYED, GRAHAM_BILL, poly
from test_links import DAIRY, GRAHAM, PIPES, doc, measure, record, report

from trade_risk_api.v2 import forecast, news_model, official, replay

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "base_rates.py"
spec = importlib.util.spec_from_file_location("base_rates", SCRIPT)
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)

LATE = "2027-03-01T00:00:00+00:00"


def at(month: int, day: int, hour: int = 12) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=UTC)


def bill(i: int, when: datetime, title: str = "Senate passes the Lindsey Graham bill") -> dict:
    return report(i, f"{title} ({i})", when, **GRAHAM_BILL)


# --- the replay -------------------------------------------------------------------------------------------------------

def test_the_feed_is_the_last_days_with_one_story_per_dedupe_key():
    rows = [report(1, "old", at(7, 13)), report(2, "kept", at(7, 14)), report(3, "kept", at(7, 16)),
            report(4, "new", at(7, 20)), report(5, "tomorrow", at(7, 21))]
    days = replay.by_day(rows)
    assert [r["id"] for r in replay.feed(days, date(2026, 7, 20), 7)] == ["r2", "r4"]      # r1 is 8 days old
    assert [r["id"] for r in replay.feed(days, date(2026, 7, 20), 2)] == ["r4"]


def test_a_day_is_asked_and_settled_as_the_live_path_does():
    data = record(DAIRY, PIPES, GRAHAM, as_of=LATE)
    rows = [bill(1, at(9, 20)), report(2, "Canada answers", at(9, 20), implementers=["CA"], affected=["US"])]
    cases = replay.one_day(rows, data, date(2026, 9, 20))
    assert len(cases) == 1 and cases[0]["anchor"] == "r1" and cases[0]["us"] == 1      # not Canada's own measure
    qs = {q["window_days"]: q for q in cases[0]["questions"]}
    assert set(qs) == {30, 60, 90} and qs[30]["chain"][0] == "q1|sanctions|30"
    # the action was signed on 2026-10-17, 27 days after the forecast
    assert qs[30]["outcome"] == "happened" and replay.settled_by(qs[30]) == ["other-graham"]
    assert qs[30]["x"]["window_30"] == 1.0 and qs[30]["x"]["kind_sanctions"] == 1.0
    # a record built before a forecast comes due leaves it open
    early = replay.one_day(rows, record(DAIRY, PIPES, GRAHAM, as_of="2026-11-01T00:00:00+00:00"), date(2026, 9, 20))
    assert [q["outcome"] for q in early[0]["questions"]] == ["happened", "not_due", "not_due"]


def test_a_storyline_continues_the_thread_most_of_its_reports_were_in():
    def case(*ids):
        return {"reports": list(ids), "questions": []}

    days = [{"cases": [case("a", "b"), case("x")]},
            {"cases": [case("b", "c", "d"), case("y")]},                 # continues a-b; y is new
            {"cases": [case("x", "c", "d", "e"), case("b", "y")]}]       # two of its three seen reports; a tie
    replay.follow(days)
    first, second, third = ([c["thread"] for c in d["cases"]] for d in days)
    assert second[0] == first[0] and second[1] not in first
    assert third == [first[0], first[0]]                                 # of equals, the older thread
    assert [[c["first"] for c in d["cases"]] for d in days] == [[True, True], [False, True], [False, False]]


def test_no_day_after_the_last_is_computed_and_a_day_is_computed_once(tmp_path, monkeypatch):
    data = record(DAIRY, PIPES, GRAHAM, as_of=LATE)
    rows = [bill(1, at(9, 20)), bill(2, at(9, 21)), bill(3, at(9, 22))]
    days = replay.run(rows, data, last=date(2026, 9, 21), cache=tmp_path, n=2)
    assert [d["day"] for d in days] == ["20260920", "20260921"]
    assert [d["full"] for d in days] == [False, True]                    # the first day's feed is a day short
    assert sorted(p.name[:8] for p in tmp_path.iterdir()) == ["20260920", "20260921"]
    assert days[1]["cases"][0]["thread"] == days[0]["cases"][0]["thread"] and not days[1]["cases"][0]["first"]
    monkeypatch.setattr(replay, "one_day", lambda *a: pytest.fail("a cached day was computed again"))
    again = replay.run(rows, data, last=date(2026, 9, 21), cache=tmp_path, n=2)
    assert [[q["outcome"] for c in d["cases"] for q in c["questions"]] for d in again] == \
        [[q["outcome"] for c in d["cases"] for q in c["questions"]] for d in days]
    # another build of the record is another key: the day is computed again
    monkeypatch.setattr(replay, "one_day", lambda *a: [])
    other = replay.run(rows, record(DAIRY, PIPES, GRAHAM, as_of="2027-04-01T00:00:00+00:00"), cache=tmp_path, n=2)
    assert len(other) == 3 and len(list(tmp_path.iterdir())) == 3


# --- base rates before a time -----------------------------------------------------------------------------------------

def test_base_rates_before_a_time_count_only_the_cases_issued_before_it():
    data = record(DELAYED, DAIRY, PIPES, GRAHAM, as_of=LATE)
    every, before = B.Cells(), B.Cells()
    cut = datetime(2026, 8, 3, tzinfo=UTC)
    assert B.q2_cells(data, before, cut)["measure_weeks"] < B.q2_cells(data, every)["measure_weeks"]
    assert "q2|s232|passed|due|56" in every.out() and "q2|s232|passed|due|56" not in before.out()   # decided in October
    rows = [bill(1, at(7, 20)), bill(2, at(8, 20), "House takes up the Lindsey Graham bill")]
    doc = B.build(data, [("t", rows)], until=cut)
    assert doc["until"] == "2026-08-03T00:00:00+00:00" and doc["version"].startswith("20260802-")
    used = doc["sources"]["news"][0]["days"]
    assert (used[0], used[-1], len(used)) == ("20260720", "20260802", 14)      # every day while the feed holds a story
    # issued on 20 July, the action of 17 October falls in the 90 days and not in the 60
    assert doc["cells"]["q1|sanctions|90"] == {"k": 1, "n": 1, "measures": 1}
    assert doc["cells"]["q1|sanctions|60"] == {"k": 0, "n": 1, "measures": 1}
    both = B.build(data, [("t", rows)])
    assert both["cells"]["q1|sanctions|90"]["n"] == 2 and both["until"] is None


def test_the_record_s_history_is_made_once_and_a_unit_can_be_left_out_of_the_counts():
    data = record(DELAYED, DAIRY, PIPES, GRAHAM, as_of=LATE)
    history = B.q2_history(data)
    cut = datetime(2026, 8, 3, tzinfo=UTC)
    for until in (None, cut):                    # counted from a history that reaches further is counted the same
        fresh, given = B.Cells(), B.Cells()
        assert B.q2_cells(data, fresh, until) == B.q2_cells(data, given, until, history=history)
        assert fresh.out() == given.out() and fresh.out()
    assert all(h["at"] < cut for h in B.q2_history(data, cut)) and len(B.q2_history(data, cut)) < len(history)
    week = next(h for h in history if h["measure"]["measure_id"] == "s232-poly2" and h["view"].stage == "passed")
    assert {c["window"] for c in week["cases"]} == {56, 84} and week["cases"][0]["due"] == week["cases"][0]["by"] + \
        forecast.Q2_GRACE and week["start"] == datetime(2026, 11, 15, 5, 1, tzinfo=UTC)
    # step 6 holds decisions out: the units named are in no count
    rows = [bill(1, at(7, 20)), report(2, "US to impose Section 232 tariffs on polysilicon", at(10, 20),
                                        products="polysilicon", hs_codes=["2804"], affected=["ALL"])]
    every = B.build(data, [("t", rows)], history=history)
    assert every["cells"]["q1|sanctions|90"]["n"] == 1 and "q2|adcvd|proposal|later|56" in every["cells"]
    without = B.build(data, [("t", rows)], history=history, skip=lambda u: u.startswith("t") or u == "m:adcvd-a-570-200")
    assert not any(k.startswith(("q1", "q2|adcvd")) for k in without["cells"])
    assert without["cells"]["q2|s232|passed|due|56"] == every["cells"]["q2|s232|passed|due|56"]
    assert without["sources"]["record"]["measure_weeks"] < every["sources"]["record"]["measure_weeks"]


# --- the features -----------------------------------------------------------------------------------------------------

def test_the_news_signals_read_what_was_seen_by_then_and_go_on_past_in_force():
    t = at(9, 26)
    reps = [report(1, "a", t - timedelta(days=3), stage="rumor"), report(2, "b", t - timedelta(hours=30), stage="rumor"),
            report(3, "c", t - timedelta(hours=2), stage="proposal", effective_date="2026-10-01", announced_rate=25.0)]
    x = news_model.news(reps, t)
    assert x["news_rumor"] == 1.0 and x["higher_claimed"] == 1.0
    assert x["log_reports"] == pytest.approx(math.log1p(3)) and x["log_last24h"] == pytest.approx(math.log1p(1))
    assert x["growth"] == pytest.approx(0.0) and x["log_days_open"] == pytest.approx(math.log1p(3))
    assert (x["date_stated"], x["date_within_14d"], x["date_passed"], x["rate_stated"]) == (1.0, 1.0, 0.0, 1.0)
    assert news_model.news(reps, t - timedelta(days=2))["log_reports"] == pytest.approx(math.log1p(1))   # seen by then
    done = news_model.news([report(i, "x", t, stage="in_force") for i in (1, 2)], t)
    assert done["news_in_force"] == 1.0 and done["log_days_at_stage"] == 0.0


def test_q2_reads_the_measure_as_it_stood_and_q3_the_announcement():
    data = record(DELAYED, DAIRY, PIPES)
    t = datetime(2026, 10, 20, tzinfo=UTC)
    q2 = [q for q in forecast.questions([poly(1, t)], data, t) if q.question == "q2"][0]
    x = news_model.features([poly(1, t)], t, "q2", 56, q2.event, data["by_id"]["s232-poly2"])
    assert x["basis_s232"] == 1.0 and x["decided"] == 1.0 and x["window_56"] == 1.0
    assert (x["start_in_window"], x["start_after_window"], x["in_transit"]) == (1.0, 0.0, 0.0)
    assert x["log_days_to_start"] == pytest.approx(math.log1p(26 + 5 / 24 + 1 / 1440))     # to 15 Nov 05:01
    clause = {**data["by_id"]["s232-poly2"], "in_transit_until": "2026-11-22T05:01:00+00:00"}
    assert news_model.features([poly(1, t)], t, "q2", 56, q2.event, clause)["in_transit"] == 1.0
    later = {**clause, "in_transit_until": "2027-03-22T05:01:00+00:00"}         # the clause of a later schedule
    assert news_model.features([poly(1, t)], t, "q2", 56, q2.event, later)["in_transit"] == 0.0
    rumor = [report(1, "50% tariff on Brazilian coffee from Nov 1", t, affected=["BR"], stage="rumor")]
    ev = {"instrument": "import_barrier", "announced": "2026-11-01", "announced_rate": 50.0, "measure_id": None}
    d = news_model.features(rumor, t, "q3_date", None, ev)
    assert d["linked"] == 0.0 and d["log_days_to_announced"] == pytest.approx(math.log1p(12))
    r = news_model.features(rumor, t, "q3_rate", None, ev)
    assert r["log_rate"] == pytest.approx(math.log1p(50.0)) and r["date_announced"] == 1.0
    assert not any(k.startswith("window_") for k in r)


WIDGETS = measure(
    "adcvd-a-570-300", "adcvd", "Widgets From China (antidumping duty)",
    [doc("2026-01-05T12:00:00+00:00", "Widgets From China: Initiation of Less-Than-Fair-Value Investigation",
         "proposal", ["CN"]),
     doc("2026-03-02T12:00:00+00:00", "Widgets From China: Postponement of Preliminary Determination in the "
         "Less-Than-Fair-Value Investigation", "procedural", ["CN"]),
     doc("2026-05-04T12:00:00+00:00", "Widgets From China: Preliminary Affirmative Determination of Sales at Less "
         "Than Fair Value", "proposal", ["CN"]),
     doc("2026-08-03T12:00:00+00:00", "Widgets From China: Final Affirmative Determination of Sales at Less Than "
         "Fair Value", "passed", ["CN"]),
     doc("2026-09-07T12:00:00+00:00", "ITC final vote: affirmative", "passed", ["CN"], source="usitc")],
    countries=["CN"], passed_at="2026-08-03T12:00:00+00:00", kind="AD")


def test_an_antidumping_case_is_read_by_the_steps_it_has_taken_and_only_such_a_case():
    data = record(WIDGETS, DAIRY)
    case = data["by_id"]["adcvd-a-570-300"]

    def steps(month: int, day: int) -> list[str]:
        return [k for k, taken in news_model.case_steps(official.view(case, at(month, day))).items() if taken]

    assert steps(4, 1) == []                                          # a postponement notice is no step
    assert steps(6, 1) == ["preliminary"]
    assert steps(8, 10) == ["decided"]                                # the earlier step is behind it
    assert steps(9, 10) == ["decided", "itc_final"]
    t = at(6, 1)
    ev = {"instrument_official": "adcvd", "stage": "proposal", "start_at_issue": None,
          "by": forecast.iso(t + timedelta(days=84))}
    x = news_model.features([], t, "q2", 84, ev, case)
    assert x["basis_adcvd"] == 1.0 and (x["case_w84"], x["case_preliminary_w84"], x["case_decided_w84"]) == (1.0, 1.0, 0.0)
    assert sorted(k for k in x if news_model.reads("q2", k)) == ["case_decided_w84", "case_itc_final_w84",
                                                                 "case_preliminary_w84", "case_w84"]     # one window's set
    dairy = news_model.features([], t, "q2", 84, {**ev, "instrument_official": "s338", "stage": "passed"},
                                data["by_id"]["s338-dairy"])
    assert dairy["basis_presidential"] == 1.0 and not any(news_model.reads("q2", k) for k in dairy)


def test_each_question_reads_its_own_signals():
    q1 = [k for k in ("news_proposal", "rate_stated", "liberalising", "window_60", "kind_sanctions", "log_reports",
                      "log_days_open", "case_w56") if news_model.reads("q1", k)]
    assert q1 == ["news_proposal", "rate_stated", "liberalising", "window_60"]
    assert news_model.reads("q3_rate", "log_rate") and news_model.reads("q3_date", "linked")
    assert not news_model.reads("q3_rate", "kind_import_barrier") and not news_model.reads("q2", "news_passed")


def test_a_model_gives_a_probability_off_0_and_1_or_none_without_a_fit(tmp_path):
    m = news_model.Model("t", {"q1": {"fitted": True, "intercept": -1.0, "coef": {"a": 2.0, "b": -50.0}},
                               "q2": {"fitted": False, "reason": "too few past cases"}})
    assert m.p("q1", {"a": 0.5}) == pytest.approx(0.5) and m.p("q1", {}) == pytest.approx(1 / (1 + math.e))
    assert m.p("q1", {"b": 1.0}) == news_model.P_MIN and m.p("q1", {"a": 40.0}) == news_model.P_MAX
    assert m.p("q2", {"a": 1.0}) is None and m.p("q3_date", {}) is None
    # a model that prices only one kind of forecast has nothing to say of the others
    cases = news_model.Model("t", {"q2": {"fitted": True, "only": "basis_adcvd", "intercept": 0.0, "coef": {"c": 2.0}}})
    assert cases.p("q2", {"basis_adcvd": 1.0, "c": 1.0}) == pytest.approx(1 / (1 + math.exp(-2.0)))
    assert cases.p("q2", {"basis_s232": 1.0, "c": 1.0}) is None
    assert news_model.Model.load(tmp_path / "none.json") is None

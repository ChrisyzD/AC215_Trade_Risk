"""The three questions, their settlement and their base rates (forecast.py, settle.py, scripts/base_rates.py; step 3
of docs/official-verification/PLAN.md): which questions a storyline gets, how a frozen forecast is settled against
the official record, how freezing and settling write their files, and how past cases become base rates."""

import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_links import BRAZIL, DAIRY, GRAHAM, PIPES, POLY, T0, _card, _said, dairy_report, doc, measure, record, report
from test_links import served  # noqa: F401  (a fixture: an official record on disk)

from trade_risk_api.v2 import forecast, official, settle

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "base_rates.py"
spec = importlib.util.spec_from_file_location("base_rates", SCRIPT)
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)

# Section 232 on polysilicon, decided 2026-10-15 to start 2026-11-15; a later proclamation (2026-11-10) delays it
DELAYED = measure(
    "s232-poly2", "s232", "Adjusting Imports of Polysilicon and Its Derivatives Into the United States",
    [doc("2025-07-14T12:00:00+00:00", "Section 232 National Security Investigation of Imports of Polysilicon",
         "proposal"),
     {**doc("2026-10-15T20:00:00+00:00", "Adjusting Imports of Polysilicon and Its Derivatives Into the United States",
            "passed", hs4=["2804"]), "rates": [25.0], "starts": ["2026-11-15T05:01:00+00:00"]},
     {**doc("2026-11-10T20:00:00+00:00", "Delaying the Duties on Polysilicon", "passed"),
      "starts": ["2026-12-15T05:01:00+00:00"]}],
    all_partners=True, product="Polysilicon and Its Derivatives", passed_at="2026-10-15T20:00:00+00:00",
    effective_at="2026-12-15T05:01:00+00:00",
    schedule=[{"known_at": "2026-10-15T20:00:00+00:00", "effective_at": "2026-11-15T05:01:00+00:00"},
              {"known_at": "2026-11-10T20:00:00+00:00", "effective_at": "2026-12-15T05:01:00+00:00"}])
RATES = forecast.BaseRates(version="t", cells={
    "q1|all|30": {"k": 1, "n": 9, "measures": 9}, "q1|sanctions|30": {"k": 3, "n": 6, "measures": 6},
    "q1|all|60": {"k": 1, "n": 9}, "q1|all|90": {"k": 1, "n": 9},
    "q2|all|all|all|56": {"k": 10, "n": 100}, "q2|all|passed|due|56": {"k": 40, "n": 40, "measures": 9},
    "q2|all|all|all|84": {"k": 10, "n": 100}, "q2|all|passed|due|84": {"k": 9, "n": 10},
})
GRAHAM_BILL = dict(instrument="sanctions", affected=["RU"], measure_name="Lindsey Graham Sanctioning Russia and Iran Act",
                   stage="proposal")


def poly(i, at=T0, **kw):
    return report(i, "US to impose Section 232 tariffs on polysilicon", at, **({"products": "polysilicon",
                  "hs_codes": ["2804"], "affected": ["ALL"], "stage": "passed"} | kw))


def frozen(q: forecast.Question) -> dict:
    """A question as freeze writes it (the fields settle reads)."""
    return {"question": q.question, "issued_at": forecast.iso(q.issued_at), "due": forecast.iso(q.due),
            "event": q.event}


# --- base rates -----------------------------------------------------------------------------------------------------

def test_a_cell_is_shrunk_toward_its_parent_and_kept_off_0_and_1():
    rates = forecast.BaseRates(version="t", cells={"a": {"k": 0, "n": 2}, "all": {"k": 30, "n": 100},
                                                   "sure": {"k": 500, "n": 500}})
    p, k, n, cell = rates.estimate(["a", "all"])
    parent = (30 + 1) / (100 + 2)
    assert (k, n, cell) == (0, 2, "a") and p == pytest.approx((0 + 2 * parent) / (2 + 2))
    assert rates.estimate(["missing", "all"])[3] == "all"           # an empty cell falls through to its parent
    assert rates.estimate(["sure"])[0] == forecast.P_MAX and rates.estimate(["nothing"]) is None


# --- which questions --------------------------------------------------------------------------------------------------

def test_news_only_gets_q1_and_a_kind_the_record_holds_no_document_for_does_not():
    data = record(DAIRY, POLY, PIPES)
    qs = forecast.questions([report(1, "US weighs curbs on Russian oil buyers", **GRAHAM_BILL)], data, T0, RATES)
    assert [(q.question, q.window_days) for q in qs] == [("q1", 30), ("q1", 60), ("q1", 90)]
    assert qs[0].cell == "q1|sanctions|30" and qs[0].k == 3 and qs[0].n == 6
    assert qs[0].event["storyline"] and qs[0].measure is None
    assert [q.p for q in qs] == sorted(q.p for q in qs)              # a longer window is never less likely
    fda = report(2, "FDA import alert on Indian spices", instrument="sps_tbt", affected=["IN"])
    assert forecast.questions([fda], data, T0, RATES) == []
    assert forecast.questions([report(3, "x", implementers=["CN"])], data, T0, RATES) == []     # not a US measure


def test_a_reported_only_storyline_gets_its_history_as_counts():
    """PLAN_V2, step 1: in place of Q1's percentage, how many past storylines with no official document got one within
    90 days. Always counted over every kind of measure, never over the storyline's own kind."""
    data = record(DAIRY, POLY, PIPES)
    rates = forecast.BaseRates(version="t", cells={
        "q1|all|90": {"k": 10, "n": 117}, "q1|sanctions|90": {"k": 4, "n": 29}, "q1|export_barrier|90": {"k": 0, "n": 2},
        "q1|all|30": {"k": 9, "n": 203}})
    bill = forecast.questions([report(1, "US weighs curbs on Russian oil buyers", **GRAHAM_BILL)], data, T0, rates)
    h = forecast.history(bill, rates)
    assert (h["k"], h["n"], h["window_days"], h["cell"]) == (10, 117, 90, "q1|all|90")     # not the 4 of 29 on sanctions
    assert h["similar"] == "past groups of reports about US measures of any kind that had no official document"
    assert "p" not in h                                               # counts, never a probability
    diesel = report(2, "Energy secretary may limit diesel exports", instrument="export_barrier", stage="rumor",
                    affected=["ALL"], products="diesel", hs_codes=["2710"])
    assert forecast.history(forecast.questions([diesel], data, T0, rates), rates) == h          # the same on every card
    assert forecast.history(bill, forecast.BaseRates(version="t", cells={"q1|sanctions|90": {"k": 4, "n": 29}})) is None
    # a storyline linked to a measure has no Q1, so no such sentence; nor is there one without base rates
    at = datetime(2026, 10, 20, tzinfo=UTC)
    assert forecast.history(forecast.questions([poly(1, at)], record(DELAYED, DAIRY, PIPES), at, rates), rates) is None
    assert forecast.history(bill, None) is None and forecast.history([], rates) is None


def test_the_card_carries_the_history_only_when_no_official_measure_is_linked(served, monkeypatch):  # noqa: F811
    served(DAIRY)
    rates = forecast.BaseRates(version="t", cells={"q1|all|90": {"k": 10, "n": 117}, "q1|export_barrier|90": {"k": 0, "n": 2}})
    monkeypatch.setattr(forecast.RATES, "_rates", rates)
    monkeypatch.setattr(forecast.RATES, "_read", True)
    diesel = report(1, "Energy secretary may limit diesel exports", instrument="export_barrier", stage="rumor",
                    affected=["ALL"], products="diesel", hs_codes=["2710"])
    sm = _card([diesel])
    assert sm["official"]["links"] == [] and sm["history"] == {
        "k": 10, "n": 117, "window_days": 90, "cell": "q1|all|90",
        "similar": "past groups of reports about US measures of any kind that had no official document"}
    assert _card([dairy_report(1), dairy_report(2)])["history"] is None          # linked: the record speaks instead
    assert _card([dairy_report(1, implementers=["CA"], affected=["US"])])["history"] is None    # not a US measure


def test_a_linked_measure_not_in_force_gets_q2_with_the_start_known_then():
    data = record(DELAYED, DAIRY, PIPES)
    at = datetime(2026, 10, 20, tzinfo=UTC)
    qs = [q for q in forecast.questions([poly(1, at)], data, at, RATES) if q.question == "q2"]
    assert [q.window_days for q in qs] == [56, 84] and qs[0].event["measure_id"] == "s232-poly2"
    assert qs[0].event["start_at_issue"] == "2026-11-15T05:01:00+00:00"        # the delay is not public yet
    assert qs[0].chain[0] == "q2|s232|passed|due|56" and qs[0].baselines["official_date"] == 1.0
    assert qs[0].text == "Duties collected by 15 Dec 2026" and qs[0].public()["priced_by"] == "base_rate"
    # once in force (and for a measure already in force) there is nothing left to forecast
    later = datetime(2026, 12, 20, tzinfo=UTC)
    assert not [q for q in forecast.questions([poly(2, later)], data, later, RATES) if q.question == "q2"]


def test_a_q2_cell_is_said_as_the_step_a_measure_stands_at():
    assert forecast.q2_step("q2|adcvd|passed|none|84") == "Commerce's final determination is made, no start set"
    assert forecast.q2_step("q2|adcvd|proposal|none|56") == (
        "Antidumping or countervailing case before Commerce's final determination, no start set")
    assert forecast.q2_step("q2|presidential|passed|later|84") == (
        "Other presidential action decided, not yet in force, its start set after the 12 weeks")
    assert forecast.q2_step("q2|all|all|all|56") == "Measure not yet in force"


# Q2 on s232-poly2 as of 2026-10-20, its start set within both windows: 12 past measures stood there at 8 weeks, 3 at 12
THIN = {"q2|s232|passed|due|56": {"k": 30, "n": 40, "measures": 12}, "q2|all|all|all|56": {"k": 10, "n": 100},
        "q2|s232|passed|due|84": {"k": 4, "n": 5, "measures": 3}, "q2|all|all|all|84": {"k": 95, "n": 100}}


def test_a_measure_with_no_storyline_gets_q2_as_a_count_of_past_measures_and_no_rate_on_too_few():
    data = record(DELAYED, DAIRY, PIPES)
    at = datetime(2026, 10, 20, tzinfo=UTC)
    m = next(m for m in data["measures"] if m["measure_id"] == "s232-poly2")
    rates = forecast.BaseRates(version="t", cells=THIN)
    eight, twelve = forecast.measure_questions(official.view(m, at), at, rates)
    # the shape and the price of the card's Q2 on the same measure; no news, so no direction: "In force"
    card = [q.public() for q in forecast.questions([poly(1, at)], data, at, rates) if q.question == "q2"]
    assert set(eight) == set(card[0]) | {"step", "said", "enough"}
    assert [eight[k] for k in ("p", "k", "n", "m", "cell")] == [card[0][k] for k in ("p", "k", "n", "m", "cell")]
    assert eight["event"] == {k: v for k, v in card[0]["event"].items() if k not in ("anchor", "instrument")}
    assert (eight["k"], eight["n"], eight["m"]) == (30, 40, 12)
    assert eight["text"] == "In force by 15 Dec 2026" and (eight["priced_by"], eight["enough"]) == ("base_rate", True)
    assert eight["step"] == "Section 232 measure decided, not yet in force, its start set within the 8 weeks"
    # measures first, then what is counted: the weeks they stood there, not "cases"
    assert eight["said"] == ("12 measures have stood at this step since 2025; in 30 of their 40 weeks there, the "
                             "measure was in force within 8 weeks.")
    # 3 past measures are too few: no rate, and the counts are the cell's own, not a parent's
    assert (twelve["p"], twelve["word"], twelve["priced_by"], twelve["enough"]) == (None, None, None, False)
    assert (twelve["k"], twelve["n"], twelve["m"], twelve["cell"]) == (4, 5, 3, "q2|s232|passed|due|84")
    assert twelve["baselines"] == {"official_date": 1.0, "instrument_stage_rate": None}
    assert twelve["said"] == ("3 measures have stood at this step since 2025: too few to give a rate (at least 10 are "
                              "needed).")
    none = forecast.measure_questions(official.view(m, at), at, forecast.BaseRates(version="t", cells={}))
    assert none[0]["said"].startswith("No measure has stood at this step since 2025: too few") and none[0]["p"] is None
    one = forecast.BaseRates(version="t", cells={"q2|s232|passed|due|56": {"k": 1, "n": 3, "measures": 1}})
    assert forecast.measure_questions(official.view(m, at), at, one)[0]["said"].startswith("1 measure has stood")
    later = datetime(2026, 12, 20, tzinfo=UTC)
    assert forecast.measure_questions(official.view(m, later), later, rates) == []       # in force: nothing to ask


def test_a_card_shows_q2_as_the_measures_page_does(served, monkeypatch, tmp_path):  # noqa: F811
    """Display only: the card's Q2 says where the measure stands and shows no rate where too few past measures stood
    there; the forecasts issued and frozen keep their rates, and they are what is settled."""
    served(DELAYED, DAIRY, PIPES)
    rates = forecast.BaseRates(version="t", cells=THIN)
    monkeypatch.setattr(forecast.RATES, "_rates", rates)
    monkeypatch.setattr(forecast.RATES, "_read", True)
    at = datetime(2026, 10, 20, tzinfo=UTC)
    sm = _card([poly(1, at)])
    eight, twelve = [q for q in sm["questions"] if q["question"] == "q2"]
    data = record(DELAYED, DAIRY, PIPES)
    m = next(m for m in data["measures"] if m["measure_id"] == "s232-poly2")
    page = forecast.measure_questions(official.view(m, at), at, rates)
    shown = ("step", "said", "enough", "p", "word", "k", "n", "m", "few", "cell", "similar", "priced_by", "baselines")
    assert [[q[k] for k in shown] for q in (eight, twelve)] == [[q[k] for k in shown] for q in page]
    assert eight["enough"] and eight["p"] is not None and (twelve["enough"], twelve["p"]) == (False, None)
    assert (eight["text"], page[0]["text"]) == ("Duties collected by 15 Dec 2026", "In force by 15 Dec 2026")  # news
    # what forecast-live issues is unchanged: both windows priced, the thin one too
    issued = [q for q in forecast.questions([poly(1, at)], data, at, rates) if q.question == "q2"]
    assert [q.p is not None for q in issued] == [True, True] and {q.priced_by for q in issued} == {"base_rate"}
    forecast.freeze([poly(1, at)], data, rates, at, tmp_path)
    frozen = [json.loads(x) for x in (tmp_path / "issued" / "20261020.jsonl").read_text().splitlines()]
    assert [(f["window_days"], f["p"]) for f in frozen if f["question"] == "q2"] == [
        (q.window_days, q.p) for q in issued]
    assert all("said" not in f and "enough" not in f for f in frozen)
    # other questions are shown as they are
    q1 = forecast.questions([report(9, "US weighs curbs on Russian oil buyers", **GRAHAM_BILL)], data, T0, RATES)
    assert q1 and all(q.p is not None for q in q1)
    assert [forecast.shown(q, RATES) for q in q1] == [q.public() for q in q1]


def test_q3_asks_whether_an_announcement_lands_late_or_lower():
    data = record(DAIRY, POLY, PIPES)
    rumor = [report(i, "Trump says 50% tariff on Brazilian coffee from Nov 1", affected=["BR"], products="coffee",
                    effective_date="2026-11-01", announced_rate=50.0, stage="rumor") for i in (1, 2)]
    qs = {q.question: q for q in forecast.questions(rumor, data, T0, RATES)}
    assert set(qs) == {"q1", "q3_date", "q3_rate"}
    assert qs["q3_date"].event["announced"] == "2026-11-01" and qs["q3_date"].due == datetime(2026, 12, 1, tzinfo=UTC)
    assert qs["q3_rate"].event["announced_rate"] == 50.0 and qs["q3_rate"].chain[0] == "q3_rate|unlinked"
    # what the reports say is already in force is no announcement; one report in four does not set the date
    done = [{**r, "stage": "in_force"} for r in rumor]
    assert not [q for q in forecast.questions(done, data, T0, RATES) if q.question.startswith("q3")]
    one = rumor[:1] + [report(i, "Brazil coffee", affected=["BR"], stage="rumor") for i in (3, 4, 5)]
    assert "q3_date" not in {q.question for q in forecast.questions(one, data, T0, RATES)}


# --- settlement -------------------------------------------------------------------------------------------------------

def test_q1_happens_when_an_official_document_it_links_to_appears_in_time():
    data = record(DAIRY, POLY, PIPES, GRAHAM)
    bill = [report(1, "Senate passes the Lindsey Graham bill", **GRAHAM_BILL)]
    qs = {q.window_days: q for q in forecast.questions(bill, data, T0, RATES)}
    snap = forecast.snapshot(bill)
    after = datetime(2027, 1, 1, tzinfo=UTC)
    got = settle.settle(frozen(qs[30]), data, after, snap)          # the action came on 2026-10-17: within 30 days
    assert got["outcome"] == "happened" and got["y"] == 1 and got["evidence"]["measure_id"] == "other-graham"
    assert got["evidence"]["first"]["date"] == "2026-10-17"
    early = {**frozen(qs[30]), "issued_at": "2026-08-01T12:00:00+00:00", "due": "2026-08-31T12:00:00+00:00"}
    assert settle.settle(early, data, after, snap)["outcome"] == "did_not_happen"
    assert settle.settle(frozen(qs[30]), data, T0 + timedelta(days=10), snap)["outcome"] == "not_due"
    assert settle.settle(frozen(qs[30]), data, after, None)["outcome"] == "void"


LATE = "2027-03-01T00:00:00+00:00"       # a record built after every forecast below is due


def test_q2_follows_the_start_as_the_record_has_it_by_the_date():
    data = record(DELAYED, DAIRY, PIPES, as_of=LATE)
    at = datetime(2026, 10, 20, tzinfo=UTC)
    qs = {q.window_days: q for q in forecast.questions([poly(1, at)], data, at, RATES) if q.question == "q2"}
    after = datetime(2027, 3, 1, tzinfo=UTC)
    short = settle.settle(frozen(qs[56]), data, after)       # by 15 Dec 05:00: the delayed start (05:01) misses it
    long = settle.settle(frozen(qs[84]), data, after)        # by 12 Jan: in force
    assert (short["outcome"], long["outcome"]) == ("did_not_happen", "happened")
    assert long["evidence"]["start"] == "2026-12-15T05:01:00+00:00"
    gone = record(DAIRY, as_of=LATE)
    assert settle.settle(frozen(qs[56]), gone, after)["outcome"] == "void"
    built_early = {**data, "as_of": "2026-12-01T00:00:00+00:00"}
    assert settle.settle(frozen(qs[56]), built_early, after)["outcome"] == "not_due"   # the record is older than due


def test_q3_date_is_late_unless_a_decided_document_sets_the_announced_start():
    data = record(DELAYED, DAIRY, PIPES, as_of=LATE)
    at = datetime(2026, 10, 1, tzinfo=UTC)
    said = [poly(i, at, stage="proposal", effective_date=d) for i, d in ((1, "2026-11-15"), (2, "2026-11-15"))]
    q = next(q for q in forecast.questions(said, data, at, RATES) if q.question == "q3_date")
    got = settle.settle(frozen(q), data, datetime(2027, 1, 1, tzinfo=UTC))
    assert got["outcome"] == "did_not_happen" and got["evidence"]["start"] == "2026-11-15T05:01:00+00:00"
    late = [{**r, "effective_date": "2026-11-01"} for r in said]
    q = next(q for q in forecast.questions(late, data, at, RATES) if q.question == "q3_date")
    assert settle.settle(frozen(q), data, datetime(2027, 1, 1, tzinfo=UTC))["outcome"] == "happened"


def test_q3_rate_is_lower_when_the_decision_sets_less_or_nothing_is_decided():
    data = record(DELAYED, DAIRY, PIPES, as_of=LATE)
    at = datetime(2026, 10, 1, tzinfo=UTC)
    after = datetime(2027, 3, 1, tzinfo=UTC)
    for announced, outcome in ((50.0, "happened"), (25.0, "did_not_happen")):
        said = [poly(i, at, stage="proposal", announced_rate=announced) for i in (1, 2)]
        q = next(q for q in forecast.questions(said, data, at, RATES) if q.question == "q3_rate")
        got = settle.settle(frozen(q), data, after)
        assert got["outcome"] == outcome and got["evidence"]["rates"] == [25.0]
    rumor = [report(i, "Trump says 50% tariff on Brazilian coffee", affected=["BR"], products="coffee",
                    announced_rate=50.0, stage="rumor") for i in (1, 2)]
    q = next(q for q in forecast.questions(rumor, data, T0, RATES) if q.question == "q3_rate")
    got = settle.settle(frozen(q), data, after, forecast.snapshot(rumor))
    assert got["outcome"] == "happened" and "not imposed" in got["evidence"]["reason"]


def test_what_the_record_cannot_answer_is_void():
    # a quota CBP administers (its bulletins are on the timeline), with no start the record can read
    quota = measure("other-quota", "other", "Ensuring Affordable Beef for the American Consumer",
                    [doc("2026-02-06T21:00:00+00:00", "Ensuring Affordable Beef for the American Consumer", "passed",
                         hs4=["0201"]),
                     doc("2026-03-02T15:00:00+00:00", "CSMS # 70003236 - Quota Bulletin: Affordable Beef Tranche 2",
                         "in_force", source="csms")],
                    passed_at="2026-02-06T21:00:00+00:00", schedule=[])
    data = record(quota, DAIRY, PIPES, as_of=LATE)
    at = datetime(2026, 9, 1, tzinfo=UTC)
    beef = report(1, "Beef import quota expansion stays", at, products="beef", hs_codes=["0201"], affected=["ALL"])
    assert not [q for q in forecast.questions([beef], data, at, RATES) if q.question == "q2"]     # not asked
    before = datetime(2026, 2, 20, tzinfo=UTC)       # asked before CBP's bulletin, it settles void
    early = report(2, "Beef import quota expansion", before, products="beef", hs_codes=["0201"], affected=["ALL"])
    q = next(q for q in forecast.questions([early], data, before, RATES) if q.question == "q2")
    got = settle.settle(frozen(q), data, datetime(2027, 1, 1, tzinfo=UTC))
    assert got["outcome"] == "void" and "no start" in got["evidence"]["reason"]
    assert settle.q2_outcome(quota, datetime(2026, 11, 1, tzinfo=UTC), datetime(2026, 11, 8, tzinfo=UTC))[0] is None
    # AD/CVD margins are not in the record: no question on a rate is asked of a case
    said = [report(i, "US sets 187% anti-dumping duty on steel pipes from China", at, instrument="trade_defence",
                   affected=["CN"], products="steel pipes", hs_codes=["7306"], announced_rate=187.0, stage="proposal")
            for i in (1, 2)]
    assert "q3_rate" not in {q.question for q in forecast.questions(said, data, at, RATES)}


# --- freezing and settling on disk ------------------------------------------------------------------------------------

def test_freeze_writes_once_a_day_and_settle_appends_each_forecast_once(tmp_path):
    data = record(DELAYED, DAIRY, PIPES, GRAHAM)
    at = datetime(2026, 9, 26, 23, 0, tzinfo=UTC)
    rows = [report(1, "Senate passes the Lindsey Graham bill", **GRAHAM_BILL),
            report(2, "Senate passes the Lindsey Graham bill, says sponsor", **GRAHAM_BILL),
            poly(3, at - timedelta(days=20)),                        # too old: no longer forecast
            report(4, "Canada brings its own measure", implementers=["CA"], affected=["US"])]
    got = forecast.freeze(rows, data, RATES, at, tmp_path)
    assert got["written"] and got["by_question"] == {"q1": 3} and got["storylines"] == 1
    lines = [json.loads(x) for x in (tmp_path / "issued" / "20260926.jsonl").read_text().splitlines()]
    assert {f["model"] for f in lines} == {"base_rates:t"} and lines[0]["anchor"] == "r1"
    assert {f["priced_by"] for f in lines} == {"base_rate"}                   # what priced each forecast
    assert lines[0]["snapshot"] == "20260926/r1" and lines[0]["event"]["by"].startswith("2026-10-26")
    assert forecast.snapshots(tmp_path, "20260926")["r1"][0]["id"] == "r1"
    assert forecast.freeze(rows, data, RATES, at, tmp_path) == {"day": "20260926", "written": False,
                                                                "reason": "already issued"}
    assert forecast.settle_all(data, at + timedelta(days=5), tmp_path)["settled"] == 0      # nothing due yet
    first = forecast.settle_all(data, datetime(2026, 12, 2, tzinfo=UTC), tmp_path)    # the 90-day one is not due
    assert first["settled"] == 2 and first["by_outcome"] == {"happened": 2}     # the action came 21 days later
    later = record(DELAYED, DAIRY, PIPES, GRAHAM, as_of=LATE)
    assert forecast.settle_all(later, datetime(2027, 1, 2, tzinfo=UTC), tmp_path)["settled"] == 1
    again = forecast.settle_all(later, datetime(2027, 1, 3, tzinfo=UTC), tmp_path)
    assert again["settled"] == 0 and again["already"] == 3                      # a settled forecast is never reopened
    settled = [json.loads(x) for x in (tmp_path / "settled.jsonl").read_text().splitlines()]
    assert {s["forecast_id"] for s in settled} == {f["forecast_id"] for f in lines}


# --- base rates from past cases ---------------------------------------------------------------------------------------

def test_freeze_issues_on_the_rule_storylines_whatever_event_grouping_is_served(tmp_path):
    """The base rates count one case a rule storyline (scripts/base_rates.py through replay.py), so the forecast job
    groups as the replay does, not as the news page does."""
    from test_grouping_bge import mem

    from trade_risk_api.baselines import rules_v2
    from trade_risk_api.v2 import membership

    data = record(DELAYED, DAIRY, PIPES, GRAHAM)
    at = datetime(2026, 9, 26, 23, 0, tzinfo=UTC)
    rows = [report(1, "Senate passes the Lindsey Graham bill", **GRAHAM_BILL),
            report(2, "Senate passes the Lindsey Graham bill, says sponsor", **GRAHAM_BILL)]
    # the event pipeline keeps the two reports apart; the rules make one storyline of them
    membership.STORE.pin(mem(tmp_path, {"r1": ["ev-1"], "r2": ["ev-2"]}, rows))
    got = forecast.freeze(rows, data, RATES, at, tmp_path / "out")
    lines = [json.loads(x) for x in (tmp_path / "out" / "issued" / "20260926.jsonl").read_text().splitlines()]
    R = rules_v2.build(rows)
    assert got["storylines"] == len(R.lines) == 1
    assert {f["storyline_id"] for f in lines} == {R.summary(0)["id"]} and {f["anchor"] for f in lines} == {"r1"}


def test_freeze_keeps_the_announcing_reports_and_land_writes_each_decision_once(tmp_path):
    """The feed forgets a report within a week and a decision can come months later: freeze keeps the reports that
    announce a rate or a start day, each once, and land puts them beside the decision three days after it."""
    early = record(BRAZIL, DAIRY, as_of="2026-06-10T00:00:00+00:00")
    rows = [_said(1, 4), _said(2, 5), dairy_report(3, at=datetime(2026, 6, 5, tzinfo=UTC), stage="in_force")]
    got = forecast.freeze(rows, early, RATES, datetime(2026, 6, 5, 23, tzinfo=UTC), tmp_path)
    assert got["written"] and got["announcing"] == 2
    more = [*rows, _said(4, 6)]
    assert forecast.freeze(more, early, RATES, datetime(2026, 6, 6, 23, tzinfo=UTC), tmp_path)["announcing"] == 1
    kept = [json.loads(x) for p in sorted((tmp_path / "issued").glob("*.announced.jsonl"))
            for x in p.read_text().splitlines()]
    assert [r["id"] for r in kept] == ["r1", "r2", "r4"] and kept[0]["announced_rate"] == 25.0 and kept[0]["url"]
    assert len(forecast.issued(tmp_path)) > 0 and all("forecast_id" in f for f in forecast.issued(tmp_path))
    data = record(BRAZIL, DAIRY)
    assert forecast.land(early, datetime(2026, 6, 9, tzinfo=UTC), tmp_path)["landed"] == 0       # nothing decided
    assert forecast.land(data, datetime(2026, 7, 17, tzinfo=UTC), tmp_path)["landed"] == 0       # too soon after it
    first = forecast.land(data, datetime(2026, 7, 24, tzinfo=UTC), tmp_path)
    assert first["landed"] == 2 and first["with_an_announcement"] == 1 and first["reports_kept"] == 3
    lines = [json.loads(x) for x in (tmp_path / "landed.jsonl").read_text().splitlines()]
    brazil = next(x for x in lines if x["measure_id"] == "s301-brazil")
    assert brazil["text"] == "Announced 25%; decided 25%." and brazil["announced"]["reports"] == 3
    again = forecast.land(data, datetime(2026, 7, 25, tzinfo=UTC), tmp_path)
    assert again == {"landed": 0, "already": 2}                      # a line is never rewritten


def test_base_rates_count_past_cases_by_the_same_code(tmp_path):
    data = record(DELAYED, DAIRY, PIPES, GRAHAM, as_of="2027-03-01T00:00:00+00:00")
    cells = B.Cells()
    stats = B.q2_cells(data, cells)
    out = cells.out()
    assert stats["measure_weeks"] > 0
    # polysilicon was decided on 2026-10-15 with a start within 8 weeks; in force (by the delayed start) by 12
    due56 = out["q2|s232|passed|due|56"]
    assert due56["measures"] == 1 and 0 < due56["k"] < due56["n"]
    assert out["q2|all|all|all|84"]["n"] >= out["q2|all|passed|all|84"]["n"]
    news = B.news_cells([report(1, "Senate passes the Lindsey Graham bill", datetime(2026, 9, 20, 12, tzinfo=UTC),
                                **GRAHAM_BILL)], data, cells, "t")
    assert news["storylines"] == 1 and news["settled"] == 3
    q1 = cells.out()["q1|sanctions|30"]
    assert (q1["k"], q1["n"]) == (1, 1)

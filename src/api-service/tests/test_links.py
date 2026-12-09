"""Linking storylines to the official record (official.view and official.link, step 2 of
docs/official-verification/PLAN.md): a measure seen as it stood at a time, the measures a storyline's reports point
to, the card's stage and documents, and the live page's "an official document appeared"."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from trade_risk_api import config
from trade_risk_api.v2 import landed, live, official, routes, stories, user_measures

T0 = datetime(2026, 9, 26, 12, 0, tzinfo=UTC)
LOW = 3.0          # for tests of what can be seen when, not of where the threshold sits


def doc(at: str, title: str, stage: str, countries=(), hs4=(), shared=False, source="federal_register") -> dict:
    return {"at": at, "date": at[:10], "stage": stage, "source": source, "source_label": "Federal Register",
            "doc_id": f"fr:{title[:12]}", "title": title, "url": f"https://www.federalregister.gov/d/{at[:10]}",
            "note": None, "countries": list(countries), "all_partners": False, "hs4": list(hs4), "shared": shared}


def measure(mid: str, instrument: str, title: str, timeline: list[dict], countries=(), all_partners=False,
            passed_at=None, effective_at=None, ended_at=None, product="", **kw) -> dict:
    return {"measure_id": mid, "aliases": [], "instrument": instrument, "instrument_label": instrument, "title": title,
            "product": product, "kind": None, "countries": list(countries), "all_partners": all_partners,
            "stage": kw.pop("stage", "proposal"), "status": "ended" if ended_at else "active",
            "in_force_evidence": kw.pop("in_force_evidence", None), "first_seen_at": timeline[0]["at"],
            "passed_at": passed_at, "effective_at": effective_at, "ended_at": ended_at,
            "next_date": None, "next_date_kind": None, "hs": [], "hs_shared": [], "timeline": timeline, **kw}


DAIRY = measure(
    "s338-dairy", "s338", "Imposing Additional Duties To Offset Canadian Discrimination With Respect to Dairy",
    [doc("2026-07-20T21:00:00+00:00", "Imposing Additional Duties To Offset Canadian Discrimination With Respect "
         "to Dairy", "passed", ["CA"], ["0401", "0406"]),
     doc("2026-08-19T02:00:00+00:00", "Temporary Suspension of Additional Duties on Alcoholic Beverages, Dairy, and "
         "Motor Vehicles", "passed", ["CA"], shared=True)],
    countries=["CA"], passed_at="2026-07-20T21:00:00+00:00", effective_at="2026-08-22T04:01:00+00:00")
CARS = measure(
    "s338-cars", "s338", "Imposing Additional Duties To Offset Canadian Discrimination With Respect to Motor Vehicles",
    [doc("2026-07-20T21:00:00+00:00", "Imposing Additional Duties To Offset Canadian Discrimination With Respect "
         "to Motor Vehicles", "passed", ["CA"], ["8703"]),
     doc("2026-08-19T02:00:00+00:00", "Temporary Suspension of Additional Duties on Alcoholic Beverages, Dairy, and "
         "Motor Vehicles", "passed", ["CA"], shared=True)],
    countries=["CA"], passed_at="2026-07-20T21:00:00+00:00", effective_at="2026-08-22T04:01:00+00:00")
POLY = measure(
    "s232-poly", "s232", "Adjusting Imports of Polysilicon and Its Derivatives Into the United States",
    [doc("2025-07-14T12:00:00+00:00", "Notice of Request for Public Comments on Section 232 National Security "
         "Investigation of Imports of Polysilicon and its Derivatives", "proposal"),
     doc("2026-10-15T20:00:00+00:00", "Adjusting Imports of Polysilicon and Its Derivatives Into the United States",
         "passed", hs4=["2804", "3818"])],
    all_partners=True, product="Polysilicon and Its Derivatives", passed_at="2026-10-15T20:00:00+00:00",
    effective_at="2026-12-04T05:01:00+00:00")
GRAHAM = measure(
    "other-graham", "other", "Implementing the Lindsey O. Graham Sanctioning Russia and Iran Act of 2026",
    [doc("2026-10-17T18:00:00+00:00", "Implementing the Lindsey O. Graham Sanctioning Russia and Iran Act of 2026",
         "passed", ["RU"])], countries=["RU"], passed_at="2026-10-17T18:00:00+00:00")
PIPES = measure(
    "adcvd-a-570-200", "adcvd", "Steel Pipes From China (antidumping duty)",
    [doc("2026-03-02T12:00:00+00:00", "Steel Pipes From the People's Republic of China: Initiation of Less-Than-"
         "Fair-Value Investigation", "proposal", ["CN"], ["7306"]),
     doc("2026-11-23T00:10:00+00:00", "Steel Pipes From the People's Republic of China: Antidumping Duty Order",
         "in_force", ["CN"], ["7306"])],
    countries=["CN"], passed_at="2026-09-01T12:00:00+00:00", effective_at="2026-11-23T00:10:00+00:00", kind="AD")


def record(*ms: dict, as_of="2026-12-02T00:00:00+00:00") -> dict:
    return official.prepare({"built_at": as_of, "as_of": as_of, "measures": [json.loads(json.dumps(m)) for m in ms]})


def report(i: int, title: str, at: datetime = T0, **kw) -> dict:
    r = {"id": f"r{i}", "crawl_time": str(at).replace("T", " "), "title": title, "source": f"site{i}.com",
         "url": f"https://site{i}.com/{i}", "category": "policy", "label": "relevant", "summary": "", "sectors": [],
         "hs_codes": [], "stage": "passed", "chokepoint": None, "dkey": title.lower(), "implementers": ["US"],
         "affected": [], "instrument": "import_barrier", "direction": "restrictive", "products": None,
         "effective_date": None, "measure_name": None, "disruption_type": None, "disruption_countries": [],
         "place": None} | kw
    r["countries"] = sorted({*r["implementers"], *r["affected"]})
    return r | {"card": f"Title: {title}"}


def dairy_report(i=1, at=T0, title="US Section 338 tariffs on Canadian dairy stay as talks stall", **kw) -> dict:
    return report(i, title, at, **(
        {"affected": ["CA"], "products": "dairy, cheese", "hs_codes": ["0406"],
         "measure_name": "Section 338 tariffs on dairy"} | kw))


# --- a measure as it stood ------------------------------------------------------------------------------------------

def _date(day: str, kind: str, known: str, closed: str | None = None, **kw) -> dict:
    return {"date": day, "at": f"{day}T23:59:00+00:00", "kind": kind, "label": kw.get("label", kind),
            "label_passed": kw.get("label_passed", f"{kind} passed"), "note_due": kw.get("note_due"),
            "due_until": kw.get("due_until"), "doc_id": "fr:x", "known_at": known,
            "closed_at": closed, "closed_by": "fr:y" if closed else None, "status": "upcoming"}


def test_a_view_knows_the_dates_awaited_then():
    """The record lists every date its documents set, with when each was known and settled: a view answers for its
    own moment, whatever the build said for today."""
    case = measure(
        "adcvd-a-570-300", "adcvd", "Widgets from China (antidumping duty)",
        [doc("2026-06-02T12:00:00+00:00", "Widgets From China: Initiation of Less-Than-Fair-Value Investigation", "proposal")],
        countries=["CN"], _as_of="2026-12-05T00:00:00+00:00", next_date="2027-03-04T23:59:00+00:00",
        next_date_kind="commerce_final", next_date_label="Commerce's final determination due",
        dates=[_date("2026-10-14", "commerce_preliminary", "2026-06-02T12:00:00+00:00", "2026-10-20T12:00:00+00:00",
                     label="Commerce's preliminary determination due",
                     label_passed="Commerce's preliminary determination was due"),
               _date("2027-03-04", "commerce_final", "2026-10-20T12:00:00+00:00",
                     label="Commerce's final determination due", label_passed="Commerce's final determination was due")])
    v = official.view(case, datetime(2026, 7, 1, tzinfo=UTC))
    assert v.next_date() == ("2026-10-14T23:59:00+00:00", "commerce_preliminary") and v.passed_date() is None
    assert v.public()["next_date_label"] == "Commerce's preliminary determination due"
    v = official.view(case, datetime(2026, 10, 17, tzinfo=UTC))          # the day has passed, the notice is not out
    pub = v.public()
    assert v.next_date() is None and (pub["next_date"], pub["next_date_label"]) == (None, None)
    assert (pub["passed_date"], pub["passed_date_kind"], pub["passed_date_label"]) == (
        "2026-10-14T23:59:00+00:00", "commerce_preliminary", "Commerce's preliminary determination was due")
    v = official.view(case, datetime(2026, 11, 1, tzinfo=UTC))           # the determination came and set the next date
    assert v.next_date() == ("2027-03-04T23:59:00+00:00", "commerce_final") and v.passed_date() is None
    now = official.view(case, datetime(2026, 12, 6, tzinfo=UTC)).public()    # at the build: the record's own answer
    assert (now["next_date"], now["next_date_label"]) == ("2027-03-04T23:59:00+00:00", "Commerce's final determination due")
    late = official.view(case, datetime(2027, 3, 10, tzinfo=UTC))        # a build gone stale does not call a past day next
    assert late.next_date() is None and late.passed_date()["kind"] == "commerce_final"
    # a measure in force or ended awaits nothing; a record built before `dates` existed still gives its scheduled start
    done = official.view({**case, "effective_at": "2026-11-15T12:00:00+00:00"}, datetime(2027, 3, 10, tzinfo=UTC))
    assert done.stage == "in_force" and done.passed_date() is None
    assert official.view(POLY, datetime(2026, 11, 1, tzinfo=UTC)).public()["next_date_label"] == "duties start"


def test_a_determination_not_printed_yet_is_due_then_passed():
    """Inside the registry's grace (`due_until`) a day gone by with no notice is due, "no notice printed yet"; after
    it, passed. A record built before the grace existed has no `due_until`: the day passes at once, as before."""
    case = measure(
        "adcvd-a-122-873", "adcvd", "Fresh Mushrooms from Canada (antidumping duty)",
        [doc("2026-05-18T12:00:00+00:00", "Fresh Mushrooms From Canada: Initiation", "proposal")], countries=["CA"],
        dates=[_date("2026-11-30", "commerce_final", "2026-07-16T12:00:00+00:00",
                     label="Commerce's final determination due", label_passed="Commerce's final determination was due",
                     note_due="no notice printed yet", due_until="2026-12-08T23:59:00+00:00")])
    pub = official.view(case, datetime(2026, 12, 5, tzinfo=UTC)).public()
    assert (pub["due_date"], pub["due_date_kind"], pub["due_date_label"], pub["due_date_note"], pub["due_until"]) == (
        "2026-11-30T23:59:00+00:00", "commerce_final", "Commerce's final determination due", "no notice printed yet",
        "2026-12-08T23:59:00+00:00")
    assert pub["passed_date"] is None and pub["next_date"] is None
    pub = official.view(case, datetime(2026, 12, 9, tzinfo=UTC)).public()
    assert pub["due_date"] is None and (pub["passed_date_kind"], pub["passed_date_label"]) == (
        "commerce_final", "Commerce's final determination was due")
    old = {**case, "dates": [{k: v for k, v in e.items() if k not in ("due_until", "note_due")} for e in case["dates"]]}
    pub = official.view(old, datetime(2026, 12, 5, tzinfo=UTC)).public()
    assert pub["due_date"] is None and pub["passed_date_kind"] == "commerce_final"


def test_a_view_sees_only_the_documents_public_by_then_and_the_stage_they_reached():
    m = POLY
    assert official.view(m, datetime(2025, 7, 1, tzinfo=UTC)) is None              # before its first document
    v = official.view(m, datetime(2026, 9, 1, tzinfo=UTC))
    assert v.stage == "proposal" and len(v.docs) == 1 and v.hs4 == frozenset() and v.effective_at() is None
    assert "polysilicon" in v.words and v.goods == {"polysilicon"}
    v = official.view(m, datetime(2026, 11, 1, tzinfo=UTC))
    assert v.stage == "passed" and v.hs4 == {"2804", "3818"}
    assert v.effective_at() == datetime(2026, 12, 4, 5, 1, tzinfo=UTC)
    assert v.next_date() == ("2026-12-04T05:01:00+00:00", "scheduled_effective")
    assert official.view(m, datetime(2026, 12, 5, tzinfo=UTC)).stage == "in_force"
    ended = measure("x", "s122", "Surcharge", [doc("2026-02-21T12:00:00+00:00", "Surcharge", "passed")],
                    all_partners=True, passed_at="2026-02-21T12:00:00+00:00", effective_at="2026-02-24T05:01:00+00:00",
                    ended_at="2026-07-21T04:00:00+00:00")
    assert not official.view(ended, datetime(2026, 7, 1, tzinfo=UTC)).ended
    assert official.view(ended, datetime(2026, 8, 1, tzinfo=UTC)).ended


def test_goods_only_shared_documents_list_are_kept_apart():
    v = official.view(DAIRY, T0)
    assert v.hs4 == {"0401", "0406"} and v.hs4_shared == frozenset() and v.countries == {"CA"}
    shared = measure("y", "s338", "Alcoholic Beverages", [doc("2026-07-20T21:00:00+00:00", "Alcohol", "passed", ["CA"]),
                                                          doc("2026-08-19T02:00:00+00:00", "Suspension", "passed",
                                                              ["CA"], ["2204"], shared=True)], countries=["CA"])
    assert official.view(shared, T0).hs4_shared == {"2204"}
    # a build from before the timeline carried each document's goods: the measure's own lists
    old = {**DAIRY, "hs": ["0406.10"], "timeline": [{k: v for k, v in e.items() if k != "hs4"}
                                                     for e in DAIRY["timeline"]]}
    assert official.view(old, T0).hs4 == {"0406"}


def test_goods_follow_the_registrys_running_list():
    """As the registry's running list stood at each document: a shared document's codes listed under the measure's
    own chapter 99 heading are its own (`hs4_own`: CBP's one list for all three Section 338 duties), and a heading a
    later document took off is gone from then on (`hs4_removed`)."""
    cars = measure("s338-cars", "s338", "Motor Vehicles", [
        doc("2026-07-20T21:00:00+00:00", "Motor Vehicles", "passed", ["CA"], ["8703", "3920"]),
        {**doc("2026-08-25T15:00:00+00:00", "CSMS Section 338 list", "passed", ["CA"], ["0406"], shared=True),
         "hs4_own": ["8708", "8433"]},
        {**doc("2026-10-25T15:00:00+00:00", "Further Modifying the Scope", "passed", ["CA"]),
         "hs4_removed": ["3920", "8433"]}], countries=["CA"])
    v = official.view(cars, datetime(2026, 9, 1, tzinfo=UTC))
    assert v.hs4 == {"8703", "3920", "8708", "8433"} and v.hs4_shared == {"0406"}
    v = official.view(cars, datetime(2026, 11, 1, tzinfo=UTC))
    assert v.hs4 == {"8703", "8708"} and v.hs4_shared == {"0406"}


# --- linking ----------------------------------------------------------------------------------------------------------

def test_a_report_links_to_the_measure_its_basis_countries_and_goods_point_to():
    data = record(DAIRY, CARS, POLY, GRAHAM, PIPES)
    links = official.link([dairy_report()], data, T0)
    assert [k.measure_id for k in links] == ["s338-dairy"]
    k = links[0]
    assert k.support == 1 and k.view.stage == "in_force" and "legal basis named" in k.reasons
    assert any(r.startswith("HS 0406") for r in k.reasons)
    pub = k.public()
    assert pub["stage"] == "in_force" and pub["documents"][0]["title"].startswith("Temporary Suspension")
    assert pub["n_documents"] == 2 and pub["effective_at"] == "2026-08-22T04:01:00+00:00"


def test_a_suspension_of_three_proclamations_links_to_each():
    data = record(DAIRY, CARS)
    r = report(2, "Trump suspends Section 338 duties on Canadian dairy and cars", affected=["CA"],
               products="dairy, motor vehicles", measure_name="Section 338 duties", direction="liberalising")
    assert {k.measure_id for k in official.link([r], data, T0)} == {"s338-dairy", "s338-cars"}


def test_what_rules_a_measure_out():
    data = record(DAIRY, POLY)
    # another legal basis named, other countries, a kind of measure the record does not hold
    assert official.link([dairy_report(title="US tariffs on Canadian dairy stay as talks stall",
                                       measure_name="Section 232 tariffs on dairy")], data, T0) == []
    assert official.link([dairy_report(title="US Section 338 tariffs on Mexican dairy", affected=["MX"])], data, T0) == []
    # ...unless the report's own text names the measure's country (a sanctions law on Russia, read as on India)
    assert official.link([dairy_report(affected=["MX"])], data, T0)
    assert official.link([dairy_report(instrument="sps_tbt", measure_name="dairy import alert",
                                       title="FDA import alert on Canadian dairy")], data, T0) == []
    assert official.link([dairy_report()], data, T0)          # and the same report as it was does link
    # not a US measure, or not policy: not read at all
    assert official.link([dairy_report(implementers=["CA"])], data, T0) == []
    assert official.link([dairy_report(category="disruption")], data, T0) == []


def test_point_in_time_documents_and_reports():
    data = record(DAIRY, CARS, POLY, GRAHAM, PIPES)     # words count by how rare they are in the record
    # what is visible when, whatever the threshold
    threat = report(3, "Senate passes Lindsey Graham bill sanctioning Russia and Iran", T0, instrument="sanctions",
                    affected=["RU"], measure_name="Lindsey Graham Sanctioning Russia and Iran Act", stage="proposal")
    assert official.link([threat], data, T0, threshold=LOW) == []                       # no document yet: news-only
    later = T0 + timedelta(days=30)
    assert [k.measure_id for k in official.link([threat], data, later, threshold=LOW)] == ["other-graham"]   # it came within 90 days
    # a report seen after as_of is not read
    assert official.link([threat], data, T0 - timedelta(hours=1), threshold=LOW) == []
    # a measure first documented more than 90 days after the report is not about it
    old = report(4, "Senate passes Lindsey Graham bill sanctioning Russia and Iran", T0 - timedelta(days=100),
                 instrument="sanctions", affected=["RU"], measure_name="Lindsey Graham Sanctioning Russia and Iran Act")
    assert official.link([old], data, later, threshold=LOW) == []


def test_news_of_a_new_step_is_not_about_a_measure_long_ended():
    gone = measure("ieepa-recip", "ieepa", "Regulating Imports With a Reciprocal Tariff",
                   [doc("2025-04-02T20:00:00+00:00", "Regulating Imports With a Reciprocal Tariff", "passed")],
                   all_partners=True, passed_at="2025-04-02T20:00:00+00:00", effective_at="2025-04-05T04:01:00+00:00",
                   ended_at="2026-02-20T15:00:00+00:00")
    data = record(DAIRY, CARS, POLY, GRAHAM, PIPES, gone)
    cut = report(8, "US and China agree to cut reciprocal tariffs", affected=["CN"], stage="passed")
    refund = report(9, "Importers receive refunds of IEEPA tariffs", stage="suspended_or_lifted")
    # a gate, whatever the threshold
    assert official.link([cut], data, T0, threshold=0.0) == []
    assert [k.measure_id for k in official.link([refund], data, T0, threshold=0.0)] == ["ieepa-recip"]


def test_a_storyline_links_to_every_measure_its_reports_point_to_best_first():
    data = record(DAIRY, CARS, POLY)
    poly = report(5, "US to impose Section 232 tariffs on polysilicon", affected=["ALL"], products="polysilicon",
                  hs_codes=["2804"], effective_date="2026-12-04", stage="passed")
    links = official.link([dairy_report(1), dairy_report(6), poly], data, datetime(2026, 11, 1, tzinfo=UTC))
    assert [k.measure_id for k in links] == ["s232-poly", "s338-dairy"]
    assert [k.support for k in links] == [1, 2]
    assert any("the date the report states" in r for r in links[0].reasons)
    assert official.link([], data, T0) == [] and official.link([poly], None, T0) == []


def test_a_threshold_can_be_set_per_call():
    data = record(DAIRY)
    r = report(7, "Canada dairy dispute", affected=["CA"], products="dairy")
    s = official.link([r], data, T0, threshold=0.0)[0].score
    assert official.link([r], data, T0, threshold=s + 0.1) == []


# --- the rules that can be switched (official.OPT): each one off, then on as it is by default --------------------------

PIPES_CVD = measure(
    "adcvd-c-570-201", "adcvd", "Steel Pipes From China (countervailing duty)",
    [doc("2026-03-02T12:00:00+00:00", "Steel Pipes From the People's Republic of China: Initiation of Countervailing "
         "Duty Investigation", "proposal", ["CN"], ["7306"])], countries=["CN"], kind="CVD")
CHIPS_RULE = measure(
    "export_control-chips", "export_control", "Revision to License Review Policy for Advanced Computing Commodities",
    [doc("2026-01-13T12:00:00+00:00", "Revision to License Review Policy for Advanced Computing Semiconductors",
         "passed")], passed_at="2026-01-13T12:00:00+00:00", effective_at="2026-01-15T05:00:00+00:00")


@pytest.fixture
def opt(monkeypatch):
    """Switch rules and weights for one test."""
    def turn(W: dict | None = None, **switches):
        for k, v in switches.items():
            monkeypatch.setitem(official.OPT, k, v)
        for k, v in (W or {}).items():
            monkeypatch.setitem(official.W, k, v)
    return turn


def ids(reports, data, as_of=T0, th=LOW):
    return [k.measure_id for k in official.link(reports, data, as_of, threshold=th)]


def test_dumping_is_the_ad_case_and_subsidies_the_cvd_case(opt):
    data = record(PIPES, PIPES_CVD, DAIRY, POLY, GRAHAM)
    kw = dict(affected=["CN"], instrument="trade_defence", products="steel pipes", hs_codes=["7306"])
    ad = report(1, "US finds dumping of steel pipes from China", **kw)
    both = report(2, "US opens anti-dumping and countervailing duty cases on steel pipes from China", **kw)
    opt(kind=False)
    assert set(ids([ad], data)) == {"adcvd-a-570-200", "adcvd-c-570-201"}        # off: the twin comes along
    opt(kind=True)
    assert ids([ad], data) == ["adcvd-a-570-200"]
    assert set(ids([both], data)) == {"adcvd-a-570-200", "adcvd-c-570-201"}
    assert ids([report(3, "US sets anti-subsidy duties on steel pipes from China", **kw)], data) == ["adcvd-c-570-201"]


def test_a_report_that_names_one_siblings_goods_does_not_link_the_others(opt):
    data = record(DAIRY, CARS, POLY, GRAHAM, PIPES)
    named = report(1, "Section 338 duties hit Canadian dairy", affected=["CA"], products="dairy")
    group = report(2, "Section 338 duties on Canada stay in place", affected=["CA"])
    opt(siblings=False)
    assert set(ids([named], data)) == {"s338-dairy", "s338-cars"}
    opt(siblings=True)
    assert ids([named], data) == ["s338-dairy"]
    assert set(ids([group], data)) == {"s338-dairy", "s338-cars"}       # it names the group: every measure of it


def test_a_law_links_to_the_action_that_carries_it_out_only_by_name(opt):
    data = record(DAIRY, CARS, POLY, GRAHAM, PIPES, CHIPS_RULE)
    kw = dict(instrument="sanctions", affected=["IN"], stage="proposal")
    later = T0 + timedelta(days=30)
    by_name = report(1, "Senate passes the Graham bill", **kw)
    described = report(2, "Senate passes the Russia sanctions bill", **kw)
    unnamed = report(3, "India braces for new Russia sanctions", **kw)
    opt(law="strict")
    assert ids([by_name], data, later) == ["other-graham"]       # India is not its country: the name alone links it
    assert ids([described], data, later) == [] and ids([unnamed], data, later) == []
    opt(law="loose")
    assert ids([described], data, later) == ["other-graham"]
    assert ids([unnamed], data, later) == []                      # no word for a bill or a law: not a name
    assert ids([by_name], data, T0) == []                         # and only once the action is in the record


def test_a_report_on_a_bill_does_not_link_to_the_rules_already_in_force(opt):
    data = record(DAIRY, CARS, POLY, GRAHAM, PIPES, CHIPS_RULE)
    kw = dict(instrument="export_barrier", affected=["CN"], products="advanced computing semiconductors")
    bill = report(1, "Congress weighs a bill to curb exports of advanced computing semiconductors to China",
                  stage="proposal", **kw)
    rule = report(2, "Commerce revises license review policy for advanced computing semiconductors", **kw)
    opt(bill=False)
    assert ids([bill], data, th=1.5) == ["export_control-chips"]
    opt(bill=True, law="loose")
    assert ids([bill], data, th=1.5) == []
    assert ids([rule], data, th=1.5) == ["export_control-chips"]


def test_countries_and_timing_alone_never_link(opt):
    near = measure("s301-cn", "s301", "China's Acts, Policies, and Practices Related to Shipbuilding",
                   [doc("2026-09-20T12:00:00+00:00", "Notice of Action: China's Shipbuilding", "passed", ["CN"])],
                   countries=["CN"], passed_at="2026-09-20T12:00:00+00:00")
    data = record(DAIRY, CARS, POLY, GRAHAM, PIPES, near)
    vague = report(1, "US weighs new curbs on China", affected=["CN"])
    ships = report(2, "US port fees on Chinese shipbuilding take hold", affected=["CN"], products="ships")
    opt(evidence=False)
    assert ids([vague], data, th=0.0) == ["s301-cn"]
    opt(evidence=True)
    assert ids([vague], data, th=0.0) == []                       # whatever the threshold
    assert ids([ships], data, th=0.0) == ["s301-cn"]


def test_a_rate_the_report_states_counts_when_the_measures_documents_set_it(opt):
    rated = {**DAIRY, "timeline": [{**DAIRY["timeline"][0], "rates": [50.0]}, DAIRY["timeline"][1]]}
    data = record(rated, CARS, POLY, GRAHAM, PIPES)
    idx = official._index(data, T0)
    v = next(x for x in idx.views if x.id == "s338-dairy")
    assert v.rates == {50.0}
    r = official._report(report(1, "Canadian dairy faces a 50% US tariff", affected=["CA"], products="dairy"))
    assert r.rates == {50.0} and official._report(report(2, "x", announced_rate=12.5)).rates == {12.5}
    opt(W={"rate": 0.0})
    base = official.score(r, v, idx).score
    opt(W={"rate": 1.5})
    assert official.score(r, v, idx).score == pytest.approx(base + 1.5)


# --- a report on a trade agreement that names no law and no legal basis (step 6 of PLAN_V2.md) -----------------------

def _rated(m: dict, *rates: float) -> dict:
    return {**m, "timeline": [{**m["timeline"][0], "rates": list(rates)}, *m["timeline"][1:]]}


AUTOS = measure(
    "s232-autos", "s232", "Adjusting Imports of Automobiles and Automobile Parts Into the United States",
    [{**doc("2025-03-26T21:00:00+00:00", "Adjusting Imports of Automobiles and Automobile Parts Into the United "
            "States", "passed"), "rates": [25.0]}],
    all_partners=True, product="Automobiles and Automobile Parts", passed_at="2025-03-26T21:00:00+00:00",
    effective_at="2025-04-03T04:01:00+00:00")


def test_a_report_on_a_trade_agreement_needs_more_than_a_country_and_goods(opt):
    """Reports on the USMCA review named Canada, autos and 25%: so do the Section 338 duties on Canadian cars, and
    the reports were not about them. A report on an agreement that names no law and no legal basis links to a measure
    on countries only by something that singles the measure out."""
    data = record(_rated(DAIRY, 50.0), _rated(CARS, 25.0, 50.0), AUTOS, POLY, GRAHAM, PIPES)
    kw = dict(affected=["CA"], products="autos", stage="proposal", instrument="trade_agreement")
    th = official.THRESHOLD
    usmca = report(1, "Can our auto sector survive the trade review?", announced_rate=25.0, **kw)
    opt(weak=False)
    assert ids([usmca], data, th=th) == ["s338-cars"]                # as it was: the country, the goods, the rate
    opt(weak=True)
    assert ids([usmca], data, th=th) == []
    named = report(2, "Section 338 duties of 25% hit Canadian autos as the review opens", announced_rate=25.0, **kw)
    assert ids([named], data, th=th) == ["s338-cars"]                # it names the legal basis
    dated = report(3, "Review ends: Canadian autos face duties from Aug. 22", effective_date="2026-08-22", **kw)
    assert ids([dated], data, th=th) == ["s338-cars"]                # the day of one of its steps
    month = report(4, "Review ends: Canadian autos face duties this month", effective_date="2026-08", **kw)
    assert ids([month], data, th=th) == []
    # a rate no other measure sets singles it out; one that two measures set does not
    odd = record(_rated(DAIRY, 50.0), _rated(CARS, 22.0), AUTOS, POLY, GRAHAM, PIPES)
    assert ids([report(5, "Canadian autos to face a 22% duty", announced_rate=22.0, **kw)], odd, th=th) == ["s338-cars"]
    assert ids([report(6, "Canadian autos to face a 50% duty", announced_rate=50.0, **kw)], data, th=th) == []
    # the report of the day the duties were signed is about a tariff, and says no more than the review's reports did:
    # the rule leaves it alone ("any", which was tried, asks the same of every report and loses it)
    signed = report(7, "Canadian autos hit with a 25% US tariff", announced_rate=25.0,
                    **(kw | {"instrument": "import_barrier", "stage": "passed"}))
    assert ids([signed], data, th=th) == ["s338-cars"]
    opt(weak="any")
    assert ids([signed], data, th=th) == []
    opt(weak=True)
    # a measure about named goods by its nature is named by its goods: the rule leaves it alone too
    s232 = record(_rated(DAIRY, 50.0), {**_rated(CARS, 25.0, 50.0), "measure_id": "s232-cars", "instrument": "s232"},
                  POLY, GRAHAM, PIPES)
    assert ids([usmca], s232, th=th) == ["s232-cars"]


def test_goods_listed_as_left_out_and_words_every_title_has_are_not_read(opt):
    r = report(1, "US proposes a tariff on Brazil", products="many imports excluding beef, coffee and aircraft")
    try:
        opt(exempt=False, plain=False)
        official.words_of.cache_clear()
        assert {"beef", "coffee", "exclude"} <= official._report(r).goods
        assert "various" in official.words_of("Acts, Policies, and Practices of Various Economies")
        opt(exempt=True, plain=True)
        official.words_of.cache_clear()
        assert official._report(r).goods == frozenset()            # "many imports" names no goods
        assert official._report(report(2, "x", products="steel, except stainless")).goods == {"steel"}
        assert official.words_of("Acts, Policies, and Practices of Various Economies; Proposed Action") == frozenset()
    finally:
        official.words_of.cache_clear()


# --- announced against decided (step 6 of PLAN_V2.md) -----------------------------------------------------------------

BRAZIL = measure(
    "s301-brazil", "s301", "Brazil's Acts, Policies, and Practices Related to Digital Trade and Ethanol Market Access",
    [doc("2026-06-03T12:00:00+00:00", "Notice of Determination and Request for Comments Concerning Action Pursuant "
         "to Section 301: Brazil's Acts, Policies, and Practices Related to Digital Trade", "proposal", ["BR"]),
     doc("2026-07-15T23:59:00+00:00", "USTR Section 301 Action on Brazil's Unreasonable Acts, Policies, and "
         "Practices", "passed", ["BR"], source="ustr_press"),
     # the notice also repeats a figure from the comments it answers; the President's action does not
     {**doc("2026-07-17T12:45:00+00:00", "Notice of Action: Brazil's Acts, Policies, and Practices Related to Digital "
            "Trade", "passed", ["BR"]), "rates": [25.0, 37.5]},
     {**doc("2026-07-17T12:46:00+00:00", "Action by the United States in the Investigation Under Section 301 of "
            "Brazil's Acts, Policies, and Practices", "passed", ["BR"]), "rates": [25.0]}],
    countries=["BR"], passed_at="2026-07-15T23:59:00+00:00", effective_at="2026-07-22T04:01:00+00:00")
AUG5 = datetime(2026, 8, 5, tzinfo=UTC)


def _said(i: int, day: int, rate: float | None = 25.0, **kw) -> dict:
    return report(i, f"USTR proposes Section 301 tariff on Brazilian goods ({i})", datetime(2026, 6, day, tzinfo=UTC),
                  **({"affected": ["BR"], "stage": "proposal", "announced_rate": rate} | kw))


def test_how_a_decided_measure_landed_against_what_was_announced():
    data = record(BRAZIL, _rated(DAIRY, 50.0), GRAHAM)
    news = [_said(1, 4), _said(2, 5, effective_date="2026-08-01"), _said(3, 6, effective_date="2026-08-01"),
            _said(4, 7), _said(5, 8, 12.5),                               # one cites another measure's rate
            _said(6, 9, 40.0, stage="passed"),                            # news of a decision is not an announcement
            report(7, "Brazil braces for a 30% US tariff", datetime(2026, 6, 10, tzinfo=UTC), affected=["BR"],
                   stage="rumor", announced_rate=30.0),                   # names no law and no legal basis
            {**_said(8, 11, 60.0), "crawl_time": "2026-07-20 00:00:00+00:00"}]     # after the decision
    assert [official.announces(r) for r in news] == [True, True, True, True, True, False, True, True]
    got = {x["measure_id"]: x for x in official.landings(news, data, AUG5)}
    assert set(got) == {"s301-brazil", "s338-dairy"}       # every measure decided by then is looked at
    x = got["s301-brazil"]
    assert x["decided_at"] == "2026-07-15T23:59:00+00:00" and x["decided"]["rates"] == [25.0]
    assert x["decided"]["date"] == "2026-07-22" and x["decided"]["document"]["title"].startswith("USTR Section 301")
    assert x["announced"]["rates"] == [25.0] and x["announced"]["date"] == "2026-08-01"
    assert x["announced"]["reports"] == 5 and len(x["announced"]["sources"]) == 3
    assert x["text"] == "Announced 25% from 1 August 2026; decided 25% from 22 July 2026."
    assert got["s338-dairy"]["announced"] is None and got["s338-dairy"]["text"] is None
    # only the measures decided since a time; and nothing for a measure still proposed
    assert [y["measure_id"] for y in official.landings(news, data, AUG5, since=datetime(2026, 7, 21, tzinfo=UTC))] == []
    assert official.landings(news, data, datetime(2026, 7, 1, tzinfo=UTC)) == []
    # a rate with no rate decided, or the other way round, is not half a sentence
    bare = record({**BRAZIL, "timeline": [{k: v for k, v in d.items() if k != "rates"} for d in BRAZIL["timeline"]]})
    only_day = official.landings(news, bare, AUG5)[0]
    assert only_day["text"] == "Announced from 1 August 2026; decided from 22 July 2026."
    assert official.landings(news[:1], bare, AUG5)[0]["announced"] is None


def test_the_card_and_the_measure_carry_the_line_once_it_is_written(served, tmp_path, monkeypatch):
    served(DAIRY, CARS)
    monkeypatch.setattr(config, "FORECAST_DIR", str(tmp_path))
    monkeypatch.setattr(config, "FORECAST_CHECK_S", 0.0)
    landed.LANDED.reset()
    try:
        assert _card([dairy_report(1)])["official"]["links"][0]["landed"] is None       # nothing written yet
        line = {"measure_id": "s338-dairy-old", "decided_at": "2026-07-20T21:00:00+00:00",
                "computed_at": "2026-07-24T00:00:00+00:00", "announced": {"rates": [50.0], "date": None, "reports": 9},
                "decided": {"rates": [50.0], "date": "2026-08-22"}, "text": "Announced 50%; decided 50%."}
        none = {"measure_id": "s338-cars", "decided_at": "2026-07-20T21:00:00+00:00", "announced": None, "text": None}
        (tmp_path / "landed.jsonl").write_text(json.dumps(line) + "\n" + json.dumps(none) + "\n")
        served({**DAIRY, "aliases": ["s338-dairy-old"]}, CARS)       # the line was written under an id it had before
        got = _card([dairy_report(1)])["official"]["links"][0]["landed"]
        assert got["text"] == "Announced 50%; decided 50%." and got["announced"]["reports"] == 9
        data = official.RECORD.get()
        views = {v.id: v for v in official._index(data, T0).views}
        assert landed.of(views["s338-cars"]) is None                 # looked at, nothing announced
        # point in time: a page read before the line was written does not see it
        before = official.view(data["by_id"]["s338-dairy"], datetime(2026, 7, 23, 23, tzinfo=UTC))
        assert landed.of(before) is None and landed.of(official.view(data["by_id"]["s338-dairy"], T0)) is not None
        assert landed.of_measure(data["by_id"]["s338-dairy"], "2026-07-24T00:00:00+00:00")["text"] == got["text"]
        assert landed.of_measure(data["by_id"]["s338-dairy"], "2026-07-23T00:00:00+00:00") is None
        from types import SimpleNamespace
        item = user_measures.measure_item(views["s338-dairy"], [SimpleNamespace(public=lambda: {})], [])
        assert item["landed"]["text"] == "Announced 50%; decided 50%."
    finally:
        landed.LANDED.reset()


# --- the card and the live page -------------------------------------------------------------------------------------

@pytest.fixture
def served(tmp_path, monkeypatch):
    """An official record on disk, as `registry official-build` leaves it."""
    folder = tmp_path / "official"
    folder.mkdir()

    def write(*ms):
        data = {"built_at": "2026-12-02T00:00:00+00:00", "as_of": "2026-12-02T00:00:00+00:00", "measures": list(ms)}
        (folder / "measures.json").write_text(json.dumps(data))
        (folder / "manifest.json").write_text(json.dumps({"built_at": data["built_at"]}))
    monkeypatch.setattr(config, "OFFICIAL_DIR", str(folder))
    monkeypatch.setattr(config, "OFFICIAL_CHECK_S", 0.0)
    official.RECORD.reset()
    yield write
    official.RECORD.reset()


def _card(rows: list[dict]) -> dict:
    st = stories.Stories(meta={}, rows=rows)
    return stories._line(st, st.lines.of_story[rows[0]["id"]], rows[0]["id"])["storyline"]


def test_the_card_takes_its_stage_from_the_official_record(served):
    served(DAIRY, CARS)
    # the reports say proposal; the record says the dairy duties are in force
    sm = _card([dairy_report(1, stage="proposal"), dairy_report(2, stage="proposal")])
    assert sm["stage"] == "in_force" and sm["stage_source"] == "official" and sm["reported_stage"] == "proposal"
    assert [m["measure_id"] for m in sm["official"]["links"]] == ["s338-dairy"] and sm["official"]["more"] == 0
    assert sm["official"]["links"][0]["documents"][0]["url"].startswith("https://www.federalregister.gov/")
    assert "odds" not in sm                # the one-week bands are gone from the card (step 3: the questions)
    assert sm["questions"] == []           # the dairy duties are in force: nothing left to forecast


def test_a_card_without_an_official_document_keeps_the_reports_stage(served):
    served(DAIRY)
    diesel = report(1, "Energy secretary may limit diesel exports", instrument="export_barrier", stage="rumor",
                    affected=["ALL"], products="diesel", hs_codes=["2710"])
    sm = _card([diesel])
    assert sm["stage"] == "rumor" and sm["stage_source"] == "reports"
    assert sm["official"] == {"links": [], "more": 0, "record_built_at": "2026-12-02T00:00:00+00:00"}
    # a measure of another government is not linked, nor said to lack a document
    assert _card([dairy_report(1, implementers=["CA"], affected=["US"])])["official"] is None


def test_without_a_record_the_card_is_as_before(monkeypatch):
    monkeypatch.setattr(config, "OFFICIAL_DIR", None)
    official.RECORD.reset()
    sm = _card([dairy_report(1), dairy_report(2)])
    assert sm["official"] is None and sm["stage"] == "passed" and sm["stage_source"] == "reports"


def test_the_live_page_lists_an_official_document_with_the_storylines_about_it(served, tmp_path, monkeypatch):
    from test_live import DAY, PROFILE, TEXT, Folder, steel
    monkeypatch.setattr(config, "LIVE_DIR", str(tmp_path / "live"))
    monkeypatch.setattr(config, "LIVE_CHECK_S", 0.0)
    monkeypatch.setattr(config, "RELEVANCE_ENDPOINT", None)
    routes.feed.reset()
    served(PIPES, POLY)
    f = Folder(tmp_path / "live")
    b1, b2 = DAY + "000000", DAY + "001500"
    f.batch(b1, [steel(b1, 0, "passed", "finalises"), steel(b1, 1, "passed", "sets")])
    f.batch(b2, [steel(b2, 2, "passed", "confirms")])
    d = live.status(routes.story_store(), routes._user(routes.ProfileIn(**PROFILE), TEXT), 8,
                    datetime(2026, 11, 23, 0, 30, tzinfo=UTC))
    newest, first = d["batches"]
    assert first["official"] == []
    [x] = newest["official"]               # the order, published at 00:10, falls in the 00:15 batch's window
    assert x["kind"] == "document" and x["measure_id"] == "adcvd-a-570-200"
    assert (x["stage_before"], x["stage"]) == ("passed", "in_force")
    assert len(x["storylines"]) == 1 and x["storylines"][0]["for_you"] is not None and x["for_you"] == 1
    routes.feed.reset()

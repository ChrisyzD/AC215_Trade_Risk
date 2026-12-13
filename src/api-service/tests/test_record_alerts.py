"""Alerts from the official record (v2/record_alerts.py, step 5 of docs/official-verification/PLAN_V2.md): what
raises one (a first document, a new step, a start date set or changed, a CBP message, a document that first covers
the user's goods) and what does not, for whom, which measures share one, the news under it, and
POST /v2/official/alerts."""

import json
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from test_links import DAIRY, dairy_report, doc, measure, record, report
from test_user_measures import BUYS_CHEESE, CHEESE, READ, SHARED, feed

from trade_risk_api import config
from trade_risk_api.api import create_app
from trade_risk_api.v2 import record_alerts, routes
from trade_risk_api.v2.matching import Good, Lane, Profile

PARTS = Good("auto parts", ("8708", "8409"), "resale")
BUYS_PARTS = Profile("US", [Lane(PARTS, "MX", "US", "buy"), Lane(PARTS, "CA", "US", "buy")])
NOW = "2026-10-01T00:00:00+00:00"


def d(at: str, title: str, stage: str, countries=(), hs4=(), shared=False, source="federal_register", **kw) -> dict:
    """A document with an id of its own (the helper's ids are a title's first words)."""
    return {**doc(at, title, stage, countries, hs4, shared, source), "doc_id": f"{source}:{title}:{at}", **kw}


def alerts(*ms: dict, p: Profile = BUYS_CHEESE, as_of: str = NOW, st=None, weeks: int = 12, **kw) -> dict:
    return record_alerts.for_user(st or feed(), record(*ms, as_of=as_of), p, weeks, **kw)


def said(out: dict) -> list[tuple]:
    return [(a["at"][:10], a["kinds"], a["step"]) for a in out["items"]]


SYRUP_BAN = measure(
    "s338-cheese", "s338", "Excluding Certain Canadian Cheese From Importation",
    [d("2026-09-08T21:00:00+00:00", "Excluding Certain Canadian Cheese From Importation", "passed", ["CA"], ["0406"],
       starts=["2026-09-29T04:01:00+00:00"]),
     d("2026-09-11T15:15:00+00:00", "Excluding Certain Canadian Cheese From Importation (Federal Register)", "passed",
       ["CA"], ["0406"], starts=["2026-09-29T04:01:00+00:00"])],
    countries=["CA"], passed_at="2026-09-08T21:00:00+00:00", effective_at="2026-09-29T04:01:00+00:00",
    schedule=[{"known_at": "2026-09-08T21:00:00+00:00", "effective_at": "2026-09-29T04:01:00+00:00"}])


def trailers(mid: str, kind: str, origin: str, *docs: dict, **kw) -> dict:
    words = "antidumping" if kind == "AD" else "countervailing"
    return measure(mid, "adcvd", f"Van-Type Trailers From {origin} ({words} duty)", list(docs), countries=[origin],
                   product="Van-Type Trailers", kind=kind, **kw)


# --- what raises an alert -------------------------------------------------------------------------------------------

def test_a_first_document_raises_an_alert_and_says_the_start_it_states():
    out = alerts(SYRUP_BAN, as_of="2026-09-20T00:00:00+00:00")
    assert out["source"] == "official" and out["total"] == 1
    a = out["items"][0]
    assert (a["at"], a["kinds"], a["step"]) == ("2026-09-08T21:00:00+00:00", ["first_document", "start_date"], None)
    assert (a["stage_before"], a["stage"], a["start_before"], a["start"]) == (
        None, "passed", None, "2026-09-29T04:01:00+00:00")
    assert a["title"] == "Excluding Certain Canadian Cheese From Importation" and a["row"] == "s338-cheese"
    # each alert links its document
    assert [(x["title"], x["url"]) for x in a["documents"]] == [
        ("Excluding Certain Canadian Cheese From Importation", "https://www.federalregister.gov/d/2026-09-08")]
    assert (a["match"]["goods"], a["match"]["headings"], a["match"]["lane"]["origin"]) == ("hs4", ["0406"], "CA")
    # the same step published again three days later raises nothing: it is counted
    assert out["quiet"] == 1 and out["kinds"] == {"first_document": 1, "step": 0, "start_date": 1, "cbp": 0, "goods": 0}


def test_a_start_reached_on_its_date_is_a_step_that_links_the_document_stating_the_date():
    out = alerts(SYRUP_BAN)
    assert said(out) == [("2026-09-29", ["step"], "in_force"), ("2026-09-08", ["first_document", "start_date"], None)]
    a = out["items"][0]
    assert a["by_date"] and (a["stage_before"], a["stage"], a["start"]) == (
        "passed", "in_force", "2026-09-29T04:01:00+00:00")
    assert [x["date"] for x in a["documents"]] == ["2026-09-11"]         # the newest document that gives that start


def test_a_decision_is_a_new_step_and_a_notice_that_changes_nothing_is_not():
    poly = measure(
        "s232-poly", "s232", "Adjusting Imports of Polysilicon Into the United States",
        [d("2025-07-14T12:00:00+00:00", "Section 232 Investigation of Imports of Polysilicon", "proposal"),
         d("2026-08-03T12:00:00+00:00", "Polysilicon: Extension of Comment Period", "procedural"),
         d("2026-09-15T20:00:00+00:00", "Adjusting Imports of Polysilicon Into the United States", "passed",
           hs4=["2804"])],
        all_partners=True, product="Polysilicon", passed_at="2026-09-15T20:00:00+00:00",
        effective_at="2026-12-04T05:01:00+00:00",
        schedule=[{"known_at": "2026-09-15T20:00:00+00:00", "effective_at": "2026-12-04T05:01:00+00:00"}])
    out = alerts(poly, p=Profile("US", [Lane(Good("polysilicon", ("2804",)), "DE", "US", "buy")]))
    assert said(out) == [("2026-09-15", ["step", "start_date"], "passed")] and out["quiet"] == 1
    a = out["items"][0]
    assert (a["stage_before"], a["stage"], a["start"], a["by_date"]) == (
        "proposal", "passed", "2026-12-04T05:01:00+00:00", False)


def test_a_case_raises_an_alert_at_each_legal_step():
    name = "Van-Type Trailers From Mexico"
    case = trailers(
        "adcvd-a-201-1", "AD", "MX",
        d("2026-03-17T12:00:00+00:00", f"{name}: Initiation of Less-Than-Fair-Value Investigation", "proposal", ["MX"],
          ["8708"]),
        d("2026-06-04T12:45:00+00:00", f"{name}: Preliminary Affirmative Determination of Sales at Less Than Fair "
          "Value", "proposal", ["MX"], ["8708"]),
        d("2026-06-16T12:45:00+00:00", f"{name}; Scheduling of the Final Phase", "procedural", ["MX"]),
        d("2026-08-20T12:45:00+00:00", f"{name}: Final Affirmative Determination of Sales at Less Than Fair Value",
          "passed", ["MX"], ["8708"]),
        d("2026-09-10T12:00:00+00:00", "ITC final vote: affirmative", "passed", source="usitc"),
        d("2026-09-23T00:10:00+00:00", f"{name}: Antidumping Duty Order", "in_force", ["MX"], ["8708"]),
        passed_at="2026-08-20T12:45:00+00:00", effective_at="2026-09-23T00:10:00+00:00",
        schedule=[{"known_at": "2026-09-23T00:10:00+00:00", "effective_at": "2026-09-23T00:10:00+00:00"}])
    out = alerts(case, p=BUYS_PARTS, weeks=40)
    assert said(out) == [
        ("2026-09-23", ["step"], "in_force"), ("2026-09-10", ["step"], "itc_final"), ("2026-08-20", ["step"], "passed"),
        ("2026-06-04", ["step"], "preliminary"), ("2026-03-17", ["first_document"], None)]
    assert out["quiet"] == 1 and not any(a["by_date"] for a in out["items"])
    order = out["items"][0]
    assert order["documents"][0]["title"].endswith("Antidumping Duty Order") and order["start"] == (
        "2026-09-23T00:10:00+00:00")


def test_a_start_date_that_changes_says_the_one_before():
    tariff = measure(
        "s338-cheese-duty", "s338", "Imposing Additional Duties on Canadian Cheese",
        [d("2026-07-20T21:00:00+00:00", "Imposing Additional Duties on Canadian Cheese", "passed", ["CA"], ["0406"]),
         d("2026-08-19T02:00:00+00:00", "Temporary Suspension of Additional Duties on Canadian Cheese", "passed",
           ["CA"])],
        countries=["CA"], passed_at="2026-07-20T21:00:00+00:00", effective_at="2026-10-22T04:01:00+00:00",
        schedule=[{"known_at": "2026-07-20T21:00:00+00:00", "effective_at": "2026-08-19T04:01:00+00:00"},
                  {"known_at": "2026-08-19T02:00:00+00:00", "effective_at": "2026-10-22T04:01:00+00:00"}])
    out = alerts(tariff)
    assert said(out) == [("2026-08-19", ["start_date"], None), ("2026-07-20", ["first_document", "start_date"], None)]
    moved, first = out["items"]
    assert (moved["start_before"], moved["start"]) == ("2026-08-19T04:01:00+00:00", "2026-10-22T04:01:00+00:00")
    assert (first["start_before"], first["start"]) == (None, "2026-08-19T04:01:00+00:00")
    assert moved["documents"][0]["title"].startswith("Temporary Suspension") and moved["stage"] == "passed"


def cheese_duty(*more: dict) -> dict:
    return measure(
        "s338-cheese-old", "s338", "Earlier Duties on Canadian Cheese",
        [d("2026-03-01T12:00:00+00:00", "Earlier Duties on Canadian Cheese", "passed", ["CA"], ["0406"]), *more],
        countries=["CA"], passed_at="2026-03-01T12:00:00+00:00", effective_at="2026-03-05T05:01:00+00:00")


def test_a_cbp_message_raises_an_alert_unless_it_names_only_other_countries():
    out = alerts(cheese_duty(
        d("2026-09-21T17:00:00+00:00", "CSMS # 1 - Harmonized System Update 2624", "in_force", source="csms"),
        d("2026-09-25T13:00:00+00:00", "CSMS # 2 - Quota Bulletin: United Kingdom Cheese", "in_force", ["GB"],
          source="csms"),
        d("2026-09-28T17:00:00+00:00", "CSMS # 3 - Additional Duties on Certain Goods of Canada", "in_force", ["CA"],
          source="csms")))
    assert said(out) == [("2026-09-28", ["cbp"], None), ("2026-09-21", ["cbp"], None)] and out["quiet"] == 1
    assert out["items"][0]["documents"][0]["source"] == "csms" and out["items"][0]["stage"] == "in_force"


def test_a_document_that_first_covers_the_users_goods_raises_an_alert():
    """The steel duties name no auto parts until a shared list of derivative products does: the measure becomes the
    user's with that document, and nothing before it was theirs."""
    out = alerts(SHARED, p=BUYS_PARTS, as_of="2026-07-01T00:00:00+00:00", weeks=52)
    assert said(out) == [("2026-06-01", ["goods"], None)]
    a = out["items"][0]
    assert (a["match"]["goods"], a["match"]["headings"], a["stage"]) == ("hs4_shared", ["8708"], "in_force")
    assert a["documents"][0]["title"] == "Adoption of Steel and Aluminum Derivative Products"


# --- for whom -------------------------------------------------------------------------------------------------------

def test_an_alert_is_raised_with_what_was_public_then():
    """A tariff on a country states no goods at first, so it is matched on the country and its first document is the
    user's alert. A later document lists goods, none of them theirs: nothing after it is theirs, the measure leaves
    their first page, and the alert that was raised stays."""
    border = measure(
        "ieepa-ca", "ieepa", "Imposing Duties To Address the Situation at Our Northern Border",
        [d("2026-08-01T12:00:00+00:00", "Imposing Duties To Address the Situation at Our Northern Border", "passed",
           ["CA"]),
         d("2026-09-01T12:00:00+00:00", "Amendment: Products of Canada Subject to the Duties", "passed", ["CA"],
           ["2709"]),
         d("2026-09-20T12:00:00+00:00", "CSMS # 9 - Duties on Energy Products of Canada", "in_force", ["CA"],
           source="csms")],
        countries=["CA"], passed_at="2026-08-01T12:00:00+00:00", effective_at="2026-08-04T04:01:00+00:00")
    out = alerts(border)
    assert said(out) == [("2026-08-04", ["step"], "in_force"), ("2026-08-01", ["first_document", "start_date"], None)]
    assert [(a["match"]["goods"], a["row"]) for a in out["items"]] == [("unstated", None), ("unstated", None)]
    assert out["quiet"] == 0
    # a user it never concerned gets nothing, and neither does a lane that misses the US
    assert alerts(border, p=Profile("US", [Lane(CHEESE, "NZ", "US", "buy")]))["total"] == 0
    assert alerts(border, p=Profile("CA", [Lane(CHEESE, "CA", "MX", "sell")]))["total"] == 0


def test_only_the_weeks_asked_for_are_listed_the_newest_first():
    assert said(alerts(SYRUP_BAN, weeks=1)) == [("2026-09-29", ["step"], "in_force")]
    out = alerts(SYRUP_BAN, cheese_duty(d("2026-09-28T17:00:00+00:00", "CSMS # 3 - Duties on Goods of Canada",
                                          "in_force", ["CA"], source="csms")), limit=2)
    assert out["total"] == 3 and [a["at"][:10] for a in out["items"]] == ["2026-09-29", "2026-09-28"]
    assert out["from"] == "2026-07-09T00:00:00+00:00" and out["as_of"] == NOW and out["weeks"] == 12


# --- one alert, several measures ------------------------------------------------------------------------------------

def test_cases_on_one_product_raise_one_alert():
    at = "2026-08-03T12:45:00+00:00"
    start = d("2026-03-17T12:00:00+00:00", "Van-Type Trailers From Canada and Mexico: Initiation of Investigations",
              "proposal", ["CA", "MX"], ["8708"])
    ad_mx = trailers("adcvd-a-201-1", "AD", "MX", start, d(
        at, "Van-Type Trailers From Mexico: Preliminary Affirmative Determination of Sales at Less Than Fair Value",
        "proposal", ["MX"], ["8708"]))
    ad_ca = trailers("adcvd-a-122-1", "AD", "CA", start, d(
        at, "Van-Type Trailers From Canada: Preliminary Affirmative Determination of Sales at Less Than Fair Value",
        "proposal", ["CA"], ["8708"]))
    cvd_mx = trailers("adcvd-c-201-2", "CVD", "MX", start)                 # nothing new for this one that day
    out = alerts(ad_mx, ad_ca, cvd_mx, p=BUYS_PARTS)
    assert out["total"] == 1
    a = out["items"][0]
    assert (a["kinds"], a["step"], a["title"]) == (["step"], "preliminary", "Van-Type Trailers (antidumping duty)")
    assert [(x["measure_id"], x["kind"], x["countries"], x["step"]) for x in a["measures"]] == [
        ("adcvd-a-201-1", "AD", ["MX"], "preliminary"), ("adcvd-a-122-1", "AD", ["CA"], "preliminary")]
    assert len(a["documents"]) == 2 and a["countries"] == ["CA", "MX"]
    assert sorted(x["lane"]["origin"] for x in [a["match"], *a["also"]]) == ["CA", "MX"]
    # the three cases are one row of the first page, and each case of the alert points to it
    assert {x["row"] for x in a["measures"]} == {a["row"]} and a["row"] in ("adcvd-a-201-1", "adcvd-a-122-1")


def test_measures_that_share_a_document_raise_one_alert():
    msg = d("2026-09-28T17:00:00+00:00", "CSMS # 3 - Additional Duties on Certain Goods of Canada", "in_force", ["CA"],
            shared=True, source="csms")
    other = measure("s338-cheese-new", "s338", "Later Duties on Canadian Cheese",
                    [d("2026-05-01T12:00:00+00:00", "Later Duties on Canadian Cheese", "passed", ["CA"], ["0406"]),
                     msg],
                    countries=["CA"], passed_at="2026-05-01T12:00:00+00:00", effective_at="2026-05-05T04:01:00+00:00")
    alone = measure("s338-cheese-3", "s338", "More Duties on Canadian Cheese",
                    [d("2026-05-01T12:00:00+00:00", "More Duties on Canadian Cheese", "passed", ["CA"], ["0406"]),
                     d("2026-09-28T17:00:00+00:00", "CSMS # 4 - Cheese of Canada", "in_force", ["CA"], source="csms")],
                    countries=["CA"], passed_at="2026-05-01T12:00:00+00:00", effective_at="2026-05-05T04:01:00+00:00")
    out = alerts(cheese_duty(msg), other, alone)
    assert out["total"] == 2
    both = next(a for a in out["items"] if len(a["measures"]) == 2)
    assert both["title"] is None and both["kinds"] == ["cbp"] and len(both["documents"]) == 1
    assert [x["title"] for x in both["measures"]] == [
        "Earlier Duties on Canadian Cheese", "Later Duties on Canadian Cheese"]
    single = next(a for a in out["items"] if len(a["measures"]) == 1)
    assert single["title"] == "More Duties on Canadian Cheese"
    assert single["documents"][0]["title"].startswith("CSMS # 4")


# --- the news after it ----------------------------------------------------------------------------------------------

def test_reports_linked_to_the_measure_go_under_the_latest_alert_before_them():
    early = dairy_report(1, at=datetime(2026, 8, 1, 9, 0, tzinfo=UTC))
    late = dairy_report(2, title="Canadian cheese makers brace as US Section 338 dairy tariffs bite")
    before = dairy_report(3, at=datetime(2026, 7, 19, 9, 0, tzinfo=UTC),
                          title="US readies Section 338 tariffs on Canadian dairy")
    out = alerts(DAIRY, st=feed(before, early, late))
    # the feed's newest report is the page's time; the suspension changed nothing the record reads, so it is quiet
    assert out["as_of"] == "2026-09-26T12:00:00+00:00" and out["quiet"] == 1
    assert said(out) == [("2026-08-22", ["step"], "in_force"), ("2026-07-20", ["first_document", "start_date"], None)]
    force, first = out["items"]
    assert [r["id"] for r in force["news"]["latest"]] == ["r2"] and force["news"]["reports"] == 1
    assert [r["id"] for r in first["news"]["latest"]] == ["r1"] and first["news"]["sources_n"] == 1
    assert force["news"]["storylines"] and first["news"]["latest"][0]["url"] == "https://site1.com/1"
    # a report from before the first alert explains none of them
    assert "r3" not in {r["id"] for a in out["items"] for r in a["news"]["latest"]}
    # a report of the same storyline that does not link to the measure itself is not news about it
    aside = report(4, "Canada answers US Section 338 tariffs with its own duties", implementers=["CA"], affected=["US"],
                   products="dairy, cheese", hs_codes=["0406"])
    with_aside = alerts(DAIRY, st=feed(before, early, late, aside))
    assert "r4" not in {r["id"] for a in with_aside["items"] for r in a["news"]["latest"]}
    assert [a["news"]["reports"] for a in with_aside["items"]] == [1, 1]
    # with no news at all the alerts are the same: the record raises them
    assert said(alerts(DAIRY, as_of="2026-09-26T12:00:00+00:00")) == said(out)


# --- the endpoint ---------------------------------------------------------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    folder = tmp_path / "official"
    monkeypatch.setattr(config, "OFFICIAL_DIR", str(folder))
    monkeypatch.setattr(config, "OFFICIAL_CHECK_S", 0.0)
    routes.record.reset()

    def write(*ms):
        folder.mkdir(parents=True, exist_ok=True)
        data = {"built_at": NOW, "as_of": NOW, "measures": list(ms)}
        (folder / "measures.json").write_text(json.dumps(data))
        (folder / "manifest.json").write_text(json.dumps({"built_at": data["built_at"]}))
    yield TestClient(create_app()), write
    routes.record.reset()


def test_post_official_alerts_returns_the_users_alerts(client, monkeypatch):
    c, write = client
    write(SYRUP_BAN, DAIRY)
    monkeypatch.setattr(routes, "story_store", lambda: feed())
    r = c.post("/v2/official/alerts", json={"matching": READ})
    assert r.status_code == 200
    out = r.json()
    assert out["source"] == "official" and out["weeks"] == 12
    assert [(a["measures"][0]["measure_id"], a["kinds"]) for a in out["items"]] == [
        ("s338-cheese", ["step"]), ("s338-cheese", ["first_document", "start_date"]), ("s338-dairy", ["step"]),
        ("s338-dairy", ["first_document", "start_date"])]
    assert len(c.post("/v2/official/alerts", json={"matching": READ, "weeks": 2}).json()["items"]) == 1
    flat = {"role": "importer", "home": "US", "origins": ["CA"], "products": [{"label": "cheese", "hs": ["0406"]}]}
    assert c.post("/v2/official/alerts", json={"profile": flat}).json()["total"] == 4
    assert c.post("/v2/official/alerts", json={}).status_code == 422          # the alerts are for a profile's goods
    assert c.post("/v2/official/alerts", json={"matching": READ, "weeks": 0}).status_code == 422
    assert c.get("/v2/official/s338-dairy").json()["measure_id"] == "s338-dairy"       # a measure's page, as before


def test_post_official_alerts_says_none_where_no_record_is_served(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr(routes, "story_store", lambda: feed(dairy_report(1)))
    out = c.post("/v2/official/alerts", json={"matching": READ}).json()
    assert (out["source"], out["total"], out["items"], out["quiet"]) == ("none", 0, [], 0)

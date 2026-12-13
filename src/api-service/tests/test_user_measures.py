"""Your measures (v2/user_measures.py, step 2 of docs/official-verification/PLAN_V2.md): which official measures
concern a user's lanes and how, the two groups and their order, the news under a measure, the reported-only news and
its order, the time the page reads the record at, and POST /v2/official."""

import json
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from test_grouping_bge import mem
from test_links import CARS, DAIRY, GRAHAM, PIPES, POLY, T0, dairy_report, doc, measure, record, report

from trade_risk_api import config
from trade_risk_api.api import create_app
from trade_risk_api.v2 import forecast, matching, membership, news_model, official, routes, stories, user_measures
from trade_risk_api.v2.matching import Good, Lane, Profile

CHEESE = Good("cheese", ("0406",), "resale")
SYRUP = Good("maple syrup", ("1702",))
BUYS_CHEESE = Profile("US", [Lane(CHEESE, "CA", "US", "buy")])
BUYS_BOTH = Profile("US", [Lane(CHEESE, "CA", "US", "buy"), Lane(SYRUP, "CA", "US", "buy")])
T1 = datetime(2026, 11, 1, tzinfo=UTC)          # the polysilicon duties are decided (15 Oct), not yet in force

# measures the record reads no HS heading for
ROBOTS = measure("s232-robots", "s232", "Adjusting Imports of Robotics and Industrial Machinery",
                 [doc("2026-06-01T12:00:00+00:00", "Section 232 Investigation of Imports of Robotics and Industrial "
                      "Machinery", "proposal")], all_partners=True, product="Robotics and Industrial Machinery")
BORDER = measure("ieepa-ca", "ieepa", "Imposing Duties To Address the Flow of Illicit Drugs Across Our Northern Border",
                 [doc("2026-02-01T12:00:00+00:00", "Imposing Duties To Address the Flow of Illicit Drugs Across Our "
                      "Northern Border", "passed", ["CA"])], countries=["CA"], passed_at="2026-02-01T12:00:00+00:00",
                 effective_at="2026-02-04T05:01:00+00:00")
CHIPS = measure("ec-ae", "export_control", "Export Controls on Advanced Computing Items to the United Arab Emirates",
                [doc("2026-05-01T12:00:00+00:00", "Export Controls on Advanced Computing Items", "passed", ["AE"])],
                countries=["AE"], passed_at="2026-05-01T12:00:00+00:00", effective_at="2026-05-01T12:00:00+00:00")
SHARED = measure("s232-steel", "s232", "Adjusting Imports of Steel Into the United States",
                 [doc("2025-02-10T12:00:00+00:00", "Adjusting Imports of Steel Into the United States", "passed"),
                  doc("2026-06-01T12:00:00+00:00", "Adoption of Steel and Aluminum Derivative Products", "passed",
                      hs4=["8708"], shared=True)],
                 all_partners=True, product="Steel", passed_at="2025-02-10T12:00:00+00:00",
                 effective_at="2025-03-12T04:01:00+00:00")
ENDED = measure("s122-x", "s122", "Imposing a Temporary Import Surcharge",
                [doc("2026-02-21T12:00:00+00:00", "Imposing a Temporary Import Surcharge", "passed")],
                all_partners=True, passed_at="2026-02-21T12:00:00+00:00", effective_at="2026-02-24T05:01:00+00:00",
                ended_at="2026-07-21T04:00:00+00:00")


def lane(m: dict, ln: Lane, at: datetime = T0):
    return user_measures.lane_match(ln, official.view(m, at))


# --- which measures -------------------------------------------------------------------------------------------------

def test_a_measure_meets_a_lane_on_the_country_and_an_hs_heading_on_its_list():
    got = lane(DAIRY, Lane(CHEESE, "CA", "US", "buy"))
    assert (got.goods, got.headings) == ("hs4", ["0406"])
    assert got.public()["lane"] == {"good": "cheese", "use": "resale", "origin": "CA", "dest": "US", "side": "buy"}
    assert lane(DAIRY, Lane(CHEESE, "NZ", "US", "buy")) is None                # another origin
    assert lane(DAIRY, Lane(Good("eggs", ("0407",)), "CA", "US", "buy")) is None    # the chapter is not the heading
    # a heading that is not on the list is not matched on the title's words ("... With Respect to Dairy")
    assert lane(DAIRY, Lane(Good("butter", ("0405",)), "CA", "US", "buy")) is None
    assert lane(DAIRY, Lane(CHEESE, "CA", "MX", "buy")) is None                # a US measure: a lane that misses the US


def test_a_measure_on_every_partner_meets_any_origin_and_goods_are_read_as_they_stood():
    silicon = Lane(Good("polysilicon", ("2804",)), "DE", "US", "buy")
    # before the decision its documents list no heading: its product's words are what names the goods
    assert lane(POLY, silicon, T0).goods == "words"
    assert lane(POLY, silicon, T1).goods == "hs4"
    assert lane(POLY, Lane(Good("solar glass", ("7007",)), "DE", "US", "buy"), T1) is None


def test_a_heading_only_a_shared_document_lists_is_said_to_be_shared():
    got = lane(SHARED, Lane(Good("auto parts", ("8708", "8409")), "MX", "US", "buy"))
    assert (got.goods, got.headings) == ("hs4_shared", ["8708"])


def test_a_measure_with_no_goods_the_record_can_read_is_matched_on_country_and_legal_basis():
    parts = Good("auto parts", ("8708",))
    # a tariff on a country names no goods: it is matched on the country, and says its goods are not stated
    assert lane(BORDER, Lane(parts, "CA", "US", "buy")).goods == "unstated"
    assert lane(BORDER, Lane(parts, "MX", "US", "buy")) is None
    assert lane(GRAHAM, Lane(parts, "RU", "US", "buy"), T1 + (T1 - T0)).goods == "unstated"
    # a measure that names its goods in words, none of them the user's, is not theirs: its goods are stated
    assert lane(ROBOTS, Lane(parts, "CA", "US", "buy")) is None
    # ... also when only its title names them ("... With Respect to Dairy") and the record gives it no heading: it
    # is not "goods not stated", and its title's words match nobody, not even a dairy importer
    bare = measure("s338-dairy-2", "s338", DAIRY["title"], [doc("2026-07-20T21:00:00+00:00", DAIRY["title"], "passed",
                                                                ["CA"])], countries=["CA"])
    assert lane(bare, Lane(parts, "CA", "US", "buy")) is None and lane(bare, Lane(CHEESE, "CA", "US", "buy")) is None
    assert lane(ROBOTS, Lane(Good("industrial robotics", ("8479",)), "JP", "US", "buy")).goods == "words"
    # the legal basis decides the side of the border: an export control meets a lane out of the US, a duty one into it
    out = Lane(Good("servers", ("8471",)), "US", "AE", "sell")
    assert lane(CHIPS, out).goods == "unstated" and lane(CHIPS, Lane(parts, "AE", "US", "buy")) is None
    assert lane(BORDER, Lane(parts, "US", "CA", "sell")) is None and lane(CHIPS, Lane(parts, "US", "SA", "sell")) is None


def test_words_are_matched_against_the_product_of_a_232_a_safeguard_or_an_adcvd_case_and_nothing_else():
    """Decided 2026-12-05: the Section 338 actions on Canadian motor vehicles matched "auto parts" through their
    title, and their duty list has no heading of auto parts."""
    parts = Lane(Good("auto parts", ("8708", "8409")), "CA", "US", "buy")
    title = ("Imposing Additional Duties To Offset Canadian Discrimination Against the Commerce of the United States "
             "With Respect to Motor Vehicles")
    step = [doc("2026-07-20T21:00:00+00:00", title, "passed", ["CA"])]
    s338 = measure("s338-cars-2", "s338", title, step, countries=["CA"], passed_at="2026-07-20T21:00:00+00:00")
    assert lane(s338, parts) is None
    # not on another legal basis's product either: such a measure is matched on its headings or not at all
    assert lane(measure("s338-p", "s338", title, step, countries=["CA"], product="Motor Vehicles and Parts"), parts) is None
    assert lane(measure("ieepa-p", "ieepa", "Duties on Automobiles", step, countries=["CA"], product="Automobiles"), parts) is None
    # the three bases that are about named goods: the product's words, with or without a heading of the user's
    autos = "Adjusting Imports of Automobiles and Automobile Parts Into the United States"
    for basis in ("s232", "s201", "adcvd"):
        m = measure(f"{basis}-autos", basis, autos, step, countries=["CA"], product="Automobiles and Automobile Parts")
        assert lane(m, parts).goods == "words", basis
    # ... and never the title: with no product in the record, the title's words match nothing
    assert lane(measure("s232-bare", "s232", autos, step, countries=["CA"]), parts) is None
    # every word of the user's good must be in the product
    trucks = measure("s232-trucks", "s232", "Adjusting Imports of Medium- and Heavy-Duty Vehicle Parts", step,
                     all_partners=True, product="Trucks")
    assert lane(trucks, parts) is None


def test_goods_sold_at_home_meet_a_duty_on_imports_from_any_country_but_only_on_their_goods():
    home = Lane(CHEESE, None, "US", "compete")
    assert lane(DAIRY, home).goods == "hs4"
    assert lane(BORDER, home) is None            # no country of theirs to match on: nothing but goods can say it


def test_a_user_gets_one_match_per_lane_the_closest_goods_first():
    p = Profile("US", [Lane(Good("auto parts", ("8708",)), "CA", "US", "buy"), Lane(CHEESE, "CA", "US", "buy"),
                       Lane(CHEESE, "MX", "US", "buy")])
    ms = user_measures.matches(p, official.view(DAIRY, T0))
    assert [(m.goods, m.lane.good.label, m.lane.origin) for m in ms] == [("hs4", "cheese", "CA")]
    both = user_measures.matches(p, official.view(BORDER, T0))
    assert [(m.goods, m.lane.good.label) for m in both] == [("unstated", "auto parts"), ("unstated", "cheese")]


# --- the page -------------------------------------------------------------------------------------------------------

def feed(*rows: dict, source: str | None = None) -> stories.Stories:
    return stories.Stories(meta={"source": source} if source else {}, rows=list(rows))


def test_the_measures_come_in_two_groups_whether_or_not_any_news_is_about_them():
    soon = measure("s338-syrup", "s338", "Excluding Certain Canadian Maple Syrup From Importation",
                   [doc("2026-09-08T21:00:00+00:00", "Excluding Certain Canadian Maple Syrup", "passed", ["CA"],
                        ["1702"])],
                   countries=["CA"], passed_at="2026-09-08T21:00:00+00:00", effective_at="2026-09-29T04:01:00+00:00")
    probe = measure("adcvd-cheese", "adcvd", "Cheese From Canada (antidumping duty)",
                    [doc("2026-09-20T12:00:00+00:00", "Cheese From Canada: Initiation of Less-Than-Fair-Value "
                         "Investigation", "proposal", ["CA"], ["0406"])], countries=["CA"], kind="AD")
    old = measure("s338-cheese-0", "s338", "Earlier Duties on Canadian Cheese",
                  [doc("2026-03-01T12:00:00+00:00", "Earlier Duties on Canadian Cheese", "passed", ["CA"], ["0406"])],
                  countries=["CA"], passed_at="2026-03-01T12:00:00+00:00", effective_at="2026-03-05T05:01:00+00:00")
    data = record(DAIRY, CARS, soon, probe, old, ENDED, PIPES)
    st = feed(dairy_report(1), dairy_report(2, title="Canadian cheese makers brace as US Section 338 dairy tariffs bite"))
    out = user_measures.for_user(st, data, BUYS_BOTH)
    assert (out["source"], out["as_of"]) == ("official", T0.isoformat())
    # in process: the one with an official date ahead first, then the one with none
    assert [m["measure_id"] for m in out["in_process"]["items"]] == ["s338-syrup", "adcvd-cheese"]
    first = out["in_process"]["items"][0]
    assert (first["stage"], first["next_date"], first["next_date_kind"]) == (
        "passed", "2026-09-29T04:01:00+00:00", "scheduled_effective")
    assert first["storylines"] == [] and first["reports"] == 0             # no news about it: listed all the same
    assert first["match"]["goods"] == "hs4" and first["match"]["headings"] == ["1702"]
    assert first["match"]["lane"]["good"] == "maple syrup"
    # in force: the most recently changed first; the measure on cars, on Chinese pipes and the ended one are not theirs
    assert [m["measure_id"] for m in out["in_force"]["items"]] == ["s338-dairy", "s338-cheese-0"]
    assert (out["in_force"]["total"], out["in_force"]["measures"]) == (2, 2)
    assert all(m["cases"] is None for g in ("in_process", "in_force") for m in out[g]["items"])     # no row of cases
    dairy = out["in_force"]["items"][0]
    assert dairy["changed_at"] == "2026-08-19T02:00:00+00:00" and dairy["documents"][0]["url"].startswith("https://")
    # the news linked to it, with its newest reports first
    [line] = dairy["storylines"]
    assert (line["reports"], dairy["reports"], dairy["n_storylines"]) == (2, 2, 1)
    assert line["storyline"].startswith("sl-") and line["latest"][0]["url"].startswith("https://site")
    assert out["unconfirmed"] == {"total": 0, "items": []}


def test_by_event_a_row_under_a_measure_is_a_card_told_by_the_reports_that_link(tmp_path, monkeypatch):
    """The news page's cards are events (v2/storylines.py). A row under a measure is such a card with a report that
    links to the measure, and it counts and lists those reports alone: the event's other reports are about what the
    event is about, which need not be the measure."""
    monkeypatch.setattr(stories, "UNIT", "event")
    deal = dict(implementers=["CA"], affected=["IN"], instrument="trade_agreement", stage="passed")
    rows = [dairy_report(1),
            report(2, "Canada and India agree to cut tariffs on most goods", **deal),
            report(3, "Canada, India trade deal: what it means for exporters", **deal),
            dairy_report(4, title="Canadian cheese makers brace as US Section 338 dairy tariffs bite"),
            dairy_report(5, title="US Section 338 tariffs on Canadian dairy: what importers pay")]
    st = feed(*rows)
    # the event pipeline put the first dairy report in the event of the Canada-India deal
    membership.STORE.pin(mem(tmp_path, {"r1": ["ev-deal"], "r2": ["ev-deal"], "r3": ["ev-deal"],
                                        "r4": ["ev-dairy"], "r5": ["ev-dairy"]}, st.rows))
    assert user_measures.unit(st) == "event"
    out = user_measures.for_user(st, record(DAIRY, CARS), BUYS_CHEESE)
    [dairy] = out["in_force"]["items"]
    # the event with the most reports that link comes first, not the largest event
    assert [(x["storyline"], x["reports"], x["group_reports"]) for x in dairy["storylines"]] == [
        ("ev-dairy", 2, 2), ("ev-deal", 1, 3)]
    assert (dairy["reports"], dairy["n_storylines"]) == (3, 2)             # the reports that link, each once
    deal_row = dairy["storylines"][1]
    assert [r["id"] for r in deal_row["latest"]] == ["r1"] and deal_row["sources_n"] == 1
    assert "dairy" in deal_row["title"].lower()                             # told by the report that links
    # a row's id is its card's, so the page hangs the card under the measure. The deal's event has no card for this
    # reader: the one report that would recall it does not speak for its event (Storylines.witnesses)
    cards = stories.for_user(st, BUYS_CHEESE, 10, 60)
    assert cards["unit"] == "event" and [c["storyline"]["id"] for c in cards["items"]] == ["ev-dairy"]


def test_while_no_event_grouping_is_served_the_rows_are_storylines_as_the_cards_are(monkeypatch):
    monkeypatch.setattr(stories, "UNIT", "event")
    st = feed(dairy_report(1), dairy_report(2, title="Canadian cheese makers brace as US Section 338 dairy tariffs bite"))
    assert st.lines.grouping["method"] == "none" and user_measures.unit(st) == "storyline"
    [dairy] = user_measures.for_user(st, record(DAIRY), BUYS_CHEESE)["in_force"]["items"]
    cards = stories.for_user(st, BUYS_CHEESE, 10, 60)
    assert cards["unit"] == "storyline"
    assert {x["storyline"] for x in dairy["storylines"]} <= {c["storyline"]["id"] for c in cards["items"]}
    assert all(x["storyline"].startswith("sl-") for x in dairy["storylines"]) and dairy["reports"] == 2


def test_by_event_unconfirmed_news_is_the_reported_only_cards(tmp_path, monkeypatch):
    """Each row is a card of the news page (an event, or a story no event holds), so the page can order its
    reported-only cards by this list."""
    monkeypatch.setattr(stories, "UNIT", "event")
    oil = Profile("US", [Lane(Good("motor oil", ("2710",)), "SA", "US", "buy"), Lane(CHEESE, "CA", "US", "buy")])

    def diesel(i, title, **kw):
        return report(i, title, **({"instrument": "export_barrier", "affected": ["ALL"], "products": "diesel",
                                    "hs_codes": ["2710"], "stage": "rumor"} | kw))
    bill = [diesel(i, "Commerce proposes a rule on lubricant exports", stage="proposal", products="lubricants",
                   measure_name="lubricant export rule") for i in (3, 4)]
    st = feed(diesel(1, "Energy secretary may limit diesel exports"), *bill, dairy_report(7))
    membership.STORE.pin(mem(tmp_path, {"r3": ["ev-bill"], "r4": ["ev-bill"], "r7": ["ev-dairy"]}, st.rows))
    got = user_measures.unconfirmed(st, record(DAIRY), oil, T0, 60, None)
    assert got[0]["storyline"] == "ev-bill" and got[0]["reports"] == 2 and got[0]["signals"]["formal_proposal"]
    assert len(got) == 2 and "ev-dairy" not in {u["storyline"] for u in got}     # linked to a measure: not unconfirmed
    cards = stories.for_user(st, oil, 10, 60)
    ids = {c["storyline"]["id"] for c in [*cards["items"], *cards["others"]]}
    assert {u["storyline"] for u in got} <= ids


def test_a_measure_in_process_says_what_happens_next_as_a_count_of_past_measures(monkeypatch):
    rates = forecast.BaseRates(version="t", cells={
        "q2|presidential|passed|due|56": {"k": 29, "n": 29, "measures": 12}, "q2|all|all|all|56": {"k": 10, "n": 100},
        "q2|presidential|passed|due|84": {"k": 29, "n": 29, "measures": 9}, "q2|all|all|all|84": {"k": 20, "n": 100}})
    monkeypatch.setattr(forecast.RATES, "get", lambda: rates)
    soon = measure("s338-syrup", "s338", "Excluding Certain Canadian Maple Syrup From Importation",
                   [doc("2026-09-08T21:00:00+00:00", "Excluding Certain Canadian Maple Syrup", "passed", ["CA"],
                        ["1702"])],
                   countries=["CA"], passed_at="2026-09-08T21:00:00+00:00", effective_at="2026-09-29T04:01:00+00:00")
    out = user_measures.for_user(feed(dairy_report(1)), record(DAIRY, soon), BUYS_BOTH)
    [syrup] = out["in_process"]["items"]
    eight, twelve = syrup["questions"]
    # Q2 at 8 and 12 weeks, as of the page's time, in a card's shape: the start is set within both windows
    assert [(q["question"], q["window_days"], q["by"][:10]) for q in syrup["questions"]] == [
        ("q2", 56, "2026-11-21"), ("q2", 84, "2026-12-19")]
    assert (eight["text"], eight["priced_by"], eight["baselines"]["official_date"]) == (
        "In force by 21 Nov 2026", "base_rate", 1.0)
    assert eight["step"] == "Other presidential action decided, not yet in force, its start set within the 8 weeks"
    assert eight["said"] == ("12 measures have stood at this step since 2025; in 29 of their 29 weeks there, the "
                             "measure was in force within 8 weeks.")
    assert twelve["p"] is None and not twelve["enough"] and twelve["said"] == (
        "9 measures have stood at this step since 2025: too few to give a rate (at least 10 are needed).")
    # in force: nothing left to ask
    assert [m["questions"] for m in out["in_force"]["items"]] == [[]]


def case(mid: str, kind: str, origin: str, name: str, *docs: dict, **kw) -> dict:
    words = "antidumping" if kind == "AD" else "countervailing"
    return measure(mid, "adcvd", f"Van-Type Trailers and Subassemblies Thereof from {name} ({words} duty)", list(docs),
                   countries=[origin], product="Van-Type Trailers and Subassemblies Thereof", kind=kind, **kw)


def test_antidumping_and_countervailing_cases_on_one_product_are_one_row():
    def doc(at, title, stage, countries=(), hs4=()):      # the helper's document ids are a title's first words
        return {**globals()["doc"](at, title, stage, countries, hs4), "doc_id": f"fr:{title}"}
    start = doc("2026-03-17T12:00:00+00:00", "Van-Type Trailers and Subassemblies Thereof From Canada and Mexico: "
                "Initiation of Less-Than-Fair-Value Investigations", "proposal", ["CA", "MX"], ["8708", "8716"])
    start_cvd = doc("2026-03-17T12:00:00+00:00", "Van-Type Trailers and Subassemblies Thereof From Mexico: Initiation "
                    "of Countervailing Duty Investigation", "proposal", ["MX"], ["8708"])
    vote = doc("2026-05-04T12:00:00+00:00", "Van-Type Trailers and Subassemblies Thereof From Canada and Mexico; "
               "Preliminary Determinations (USITC)", "proposal", ["CA", "MX"])
    prelim = {**doc("2026-08-17T12:00:00+00:00", "Van-Type Trailers and Subassemblies Thereof From Mexico: Preliminary "
                    "Affirmative Countervailing Duty Determination", "proposal", ["MX"]), "rates": [12.5]}
    hearing = {"at": "2026-07-30T12:00:00+00:00", "kind": "itc_hearing", "label": "USITC hearing",  # nothing since
               "label_passed": "USITC hearing was due", "known_at": "2026-05-04T12:00:00+00:00", "closed_at": None}
    final = {"at": "2026-09-24T23:59:00+00:00", "kind": "commerce_final", "label": "Commerce's final determination due",
             "label_passed": "Commerce's final determination was due", "note_due": "no notice printed yet",
             "due_until": "2026-10-02T23:59:00+00:00", "known_at": "2026-05-04T12:00:00+00:00", "closed_at": None}
    ad_mx = case("adcvd-a-201-867", "AD", "MX", "Mexico", start, vote, dates=[hearing])
    cvd_mx = case("adcvd-c-201-868", "CVD", "MX", "Mexico", start_cvd, vote, prelim, dates=[
        {"at": "2026-10-20T00:00:00+00:00", "kind": "itc_vote", "label": "USITC vote",
         "known_at": "2026-08-17T12:00:00+00:00", "closed_at": None}])
    ad_ca = case("adcvd-a-122-875", "AD", "CA", "Canada", start, vote, dates=[final])
    # the same product under an order already: in force, so a row of the other group
    order = case("adcvd-a-570-135", "AD", "CN", "China", {**doc(
        "2025-06-02T12:00:00+00:00", "Van-Type Trailers and Subassemblies Thereof From China: Antidumping Duty Order",
        "in_force", ["CN"], ["8708"])}, passed_at="2025-05-01T12:00:00+00:00", effective_at="2025-06-02T12:00:00+00:00")
    pipes = measure("adcvd-pipes-mx", "adcvd", "Steel Pipes From Mexico (antidumping duty)",
                    [doc("2026-09-01T12:00:00+00:00", "Steel Pipes From Mexico: Initiation", "proposal", ["MX"], ["8708"])],
                    countries=["MX"], product="Steel Pipes", kind="AD")
    p = Profile("US", [Lane(Good("auto parts", ("8708",)), o, "US", "buy") for o in ("MX", "CA", "CN")])
    trailer_news = report(1, "US opens trade cases on van trailers from Mexico and Canada", affected=["MX", "CA"],
                          products="van-type trailers", hs_codes=["8716"], instrument="trade_defence", stage="proposal",
                          measure_name="antidumping and countervailing duty investigations on van-type trailers")
    out = user_measures.for_user(feed(trailer_news), record(ad_mx, cvd_mx, ad_ca, order, pipes), p)
    # three cases, one row; another product is its own row; the page counts rows and says how many measures they hold
    assert (out["in_process"]["total"], out["in_process"]["measures"]) == (2, 4)
    row, other = out["in_process"]["items"]
    assert other["measure_id"] == "adcvd-pipes-mx" and other["cases"] is None
    # the case with a date ahead leads the row, and the row is listed by it
    assert (row["measure_id"], row["next_date"], row["next_date_kind"]) == (
        "adcvd-c-201-868", "2026-10-20T00:00:00+00:00", "itc_vote")
    assert row["title"] == "Van-Type Trailers and Subassemblies Thereof (antidumping and countervailing duty)"
    assert row["countries"] == ["CA", "MX"]
    assert [(c["measure_id"], c["kind"], c["countries"], c["stage"]) for c in row["cases"]] == [
        ("adcvd-c-201-868", "CVD", ["MX"], "proposal"), ("adcvd-a-201-867", "AD", ["MX"], "proposal"),
        ("adcvd-a-122-875", "AD", ["CA"], "proposal")]
    assert row["cases"][0]["title"].endswith("from Mexico (countervailing duty)")
    # each case says its own dates as of the page's time: one passed with no document, one due with no notice printed
    by = {c["measure_id"]: c for c in row["cases"]}
    assert (by["adcvd-a-201-867"]["passed_date"], by["adcvd-a-201-867"]["passed_date_kind"],
            by["adcvd-a-201-867"]["passed_date_label"]) == ("2026-07-30T12:00:00+00:00", "itc_hearing",
                                                           "USITC hearing was due")
    assert (by["adcvd-a-122-875"]["due_date"], by["adcvd-a-122-875"]["due_date_label"],
            by["adcvd-a-122-875"]["due_date_note"], by["adcvd-a-122-875"]["due_until"]) == (
        "2026-09-24T23:59:00+00:00", "Commerce's final determination due", "no notice printed yet",
        "2026-10-02T23:59:00+00:00")
    assert by["adcvd-c-201-868"]["passed_date"] is None and by["adcvd-c-201-868"]["due_date"] is None
    assert all(c["landed"] is None for c in row["cases"])           # none of them is decided
    # each case says what happens next on its own: Q2 at 8 and 12 weeks; the row's own questions are its lead's
    assert all([q["window_days"] for q in c["questions"]] == [56, 84] for c in row["cases"])
    assert [q["event"]["measure_id"] for q in row["questions"]] == ["adcvd-c-201-868"] * 2
    assert row["questions"][0]["step"].startswith("Antidumping or countervailing case before Commerce's final")
    # every case's lanes, documents (a shared one once, the newest first), headings, rates and news
    assert [(m["goods"], m["lane"]["origin"]) for m in [row["match"], *row["also"]]] == [("hs4", "MX"), ("hs4", "CA")]
    assert [d["date"] for d in row["documents"]] == ["2026-08-17", "2026-05-04", "2026-03-17", "2026-03-17"]
    assert (row["n_documents"], row["headings"], row["rates"]) == (4, ["8708", "8716"], [12.5])
    assert row["changed_at"] == "2026-08-17T12:00:00+00:00"
    lines = {x["storyline"] for x in row["storylines"]}
    assert len(lines) == row["n_storylines"] and row["reports"] == sum(x["reports"] for x in row["storylines"])
    # in force is another group: the order on the same product is a row there, alone
    assert [(m["measure_id"], m["cases"], m["questions"]) for m in out["in_force"]["items"]] == [
        ("adcvd-a-570-135", None, [])]
    # one kind only says so
    two = user_measures.for_user(feed(), record(ad_mx, ad_ca), p)["in_process"]["items"]
    assert [m["title"] for m in two] == ["Van-Type Trailers and Subassemblies Thereof (antidumping duty)"]
    assert len(two[0]["cases"]) == 2


def test_a_measure_carries_its_rates_and_cbps_message_when_the_record_holds_them():
    cbp = {**doc("2026-08-23T12:00:00+00:00", "CSMS: Additional Duties on Canadian Dairy", "in_force", ["CA"],
                 source="csms"), "source_label": "CBP"}
    m = json.loads(json.dumps(DAIRY))
    m["timeline"][0]["rates"] = [50.0]
    m["timeline"].append(cbp)
    [item] = user_measures.for_user(feed(dairy_report(1)), record(m), BUYS_CHEESE)["in_force"]["items"]
    assert item["rates"] == [50.0] and item["cbp"]["title"] == "CSMS: Additional Duties on Canadian Dairy"
    assert (item["headings"], item["n_headings"], item["n_headings_shared"]) == (["0401", "0406"], 2, 0)
    assert item["also"] == []


def test_unconfirmed_news_is_the_users_reported_only_storylines_a_rate_or_a_formal_proposal_first(tmp_path):
    """Stand-in weights: what is tested is that the list is ordered by the model and the two signals, not the fit."""
    model = news_model.Model(version="t", questions={"q1": {"intercept": -3.0, "coef": {
        "rate_stated": 1.0, "news_proposal": 0.7, "news_in_force": -0.5, "window_90": 0.3}}})
    oil = Profile("US", [Lane(Good("motor oil", ("2710",)), "SA", "US", "buy"), Lane(CHEESE, "CA", "US", "buy")])

    def diesel(i, title, **kw):
        return report(i, title, **({"instrument": "export_barrier", "affected": ["ALL"], "products": "diesel",
                                    "hs_codes": ["2710"], "stage": "rumor"} | kw))
    talk = diesel(1, "Energy secretary may limit diesel exports")
    claim = diesel(2, "Refiners say fuel oil export curbs already apply", stage="in_force", products="fuel oil")
    bill = [diesel(i, "Commerce proposes a rule on lubricant exports", stage="proposal", products="lubricants",
                   measure_name="lubricant export rule") for i in (3, 4)]
    rate = diesel(5, "White House floats 15% levy on gasoline exports", announced_rate=15.0, products="gasoline",
                  measure_name="gasoline export levy")
    abroad = diesel(6, "Russia bans petrol exports", implementers=["RU"], products="petrol")     # not a US measure
    st = feed(talk, claim, *bill, rate, abroad, dairy_report(7))
    # storylines are grouped by event membership (v2/membership.py): the two reports of the bill are one event
    membership.STORE.pin(mem(tmp_path, {"r3": ["ev-bill"], "r4": ["ev-bill"]}, st.rows))
    data = record(DAIRY)
    got = user_measures.unconfirmed(st, data, oil, T0, 60, model)
    titles = [u["latest"][0]["title"] for u in got]
    assert set(titles[:2]) == {"White House floats 15% levy on gasoline exports", "Commerce proposes a rule on lubricant exports"}
    assert titles[0].startswith("White House")                              # of the two, the higher score
    assert titles[2:] == ["Energy secretary may limit diesel exports", "Refiners say fuel oil export curbs already apply"]
    assert got[0]["signals"] == {"rate_stated": True, "formal_proposal": False}
    assert got[1]["signals"] == {"rate_stated": False, "formal_proposal": True}
    assert all("score" not in u and "p" not in u for u in got)              # the score orders, and is not returned
    assert got[0]["match"]["lane"]["good"] == "motor oil" and got[0]["storyline"].startswith("sl-")
    # the dairy story is linked to a measure and the Russian one is another government's: neither is "unconfirmed"
    assert not any("dairy" in t.lower() or "Russia" in t for t in titles)
    # without a model file the two signals and the newest report still order it
    plain = user_measures.unconfirmed(st, data, oil, T0, 60, None)
    assert {u["latest"][0]["title"] for u in plain[:2]} == set(titles[:2]) and len(plain) == 4
    out = user_measures.for_user(st, data, oil)
    assert out["unconfirmed"]["total"] == 4 and [m["measure_id"] for m in out["in_force"]["items"]] == ["s338-dairy"]


def test_the_seed_ships_the_fitted_model_and_only_q1_orders_the_list(monkeypatch):
    m = news_model.Model.load(config.NEWS_MODEL_PATH)
    assert m is not None and m.questions["q1"]["fitted"] and m.meta["test_period"] == ["2026-08-03", "2026-09-06"]
    us = [report(1, "x", stage="proposal", announced_rate=25.0), report(2, "y", stage="proposal")]
    flags, score = user_measures.signals(us, T0, m)
    assert flags == {"rate_stated": True, "formal_proposal": True} and 0 < score < 1
    assert score > user_measures.signals([report(3, "z", stage="in_force"), report(4, "w", stage="in_force")], T0, m)[1]


def test_the_page_reads_the_record_at_the_feeds_time_and_at_its_own_when_a_live_feed_is_behind():
    data = record(POLY, as_of="2026-12-05T00:00:00+00:00")
    built = datetime(2026, 12, 5, tzinfo=UTC)
    row = report(1, "x")
    assert user_measures.clock(feed(row), data) == T0                        # a saved sample keeps its own date
    assert user_measures.clock(feed(row, source="live"), data) == built      # a live feed behind the record
    late = report(2, "y", at=datetime(2026, 12, 5, 0, 30, tzinfo=UTC))
    assert user_measures.clock(feed(late, source="live"), data) == datetime(2026, 12, 5, 0, 30, tzinfo=UTC)
    assert user_measures.clock(feed(), data) == built and user_measures.clock(feed(), None) is None
    buys = Profile("US", [Lane(Good("polysilicon", ("2804",)), "DE", "US", "buy")])
    # so the same measure is in process on the saved sample, and where the record has moved on it is in force
    assert [m["stage"] for m in user_measures.for_user(feed(row), data, buys)["in_process"]["items"]] == ["proposal"]
    live = user_measures.for_user(feed(row, source="live"), data, buys)
    assert live["in_process"]["total"] == 0 and [m["stage"] for m in live["in_force"]["items"]] == ["in_force"]


def test_without_a_record_nothing_is_listed_and_nothing_is_called_unconfirmed():
    out = user_measures.for_user(feed(report(1, "US weighs tariffs on cheese", affected=["CA"], hs_codes=["0406"])),
                                 None, BUYS_CHEESE)
    assert out["source"] == "none" and out["in_process"]["items"] == [] and out["unconfirmed"]["items"] == []


# --- the endpoint ---------------------------------------------------------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    folder = tmp_path / "official"
    monkeypatch.setattr(config, "OFFICIAL_DIR", str(folder))
    monkeypatch.setattr(config, "OFFICIAL_CHECK_S", 0.0)
    routes.record.reset()

    def write(*ms):
        folder.mkdir(parents=True, exist_ok=True)
        data = {"built_at": "2026-12-02T00:00:00+00:00", "as_of": "2026-12-02T00:00:00+00:00", "measures": list(ms)}
        (folder / "measures.json").write_text(json.dumps(data))
        (folder / "manifest.json").write_text(json.dumps({"built_at": data["built_at"]}))
    yield TestClient(create_app()), write
    routes.record.reset()


READ = {"home": "US", "role": "importer", "raw_text": "We import cheese from Canada and olive oil from Spain.",
        "buys": [{"label": "cheese", "hs": ["0406"], "from": ["CA"], "use": "resale"},
                 {"label": "olive oil", "hs": ["1509"], "from": ["ES"], "use": "resale"}], "sells": []}


def test_post_official_returns_the_users_measures(client, monkeypatch):
    c, write = client
    write(DAIRY, CARS, PIPES)
    st = feed(dairy_report(1), report(2, "US may raise tariffs on Spanish olive oil", affected=["ES"],
                                      products="olive oil", hs_codes=["1509"], stage="rumor"))
    monkeypatch.setattr(routes, "story_store", lambda: st)
    r = c.post("/v2/official", json={"matching": READ})
    assert r.status_code == 200
    out = r.json()
    assert out["source"] == "official" and out["news"]["source"] == "seed"
    assert [m["measure_id"] for m in out["in_force"]["items"]] == ["s338-dairy"] and out["in_process"]["total"] == 0
    assert out["in_force"]["items"][0]["storylines"][0]["reports"] == 1
    assert [u["latest"][0]["title"] for u in out["unconfirmed"]["items"]] == ["US may raise tariffs on Spanish olive oil"]
    # the measure app's profile works too: an importer's origins are where they buy
    flat = {"role": "importer", "home": "US", "origins": ["CA"], "products": [{"label": "cheese", "hs": ["0406"]}]}
    assert [m["measure_id"] for m in c.post("/v2/official", json={"profile": flat}).json()["in_force"]["items"]] == ["s338-dairy"]
    assert c.post("/v2/official", json={}).status_code == 422                 # the measures are matched to a profile
    assert c.get("/v2/official").json()["total"] == 3                         # the whole record, as before


def test_post_official_says_none_where_no_record_is_served(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr(routes, "story_store", lambda: feed(dairy_report(1)))
    out = c.post("/v2/official", json={"matching": READ}).json()
    assert out["source"] == "none" and out["in_force"] == {"total": 0, "measures": 0, "items": []}


def test_the_users_goods_are_matched_as_hits_are_everywhere_else():
    """A sanity check on the lanes a read profile becomes: the measures are matched on the same lanes the news is."""
    p = matching.Profile.from_read(READ)
    assert [(ln.good.label, ln.origin, ln.dest, ln.side) for ln in p.lanes] == [
        ("cheese", "CA", "US", "buy"), ("olive oil", "ES", "US", "buy")]

"""What a model read from the official documents (official.read_shown, step 5 of
docs/official-verification/PLAN_READING.md): the registry's `read` block shaped for the pages (the values the rules
did not read, the dates a reader plans by), as it stood at the time asked, on every endpoint that sends a measure's
rates, countries or dates; and read by nothing else (matching, the measures page, alerts, next dates, the linker,
forecasts and their settlement)."""

import json
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from test_agent_loop import turn
from test_forecast import frozen, poly
from test_links import DAIRY, POLY, dairy_report, doc, measure, record, report
from test_user_measures import BUYS_CHEESE, feed
from test_verify import DATA as VERIFY_DATA
from test_verify import OK, WHEY, WHEY_NEWS, play

from trade_risk_api import config
from trade_risk_api.api import create_app
from trade_risk_api.v2 import forecast, official, record_alerts, routes, settle, stories, user_measures, verify
from trade_risk_api.v2.matching import Good, Lane, Profile

NOW = "2026-12-10T00:00:00+00:00"
LATE = "2027-06-01T00:00:00+00:00"


def d(at: str, title: str, stage: str, doc_id: str, countries=("CN",), hs4=("7308",), **kw) -> dict:
    return {**doc(at, title, stage, countries, hs4), "doc_id": doc_id, **kw}


def item(document: dict, **kw) -> dict:
    """A value as the registry writes it (measure-registry, readings.block)."""
    return {**kw, "doc_id": document["doc_id"], "date_of_document": document["at"][:10], "read_by": "model"}


def rate(document: dict, value: float, to: str) -> dict:
    return item(document, rate=value, status="sets", applies_to=to, applies_to_kind="company",
                quote=f"{to} .......... {value}")


def day(document: dict, kind: str, when: str, what: str, time: str = "") -> dict:
    return item(document, kind=kind, date=when, time=time, what=what, quote=f"{what}: {when}")


def reading(rates=(), countries=(), dates=(), held=(), elsewhere=(), review=()) -> dict:
    """A measure's `read` block as `registry official-build` writes it."""
    def field(added, held=(), elsewhere=()):
        return {"added": list(added), "agrees": [], "held": list(held), "elsewhere": list(elsewhere)}
    return {"read_by": "model", "model": "gemini-3.8-flash", "prompt": "reading-v4", "fingerprint": "a9c6e05c9afe2b46",
            "documents": 4, "documents_read": 4, "rates": field(rates, held, elsewhere), "countries": field(countries),
            "dates": field(dates), "review": list(review)}


INIT = d("2025-02-04T12:45:00+00:00", "Temporary Steel Fencing From China: Initiation of Less-Than-Fair-Value "
         "Investigation", "proposal", "fr:2025-02442")
PRELIM = d("2025-08-19T12:45:00+00:00", "Temporary Steel Fencing From China: Preliminary Affirmative Determination of "
           "Sales at Less Than Fair Value", "proposal", "fr:2025-15781")
FINAL = d("2026-03-13T12:45:00+00:00", "Temporary Steel Fencing From China: Final Affirmative Determination of Sales "
          "at Less Than Fair Value", "passed", "fr:2026-05004")
CVD_FINAL = d("2026-03-20T12:45:00+00:00", "Temporary Steel Fencing From China: Final Affirmative Countervailing Duty "
              "Determination", "passed", "fr:2026-05010")
SCHEDULE = d("2026-10-01T12:45:00+00:00", "Temporary Steel Fencing From China; Scheduling of the Final Phase of "
             "Antidumping and Countervailing Duty Investigations", "proposal", "fr:2026-20000")

FENCE_AD = measure(
    "adcvd-a-570-198", "adcvd", "Temporary Steel Fencing From China (antidumping duty)", [INIT, PRELIM, FINAL, SCHEDULE],
    countries=["CN"], passed_at=FINAL["at"], product="Temporary Steel Fencing", kind="AD",
    read=reading(
        rates=[rate(FINAL, 129.7, "Fence Works Co., Ltd."), rate(FINAL, 184.27, "China-wide entity")],
        elsewhere=[rate(PRELIM, 98.9, "China-wide entity")],                   # a preliminary margin: not shown
        dates=[day(INIT, "effective", "2025-02-04", "Applicable date of initiation"),
               day(INIT, "comments_close", "2025-03-01", "case briefs"),
               day(FINAL, "effective", "2026-03-16", "applicable date of the final determination"),
               day(FINAL, "end", "2026-02-14", "provisional measures ended"),
               day(SCHEDULE, "other", "2027-01-05", "Commission vote"),
               day(SCHEDULE, "hearing", "2026-12-15", "hearing", "9:30 a.m."),
               day(SCHEDULE, "comments_close", "2026-12-10", "posthearing briefs")],
        held=[], review=[{"field": "dates", "doc_id": PRELIM["doc_id"], "rules": ["effective 2025-08-19"],
                          "model": ["effective 2025-08-20"]}]))
FENCE_CVD = measure(
    "adcvd-c-570-199", "adcvd", "Temporary Steel Fencing From China (countervailing duty)", [CVD_FINAL, SCHEDULE],
    countries=["CN"], passed_at=CVD_FINAL["at"], product="Temporary Steel Fencing", kind="CVD",
    read=reading(rates=[rate(CVD_FINAL, 12.0, "All others"), rate(CVD_FINAL, 129.7, "Fence Works Co., Ltd.")],
                 dates=[day(SCHEDULE, "hearing", "2026-12-15", "hearing", "9:30 a.m."),          # the AD case's too
                        day(CVD_FINAL, "effective", "2026-03-20", "applicable date")]))

RULE = d("2025-11-10T12:45:00+00:00", "Expansion of End-User Controls To Cover Affiliates of Certain Listed Entities",
         "passed", "fr:2025-19000", countries=(), hs4=())
STAY = d("2026-11-05T12:45:00+00:00", "Extension of the Suspension of Expansion of End-User Controls for Affiliates",
         "passed", "fr:2026-22793", countries=(), hs4=())
CHIPS = measure(
    "export_control-rin-0694-ak34", "export_control", "Expansion of End-User Controls To Cover Affiliates of Certain "
    "Listed Entities", [RULE, STAY], passed_at=RULE["at"], effective_at="2025-11-10T05:00:00+00:00",
    read=reading(countries=[item(RULE, country="AE", quote="entities in the United Arab Emirates"),
                            item(RULE, country="SA", quote="entities in Saudi Arabia"),
                            item(STAY, country="AE", quote="the United Arab Emirates")],           # given once
                 dates=[day(STAY, "effective", "2026-11-09", "further stay of the amendments takes effect"),
                        day(STAY, "end", "2027-01-10", "suspension of the interim final rule ends")]))
# the rules read no rate and no end for these: a model's would change a settlement or a next date if anything read it
POLY_READ = {**POLY, "read": reading(rates=[rate(POLY["timeline"][1], 25.0, "polysilicon")],
                                     dates=[day(POLY["timeline"][1], "end", "2027-12-04", "the duties end")])}
DAIRY_READ = {**DAIRY, "read": reading(rates=[rate(DAIRY["timeline"][0], 35.0, "cheese")])}

BUYS_FENCE = Profile("US", [Lane(Good("fencing", ("7308",)), "CN", "US", "buy")])
SELLS_CHIPS = Profile("US", [Lane(Good("chips", ("8542",)), "US", "AE", "sell")])
POLY_IN = Profile("US", [Lane(Good("polysilicon", ("2804",)), "DE", "US", "buy")])


def at(s: str) -> datetime:
    return datetime.fromisoformat(s)


def shown(m: dict, when: str = NOW) -> dict | None:
    return official.read_shown(official.view(json.loads(json.dumps(m)), at(when)))


# --- the shape -------------------------------------------------------------------------------------------------------

def test_the_values_the_rules_did_not_read_are_shown_with_their_document_and_words():
    r = shown(FENCE_AD)
    assert (r["read_by"], r["model"], r["prompt"], r["fingerprint"]) == (
        "model", "gemini-3.8-flash", "reading-v4", "a9c6e05c9afe2b46")
    assert [(x["rate"], x["applies_to"], x["doc_id"]) for x in r["rates"]] == [
        (129.7, "Fence Works Co., Ltd.", "fr:2026-05004"), (184.27, "China-wide entity", "fr:2026-05004")]
    first = r["rates"][0]
    assert (first["read_by"], first["measure_id"], first["source_label"], first["date_of_document"]) == (
        "model", "adcvd-a-570-198", "Federal Register", "2026-03-13")
    assert first["url"] == FINAL["url"] and first["quote"] == "Fence Works Co., Ltd. .......... 129.7"
    assert r["countries"] == []
    # held and elsewhere are not shown; where the model read otherwise than the rules, the field says so
    assert 98.9 not in {x["rate"] for x in r["rates"]} and r["review"] == ["dates"]


def test_a_rate_the_model_read_is_shown_whatever_the_rules_read_and_is_never_marked_for_review():
    # the registry adds a model's rate wherever the rules do not hold it, and keeps the difference in its own review
    # list: the page's note ("the record's are shown") is true of countries and dates only
    m = {**FENCE_AD, "read": {**FENCE_AD["read"], "review": FENCE_AD["read"]["review"] + [
        {"field": "rates", "doc_id": FINAL["doc_id"], "rules": [99.99], "model": [129.7, 184.27]}]}}
    r = shown(m)
    assert [x["rate"] for x in r["rates"]] == [129.7, 184.27] and r["review"] == ["dates"]


def test_the_dates_are_what_a_reader_plans_by_not_the_whole_list():
    dates = shown(FENCE_AD)["dates"]
    # still ahead (today's included), soonest first
    assert [(x["date"], x["kind"], x["time"]) for x in dates["ahead"]] == [
        ("2026-12-10", "comments_close", ""), ("2026-12-15", "hearing", "9:30 a.m."), ("2027-01-05", "other", "")]
    # before today: the starts and the ends, newest first, each with the model's words for it
    assert [(x["date"], x["what"]) for x in dates["starts"]] == [
        ("2026-03-16", "applicable date of the final determination"), ("2025-02-04", "Applicable date of initiation")]
    assert [x["date"] for x in dates["ends"]] == ["2026-02-14"]
    assert dates["more"] == 1                                            # the past comment deadline is left out
    # a measure that has ended has nothing ahead
    gone = {**FENCE_AD, "ended_at": "2026-11-01T00:00:00+00:00", "status": "ended"}
    assert shown(gone)["dates"]["ahead"] == [] and shown(gone)["dates"]["more"] == 4


def test_the_values_are_as_they_stood_at_the_time_asked():
    then = shown(FENCE_AD, "2026-03-14T00:00:00+00:00")         # the day after the final: no schedule yet
    assert [x["rate"] for x in then["rates"]] == [129.7, 184.27]
    assert [(x["date"], x["kind"]) for x in then["dates"]["ahead"]] == [("2026-03-16", "effective")]
    assert [x["date"] for x in then["dates"]["starts"]] == ["2025-02-04"] and then["review"] == ["dates"]
    before = shown(FENCE_AD, "2025-03-01T00:00:00+00:00")        # the initiation alone
    assert before["rates"] == [] and before["review"] == [] and before["dates"]["ahead"][0]["date"] == "2025-03-01"
    assert official.read_shown(official.view(FENCE_AD, at("2025-01-01T00:00:00+00:00"))) is None     # no document yet


def test_the_cases_on_one_product_give_one_block_each_value_naming_its_case():
    vs = [official.view(m, at(NOW)) for m in (FENCE_AD, FENCE_CVD)]
    r = official.read_shown(vs)
    # a rate is its case's: the same number in both cases is listed under each
    assert [(x["measure_id"][6], x["rate"]) for x in r["rates"]] == [("a", 129.7), ("a", 184.27), ("c", 12.0),
                                                                    ("c", 129.7)]
    # a date the two cases share (one joint schedule) is given once
    assert [x["date"] for x in r["dates"]["ahead"]] == ["2026-12-10", "2026-12-15", "2027-01-05"]
    assert [x["date"] for x in r["dates"]["starts"]] == ["2026-03-20", "2026-03-16", "2025-02-04"]
    assert [x["country"] for x in shown(CHIPS)["countries"]] == ["AE", "SA"]          # a country once


def test_without_a_reading_there_is_nothing_to_show():
    bare = {k: v for k, v in FENCE_AD.items() if k != "read"}
    assert shown(bare) is None and official.read_shown(None) is None and official.read_shown([]) is None
    assert official.read_of(bare, NOW) is None and official.read_of(FENCE_AD, None) is None
    assert official.read_of(FENCE_AD, NOW) == shown(FENCE_AD)


# --- on every endpoint that sends a measure ---------------------------------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    folder = tmp_path / "official"
    folder.mkdir()

    def write(*ms, as_of=NOW):
        data = {"built_at": as_of, "as_of": as_of, "measures": list(ms)}
        (folder / "measures.json").write_text(json.dumps(data))
        (folder / "manifest.json").write_text(json.dumps({"built_at": as_of}))
    monkeypatch.setattr(config, "OFFICIAL_DIR", str(folder))
    monkeypatch.setattr(config, "OFFICIAL_CHECK_S", 0.0)
    routes.record.reset()
    official.RECORD.reset()
    yield TestClient(create_app()), write
    routes.record.reset()
    official.RECORD.reset()


def test_get_official_shows_the_record_s_block_shaped_as_of_the_build(client):
    c, write = client
    write(FENCE_AD, CHIPS, DAIRY)
    items = {m["measure_id"]: m for m in c.get("/v2/official").json()["items"]}
    assert items["adcvd-a-570-198"]["read"] == shown(FENCE_AD)
    assert set(items["adcvd-a-570-198"]["read"]) == {                       # the shaped block, not the record's
        "read_by", "model", "prompt", "fingerprint", "rates", "countries", "dates", "review"}
    assert items["s338-dairy"]["read"] is None                             # no reading in the record
    assert c.get("/v2/official/export_control-rin-0694-ak34").json()["read"]["countries"][0]["country"] == "AE"
    # a country filter is the rules': the model's countries match nothing
    assert [m["measure_id"] for m in c.get("/v2/official", params={"country": "AE"}).json()["items"]] == []


def test_the_measures_page_shows_each_measure_s_and_a_row_of_cases_shows_every_case_s(client, monkeypatch):
    c, write = client
    write(FENCE_AD, FENCE_CVD, DAIRY_READ)
    monkeypatch.setattr(routes, "story_store", lambda: feed())
    flat = {"role": "importer", "home": "US", "origins": ["CN", "CA"],
            "products": [{"label": "fencing", "hs": ["7308"]}, {"label": "cheese", "hs": ["0406"]}]}
    out = c.post("/v2/official", json={"profile": flat}).json()
    row = next(m for m in out["in_process"]["items"] if m["cases"])
    assert {x["measure_id"] for x in row["read"]["rates"]} == {"adcvd-a-570-198", "adcvd-c-570-199"}
    assert row["read"]["dates"]["ahead"][1]["date"] == "2026-12-15"
    assert row["rates"] == []                                              # the rules' own rates, as before
    dairy = out["in_force"]["items"][0]
    assert [x["rate"] for x in dairy["read"]["rates"]] == [35.0] and dairy["rates"] == []


def test_an_alert_shows_what_was_read_from_the_documents_public_at_its_moment():
    out = record_alerts.for_user(feed(), record(FENCE_AD, FENCE_CVD, as_of=NOW), BUYS_FENCE, 52)
    final = next(a for a in out["items"] if a["at"].startswith("2026-03-13"))
    assert [x["rate"] for x in final["read"]["rates"]] == [129.7, 184.27]
    assert [x["date"] for x in final["read"]["dates"]["ahead"]] == ["2026-03-16"]   # ahead then, a start now


def test_a_card_shows_it_on_the_measures_its_thread_is_about(client):
    _, write = client
    write(DAIRY_READ, POLY)
    st = stories.Stories(meta={}, rows=[dairy_report(1), dairy_report(2)])
    card = stories._line(st, st.lines.of_story["r1"], "r1")["storyline"]
    link, = card["official"]["links"]
    assert link["measure_id"] == "s338-dairy" and [x["rate"] for x in link["read"]["rates"]] == [35.0]


def test_a_check_shows_it_on_its_measures_but_the_agent_is_not_told():
    whey = {**WHEY, "read": reading(dates=[day(WHEY["timeline"][0], "end", "2027-08-19", "the duties end")])}
    data = record(*[m for m in VERIFY_DATA["measures"] if m["measure_id"] != "s338-whey"], whey,
                  as_of=VERIFY_DATA["as_of"])
    seen = verify.Session(verify.from_feed(WHEY_NEWS), data, at(VERIFY_DATA["as_of"]))
    plain = verify.Session(verify.from_feed(WHEY_NEWS), VERIFY_DATA, at(VERIFY_DATA["as_of"]))
    # what the tools give the model is the same with or without a reading
    assert verify.measure_line(seen.views["s338-whey"]) == verify.measure_line(plain.views["s338-whey"])
    assert seen._get_measure({"measure_id": "s338-whey"}) == plain._get_measure({"measure_id": "s338-whey"})
    out = verify.check(verify.from_feed(WHEY_NEWS), data, at(VERIFY_DATA["as_of"]), chat=play(turn(("finish", OK))))
    m, = out["measures"]
    assert [x["date"] for x in m["read"]["dates"]["ahead"]] == ["2027-08-19"]
    assert [c["result"] for c in m["checks"]] == ["agrees", "agrees", "record_ahead"]      # the rules' values


# --- read by nothing else --------------------------------------------------------------------------------------------

def strip(x):
    """An answer without its `read` fields."""
    if isinstance(x, dict):
        return {k: strip(v) for k, v in x.items() if k != "read"}
    if isinstance(x, list):
        return [strip(v) for v in x]
    return x


def test_nothing_but_the_page_reads_a_model_s_values():
    ms = [FENCE_AD, FENCE_CVD, CHIPS, POLY_READ, DAIRY_READ]
    bare = [{k: v for k, v in m.items() if k != "read"} for m in ms]
    when = datetime(2026, 9, 1, tzinfo=UTC)          # the polysilicon duties proposed, the fencing case decided
    fence_news = report(3, "Commerce sets antidumping duties of 129.7% on Chinese steel fencing", when,
                        affected=["CN"], products="temporary steel fencing", hs_codes=["7308"],
                        instrument="trade_defence", stage="passed", announced_rate=129.7,
                        measure_name="antidumping duties on temporary steel fencing from China")
    reps = [poly(1, when, stage="proposal", effective_date="2026-12-04", announced_rate=30.0),
            dairy_report(2, when), fence_news]
    profiles = (BUYS_FENCE, SELLS_CHIPS, POLY_IN, BUYS_CHEESE)
    for as_of in (NOW, LATE):
        data, plain = record(*ms, as_of=as_of), record(*bare, as_of=as_of)
        t = at(as_of)
        # where a measure stands, its next date and the lanes it meets
        for m, b in zip(ms, bare, strict=True):
            v, w = official.view(m, t), official.view(b, t)
            assert (v.public(), v.next_date(), v.passed_date(), v.due_date()) == (
                w.public(), w.next_date(), w.passed_date(), w.due_date())
            for p in profiles:
                assert [x.public() for x in user_measures.matches(p, v)] == [
                    x.public() for x in user_measures.matches(p, w)]
        # the measures page and the alerts, but for the model's values (two feeds, so no cached map is shared)
        st, st_plain = feed(*reps), feed(*reps)
        for p in profiles:
            assert strip(user_measures.for_user(st, data, p)) == strip(user_measures.for_user(st_plain, plain, p))
            assert strip(record_alerts.for_user(st, data, p, 52)) == strip(record_alerts.for_user(st_plain, plain, p,
                                                                                                    52))
        # the linker
        for r in reps:
            assert [(h.view.id, h.score, h.support, h.reasons) for h in official.link([r], data, when)] == [
                (h.view.id, h.score, h.support, h.reasons) for h in official.link([r], plain, when)]
    # forecasts, and their settlement on a record built after they are due
    data, plain = record(*ms, as_of=NOW), record(*bare, as_of=NOW)
    late, late_plain = record(*ms, as_of=LATE), record(*bare, as_of=LATE)
    qs = [q for r in reps for q in forecast.questions([r], data, when)]
    assert [q.public() for q in qs] == [q.public() for r in reps for q in forecast.questions([r], plain, when)]
    assert {q.question for q in qs} >= {"q2", "q3_date", "q3_rate"}
    for q in qs:
        assert settle.settle(frozen(q), late, at(LATE), reps) == settle.settle(frozen(q), late_plain, at(LATE), reps)
    # the decision states no rate the rules read: settled void, though a model read 25% in it
    q3 = next(q for q in qs if q.question == "q3_rate")
    assert settle.settle(frozen(q3), late, at(LATE), reps)["outcome"] == "void"
    # the values were there to read: the page shows them
    page = user_measures.for_user(feed(*reps), data, BUYS_FENCE)
    assert any(x["read"] for g in ("in_process", "in_force") for x in page[g]["items"])
    # a country the rules held would have met the exporter's lane: the model's does not
    ruled = {**CHIPS, "countries": ["AE"]}
    assert user_measures.matches(SELLS_CHIPS, official.view(ruled, at(NOW)))
    assert not user_measures.matches(SELLS_CHIPS, official.view(CHIPS, at(NOW)))

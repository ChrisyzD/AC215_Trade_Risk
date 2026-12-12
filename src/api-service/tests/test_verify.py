"""The verify agent's task (v2/verify.py, docs/official-verification/PLAN_VERIFY.md) with a scripted model: what the
tools return, what the checks refuse, and how the answer is built from the record. No network."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_agent_loop import Script, turn
from test_links import CARS, DAIRY, GRAHAM, PIPES, POLY, T0, dairy_report, doc, measure, record, report

from trade_risk_api import config
from trade_risk_api.agent.loop import Limits
from trade_risk_api.v2 import landed, official, official_docs, verify, verify_prompt

# a measure whose documents carry a rate and a start, as the registry's timeline does
WHEY_DOC = doc("2026-07-20T21:00:00+00:00", "Imposing Additional Duties With Respect to Whey", "passed", ["CA"],
               ["0404"]) | {"rates": [50.0], "starts": ["2026-08-19T04:01:00+00:00"], "doc_id": "wh:whey"}
WHEY = measure("s338-whey", "s338", "Imposing Additional Duties To Offset Canadian Discrimination With Respect to Whey",
               [WHEY_DOC], countries=["CA"], passed_at="2026-07-20T21:00:00+00:00",
               effective_at="2026-08-19T04:01:00+00:00")
DATA = record(DAIRY, CARS, POLY, GRAHAM, PIPES, WHEY)
WHEY_NEWS = report(7, "Trump signs Section 338 proclamation: 50% tariff on Canadian whey from Aug. 19", T0,
                   affected=["CA"], products="whey", hs_codes=["0404"], measure_name="Section 338 tariffs on whey",
                   summary="The president signed a proclamation putting a 50% duty on Canadian whey, in force from "
                           "19 August.", announced_rate=50.0, effective_date="2026-08-19")
OK = {"verdict": "official", "reason": "It names the Section 338 duties on whey.",
      "claim": "A 50% duty on Canadian whey starts on 19 August.", "claim_quote": "putting a 50% duty on Canadian whey",
      "measures": [{"id": "s338-whey", "evidence": "50% tariff on Canadian whey",
                    "rate_percent": 50, "rate_quote": "a 50% duty on Canadian whey",
                    "start_date": "2026-08-19", "start_quote": "in force from 19 August",
                    "stage": "decided", "stage_quote": "signed a proclamation"}]}


def play(*turns, tools_seen: list | None = None):
    """A chat maker that plays the turns back, whatever the instructions and tools."""
    script = Script(list(turns))

    def make(system, tools):
        if tools_seen is not None:
            tools_seen.extend(t.name for t in tools)
        script.system = system
        return script

    make.script = script
    return make


def never(system, tools):
    raise AssertionError("no model call was expected")


# --- the instructions -------------------------------------------------------------------------------------------------

def test_the_guideline_in_the_package_is_the_labellers_own():
    g = (Path(__file__).parent / "eval" / "links" / "GUIDELINE.md").read_text(encoding="utf-8")
    part = g.split("<!-- labellers: from here -->")[1].split("<!-- labellers: to here -->")[0]
    assert verify_prompt.GUIDELINE.strip() == part.split("## What to write")[0].strip()
    assert verify_prompt.GUIDELINE in verify_prompt.system(True) and "find_candidates" in verify_prompt.system(False)
    assert "find_candidates" not in verify_prompt.system(True)


def test_the_fingerprint_changes_with_the_instructions_and_the_tools(monkeypatch):
    s = verify.Session(verify.from_feed(WHEY_NEWS), DATA, T0)
    fp = verify_prompt.fingerprint(s.tools())
    assert fp == verify_prompt.fingerprint(s.tools()) and len(fp) == 12
    monkeypatch.setattr(verify_prompt, "NOTES", verify_prompt.NOTES + " More.")
    assert verify_prompt.fingerprint(s.tools()) != fp


# --- quotes -----------------------------------------------------------------------------------------------------------

def test_a_quote_is_found_whatever_its_case_spacing_and_quote_marks():
    hay = verify.norm("The President’s order  puts a 50% duty\non “certain” whey — from 19 August.")
    assert verify.found("the president's order puts a 50% duty", hay)
    assert verify.found('on "certain" whey - from 19 August', hay)
    assert verify.found("The President's order ... from 19 August.", hay)        # words left out
    assert not verify.found("a 25% duty", hay) and not verify.found("", hay) and not verify.found(None, hay)
    assert not verify.found("a ... on", hay)                                     # pieces too short to prove anything
    assert verify._number_in("a 50% duty", 50.0) and verify._number_in("12.5 percent", 12.5)
    assert not verify._number_in("a 150% duty", 50.0) and not verify._number_in("fifty percent", 50.0)


def test_a_feed_report_is_shown_as_the_labellers_saw_it_and_its_url_words_can_be_quoted():
    rep = verify.from_feed(WHEY_NEWS | {"url": "https://site7.com/news/trump-signs-whey-tariff"})
    block = rep.block()
    assert block.splitlines()[0] == f"[r7] {str(T0)[:16]} | site7.com | {WHEY_NEWS['title']}"
    assert "model's reading: by US; on CA; kind import_barrier; stage passed; goods whey; HS 0404; date 2026-08-19; " \
           "rate 50%; measure Section 338 tariffs on whey" in block
    assert verify.found("trump signs whey tariff", rep.haystack())
    other = verify.from_feed(report(8, "Port strike ends", category="disruption", label="relevant"))
    assert "model's reading: disruption (relevant)" in other.block()


# --- the candidates ---------------------------------------------------------------------------------------------------

def test_the_shortlist_turns_the_evidence_rules_off_for_itself_only():
    vague = report(1, "US tariffs on Canada stay as talks stall", affected=["CA"])       # names no measure
    before = dict(official.OPT)
    assert official.link_report(vague, DATA, T0) == []                # the served linker: nothing in the report
    ids = {h.view.id for h in verify.shortlist(vague, DATA, T0)}
    assert {"s338-dairy", "s338-cars", "s338-whey"} <= ids            # the shortlist leaves that to the model
    assert official.OPT == before and official.link_report(vague, DATA, T0) == []
    assert verify.shortlist(report(2, "Canada answers with tariffs", implementers=["CA"]), DATA, T0) == []
    assert verify.shortlist(vague, DATA, T0 - timedelta(days=400)) == []       # before the report itself


def test_a_feed_report_gets_its_candidates_in_the_message_and_no_reading_tool():
    seen: list = []
    make = play(turn(("finish", OK)), tools_seen=seen)
    verify.check(verify.from_feed(WHEY_NEWS), DATA, T0, chat=make)
    message, _ = make.script.sent[0]
    assert "[s338-whey] s338 | CA | Imposing Additional Duties To Offset Canadian Discrimination" in message
    assert "duty rates in its documents: 50%" in message and "<report>" in message
    assert "as it stood on 2026-09-26T12:00 UTC, 5 measures" in message        # the pipes' order came later
    assert seen == ["search_measures", "get_measure", "read_document", "finish"]


# --- the answer -------------------------------------------------------------------------------------------------------

def test_an_official_answer_is_built_from_the_record_and_compares_rate_start_and_stage():
    out = verify.check(verify.from_feed(WHEY_NEWS), DATA, T0, chat=play(turn(("finish", OK))))
    assert (out["verdict"], out["verdict_by"], out["headline"]) == (
        "official", "model", "An official document stands behind this report.")
    m, = out["measures"]
    assert (m["measure_id"], m["stage"], m["effective_at"][:10], m["n_documents"]) == (
        "s338-whey", "in_force", "2026-08-19", 1)                    # the record's own facts, as of the time asked
    assert m["evidence"] == "50% tariff on Canadian whey" and m["evidence_checked"] and m["by"] == "model"
    rate, start, stage = m["checks"]
    assert (rate["what"], rate["report"], rate["result"], rate["record"]) == (
        "rate", "50%", "agrees", "Its documents set 50%.")
    assert (start["report"], start["result"], start["record"]) == ("2026-08-19", "agrees", "Its start is 2026-08-19.")
    assert (stage["report"], stage["result"]) == ("decided", "record_ahead")     # in force since, by the record
    assert stage["record"].startswith("In force since 2026-08-19. The measure is further along than the stage the ")
    assert out["report"]["claim"] == {"what": OK["claim"], "quote": OK["claim_quote"]}
    assert out["report"]["reading"]["announced_rate"] == 50.0 and out["history"] is None and out["dropped"] == []
    assert out["record"] == {"as_of": T0.isoformat(), "built_at": "2026-12-02T00:00:00+00:00", "measures": 5}
    assert out["run"]["stop"] == "finished" and out["run"]["usage"]["calls"] == 1 and len(out["prompt"]) == 12
    assert out["trail"] == [{"turn": 1, "tool": "finish", "label": "Gave the answer", "detail": "", "ok": True,
                             "ms": out["trail"][0]["ms"]}]


def test_a_rate_and_a_start_the_record_does_not_hold_differ_and_a_silent_record_says_so():
    said = {**OK, "claim_quote": "A 35% duty on Canadian whey", "measures": [{
        **OK["measures"][0], "evidence": "35% duty on Canadian whey", "rate_percent": 35, "rate_quote": "a 35% duty",
                               "start_date": "2026-09-01", "start_quote": "from 1 September", "stage": "in_force",
                               "stage_quote": "from 1 September"}]}
    news = WHEY_NEWS | {"summary": "A 35% duty on Canadian whey applies from 1 September."}
    early = T0.replace(month=8, day=1)                                  # decided, not yet in force
    out = verify.check(verify.from_feed(news | {"crawl_time": str(early)}), DATA, early, chat=play(turn(("finish", said))))
    rate, start, stage = out["measures"][0]["checks"]
    assert (rate["result"], rate["record"]) == ("differs", "Its documents set 50%.")
    assert (start["result"], start["record"]) == ("differs", "Its start is 2026-08-19.")
    assert (stage["result"], stage["record"]) == (
        "report_ahead", "Decided, duties start 2026-08-19. The record holds no document yet for the step the report "
                        "gives.")
    # the dairy measure's documents carry no rate: the record is silent, which is not a disagreement
    said = {"verdict": "official", "reason": "x", "measures": [{
        "id": "s338-dairy", "evidence": "Section 338 tariffs on Canadian dairy", "rate_percent": 50,
        "rate_quote": "50% on dairy"}]}
    out = verify.check(verify.from_feed(dairy_report(summary="Duties of 50% on dairy stay.")), DATA, T0,
                       chat=play(turn(("finish", said))))
    assert out["measures"][0]["checks"][0]["result"] == "record_silent"


def test_a_new_step_on_a_measure_that_exists_is_not_called_a_difference():
    # a later document, shared with other measures, cuts the rate to 35% from 10 November: the measure's own start
    # and rate stay, and a report about the change agrees with that document
    change = doc("2026-10-30T21:00:00+00:00", "Further Adjusting Duties on Canadian Products", "in_force", ["CA"],
                 ["0404"], shared=True) | {"rates": [35.0], "starts": ["2026-11-10T05:01:00+00:00"]}
    whey = WHEY | {"timeline": [WHEY_DOC, change]}
    data = record(DAIRY, whey)
    news = WHEY_NEWS | {"summary": "The duty on Canadian whey falls to 35% from 10 November, and a plan to end it "
                                   "in March is proposed. A senator wants 20% instead."}

    def checks(**m):
        said = {"verdict": "official", "reason": "x", "measures": [{
            "id": "s338-whey", "evidence": "The duty on Canadian whey", **m}]}
        out = verify.check(verify.from_feed(news), data, datetime(2026, 12, 1, tzinfo=UTC),
                           chat=play(turn(("finish", said))))
        return {c["what"]: (c["result"], c["record"]) for c in out["measures"][0]["checks"]}

    got = checks(rate_percent=35, rate_quote="falls to 35%", start_date="2026-11-10", start_quote="from 10 November",
                 stage="proposed", stage_quote="is proposed")
    assert got["rate"] == ("agrees", "A document it shares with other measures sets 35%. Its own documents set 50%.")
    assert got["start"] == ("agrees", "One of its documents sets 2026-11-10. The measure itself started 2026-08-19.")
    assert got["stage"][0] == "record_ahead" and "would be a new step" in got["stage"][1]
    # a date far from the measure's start that no document sets is one the record does not hold, not a difference
    far = checks(start_date="2027-03-01", start_quote="in March")["start"]
    assert far[0] == "record_silent" and far[1].startswith("Its start is 2026-08-19, and none of its documents sets "
                                                           "2027-03-01")
    # ... while one within a month of it competes with the record's
    assert checks(start_date="2026-08-22", start_quote="The duty")["start"] == ("differs", "Its start is 2026-08-19.")
    # a rate and a date the report gives as a plan, on a measure the record holds in force, are for a step still to
    # come: the record does not hold them, and that is not a difference
    plan = checks(rate_percent=20, rate_quote="wants 20%", start_date="2026-08-22", start_quote="The duty",
                  stage="proposed", stage_quote="is proposed")
    assert plan["rate"][0] == "record_silent" and plan["rate"][1].startswith(
        "Its documents set 50%; none sets 20%. The report gives the measure an earlier stage than the record does, "
        "so this rate may be for a new step")
    assert plan["start"][0] == "record_silent" and plan["start"][1].startswith(
        "Its start is 2026-08-19; none of its documents sets 2026-08-22. The report gives the measure an earlier ")
    # the same rate in a report that gives the measure the stage the record holds does compete with it
    assert checks(rate_percent=20, rate_quote="wants 20%", stage="in_force", stage_quote="The duty")["rate"] == (
        "differs", "Its documents set 50%.")


def test_an_old_report_of_a_plan_is_told_apart_from_a_new_step_by_its_day():
    # the report is of 25 July: the duty was decided, to start on 19 August. Checked in December, the record holds
    # it in force. That is the step the report wrote of, so its rate and its date are compared as usual
    old = WHEY_NEWS | {"crawl_time": "2026-07-25 12:00:00+00:00",
                       "summary": "A 40% duty on Canadian whey is to start on 22 August."}
    said = {"verdict": "official", "reason": "x", "measures": [{
        "id": "s338-whey", "evidence": "duty on Canadian whey", "rate_percent": 40, "rate_quote": "A 40% duty",
        "start_date": "2026-08-22", "start_quote": "on 22 August", "stage": "decided", "stage_quote": "is to start"}]}
    late = datetime(2026, 12, 1, tzinfo=UTC)
    rate, start, stage = verify.check(verify.from_feed(old), DATA, late,
                                      chat=play(turn(("finish", said))))["measures"][0]["checks"]
    assert (stage["result"], stage["record"]) == (
        "record_ahead", "In force since 2026-08-19. It reached that after the report's date, 2026-07-25.")
    assert (rate["result"], rate["record"]) == ("differs", "Its documents set 50%.")
    assert (start["result"], start["record"]) == ("differs", "Its start is 2026-08-19.")
    # pasted text with no day: whether the step came before or after the report is open, and the wording says so
    text = verify.Report(title="Whey duty", text="A 40% duty on Canadian whey under Section 338 is to start soon.",
                         origin="text")
    read = {"about": "us_measure", "summary": "A duty on Canadian whey under Section 338.", "implementers": ["US"],
            "affected": ["CA"], "legal_basis": "s338", "goods": ["whey"]}
    said = {"verdict": "official", "reason": "x", "measures": [{
        "id": "s338-whey", "evidence": "duty on Canadian whey under Section 338", "rate_percent": 40,
        "rate_quote": "A 40% duty", "stage": "decided", "stage_quote": "is to start soon"}]}
    rate, stage = verify.check(text, DATA, late, chat=play(turn(("find_candidates", read)),
                                                           turn(("finish", said))))["measures"][0]["checks"]
    assert stage["result"] == "record_ahead" and "the report may be older than that step, or about a new plan" in (
        stage["record"])
    assert rate["result"] == "record_silent" and "none sets 40%" in rate["record"]


def test_the_comparison_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(verify.config, "VERIFY_COMPARE", False)
    out = verify.check(verify.from_feed(WHEY_NEWS), DATA, T0, chat=play(turn(("finish", OK))))
    assert out["verdict"] == "official" and out["measures"][0]["checks"] == []
    assert out["measures"][0]["evidence"] == "50% tariff on Canadian whey"


def test_an_answer_that_fails_a_check_goes_back_once_and_the_model_can_correct_it():
    bad = {**OK, "measures": [{**OK["measures"][0], "id": "s338-cheese"},                 # no such measure
                              {"id": "s338-dairy", "evidence": "a blanket tariff on all Canadian food"}]}
    make = play(turn(("finish", bad)), turn(("finish", OK)))
    out = verify.check(verify.from_feed(WHEY_NEWS), DATA, T0, chat=make)
    replies, _ = make.script.sent[1]
    back = replies[0].response
    assert back["accepted"] is False and len(back["problems"]) == 2
    assert "'s338-cheese' is not a measure of the record" in back["problems"][0]
    assert "The evidence for s338-dairy is not in the report" in back["problems"][1]
    assert out["verdict"] == "official" and [m["measure_id"] for m in out["measures"]] == ["s338-whey"]
    assert out["dropped"] == [] and [t["label"] for t in out["trail"]] == ["Answer sent back for correction",
                                                                          "Gave the answer"]


def test_what_still_fails_the_second_time_is_dropped_and_listed():
    bad = {**OK, "claim_quote": "tariffs will double", "measures": [
        {**OK["measures"][0], "rate_quote": "a duty of fifty percent", "start_quote": "from mid-August"},
        {"id": "s338-dairy", "evidence": "a blanket tariff on all Canadian food"}]}
    out = verify.check(verify.from_feed(WHEY_NEWS), DATA, T0, chat=play(turn(("finish", bad)), turn(("finish", bad))))
    whey, dairy = out["measures"]
    assert [c["what"] for c in whey["checks"]] == ["stage"]                 # the rate and the start had no real quote
    assert dairy["evidence"] is None and dairy["evidence_checked"] is False   # kept, marked: its quote was not found
    assert out["report"]["claim"] == {"what": OK["claim"], "quote": None}
    assert len(out["dropped"]) == 4 and out["verdict"] == "official"


def test_measures_go_only_with_the_verdict_official():
    said = {**OK, "verdict": "reported_only"}
    make = play(turn(("finish", said)), turn(("finish", {**said, "measures": []})))
    out = verify.check(verify.from_feed(WHEY_NEWS), DATA, T0, chat=make)
    assert "With the verdict reported_only no measure is listed" in make.script.sent[1][0][0].response["problems"][0]
    assert out["verdict"] == "reported_only" and out["measures"] == []
    assert out["history"]["window_days"] == 90 and out["history"]["n"] > 0          # the cards' sentence of history
    assert out["first_document"] == verify.FIRST_DOCUMENT["presidential"]         # it names Section 338
    assert out["outside"] is None


def test_the_answer_says_what_was_announced_beside_what_was_decided_as_of_the_time_asked(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(config, "FORECAST_DIR", str(tmp_path))
    monkeypatch.setattr(config, "FORECAST_CHECK_S", 0.0)
    landed.LANDED.reset()
    try:
        assert verify.check(verify.from_feed(WHEY_NEWS), DATA, T0, chat=play(turn(("finish", OK))))[
            "measures"][0]["landed"] is None                                            # no line written
        line = {"measure_id": "s338-whey", "decided_at": "2026-07-20T21:00:00+00:00",
                "computed_at": "2026-07-24T00:00:00+00:00", "announced": {"rates": [50.0], "date": None, "reports": 3},
                "decided": {"rates": [50.0], "date": "2026-08-19"}, "text": "Announced 50%; decided 50% from 19 "
                "August 2026."}
        (tmp_path / "landed.jsonl").write_text(json.dumps(line) + "\n")
        out = verify.check(verify.from_feed(WHEY_NEWS), DATA, T0, chat=play(turn(("finish", OK))))
        assert out["measures"][0]["landed"]["text"] == line["text"]
        early = {**WHEY_NEWS, "crawl_time": "2026-07-22 12:00:00"}                     # a report checked as of its day
        said = {**OK, "measures": [{"id": "s338-whey", "evidence": "50% tariff on Canadian whey"}]}
        got = verify.check(verify.from_feed(early), DATA, datetime(2026, 7, 22, 12, tzinfo=UTC),
                           chat=play(turn(("finish", said))))
        assert [m["landed"] for m in got["measures"]] == [None]                          # not yet written then
        looked = verify.check(verify.from_feed(WHEY_NEWS), DATA, T0, chat=play(
            turn(("get_measure", {"measure_id": "s338-whey"})),
            turn(("finish", {"verdict": "reported_only", "reason": "No document yet."}))))["looked_at"]
        assert looked[0]["landed"]["text"] == line["text"]
    finally:
        landed.LANDED.reset()


def test_a_reported_only_answer_lists_the_measures_the_run_opened():
    said = {"verdict": "reported_only", "reason": "A plan for a new step; no document yet."}
    make = play(turn(("get_measure", {"measure_id": "s338-whey"})),
                turn(("get_measure", {"measure_id": "s338-cheese"}),            # no such measure: not listed
                     ("get_measure", {"measure_id": "[s338-dairy]"})),          # an id copied with its brackets
                turn(("get_measure", {"measure_id": "s338-whey"})),             # opened again: listed once
                turn(("finish", said)))
    out = verify.check(verify.from_feed(WHEY_NEWS), DATA, T0, chat=make)
    assert (out["verdict"], out["measures"]) == ("reported_only", [])
    assert [m["measure_id"] for m in out["looked_at"]] == ["s338-whey", "s338-dairy"]       # in the order opened
    whey = out["looked_at"][0]
    assert (whey["stage"], whey["effective_at"][:10], whey["n_documents"], whey["title"]) == (
        "in_force", "2026-08-19", 1, WHEY["title"])                                      # the record's own facts
    assert not {"evidence", "checks", "by"} & set(whey)                                 # nothing ties it to the report
    opened = [t for t in out["trail"] if t["tool"] == "get_measure"]
    assert [t.get("measure_id") for t in opened] == ["s338-whey", None, "s338-dairy", "s338-whey"]
    assert opened[1]["ok"] is False and "measure_id" not in out["trail"][-1]
    # a reply cut for length carries no id: the step still names the measure the tool answered for
    cut = verify.check(verify.from_feed(WHEY_NEWS), DATA, T0, lim=Limits(reply_chars=40),
                       chat=play(turn(("get_measure", {"measure_id": "s338-whey"})), turn(("finish", said))))
    assert cut["trail"][0]["measure_id"] == "s338-whey" and [m["measure_id"] for m in cut["looked_at"]] == ["s338-whey"]
    # with any other verdict nothing is listed, though the step keeps its id
    for verdict in ("official", "outside_record", "no_specific_measure"):
        answer = OK if verdict == "official" else {"verdict": verdict, "reason": "r"}
        out = verify.check(verify.from_feed(WHEY_NEWS), DATA, T0,
                           chat=play(turn(("get_measure", {"measure_id": "s338-dairy"})), turn(("finish", answer))))
        assert out["verdict"] == verdict and out["looked_at"] == [] and out["trail"][0]["measure_id"] == "s338-dairy"
    # a trail stored before the steps carried an id lists nothing
    assert verify.looked_at([{"tool": "get_measure", "ok": True, "detail": WHEY["title"]}]) == []


def test_the_evaluation_finds_the_ids_of_measures_opened_before_the_steps_carried_them():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "verify_eval", Path(__file__).resolve().parents[1] / "scripts" / "verify_eval.py")
    ve = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ve)
    twin = measure("s338-whey-2", "s338", WHEY["title"], [WHEY_DOC], countries=["CA"])     # the same title
    data = record(DAIRY, WHEY, twin)
    old = [{"tool": "get_measure", "ok": True, "detail": DAIRY["title"]},
           {"tool": "get_measure", "ok": True, "detail": "s338-whey-2"},                  # a measure with no title kept
           {"tool": "get_measure", "ok": True, "detail": WHEY["title"]},                   # two measures have it
           {"tool": "get_measure", "ok": False, "detail": "No measure 's338-cheese' in the record"},
           {"tool": "get_measure", "ok": True, "detail": "x", "measure_id": "s338-dairy"}]  # a new step: as it is
    trail, unsure = ve.trail_ids(old, data, T0)
    assert [t.get("measure_id") for t in trail] == ["s338-dairy", "s338-whey-2", None, None, "s338-dairy"]
    assert unsure == 1 and verify.looked_at(trail) == ["s338-dairy", "s338-whey-2"]


def test_the_other_verdicts_carry_their_fixed_texts():
    for verdict, key in (("outside_record", "outside"), ("not_us", None), ("no_specific_measure", None)):
        out = verify.check(verify.from_feed(WHEY_NEWS), DATA, T0,
                           chat=play(turn(("finish", {"verdict": verdict, "reason": "r"}))))
        assert out["verdict"] == verdict and out["headline"] == verify.HEADLINES[verdict] and out["measures"] == []
        assert (out["outside"] == verify.OUTSIDE) == (key == "outside") and out["history"] is None
    assert verify._first_document({"title": "Antidumping duties on steel pipes threatened"}) == \
        verify.FIRST_DOCUMENT["adcvd"]
    assert verify._first_document({"title": "New tariffs threatened", "instrument": "export_barrier"}) == \
        verify.FIRST_DOCUMENT["export_control"]
    assert verify._first_document({"title": "Section 232 and Section 301 tariffs weighed"}) == \
        verify.FIRST_DOCUMENT["any"]


# --- point in time ----------------------------------------------------------------------------------------------------

def test_a_measure_not_yet_public_cannot_be_named():
    june = datetime(2026, 6, 1, tzinfo=UTC)                          # before the proclamation of 20 July
    news = WHEY_NEWS | {"crawl_time": str(june)}
    make = play(turn(("finish", OK)), turn(("finish", OK)))
    out = verify.check(verify.from_feed(news), DATA, june, chat=make)
    assert "is not a measure of the record as of 2026-06-01" in make.script.sent[1][0][0].response["problems"][0]
    assert out["verdict"] == "unclear" and out["verdict_by"] == "rules" and out["measures"] == []
    assert "None: the rules drew no candidate" in make.script.sent[0][0]


# --- the tools --------------------------------------------------------------------------------------------------------

def test_search_finds_by_words_countries_basis_and_heading_and_stops_after_two():
    s = verify.Session(verify.from_feed(WHEY_NEWS), DATA, datetime(2026, 12, 1, tzinfo=UTC))
    tools = {t.name: t for t in s.tools()}
    got = tools["search_measures"].run({"query": "Graham Russia sanctions law"})
    assert got["found"] == 1 and "[other-graham]" in got["measures"] and "1 more search allowed" in got["note"]
    got = tools["search_measures"].run({"query": "0404", "legal_basis": "s338", "country": "CA"})
    assert got["measures"].startswith("[s338-dairy]") or "[s338-whey]" in got["measures"]
    assert got["found"] == 1 and "[s338-whey]" in got["measures"]         # the heading singles it out
    with pytest.raises(verify.ToolError, match="searched 2 times"):
        tools["search_measures"].run({"query": "pipes"})
    assert s.shown == {"other-graham", "s338-whey"}
    fresh = verify.Session(verify.from_feed(WHEY_NEWS), DATA, T0)
    with pytest.raises(verify.ToolError, match="Give words"):
        fresh.tools()[0].run({})
    assert fresh.tools()[0].run({"query": "zeppelins"})["found"] == 0
    china = fresh.tools()[0].run({"query": "China"})                      # a country named in the words
    assert china["found"] == 1 and "[adcvd-a-570-200]" in china["measures"]


def test_a_measure_is_opened_in_full_and_its_documents_can_be_read_and_quoted(monkeypatch):
    text = "Proclamation. A duty of 50 percent applies to whey of Canada. Goods that qualify under the USMCA are exempt."
    monkeypatch.setattr(official_docs, "text", lambda d: text if d == "wh:whey" else None)
    note = {"measure_id": "s338-whey", "doc_id": "wh:whey", "quote": "Goods that qualify under the USMCA are exempt",
            "says": "The report leaves out the exemption."}
    make = play(turn(("read_document", {"doc_id": "wh:whey"})),                      # before the measure was opened
                turn(("get_measure", {"measure_id": "s338-whey"})),
                turn(("read_document", {"doc_id": "wh:whey", "find": "exempt, 50 percent"}),
                     ("read_document", {"doc_id": "fr:Imposing Add"})),               # another measure's document
                turn(("finish", {**OK, "notes": [note, {**note, "quote": "All goods are covered"}]})),
                turn(("finish", {**OK, "notes": [note]})))
    news = WHEY_NEWS | {"measure_name": None, "products": None, "hs_codes": [], "affected": [],
                        "title": "Section 232 polysilicon duties signed", "summary": "putting a 50% duty on Canadian "
                        "whey, in force from 19 August, signed a proclamation; 50% tariff on Canadian whey"}
    out = verify.check(verify.from_feed(news), DATA, T0, chat=make)
    sent = [m for m, _ in make.script.sent]
    assert "is not a document of a measure you were shown" in sent[1][0].response["error"]
    opened = sent[2][0].response
    assert opened["stage"] == "in force" and opened["duty_rates_percent"] == [50.0]
    assert opened["documents"] == [{"doc_id": "wh:whey", "date": "2026-07-20", "source": "Federal Register",
                                    "title": WHEY_DOC["title"], "note": None, "has_text": True}]
    read = sent[3][0].response
    assert [p["text"] for p in read["passages"]] == [text] and "is not a document" in sent[3][1].response["error"]
    assert "A note's quote is not in wh:whey" in sent[4][0].response["problems"][0]
    assert out["notes"] == [{**note, "doc_title": WHEY_DOC["title"], "doc_url": WHEY_DOC["url"],
                             "doc_date": "2026-07-20"}]
    assert [t["label"] for t in out["trail"]][:3] == ["Read an official document", "Opened a measure",
                                                     "Read an official document"]
    assert out["trail"][0]["ok"] is False and "looked for “exempt, 50 percent”" in out["trail"][2]["detail"]


def test_a_note_needs_a_document_that_was_opened():
    s = verify.Session(verify.from_feed(WHEY_NEWS), DATA, T0)
    clean, problems = s._check({**OK, "notes": [{"measure_id": "s338-whey", "doc_id": "wh:whey", "quote": "x y z",
                                                 "says": ""}]})
    assert clean["notes"] == [] and "which you did not open with read_document" in problems[0]


# --- a report the model reads itself ----------------------------------------------------------------------------------

def test_a_pasted_report_is_read_by_the_model_and_rules_draw_its_candidates():
    text = ("WASHINGTON, Sept 25 - The president signed a proclamation under Section 338 putting a 50% tariff on "
            "Canadian whey, in force from 19 August, the White House said.")
    rep = verify.Report(title="Whey tariff signed", text=text, url="https://example.com/a", source="example.com",
                        origin="link")
    reading = {"about": "us_measure", "summary": "The president signed a Section 338 proclamation with a 50% tariff "
               "on Canadian whey.", "published": "2026-09-25", "affected": ["ca"], "instrument": "import_barrier",
               "legal_basis": "Section 338", "products": "whey", "rate_percent": 50, "start_date": "2026-08-19",
               "stage": "passed"}
    answer = {**OK, "claim_quote": "putting a 50% tariff on Canadian whey", "measures": [{
        "id": "s338-whey", "evidence": "under Section 338 putting a 50% tariff on Canadian whey",
        "rate_percent": 50, "rate_quote": "a 50% tariff on Canadian whey"}]}
    seen: list = []
    make = play(turn(("find_candidates", reading)), turn(("finish", answer)), tools_seen=seen)
    out = verify.check(rep, DATA, datetime(2026, 12, 1, tzinfo=UTC), chat=make)
    assert seen[0] == "find_candidates" and "find_candidates" in make.script.system
    assert "text:\nWASHINGTON" in make.script.sent[0][0] and "Candidate measures" not in make.script.sent[0][0]
    drawn = make.script.sent[1][0][0].response
    assert drawn["candidates"] >= 3 and "[s338-whey]" in drawn["measures"]
    assert out["verdict"] == "official" and out["measures"][0]["checks"][0]["result"] == "agrees"
    r = out["report"]
    assert r["origin"] == "link" and r["seen"].startswith("2026-09-25") and r["reading"]["affected"] == ["CA"]
    assert r["reading"]["measure_name"] == "Section 338" and r["reading"]["implementers"] == ["US"]
    assert out["trail"][0]["label"] == "Read the report" and "Rules drew" in out["trail"][0]["detail"]


def test_a_report_on_another_government_gets_no_candidates_from_the_rules():
    rep = verify.Report(title="Canada answers", text="Ottawa will put a 25% surtax on US steel.")
    reading = {"about": "other_government", "summary": "Canada will tax US steel."}
    make = play(turn(("find_candidates", reading)), turn(("finish", {"verdict": "not_us", "reason": "Canada's."})))
    out = verify.check(rep, DATA, T0, chat=make)
    assert make.script.sent[1][0][0].response["candidates"] == 0 and out["verdict"] == "not_us"
    assert out["report"]["reading"]["implementers"] == []
    assert out["report"]["seen"] is None          # the text gives no day: the day of asking is not shown as its own


# --- when no model answers --------------------------------------------------------------------------------------------

def test_a_stored_reading_that_is_not_a_us_measure_is_answered_without_a_model():
    strike = report(3, "Port strike ends", category="disruption", label="relevant", implementers=[])
    out = verify.check(verify.from_feed(strike), DATA, T0, chat=never)
    assert (out["verdict"], out["verdict_by"], out["run"], out["trail"]) == ("no_specific_measure", "reading", None, [])
    out = verify.check(verify.from_feed(report(4, "Canada answers with tariffs", implementers=["CA"])), DATA, T0,
                       chat=never)
    assert (out["verdict"], out["verdict_by"]) == ("not_us", "reading") and "another government" in out["reason"]


def test_a_run_that_does_not_finish_falls_back_to_the_rule_linker_and_says_so():
    searching = [turn(("search_measures", {"query": "whey"})) for _ in range(3)]
    out = verify.check(verify.from_feed(dairy_report()), DATA, T0, chat=play(*searching), lim=Limits(turns=3))
    assert out["run"]["stop"] == "turns" and (out["verdict"], out["verdict_by"]) == ("official", "rules")
    assert [(m["measure_id"], m["by"], m["evidence_checked"]) for m in out["measures"]] == [
        ("s338-dairy", "rules", False)]
    assert out["trail"][2]["ok"] is False and "searched 2 times" in out["trail"][2]["detail"]
    vague = report(1, "US tariffs on Canada stay as talks stall", affected=["CA"])
    out = verify.check(verify.from_feed(vague), DATA, T0, chat=play(*searching[:1]), lim=Limits(turns=1))
    assert (out["verdict"], out["verdict_by"], out["headline"]) == ("unclear", "rules", "The check did not finish.")

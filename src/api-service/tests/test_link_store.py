"""Links stored once (v2/link_store.py, v2/links.py, docs/official-verification/PLAN_LINKS.md): the store as
official.link reads it (a stored answer before the rules, point in time, the rules where there is none), and the job
that writes it (a report asked once, again only when the record gives it a new candidate, within a budget)."""

import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_links import CARS, DAIRY, POLY, T0, dairy_report, measure, doc, record, report

from trade_risk_api import config
from trade_risk_api.v2 import forecast, link_store, links, official, verify

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "links_llm.py"
spec = importlib.util.spec_from_file_location("links_llm", SCRIPT)
L = importlib.util.module_from_spec(spec)
spec.loader.exec_module(L)

NOW = T0 + timedelta(hours=1)


def quiet(i: int = 2, **kw) -> dict:
    """A report about a US measure that the rules draw no candidate for from these records."""
    return report(i, "US export controls on chips to China", **({"instrument": "export_barrier", "affected": ["CN"]} | kw))


def line(r: dict, measures: list[str], as_of: datetime = T0, outcome: str = "ok", **kw) -> dict:
    return {"report": r["id"], "fields": links.fields_of(r), "as_of": as_of.isoformat(),
            "asked_at": kw.pop("asked_at", "2026-09-26T13:00:00+00:00"), "outcome": outcome, "measures": measures,
            "candidates": kw.pop("candidates", measures), "evidence": kw.pop("evidence", "It names the measure."), **kw}


@pytest.fixture
def store(tmp_path, monkeypatch):
    """A links folder official.link reads; `write(*lines)` appends to it."""
    monkeypatch.setattr(config, "LINKS_DIR", str(tmp_path))

    def write(*lines: dict, day: str = "2026-09-26") -> None:
        p = link_store.lines_dir(tmp_path) / f"{day}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            for x in lines:
                fh.write(json.dumps(x) + "\n")
        link_store.STORE.reset()

    write.folder = tmp_path
    return write


# --- the store --------------------------------------------------------------------------------------------------------

def test_a_report_reads_the_same_in_the_feed_and_in_a_frozen_forecast():
    r = dairy_report()
    frozen = json.loads(json.dumps(forecast.snapshot([{**r, "crawl_time": T0.isoformat()}])[0]))
    assert "source" not in frozen and frozen["crawl_time"] != r["crawl_time"]
    assert links.fields_of(frozen) == links.fields_of(r)
    assert links.fields_of({**r, "title": "Another title"}) != links.fields_of(r)
    assert links.fields_of({**r, "source": "elsewhere.com"}) == links.fields_of(r)      # not a field the linker reads


def test_the_store_gives_the_answer_asked_last_that_rests_on_nothing_later(store):
    r = dairy_report()
    f = links.fields_of(r)
    assert link_store.STORE.of("r1", f, NOW) is None and not link_store.STORE.on()
    store(line(r, [], as_of=T0), line(r, ["s338-dairy"], as_of=T0 + timedelta(days=2)))
    assert link_store.STORE.on()
    assert link_store.STORE.of("r1", f, T0).measures == ()
    assert link_store.STORE.of("r1", f, T0 + timedelta(days=3)).measures == ("s338-dairy",)
    assert link_store.STORE.of("r1", f, T0 - timedelta(seconds=1)) is None         # before anything it rests on
    assert link_store.STORE.of("r1", "other-fields", NOW) is None                   # the story was read again
    # an answer that could not be read is not an answer; a line cut short by a crash is skipped
    store(line(r, [], as_of=T0, outcome="invalid"))
    with (link_store.lines_dir(store.folder) / "2026-09-26.jsonl").open("a") as fh:
        fh.write('{"report": "r1", "fields": "')
    link_store.STORE.reset()
    assert link_store.STORE.of("r1", f, T0 + timedelta(days=3)).measures == ("s338-dairy",)
    # a later day's file is read after an earlier one's, whatever the order they were written in
    store(line(r, ["s338-cars"], as_of=T0), day="2026-09-27")
    assert link_store.STORE.of("r1", f, T0 + timedelta(days=3)).measures == ("s338-cars",)


def test_the_store_is_read_again_when_a_file_grows(store):
    r = dairy_report()
    store(line(r, []))
    v = link_store.STORE.version
    assert link_store.STORE.of("r1", links.fields_of(r), NOW).measures == ()
    p = link_store.lines_dir(store.folder) / "2026-09-26.jsonl"
    with p.open("a") as fh:
        fh.write(json.dumps(line(r, ["s338-dairy"])) + "\n")
    assert link_store.STORE.of("r1", links.fields_of(r), NOW).measures == ("s338-dairy",)      # LINKS_CHECK_S is 0
    assert link_store.STORE.version > v


# --- official.link reads it -------------------------------------------------------------------------------------------

def test_a_stored_answer_links_before_the_rules_do(store):
    data = record(DAIRY, CARS, POLY)
    r = dairy_report()
    by_rules = official.link([r], data, NOW)
    assert [k.measure_id for k in by_rules] == ["s338-dairy"] and by_rules[0].by == "rules"
    assert by_rules[0].public()["by"] == "rules"
    # the answer names the cars measure, which the rules do not link: the answer stands, with its evidence
    store(line(r, ["s338-cars"], evidence="It reports the duties on Canadian vehicles."))
    got = official.link([r], data, NOW)
    assert [(k.measure_id, k.by, k.reasons) for k in got] == [
        ("s338-cars", "model", ["It reports the duties on Canadian vehicles."])]
    assert got[0].public()["by"] == "model" and got[0].view.stage == "in_force"
    # the rules being measured (a threshold is given) never read the store
    assert [k.measure_id for k in official.link([r], data, NOW, threshold=3.0)] == ["s338-dairy"]
    assert [h.view.id for h in official.link_report(r, data, NOW)] == ["s338-dairy"]


def test_an_answer_that_names_no_measure_stands(store):
    data = record(DAIRY, CARS)
    r = dairy_report()
    store(line(r, []), line(dairy_report(2), [], outcome="none"))
    assert official.link([r, dairy_report(2)], data, NOW) == []
    # a report with no line is still linked by the rules, beside one that has an answer
    got = official.link([r, dairy_report(3)], data, NOW)
    assert [(k.measure_id, k.by, k.reports) for k in got] == [("s338-dairy", "rules", ["r3"])]


def test_a_stored_answer_is_not_read_before_what_it_rests_on(store):
    data = record(DAIRY, CARS)
    r = dairy_report()
    store(line(r, ["s338-cars"], as_of=T0 + timedelta(days=5)))
    assert [(k.measure_id, k.by) for k in official.link([r], data, T0 + timedelta(days=1))] == [("s338-dairy", "rules")]
    assert [(k.measure_id, k.by) for k in official.link([r], data, T0 + timedelta(days=5))] == [("s338-cars", "model")]
    # a report seen after the time read links to nothing, stored or not
    assert official.link([r], data, T0 - timedelta(days=1)) == []


def test_a_stored_measure_is_read_under_its_new_id_and_only_once_it_has_a_document(store):
    late = measure("s232-late", "s232", "Adjusting Imports of Cheese", [
        doc("2026-10-10T12:00:00+00:00", "Adjusting Imports of Cheese", "passed", hs4=["0406"])], all_partners=True)
    renamed = {**DAIRY, "measure_id": "s338-dairy-2", "aliases": ["s338-dairy"]}
    data = record(renamed, late)
    r = dairy_report()
    store(line(r, ["s338-dairy", "s232-late", "gone-from-the-record"]))
    assert [k.measure_id for k in official.link([r], data, NOW)] == ["s338-dairy-2"]
    assert {k.measure_id for k in official.link([r], data, datetime(2026, 11, 1, tzinfo=UTC))} == {
        "s338-dairy-2", "s232-late"}


def test_reports_of_one_storyline_add_up_and_the_answer_speaks_first(store):
    data = record(DAIRY, CARS)
    a, b = dairy_report(1), dairy_report(2)
    store(line(a, ["s338-dairy"], evidence="Dairy duties under Section 338."))
    (k,) = official.link([b, a], data, NOW)          # b by the rules, a by its stored answer
    assert (k.measure_id, k.support, k.by, k.reports) == ("s338-dairy", 2, "model", ["r2", "r1"])
    assert k.reasons == ["Dairy duties under Section 338."]


# --- what is sent -----------------------------------------------------------------------------------------------------

def test_the_call_is_the_one_the_experiment_scored():
    """The instructions, the report and the shortlist are the experiment's (scripts/links_llm.py, variant v1), so
    its measured numbers are this module's and its cached answers are found under the same key."""
    assert links.instructions() == L.instructions("v1")
    assert verify.RELAX == L.RELAX and set(official._RELAXED) == set(verify.RELAX)
    assert (verify.FLOOR, verify.TOP_K) == (L.FLOOR, L.TOP_K)
    assert config.LINKS_MODEL == L.MODEL and links.THINKING == L.VARIANTS["v1"]["thinking"]
    data = record(DAIRY, CARS, POLY)
    r = dairy_report(summary="Line one.\nLine two.")
    assert links.report_text(r) == L.report_text(r)
    hits = verify.shortlist(r, data, NOW)
    order = {m["measure_id"]: i for i, m in enumerate(data["measures"])}
    mine, theirs = links.user_text(r, hits, NOW, order), L.user_text(r, hits, NOW, order)
    assert mine == theirs and "[s338-dairy]" in mine
    assert links.key_of(links.instructions(), mine) == L.key_of("v1", L.instructions("v1"), theirs)
    rows = [s for s in L.le.read(L.le.EVAL / "storylines.jsonl") if s["set"] == "test2"][:5]
    for s in rows:
        for x in s["reports"]:
            assert links.report_text(x) == L.report_text(x)


def test_an_id_copied_with_a_slip_is_read_as_its_candidate():
    cands = ["s232-wh-2025-02-addressing-the-threat-to-nationalsecurity-from-imports-of-co-8e6b5b2a",
             "s232-wh-2025-02-adjusting-imports-of-steel-into-the-united-states-3c464772"]
    listed = ["s232-wh-2025-02-addressing-threat-to-nationalsecurity-from-imports-of-co-8e6b5b2a",
              "s301-not-a-candidate", cands[1], cands[1]]
    assert links.named(listed, cands) == cands


# --- the job ----------------------------------------------------------------------------------------------------------

class Ask:
    """A model that answers with the measures told, and remembers what it was sent."""

    def __init__(self, *answers, usd: float = 0.006) -> None:
        self.answers, self.sent, self.usd = list(answers), [], usd

    def __call__(self, system: str, user: str) -> links.Got:
        self.sent.append(user)
        a = self.answers.pop(0) if self.answers else []
        if isinstance(a, Exception):
            raise a
        if a is None:
            return links.Got("invalid", usd=self.usd, raw="{")
        return links.Got("ok", list(a), "Because it says so.", {"prompt": 4000, "output": 100}, self.usd, "g-3.8")


def run(reports, data, folder, ask, now=NOW, **kw) -> dict:
    return links.run(reports, data, now, folder, ask, workers=1, **kw)


def test_a_report_is_asked_once_and_the_answer_is_read_by_the_linker(store):
    data = record(DAIRY, CARS, POLY)
    r = dairy_report()
    foreign = report(3, "EU tariffs on Chinese cars", implementers=["EU"])
    ask = Ask(["s338-cars"])
    got = run([r, quiet(), foreign], data, store.folder, ask)
    assert (got["reports"], got["calls"], got["linked"], got["no_candidate"]) == (2, 1, 1, 1)
    assert len(ask.sent) == 1 and "[s338-dairy]" in ask.sent[0] and "[r1]" in ask.sent[0]
    one, none = sorted(link_store.read_all(store.folder), key=lambda x: x["report"])
    assert (one["report"], one["measures"], one["outcome"], one["why"]) == ("r1", ["s338-cars"], "ok", "new")
    assert one["candidates"] == ["s338-cars", "s338-dairy"] or set(one["candidates"]) >= {"s338-cars", "s338-dairy"}
    assert one["prompt"] == links.prompt_id() and one["key"] == links.key_of(links.instructions(), ask.sent[0])
    assert one["record"]["built_at"] == data["built_at"] and one["usd"] == 0.006
    # what the answer rests on: the report, or the newest document among its candidates public by then
    assert official.ts(one["as_of"]) == T0
    assert (none["report"], none["outcome"], none["measures"], none.get("usd")) == ("r2", "none", [], None)
    # official.link reads it at once, in this process
    assert [(k.measure_id, k.by) for k in official.link([r], data, NOW)] == [("s338-cars", "model")]
    # a second run asks nothing and writes nothing: the lines stay the same
    again = run([r, quiet(), foreign], data, store.folder, Ask(["s338-dairy"]))
    assert (again["planned"], again["calls"]) == (0, 0) and len(link_store.read_all(store.folder)) == 2


def test_a_report_read_again_by_the_live_path_is_asked_again(store):
    data = record(DAIRY, CARS)
    r = dairy_report()
    run([r], data, store.folder, Ask(["s338-dairy"]))
    reread = {**r, "summary": "The duties on Canadian vehicles stay too."}
    got = run([reread], data, store.folder, Ask(["s338-dairy", "s338-cars"]))
    assert got["calls"] == 1 and len(link_store.read_all(store.folder)) == 2
    assert {k.measure_id for k in official.link([reread], data, NOW)} == {"s338-dairy", "s338-cars"}
    assert {k.measure_id for k in official.link([r], data, NOW)} == {"s338-dairy"}      # a forecast frozen on the first


def test_a_report_is_asked_again_when_the_record_gives_it_a_new_candidate(store):
    """The record gains a measure the report could be about: one more call, read as the record stood when that
    measure got its first document, and resting on that time, so a settlement as of a later due time reads it."""
    r = dairy_report()
    before = record(DAIRY, CARS)
    run([r], before, store.folder, Ask([]))
    assert official.link([r], before, NOW) == []
    born = T0 + timedelta(days=20)
    cheese = measure("s338-cheese", "s338", "Imposing Additional Duties To Offset Canadian Discrimination With "
                     "Respect to Cheese", [doc(born.isoformat(), "Imposing Additional Duties To Offset Canadian "
                                               "Discrimination With Respect to Cheese", "passed", ["CA"], ["0406"])],
                     countries=["CA"], passed_at=born.isoformat())
    after = record(DAIRY, CARS, cheese)
    ask = Ask(["s338-cheese"])
    later = T0 + timedelta(days=25)
    got = run([], after, store.folder, ask, now=later)          # the report is out of the feed: the job remembers it
    assert (got["remembered"], got["why_record"], got["calls"]) == (1, 1, 1)
    assert f"as of {born.isoformat()[:16]} UTC" in ask.sent[0] and "[s338-cheese]" in ask.sent[0]
    last = link_store.read_all(store.folder)[-1]
    assert (last["why"], last["measures"], official.ts(last["as_of"]), official.ts(last["read_at"])) == (
        "record", ["s338-cheese"], born, born)
    assert official.link([r], after, born - timedelta(seconds=1)) == []                # the first answer still
    assert [k.measure_id for k in official.link([r], after, born)] == ["s338-cheese"]
    # once shown, a candidate never asks again; and a report older than LINKS_DAYS is left alone
    assert run([], after, store.folder, Ask(), now=later + timedelta(days=1))["planned"] == 0
    other = dairy_report(9)
    assert run([other], after, store.folder, Ask(), now=T0 + timedelta(days=200))["planned"] == 0


def test_a_failed_call_leaves_no_line_and_an_unreadable_answer_is_asked_once_more(store):
    data = record(DAIRY, CARS)
    r = dairy_report()
    got = run([r], data, store.folder, Ask(RuntimeError("503")))
    assert (got["failed"], got["calls"]) == (1, 0) and link_store.read_all(store.folder) == []
    assert [k.by for k in official.link([r], data, NOW)] == ["rules"]            # until an answer is stored
    assert run([r], data, store.folder, Ask(None))["invalid"] == 1
    assert [k.by for k in official.link([r], data, NOW)] == ["rules"]            # an unreadable answer is not one
    assert run([r], data, store.folder, Ask(None))["why_retry"] == 1
    assert run([r], data, store.folder, Ask(["s338-dairy"]))["planned"] == 0     # twice unread: left to the rules
    assert [x["outcome"] for x in link_store.read_all(store.folder)] == ["invalid", "invalid"]


def test_a_run_stops_at_its_budget_and_the_rest_waits(store):
    data = record(DAIRY, CARS)
    reps = [dairy_report(i, at=T0 + timedelta(minutes=i)) for i in range(1, 6)]
    got = run(reps, data, store.folder, Ask(*[["s338-dairy"]] * 5, usd=0.01), day_usd=0.025)
    assert (got["calls"], got["waiting"]) == (3, 2) and got["usd"] == 0.03
    assert [x["report"] for x in link_store.read_all(store.folder)] == ["r5", "r4", "r3"]      # the newest first
    assert links.Ledger(store.folder / "ledger.jsonl").day()["usd"] == 0.03
    # the day's account holds across runs: nothing more is asked today
    assert run(reps, data, store.folder, Ask(["s338-dairy"]), day_usd=0.025)["calls"] == 0
    assert run(reps, data, store.folder, Ask(*[["s338-dairy"]] * 2), day_usd=1.0, max_calls=1)["calls"] == 1
    # with no model, only the reports with no candidate get their line
    got = run([quiet(8), *reps], data, store.folder, None)
    assert (got["no_candidate"], got["waiting"], got["calls"]) == (1, 1, 0)


def test_cached_answers_cost_nothing_and_a_miss_without_a_model_asks_nothing(store, tmp_path):
    data = record(DAIRY, CARS)
    r = dairy_report()
    order = {m["measure_id"]: i for i, m in enumerate(data["measures"])}
    key = links.key_of(links.instructions(), links.user_text(r, verify.shortlist(r, data, NOW), NOW, order))
    cache = tmp_path / "answers.jsonl"
    cache.write_text(json.dumps({"key": key, "outcome": "ok", "answer": {"measures": ["s338-dairy"], "evidence": "x"},
                                 "usage": {"prompt": 1}}) + "\n")
    ask = links.Cached(cache)
    got = run([r, dairy_report(2, title="Canada dairy tariffs under Section 338 hit cheese makers")], data,
              store.folder, ask)
    assert (got["linked"], got["uncached"], got["calls"], got["usd"]) == (1, 1, 0, 0.0)
    assert (ask.hits, ask.misses) == (1, 1) and not (store.folder / "ledger.jsonl").exists()
    with pytest.raises(links.Missing):
        links.Cached(tmp_path / "none.jsonl")("s", "u")


def test_the_job_runs_only_where_a_folder_is_set(monkeypatch, tmp_path):
    assert "skipped" in links.live([], record(DAIRY), NOW)
    monkeypatch.setattr(config, "LINKS_DIR", str(tmp_path))
    monkeypatch.setattr(links.gemini, "available", lambda: False)
    got = links.live([quiet()], record(DAIRY), NOW)
    assert got["no_candidate"] == 1 and "not available" in got["model"]


# --- watching it ------------------------------------------------------------------------------------------------------

def test_status_counts_each_day_and_a_checked_sheet_is_tallied(store, tmp_path):
    data = record(DAIRY, CARS)
    reps = [dairy_report(i) for i in range(1, 4)] + [quiet(7)]
    run(reps, data, store.folder, Ask(["s338-dairy"], ["s338-dairy", "s338-cars"], []))
    st = links.status(store.folder)
    (day,) = st["days"]
    assert (day["lines"], day["asked"], day["linked"], day["no_candidate"]) == (4, 3, 2, 1)
    assert day["share_linked"] == 0.667 and st["alerts"] == [] and st["spent"]["calls"] == 3
    rows = links.sample(store.folder, data, n=10)
    assert len(rows) == 3 and {r["measure"] for r in rows} == {"s338-dairy", "s338-cars"}
    assert all(r["verdict"] == "" and r["report_title"] and r["measure_title"] for r in rows)
    sheet = tmp_path / "sheet.tsv"
    sheet.write_text("verdict\treport\n" + "".join(f"{v}\tr\n" for v in ["right"] * 9 + ["wrong", "unsure", ""]))
    t = links.tally(sheet)
    assert (t["judged"], t["right_share"], t["meets_the_bar"], t["unchecked"]) == (10, 0.9, True, 1)


# --- the call itself, and the command line ----------------------------------------------------------------------------

class Client:
    """A stand-in for the Vertex AI client: answers in turn, and keeps what it was sent."""

    def __init__(self, *answers) -> None:
        self.answers, self.requests = list(answers), []
        self.models = self

    def generate_content(self, model, contents, config):
        self.requests.append((model, contents, config))
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


def reply(text: str, prompt=4000, out=60, thoughts=40):
    from types import SimpleNamespace as NS

    return NS(text=text, model_version="gemini-3.8-flash-001",
              usage_metadata=NS(prompt_token_count=prompt, cached_content_token_count=0, candidates_token_count=out,
                                thoughts_token_count=thoughts))


class Busy(Exception):
    code = 503


def test_one_call_is_sent_as_the_experiment_sent_it_and_priced():
    client = Client(Busy("unavailable"), reply('{"measures": ["s338-dairy"], "evidence": "It names the dairy duties."}'),
                    reply('{"measures": ["s338'))
    waits = []
    ask = links.Gemini(client_=client, sleep=waits.append, location="global")
    got = ask("the instructions", "the report and its candidates")
    assert (got.outcome, got.measures, got.evidence) == ("ok", ["s338-dairy"], "It names the dairy duties.")
    assert waits == [2.0] and len(client.requests) == 2                      # a busy server is asked again
    model, contents, cfg = client.requests[-1]
    assert model == "gemini-3.8-flash" and contents == "the report and its candidates"
    assert cfg.system_instruction == "the instructions" and cfg.temperature == 0.0
    assert cfg.response_mime_type == "application/json" and str(cfg.thinking_config.thinking_level).endswith("LOW")
    assert got.usd == pytest.approx((4000 * 1.50 + 100 * 7.50) / 1e6) and got.model_version == "gemini-3.8-flash-001"
    cut = ask("the instructions", "another")                                 # cut off at the output cap
    assert (cut.outcome, cut.measures, cut.raw) == ("invalid", [], '{"measures": ["s338') and cut.usd > 0


def test_the_command_line_links_a_file_of_stories_from_a_cache_and_reports(store, tmp_path, monkeypatch, capsys):
    data = record(DAIRY, CARS)
    monkeypatch.setattr(official.RECORD, "get", lambda: data)
    r = dairy_report()
    stories_file = tmp_path / "stories.jsonl"
    stories_file.write_text(json.dumps(r) + "\n" + json.dumps(quiet()) + "\n")
    order = {m["measure_id"]: i for i, m in enumerate(data["measures"])}
    at = "2026-09-26T13:00:00+00:00"
    key = links.key_of(links.instructions(), links.user_text(r, verify.shortlist(r, data, NOW), NOW, order))
    cache = tmp_path / "answers.jsonl"
    cache.write_text(json.dumps({"key": key, "outcome": "ok", "answer": {"measures": ["s338-dairy"], "evidence": "x"},
                                 "usage": {}}) + "\n")
    args = ["--out", str(store.folder), "--stories", str(stories_file), "--as-of", at]
    links.main(["run", *args, "--dry"])
    assert json.loads(capsys.readouterr().out)["planned"] == 2 and link_store.read_all(store.folder) == []
    links.main(["run", *args, "--answers", str(cache), "--no-model"])
    got = json.loads(capsys.readouterr().out)
    assert (got["linked"], got["no_candidate"], got["calls"]) == (1, 1, 0)
    links.main(["status", "--out", str(store.folder)])
    assert json.loads(capsys.readouterr().out)["days"][0]["lines"] == 2
    links.main(["sample", "--out", str(store.folder)])
    sheet = capsys.readouterr().out.splitlines()
    assert sheet[0].split("\t")[:3] == ["verdict", "report", "measure"] and "s338-dairy" in sheet[1]
    checked = tmp_path / "sheet.tsv"
    checked.write_text(sheet[0] + "\n" + "right" + sheet[1] + "\n")
    links.main(["tally", str(checked)])
    assert json.loads(capsys.readouterr().out)["right"] == 1
    monkeypatch.setattr(config, "LINKS_DIR", None)
    with pytest.raises(SystemExit):
        links.main(["status"])                                               # no folder given or set


def test_forecast_live_links_before_it_freezes_only_where_the_job_is_on(store, tmp_path, monkeypatch):
    """`watch` with API_LINKS_JOB: the linking step runs first, on the same rows and record, and a failure in it does
    not stop the freeze."""
    data = record(DAIRY, CARS)
    monkeypatch.setattr(official.RECORD, "get", lambda: data)
    stories_file = tmp_path / "stories.jsonl"
    stories_file.write_text(json.dumps(dairy_report()) + "\n")
    seen = []
    monkeypatch.setattr(links, "live", lambda rows, d, now: seen.append(("links", len(rows))) or {"calls": 0})
    monkeypatch.setattr(forecast, "freeze", lambda rows, *a, **k: seen.append(("freeze", len(rows))) or {})
    monkeypatch.setattr(forecast, "settle_all", lambda *a, **k: {})
    monkeypatch.setattr(forecast, "land", lambda *a, **k: {})

    class Stop(BaseException):
        pass

    def stop(_):
        raise Stop

    monkeypatch.setattr(forecast.time, "sleep", stop)
    args = ["watch", "--out", str(tmp_path / "f"), "--stories", str(stories_file)]
    with pytest.raises(Stop):
        forecast.main(args)
    assert seen == [("freeze", 1)]                           # the job is off: nothing is linked or asked
    monkeypatch.setattr(config, "LINKS_JOB", True)
    seen.clear()
    with pytest.raises(Stop):
        forecast.main(args)
    assert seen == [("links", 1), ("freeze", 1)]
    monkeypatch.setattr(links, "live", lambda *a: 1 / 0)
    seen.clear()
    with pytest.raises(Stop):
        forecast.main(args)
    assert seen == [("freeze", 1)]

"""The live path on synthetic batches, a fake web, a fake Jev and a fake Gemini: a day processed batch by batch ends
with the same articles, scores, judgments and stories as the day processed whole; a run pays only for what is new;
the days of a week stay in order; what is new or changed is recorded per batch; outages hold a batch back without
losing the selected runs; and the story card is the relevance tuner's. Nothing here touches the network."""

import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest
from test_layer2 import BROKEN, FakeJev, _batch
from test_layer3 import ANSWERS, BAKERY, GRAIN, OIL, PORT, STUCK, TRADE, FakeGemini, FakeWeb, clean  # noqa: F401

from trade_risk_processor import cli, config, live, steps, steps_layer2, steps_layer3, stories

MON, TUE = "20261019", "20261020"
AM, PM = "000000", "120000"            # the fixture's two batches a day
MORNING = ((TRADE, "a.com"), (BAKERY, "b.com"), (OIL, "e.com"))
NOON = ((PORT, "c.com"), (GRAIN, "d.com"), (TRADE, "f.com"))      # the tariff story again: not a new story


class Fakes:
    def __init__(self, rows=MORNING + NOON, **gemini):
        self.jev, self.gemini, self.web = FakeJev(), FakeGemini(**gemini), FakeWeb()
        self.web.titles |= {host: title for title, host in rows}

    def run(self, through=None, **kw):
        return live.run(through, jev=self.jev, gemini=self.gemini, transport=self.web.transport, **kw)

    def calls(self):
        return sum(self.jev.calls.values()), sum(self.gemini.calls.values())


def _point(monkeypatch, root: Path) -> Path:
    for name, sub in (("DATA_DIR", ""), ("CLEAN_DIR", "clean/gkg"), ("OUT_DIR", "processed/layer1"),
                      ("OUT2_DIR", "processed/layer2"), ("OUT3_DIR", "processed/layer3")):
        monkeypatch.setattr(config, name, root / sub if sub else root)
    (root / "clean/gkg").mkdir(parents=True, exist_ok=True)
    return root / "clean/gkg"


def _content(day=MON) -> dict:
    """What a day's selected runs hold, without the times and ids that differ between two runs of the same input."""
    A = pd.read_parquet(steps.current(day)[0] / "articles.parquet")
    S = pd.read_parquet(steps_layer2.current(day)[0] / "scores.parquet")
    J = pd.read_parquet(steps_layer3.current(day)[0] / "judgments.parquet").drop(
        columns=["fetched_at", "judged_at", "available_at"])
    rows = [{k: v for k, v in r.items() if k != "available_at"} for r in stories.rows(day)]
    return {"articles": A.to_json(date_format="iso"), "scores": S.to_json(date_format="iso"), "judgments": J.to_json(date_format="iso"), "stories": rows}


def test_batch_by_batch_ends_as_the_whole_day(clean, tmp_path, monkeypatch):
    _batch(clean, MON + AM, list(MORNING))
    f = Fakes()
    first = f.run()
    assert first["batch"] == MON + AM and first["partial"] is True
    assert steps.current(MON)[1]["partial"] is True and steps.current(MON)[1]["through"] == MON + AM
    _batch(clean, MON + PM, list(NOON))
    second = f.run()
    assert second["partial"] is False and "partial" not in steps.current(MON)[1]
    by_batches = _content()
    assert [r["title"] for r in by_batches["stories"]] == [TRADE, PORT, GRAIN]

    other = _point(monkeypatch, tmp_path / "whole")
    _batch(other, MON + AM, list(MORNING))
    _batch(other, MON + PM, list(NOON))
    g = Fakes()
    steps.run_day(MON)
    steps_layer2.run_day(MON, call=g.jev)
    steps_layer3.run_day(MON, call=g.gemini, transport=g.web.transport)
    assert _content() == by_batches
    assert f.calls() == g.calls()             # and it cost the same calls


def test_a_run_pays_only_for_the_new_batch(clean):
    _batch(clean, MON + AM, list(MORNING))
    f = Fakes()
    a = f.run()
    assert a["calls"] == {"jev": 3, "gemini": 2, "fetches": 2} and a["usd"] > 0     # the bakery stops at layer 2
    assert a["in_batch"] == {"collected": 3, "layer1": 3, "layer2": 2, "stories": 1}
    again = f.run()
    assert again["calls"] == {"jev": 0, "gemini": 0, "fetches": 0} and again["usd"] == 0
    assert again["new"] == [] and again["runs"] == a["runs"]                        # the selected runs stay
    _batch(clean, MON + PM, list(NOON))
    b = f.run()
    assert b["calls"]["jev"] == 2 and b["calls"]["gemini"] == 2      # port and grain; the second tariff copy is no story
    assert b["in_batch"] == {"collected": 3, "layer1": 2, "layer2": 2, "stories": 2}
    assert b["day_so_far"] == {"layer1": 5, "layer2": 4, "stories": 3, "unjudged": 0}
    assert f.jev.calls[TRADE] == 1 and f.gemini.calls[TRADE] == 1


def test_new_and_updated_stories_are_recorded_per_batch(clean):
    """A story first read from its card (the page failed) is read again once the page loads: its card changes."""
    class ByText(FakeGemini):
        async def __call__(self, st):
            r = await super().__call__(st)
            if st["title"] == TRADE and r["answer"]:
                r["answer"] = r["answer"] | {"summary": "From the article." if "text" in st else "From the title."}
            return r

    _batch(clean, MON + AM, [(TRADE, "flaky.com")])
    f = Fakes(rows=((TRADE, "flaky.com"),))
    f.gemini = ByText()
    a = f.run()
    assert a["new"] == [f"{MON}{AM}-0"] and a["updated"] == []
    assert stories.read(live.root() / "stories" / f"{MON}.jsonl")[0]["text_source"] == "gkg_card"
    _batch(clean, MON + PM, [(PORT, "c.com")])
    f.web.titles["c.com"] = PORT
    b = f.run()
    assert b["new"] == [f"{MON}{PM}-0"] and b["updated"] == [f"{MON}{AM}-0"]
    rows = stories.read(live.root() / "stories" / f"{MON}.jsonl")
    assert rows[0]["text_source"] == "full_text" and "Summary: From the article." in rows[0]["card"]
    lines = stories.read(live.root() / "batches.jsonl")
    assert [x["batch"] for x in lines] == [MON + AM, MON + PM]
    assert json.loads((live.root() / "LATEST.json").read_text()) == lines[-1] == b
    assert pd.Timestamp(rows[1]["available_at"]) >= pd.Timestamp(rows[1]["crawl_time"])


def test_the_next_day_processes_the_partial_day_whole_first(clean):
    _batch(clean, MON + AM, list(MORNING))
    f = Fakes()
    f.run()
    _batch(clean, MON + PM, list(NOON))
    _batch(clean, TUE + AM, [(STUCK.replace("stalls", "resume"), "g.com")])
    with pytest.raises(SystemExit, match="only up to batch"):
        steps.run_day(TUE, through=TUE + AM)                 # layer 1 alone refuses: Monday is partial
    r = f.run()                                              # the live run catches Monday up, then Tuesday
    assert r["batch"] == TUE + AM and r["partial"] is True
    assert "partial" not in steps.current(MON)[1] and steps_layer3.current(MON) is not None
    assert [x["title"] for x in stories.read(live.root() / "stories" / f"{MON}.jsonl")] == [TRADE, PORT, GRAIN]
    assert not steps.week_problems(TUE)


def test_a_missing_batch_needs_allow_missing(clean):
    _batch(clean, MON + PM, list(NOON))                      # the morning batch never came
    f = Fakes()
    with pytest.raises(SystemExit, match="not collected"):
        f.run()
    assert f.run(allow_missing=True)["batch"] == MON + PM
    with pytest.raises(SystemExit, match="not a batch of"):
        steps.run_day(MON, through=TUE + AM)


def test_a_stuck_article_is_left_out_and_asked_again(clean):
    _batch(clean, MON + AM, [(TRADE, "a.com"), (STUCK, "g.com")])
    f = Fakes()
    a = f.run()
    assert a["day_so_far"]["unjudged"] == 1 and a["day_so_far"]["stories"] == 1
    n = f.gemini.calls[STUCK]
    b = f.run()
    assert f.gemini.calls[STUCK] > n and f.gemini.calls[TRADE] == 1 and b["new"] == []


def test_without_jev_nothing_is_published(clean):
    _batch(clean, MON + AM, list(MORNING))
    f = Fakes()
    a = f.run()
    _batch(clean, MON + PM, [(BROKEN, "h.com"), (PORT, "c.com")])
    with pytest.raises(SystemExit, match="no Jev score"):
        f.run()
    assert live.done() == MON + AM and json.loads((live.root() / "LATEST.json").read_text()) == a
    assert len(stories.read(live.root() / "stories" / f"{MON}.jsonl")) == 1


def test_the_day_budget_stops_a_run_before_its_paid_step(clean, monkeypatch):
    """Prices a thousand times the real ones, so that a handful of calls costs dollars: about $6.72 planned and
    $4.05 charged per Gemini call."""
    price = config.PRICES["gemini-3.8-flash"]
    monkeypatch.setattr(config, "PRICES", {"gemini-3.8-flash": {k: v * 1000 for k, v in price.items()}})
    _batch(clean, MON + AM, list(MORNING))
    f = Fakes()

    monkeypatch.setattr(config, "COST_PER_TOKEN", 1e-3)              # Jev: 3 calls planned at $7.87
    monkeypatch.setattr(config, "LIVE_DAY_BUDGET_USD", 5.0)
    with pytest.raises(SystemExit, match="day budget: layer 2 of 20261019 would cost about .7.87; .0.00 of .5.00"):
        f.run()
    assert f.calls() == (0, 0) and live.done() is None               # nothing sent, nothing published

    monkeypatch.undo()
    monkeypatch.setattr(config, "PRICES", {"gemini-3.8-flash": {k: v * 1000 for k, v in price.items()}})
    for name, sub in (("DATA_DIR", ""), ("CLEAN_DIR", "clean/gkg"), ("OUT_DIR", "processed/layer1"),
                      ("OUT2_DIR", "processed/layer2"), ("OUT3_DIR", "processed/layer3")):
        monkeypatch.setattr(config, name, clean.parents[1] / sub if sub else clean.parents[1])
    monkeypatch.setattr(config, "BATCH_MINUTES", 720)
    monkeypatch.setattr(config, "JEV_RETRY_WAIT_S", 0.0)
    monkeypatch.setattr(config, "LLM_RETRY_WAIT_S", 0.0)
    monkeypatch.setattr(config, "LAYER2_SCORER", "jev")
    monkeypatch.setattr(config, "LIVE_DAY_BUDGET_USD", 5.0)          # Jev fits now; Gemini's 2 calls are $13.43
    with pytest.raises(SystemExit, match="day budget: layer 3 of 20261019 would cost about .13.4"):
        f.run()
    assert f.calls() == (3, 0) and live.done() is None               # Jev was asked and is cached; Gemini was not

    monkeypatch.setattr(config, "LIVE_DAY_BUDGET_USD", 20.0)
    a = f.run()
    assert f.calls() == (3, 2)                                       # Jev's answers came from the cache
    assert a["usd"] == pytest.approx(8.10, abs=0.01) and a["usd_catch_up"] == 0
    assert a["day_usd"] == a["usd"] and a["day_budget_usd"] == 20.0

    _batch(clean, MON + PM, list(NOON))                              # two more Gemini calls: 8.10 spent + 13.43 > 20
    with pytest.raises(SystemExit, match="8.10 of .20.00 is spent for 20261019"):
        f.run()
    assert f.calls()[1] == 2 and live.done() == MON + AM
    assert live.Budget(TUE).before == 0 and live.Budget(MON).before == a["usd"]      # the next UTC day starts at zero
    assert a["total_usd"] == a["usd"] and a["total_budget_usd"] == config.LIVE_TOTAL_BUDGET_USD

    monkeypatch.setattr(config, "LIVE_DAY_BUDGET_USD", 1000.0)       # the day would allow it; the limit over all days
    monkeypatch.setattr(config, "LIVE_TOTAL_BUDGET_USD", 15.0)       # does not: 8.10 spent + 13.43
    with pytest.raises(SystemExit, match="total budget: layer 3 of 20261019 .*8.10 of .15.00 is spent over all days"):
        f.run()
    assert f.calls()[1] == 2 and live.Budget(TUE).total_before == a["usd"]           # and it does not reset the next day


def test_catching_up_an_earlier_day_counts_toward_the_day(clean, monkeypatch):
    price = config.PRICES["gemini-3.8-flash"]
    monkeypatch.setattr(config, "PRICES", {"gemini-3.8-flash": {k: v * 1000 for k, v in price.items()}})
    monkeypatch.setattr(config, "LIVE_DAY_BUDGET_USD", 100.0)
    _batch(clean, MON + AM, [(TRADE, "a.com")])
    _batch(clean, MON + PM, [(PORT, "c.com")])
    _batch(clean, TUE + AM, [(GRAIN, "d.com")])
    f = Fakes()
    r = f.run()                                                      # Monday whole (2 calls), then Tuesday (1)
    assert r["batch"] == TUE + AM and r["usd_catch_up"] == pytest.approx(8.10, abs=0.01)
    assert r["usd"] == pytest.approx(12.15, abs=0.01) == r["day_usd"]
    monkeypatch.setattr(config, "LIVE_DAY_BUDGET_USD", 1.0)
    assert f.run()["usd"] == 0                                       # nothing new to pay for: a spent budget does not stop it


def test_what_a_stopped_run_paid_counts_toward_the_day(clean, monkeypatch):
    """2026-12-08: a day was caught up for $6.61, the next step did not fit $12 and the run stopped. The $6.61 was in
    no line of batches.jsonl, so the next try started from zero and the day ended over its limit."""
    price = config.PRICES["gemini-3.8-flash"]
    monkeypatch.setattr(config, "PRICES", {"gemini-3.8-flash": {k: v * 1000 for k, v in price.items()}})
    monkeypatch.setattr(config, "LIVE_DAY_BUDGET_USD", 14.0)         # Monday's 2 calls fit ($13.43 planned, $8.10 paid)
    _batch(clean, MON + AM, [(TRADE, "a.com")])
    _batch(clean, MON + PM, [(PORT, "c.com")])
    _batch(clean, TUE + AM, [(GRAIN, "d.com")])
    f = Fakes()
    with pytest.raises(SystemExit, match="day budget: layer 3 of 20261020 .*8.10 of .14.00 is spent"):
        f.run()                                                      # Monday caught up; Tuesday's call does not fit
    assert f.calls()[1] == 2 and live.done() is None
    paid = stories.read(live.root() / "unfinished.jsonl")
    assert [(r["day"], r["batch"]) for r in paid] == [(TUE, TUE + AM)] and paid[0]["usd"] == pytest.approx(8.10, abs=0.01)
    assert live.Budget(TUE).before == paid[0]["usd"] == live.Budget(TUE).total_before

    with pytest.raises(SystemExit, match="8.10 of .14.00 is spent for 20261020"):
        f.run()                                                      # the next try does not start from zero
    assert f.calls()[1] == 2 and len(stories.read(live.root() / "unfinished.jsonl")) == 1    # and paid nothing more

    monkeypatch.setattr(config, "LIVE_DAY_BUDGET_USD", 100.0)
    r = f.run()
    assert r["usd_catch_up"] == 0 and r["day_usd"] == pytest.approx(12.15, abs=0.01) == r["total_usd"]


def test_a_run_that_fails_after_its_line_is_written_is_counted_once(clean, monkeypatch):
    price = config.PRICES["gemini-3.8-flash"]
    monkeypatch.setattr(config, "PRICES", {"gemini-3.8-flash": {k: v * 1000 for k, v in price.items()}})
    monkeypatch.setattr(config, "LIVE_DAY_BUDGET_USD", 100.0)
    _batch(clean, MON + AM, list(MORNING))

    write = live.runs.write_json

    def full(path, rec, *a, **kw):                                   # LATEST.json, after the line in batches.jsonl
        if path.name == "LATEST.json":
            raise OSError("disk full")
        return write(path, rec, *a, **kw)
    monkeypatch.setattr(live.runs, "write_json", full)
    with pytest.raises(OSError):
        Fakes().run()
    assert not (live.root() / "unfinished.jsonl").exists()
    assert live.Budget(MON).before == stories.read(live.root() / "batches.jsonl")[0]["usd"] > 0


def test_watch_runs_once_per_new_batch(clean, monkeypatch):
    ran = []
    monkeypatch.setattr(live, "run", lambda b, allow_missing=False: ran.append(b))
    monkeypatch.setattr(live, "done", lambda: ran[-1] if ran else None)
    live.watch(0, once=2)
    assert ran == []                                         # nothing collected yet
    _batch(clean, MON + AM, list(MORNING))
    live.watch(0, once=3)
    assert ran == [MON + AM]

    def fail(b, allow_missing=False):
        raise SystemExit("no Jev score")
    monkeypatch.setattr(live, "run", fail)
    _batch(clean, MON + PM, list(NOON))
    live.watch(0, once=2)                                    # a failed run is logged and tried again; no crash


def test_cli(clean, monkeypatch, capsys):
    with pytest.raises(SystemExit, match="no batch"):
        live.run()                                           # nothing collected yet
    monkeypatch.setattr(live, "run", lambda through, allow_missing: {"batch": through, "allow_missing": allow_missing})
    monkeypatch.setattr("sys.argv", ["processor", "live", "--through", MON + AM, "--allow-missing"])
    cli.main()
    assert json.loads(capsys.readouterr().out) == {"batch": MON + AM, "allow_missing": True}


TUNER = Path(__file__).resolve().parents[2] / "relevance-tuner/src/trade_risk_tuning"


def _tuner(name: str):
    spec = importlib.util.spec_from_file_location(f"tuner_{name}", TUNER / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.skipif(not TUNER.exists(), reason="the relevance tuner is not in this checkout (the image has only the processor)")
def test_the_card_is_the_tuners(clean, monkeypatch):
    """The tuned model was trained on events.render's text: every story row here must carry exactly that card, and
    the fields the tuner's export writes."""
    import sys
    schema = _tuner("schema")
    monkeypatch.setitem(sys.modules, "trade_risk_tuning", type(sys)("trade_risk_tuning"))
    monkeypatch.setitem(sys.modules, "trade_risk_tuning.schema", schema)
    monkeypatch.setitem(sys.modules, "trade_risk_tuning.config", type(sys)("trade_risk_tuning.config"))
    sys.modules["trade_risk_tuning"].config = sys.modules["trade_risk_tuning.config"]
    events = _tuner("events")
    _batch(clean, MON + AM, list(MORNING))
    _batch(clean, MON + PM, list(NOON))
    Fakes().run()
    rows = stories.rows(MON)
    assert {r["category"] for r in rows} == {"policy", "disruption"} and {r["label"] for r in rows} == {
        "relevant", "borderline"}
    f = stories.frame(MON)
    f["day"] = MON
    theirs = {e.id: e for e in events.cards(f)}
    assert list(theirs) == [r["id"] for r in rows]
    for r in rows:
        e = theirs[r["id"]]
        assert r["card"] == events.render(e)
        assert r["countries"] == sorted(e.countries()) and r["stage"] == (e.stage or e.disruption_status)
        export = {"id", "day", "crawl_time", "title", "source", "url", "category", "label", "summary", "sectors",
                  "countries", "hs_codes", "stage", "chokepoint", "dkey", "implementers", "affected", "instrument",
                  "direction", "products", "effective_date", "measure_name", "disruption_type",
                  "disruption_countries", "place", "card"}
        assert set(r) == export | {"available_at", "text_source", "announced_rate"}   # the last never in the card
        for k in ("id", "dkey", "title", "source", "url", "summary", "sectors", "implementers", "affected",
                  "hs_codes", "instrument", "direction", "products", "effective_date", "measure_name",
                  "disruption_type", "disruption_countries", "place"):
            assert r[k] == getattr(e, k), k


def test_pull_copies_the_weeks_missing_batches_oldest_first(clean, monkeypatch, tmp_path):
    from datetime import datetime, timezone

    class Blob:
        def __init__(self, name): self.name = name
        def download_to_filename(self, path): Path(path).write_bytes(b"x")

    class Bucket:
        def __init__(self): self.asked = []
        def list_blobs(self, prefix):
            self.asked.append(prefix)
            names = ["20261130001500", "20261130000000", "20261201000000", "20261129234500"]
            return [Blob(f"clean/gkg/{n}.parquet") for n in names if f"clean/gkg/{n}".startswith(prefix)] + \
                   [Blob(prefix + "notes.txt")]

    monkeypatch.setattr(config, "CLEAN_DIR", tmp_path / "pulled")
    (tmp_path / "pulled").mkdir()
    (tmp_path / "pulled" / "20261130000000.parquet").write_bytes(b"have")
    b = Bucket()
    now = datetime(2026, 12, 1, 0, 20, tzinfo=timezone.utc)      # a Tuesday: the week began on 30 November
    assert live.pull("gs://bucket/clean/gkg", now, b) == ["20261130001500", "20261201000000"]
    assert b.asked == ["clean/gkg/20261130", "clean/gkg/20261201"]
    assert (tmp_path / "pulled" / "20261130000000.parquet").read_bytes() == b"have"
    assert not list((tmp_path / "pulled").glob("*.part"))
    assert live.pull("", now, b) == [] and live.pull("gs://bucket/clean/gkg", now, b) == []


def test_a_late_batch_of_a_closed_earlier_day_does_not_stall_the_live_path(clean):
    """H1. Monday was closed with its noon batch missing and Tuesday went on. Monday's noon batch then arrives late.
    Before the fix every run for Tuesday refused ("batches up to 20261019 were added or changed ...") and `watch`
    retried forever. The run now processes the week again in order, pays only for the new articles, and publishes."""
    _batch(clean, MON + AM, list(MORNING))
    _batch(clean, TUE + AM, [(GRAIN, "d.com")])
    f = Fakes()
    first = f.run(allow_missing=True)                          # Monday whole with its noon batch missing, then Tuesday
    assert first["batch"] == TUE + AM and steps.current(MON)[1]["missing"] == [MON + PM]
    assert [r["title"] for r in stories.read(live.root() / "stories" / f"{MON}.jsonl")] == [TRADE]
    calls = f.calls()

    _batch(clean, MON + PM, list(NOON))                        # the late batch of the closed day
    _batch(clean, TUE + PM, [(PORT.replace("port", "harbour"), "i.com")])
    f.web.titles["i.com"] = PORT.replace("port", "harbour")
    second = f.run(allow_missing=True)
    assert second["batch"] == TUE + PM and live.done() == TUE + PM
    assert steps.current(MON)[1]["missing"] == [] and not steps.week_problems(TUE)
    assert [r["title"] for r in stories.read(live.root() / "stories" / f"{MON}.jsonl")] == [TRADE, PORT, GRAIN]
    assert second["usd_catch_up"] > 0                          # Monday's late articles were judged on the way
    assert f.calls()[0] == calls[0] + 2 and f.calls()[1] == calls[1] + 2     # port and harbour: the grain story was cached
    assert f.jev.calls[TRADE] == 1 and f.gemini.calls[TRADE] == 1
    again = f.run(allow_missing=True)                          # a third run finds nothing to redo
    assert again["calls"] == {"jev": 0, "gemini": 0, "fetches": 0} and again["runs"] == second["runs"]


def test_watch_recovers_from_a_late_batch_of_a_closed_day(clean):
    """H1 through the loop that runs on the VM: the look after the late batch publishes, no manual rerun."""
    _batch(clean, MON + AM, list(MORNING))
    _batch(clean, TUE + AM, [(GRAIN, "d.com")])
    f = Fakes()
    f.run(allow_missing=True)
    _batch(clean, MON + PM, list(NOON))
    _batch(clean, TUE + PM, [(PORT.replace("port", "harbour"), "i.com")])
    f.web.titles["i.com"] = PORT.replace("port", "harbour")
    real = live.run
    live.run = lambda b, allow_missing=False: real(b, allow_missing, jev=f.jev, gemini=f.gemini,
                                                  transport=f.web.transport)
    try:
        live.watch(0, allow_missing=True, once=1)
    finally:
        live.run = real
    assert live.done() == TUE + PM


def test_inputs_changed_reads_content_not_names_only(clean):
    _batch(clean, MON + AM, list(MORNING))
    assert steps.inputs_changed(MON)                           # no run yet
    steps.run_day(MON, allow_missing=True)
    assert not steps.inputs_changed(MON)
    _batch(clean, MON + PM, list(NOON))
    assert steps.inputs_changed(MON)                           # a batch added
    steps.run_day(MON, allow_missing=True)
    assert not steps.inputs_changed(MON)
    (clean / f"{MON + AM}.parquet").write_bytes((clean / f"{MON + PM}.parquet").read_bytes())
    assert steps.inputs_changed(MON)                           # same name, other content

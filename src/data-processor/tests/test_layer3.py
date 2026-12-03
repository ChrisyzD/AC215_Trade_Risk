"""The processor's layer 3 on synthetic batches, a fake web (httpx.MockTransport) and a fake Gemini: one judgments row
per article layer 2 kept, full text or card, the week's fetch log and answer cache, retries of failed fetches and
calls, terminal and fatal outcomes, the strict / allow-unjudged policy, normalisation, the weekly record, and the pins
that tie it to the chosen prompt and settings. Nothing here touches the network."""

import json
import subprocess
import sys
from datetime import timedelta

import httpx
import numpy as np
import pandas as pd
import pytest
from test_layer2 import FakeJev, _batch, _day

from trade_risk_processor import (cli, config, fulltext, gemini, layer3, layer3_vocab, runs, steps, steps_layer2,
                                  steps_layer3)

MON = "20261019"
TRADE = "Tariffs on steel imports rise"          # relevant policy
PORT = "Port strike halts shipping"              # relevant disruption
GRAIN = "Grain exports halted by drought"        # borderline
OIL = "Oil export prices drift"                  # none
BAKERY = "Local bakery wins award"               # layer 2 drops it
STUCK = "Sanction talk on tankers stalls"        # Gemini never answers

BODY = ("{title}. " + "Officials said the change follows months of talks between the two governments and covers a "
        "wide range of goods shipped across the border. Importers said they would review contracts and inventory "
        "plans, while exporters warned of delays at the ports and higher costs for customers. " * 4)


def page(title: str) -> str:
    return (f"<html><head><title>{title}</title><meta property='article:published_time' content='2026-10-19'></head>"
            f"<body><nav>Home | News | Sports | Weather</nav><article><h1>{title}</h1><p>{BODY.format(title=title)}"
            f"</p></article><footer>Copyright</footer></body></html>")


class FakeWeb:
    """By host: ok hosts serve an article page; d.com 404; flaky.com 503 once then ok; down.com always 503;
    blocked.com disallows /news/ in robots.txt. Counts article requests per host."""

    def __init__(self):
        self.hits: dict[str, int] = {}
        self.titles: dict[str, str] = {}
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        if path == "/robots.txt":
            if host == "blocked.com":
                return httpx.Response(200, text="User-agent: *\nDisallow: /news/\n")
            return httpx.Response(404)
        self.hits[host] = self.hits.get(host, 0) + 1
        assert request.headers["user-agent"] == config.FETCH_UA
        if host == "d.com":
            return httpx.Response(404)
        if host == "down.com" or (host == "flaky.com" and self.hits[host] == 1):
            return httpx.Response(503)
        return httpx.Response(200, html=page(self.titles.get(host, "A story")))


ANSWERS = {
    TRADE: {"note": "US tariff on steel", "text_ok": True, "label": "relevant", "category": "policy",
            "borderline_type": None, "sectors": ["metals"], "summary": "The US raised tariffs on steel imports.",
            "policy": {"implementers": ["US"], "affected": ["cn", "UK"], "instrument": "import_barrier",
                       "direction": "restrictive", "stage": "passed", "evidence": "decision", "products": "steel",
                       "hs_codes": ["7208.10", "72"], "effective_date": "2026-11-01", "announced_rate": 25,
                       "measure_name": "Section 232 steel tariffs", "more_measures": False},
            "disruption": None},
    PORT: {"note": "a port strike", "text_ok": True, "label": "relevant", "category": "disruption",
           "borderline_type": None, "sectors": ["all_goods"], "summary": "Dockworkers struck at the port.",
           "policy": None, "disruption": {"disruption_type": "strike", "countries": ["CA"],
                                          "place": "Port of Montreal", "chokepoint": "none", "status": "ongoing"}},
    GRAIN: {"note": "prices only", "text_ok": True, "label": "borderline", "category": "disruption",
            "borderline_type": "price_no_event", "sectors": ["agri_food"], "summary": "Grain prices moved.",
            "policy": None, "disruption": None},
}
NONE = {"note": "markets", "text_ok": True, "label": "none", "category": "none", "borderline_type": None,
        "sectors": [], "summary": None, "policy": None, "disruption": None}


class FakeGemini:
    """Answers by title; counts calls per title; STUCK always fails (a transient error); `fatal` titles raise Fatal;
    `blocked` titles come back blocked."""

    def __init__(self, fatal=(), blocked=()):
        self.calls: dict[str, int] = {}
        self.fatal, self.blocked = set(fatal), set(blocked)
        self.sent: list[dict] = []

    async def __call__(self, st):
        t = st["title"]
        self.calls[t] = self.calls.get(t, 0) + 1
        self.sent.append(st)
        if t in self.fatal:
            raise gemini.Fatal("403 PERMISSION_DENIED")
        if t == STUCK:
            raise RuntimeError("503 UNAVAILABLE")
        usage = {"prompt": 3000, "cached": 1000, "output": 120, "thoughts": 0}
        if t in self.blocked:
            return {"outcome": "blocked", "answer": None, "finish_reason": "SAFETY", "model_version": "fake-1",
                    "usage": usage}
        return {"outcome": "ok", "answer": ANSWERS.get(t, NONE), "finish_reason": "STOP", "model_version": "fake-1",
                "usage": usage}


@pytest.fixture
def clean(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "CLEAN_DIR", tmp_path / "clean/gkg")
    monkeypatch.setattr(config, "OUT_DIR", tmp_path / "processed/layer1")
    monkeypatch.setattr(config, "OUT2_DIR", tmp_path / "processed/layer2")
    monkeypatch.setattr(config, "OUT3_DIR", tmp_path / "processed/layer3")
    monkeypatch.setattr(config, "BATCH_MINUTES", 720)
    monkeypatch.setattr(config, "JEV_RETRY_WAIT_S", 0.0)
    monkeypatch.setattr(config, "LLM_RETRY_WAIT_S", 0.0)
    (tmp_path / "clean/gkg").mkdir(parents=True)
    return tmp_path / "clean/gkg"


def _upstream(clean, rows, web=None):
    """Layer 1 and layer 2 (fake Jev) on one Monday; rows are (title, host). The web serves each host's title."""
    _day(clean, MON, list(rows))
    steps.run_day(MON, allow_missing=True)
    steps_layer2.run_day(MON, call=FakeJev())
    if web is not None:
        web.titles |= {host: title for title, host in rows}


ROWS = ((TRADE, "a.com"), (BAKERY, "b.com"), (PORT, "c.com"), (GRAIN, "d.com"), (OIL, "e.com"))


def _judgments(day=MON):
    return pd.read_parquet(steps_layer3.current(day)[0] / "judgments.parquet")


def test_pinned_prompt_model_and_settings():
    # Changing a prompt, its schema, a call setting or the post-processing breaks these: evaluate the change
    # (experiments/layer3) first, then update the pins in config
    assert config.LAYER3_PROFILE == "quality"                       # the default: the profile the test week accepted
    assert layer3.fingerprint() == config.LAYER3_FINGERPRINT and layer3.PROMPT.NAME == config.LAYER3_PROMPT
    assert {n: layer3.profile_fingerprint(n) for n in config.LAYER3_PROFILES} == {
        n: p["fingerprint"] for n, p in config.LAYER3_PROFILES.items()} == {"quality": "bab11a8108d2",
                                                                             "economy": "a00e2202a943",
                                                                             "quality-3.7": "c253ad3476d7"}
    assert layer3.normalise_source() == config.LAYER3_NORMALISE_SOURCE
    assert layer3.settings() == {"model": "gemini-3.8-flash", "thinking": "LOW", "temperature": 0.0,
                                 "max_output_tokens": 1024, "safety": "off", "text_cap": 8000,
                                 "min_text_chars": 500}


def test_the_economy_profile_is_one_switch_away():
    code = ("from trade_risk_processor import config, layer3; "
            "assert (config.LLM_MODEL, config.LLM_THINKING, layer3.PROMPT.NAME) == "
            "('gemini-3.5-flash-lite', 'MINIMAL', 'v2'); assert layer3.fingerprint() == config.LAYER3_FINGERPRINT")
    subprocess.run([sys.executable, "-c", code], check=True, env={**__import__("os").environ,
                                                                    "LAYER3_PROFILE": "economy"})
    bad = subprocess.run([sys.executable, "-c", "import trade_risk_processor.config"], capture_output=True, text=True,
                         env={**__import__("os").environ, "LAYER3_PROFILE": "cheapest"})
    assert bad.returncode != 0 and "one of quality, economy, quality-3.7" in bad.stderr


def test_vocab_matches_layer2_and_the_labels():
    from trade_risk_processor.jev_lab.questions import v2_scope
    from trade_risk_processor.layer1_eval import label
    assert layer3_vocab.SECTORS == tuple(v2_scope.QUESTIONS["sector"].criteria)
    assert layer3_vocab.STAGES == (*[s for s in v2_scope.QUESTIONS["stage"].criteria if s != "not_applicable"],
                                   "unknown")
    assert layer3_vocab.EVIDENCE == tuple(v2_scope.QUESTIONS["evidence"].criteria)
    assert layer3_vocab.LABELS == label.FIELDS["label"] and layer3_vocab.CATEGORIES == label.FIELDS["category"]
    assert len(layer3_vocab.ISO2) == 250 and {"GB", "CN", "JP", "AU", "XK"} <= layer3_vocab.ISO2
    assert "UK" not in layer3_vocab.ISO2 and "EU" not in layer3_vocab.ISO2


def test_one_row_per_kept_article(clean):
    web, gem = FakeWeb(), FakeGemini()
    _upstream(clean, ROWS, web)
    m = steps_layer3.run_day(MON, call=gem, transport=web.transport)
    J = _judgments()
    S = pd.read_parquet(steps_layer2.current(MON)[0] / "scores.parquet")
    assert J["GKGRECORDID"].tolist() == S.loc[S["kept"], "GKGRECORDID"].tolist() and len(J) == 4    # no bakery
    assert list(J.columns) == list(layer3.JUDGMENTS)
    assert J["label"].tolist() == ["relevant", "relevant", "borderline", "none"]
    assert J["category"].tolist() == ["policy", "disruption", "disruption", "none"]
    assert J["relevant"].tolist() == [True, True, False, False] and (J["judge_status"] == "ok").all()
    assert J["text_source"].tolist() == ["full_text", "full_text", "gkg_card", "full_text"]   # d.com: 404
    assert J["fetch_status"].tolist() == ["ok", "ok", "http_error", "ok"]
    t = J.iloc[0]
    assert (list(t["implementers"]), list(t["affected"]), list(t["hs_codes"])) == (["US"], ["CN", "GB"], ["7208", "72"])
    assert t["stage"] == "passed" and t["effective_date"] == "2026-11-01" and list(t["repairs"]) == [
        "hs_codes: '7208.10' cut to 7208"]
    assert t["announced_rate"] == 25.0 and J["announced_rate"].iloc[1:].isna().all()   # policy rows only
    assert pd.isna(t["disruption_type"]) and J.iloc[1]["place"] == "Port of Montreal"
    assert list(J.iloc[1]["disruption_countries"]) == ["CA"] and pd.isna(J.iloc[1]["instrument"])
    assert J.iloc[2]["borderline_type"] == "price_no_event" and pd.isna(J.iloc[3]["summary"])
    assert (J["available_at"] >= J["judged_at"]).all() and (J["available_at"] >= J["crawl_time"]).all()
    assert (J["available_at"] == J[["crawl_time", "fetched_at", "judged_at"]].max(axis=1)).all()
    assert J["model"].eq("gemini-3.8-flash").all() and J["model_version"].eq("fake-1").all()
    assert m["counts"] | {} == {"articles": 4, "judged": 4, "unjudged": 0, "blocked": 0, "invalid": 0, "relevant": 2,
                                "by_label": {"relevant": 2, "borderline": 1, "none": 1},
                                "by_category": {"policy": 1, "disruption": 1},
                                "by_borderline_type": {"price_no_event": 1},
                                "by_text_source": {"full_text": 3, "gkg_card": 1}, "text_not_ok": 0, "repaired": 1}
    assert m["prompt"]["fingerprint"] == config.LAYER3_FINGERPRINT and m["prompt"]["name"] == "v5"
    assert m["layer2"]["run_id"] == steps_layer2.current(MON)[1]["run_id"] and m["layer2"]["kept"] == 4
    assert m["llm"]["new_calls"] == 4 and m["llm"]["tokens"] == {"in": 12000, "cached": 4000, "out": 480, "thought": 0}
    assert m["llm"]["new_usd"] == pytest.approx(layer3.usd("gemini-3.8-flash", 12000, 4000, 480, 0), abs=1e-4)
    assert json.loads((steps_layer3.current(MON)[0] / "manifest.json").read_text()) == m
    T = pd.read_parquet(steps_layer3.current(MON)[0] / "texts.parquet")
    assert T["url"].tolist() == [f"https://{h}/news/{MON}000000-{i}-trade-story.html" for i, h in
                                 ((0, "a.com"), (2, "c.com"), (3, "d.com"), (4, "e.com"))]
    assert T["text"].iloc[0].startswith(TRADE) and pd.isna(T["text"].iloc[2]) and T["http_status"].iloc[2] == 404


def test_input_is_full_text_or_card(clean, monkeypatch):
    monkeypatch.setattr(config, "TEXT_CAP", 600)
    web, gem = FakeWeb(), FakeGemini()
    _upstream(clean, ((TRADE, "a.com"), (GRAIN, "d.com")), web)
    steps_layer3.run_day(MON, call=gem, transport=web.transport)
    full, card = sorted(gem.sent, key=lambda s: s["title"] != TRADE)
    assert set(full) == {"title", "source", "date", "url_words", "text"} and len(full["text"]) == 600
    assert full["text"].startswith(TRADE) and full["date"] == "2026-10-19" and full["source"] == "a.com"
    assert set(card) == {"title", "source", "date", "url_words", "locations", "organizations"}
    assert card["locations"] == ["United States", "Shanghai, China"]          # names, never the FIPS codes
    assert "</article>" in layer3.PROMPT.render(full) and "Text: not available." in layer3.PROMPT.render(card)


def test_unchanged_rerun_keeps_the_run(clean):
    web, gem = FakeWeb(), FakeGemini()
    _upstream(clean, ROWS, web)
    first = steps_layer3.run_day(MON, call=gem, transport=web.transport)
    hits, calls = dict(web.hits), dict(gem.calls)
    again = steps_layer3.run_day(MON, call=gem, transport=web.transport)
    assert again == first and web.hits == hits and gem.calls == calls        # d.com's 404 is final: not refetched
    p = steps_layer3.plan(MON, MON)
    assert p["to_call"] == 0 and p["to_fetch"] == 0 and p["days"][MON]["cached"] == 4


def test_answers_are_cached_per_prompt_and_model(clean, monkeypatch):
    web, gem = FakeWeb(), FakeGemini()
    _upstream(clean, ((TRADE, "a.com"), (PORT, "c.com")), web)
    first = steps_layer3.run_day(MON, call=gem, transport=web.transport)
    cache = config.DATA_DIR / first["llm"]["cache"]
    ident = layer3.cache_identity()
    assert cache == config.OUT3_DIR / "llm" / f"{ident['fingerprint']}-{ident['model']}" / MON / f"{MON}.jsonl"
    lines = [json.loads(x) for x in cache.read_text().splitlines()]
    assert all((x["prompt"], x["fingerprint"], x["model"], x["backend"], x["outcome"]) ==
               ("v5", config.LAYER3_FINGERPRINT, "gemini-3.8-flash", "fake", "ok") for x in lines)
    monkeypatch.setattr(config, "LAYER3_NORMALISE_SOURCE", "x")   # nothing of the call changes: a new run, no calls
    monkeypatch.setattr(layer3, "normalise_source", lambda: "x")
    assert steps_layer3.run_day(MON, call=gem, transport=web.transport)["llm"]["new_calls"] == 0
    monkeypatch.setattr(layer3.PROMPT, "INSTRUCTIONS", layer3.PROMPT.INSTRUCTIONS + "\nBe brief.")
    assert layer3.fingerprint() != config.LAYER3_FINGERPRINT
    changed = steps_layer3.run_day(MON, call=gem, transport=web.transport)
    assert changed["llm"]["cached"] == 0 and changed["llm"]["new_calls"] == 2 and gem.calls == {TRADE: 2, PORT: 2}
    monkeypatch.setattr(config, "LLM_MODEL", "gemini-3.5-flash-lite")
    other = steps_layer3.run_day(MON, call=gem, transport=web.transport)
    assert other["llm"]["new_calls"] == 2 and other["prompt"]["model"] == "gemini-3.5-flash-lite"
    assert _judgments()["model"].eq("gemini-3.5-flash-lite").all()
    assert len(cache.read_text().splitlines()) == 2                         # the first answers are kept, not reused


def test_a_failed_fetch_is_retried_and_a_new_text_is_a_new_run(clean):
    web, gem = FakeWeb(), FakeGemini()
    _upstream(clean, ((TRADE, "flaky.com"), (PORT, "down.com"), (GRAIN, "d.com")), web)
    first = steps_layer3.run_day(MON, call=gem, transport=web.transport)
    assert _judgments()["text_source"].tolist() == ["gkg_card"] * 3
    second = steps_layer3.run_day(MON, call=gem, transport=web.transport)   # flaky works now; down.com still 503
    assert second["run_id"] != first["run_id"] and second["input_fingerprint"] != first["input_fingerprint"]
    assert _judgments()["text_source"].tolist() == ["full_text", "gkg_card", "gkg_card"]
    assert gem.calls == {TRADE: 2, PORT: 1, GRAIN: 1}                        # only the new input is asked
    assert web.hits == {"flaky.com": 2, "down.com": 2, "d.com": 1}          # a 404 is final
    log_file = steps_layer3.text_dir(MON) / f"{MON}.jsonl"
    before = log_file.read_text()
    steps_layer3.run_day(MON, call=gem, transport=web.transport)             # third and last attempt for down.com
    assert web.hits["down.com"] == 3 and web.hits["flaky.com"] == 2          # an ok URL is never fetched again
    assert log_file.read_text().startswith(before)                           # the log only grows
    steps_layer3.run_day(MON, call=gem, transport=web.transport)
    assert web.hits["down.com"] == 3                                         # FETCH_MAX_ATTEMPTS reached


def test_no_fetch_after_the_retry_window(clean):
    web, gem = FakeWeb(), FakeGemini()
    _upstream(clean, ((PORT, "down.com"),), web)
    steps_layer3.run_day(MON, call=gem, transport=web.transport)
    later = fulltext.now() + timedelta(hours=config.FETCH_RETRY_WINDOW_H + 1)
    steps_layer3.run_day(MON, call=gem, transport=web.transport, at=later)
    assert web.hits["down.com"] == 1 and gem.calls == {PORT: 1}


def test_strict_by_default_and_allow_unjudged(clean):
    web, gem = FakeWeb(), FakeGemini()
    _upstream(clean, ((TRADE, "a.com"), (STUCK, "c.com")), web)
    with pytest.raises(SystemExit, match="1 of 2 articles have no Gemini answer after 3 passes"):
        steps_layer3.run_day(MON, call=gem, transport=web.transport)
    assert gem.calls[STUCK] == config.LLM_PASSES and gem.calls[TRADE] == 1
    assert steps_layer3.current(MON) is None and runs.history(steps_layer3.day_dir(MON)) == []
    m = steps_layer3.run_day(MON, allow_unjudged=True, call=gem, transport=web.transport)
    assert m["allow_unjudged"] and m["counts"]["unjudged"] == 1 and m["counts"]["judged"] == 1
    stuck = _judgments().iloc[1]
    assert stuck["judge_status"] == "failed" and pd.isna(stuck["relevant"]) and pd.isna(stuck["label"])
    assert any("without a Gemini answer" in a for a in steps_layer3.week_record(MON)["alerts"])


def test_blocked_answers_are_cached_and_published(clean):
    web, gem = FakeWeb(), FakeGemini(blocked={PORT})
    _upstream(clean, ((TRADE, "a.com"), (PORT, "c.com")), web)
    m = steps_layer3.run_day(MON, call=gem, transport=web.transport)
    J = _judgments()
    assert J["judge_status"].tolist() == ["ok", "blocked"] and pd.isna(J.iloc[1]["relevant"])
    assert m["counts"]["blocked"] == 1 and m["counts"]["unjudged"] == 0
    steps_layer3.run_day(MON, call=gem, transport=web.transport)
    assert gem.calls[PORT] == 1                                              # never asked again


def test_a_fatal_error_stops_the_day_at_once(clean, monkeypatch):
    monkeypatch.setattr(config, "LLM_CHUNK", 1)
    web, gem = FakeWeb(), FakeGemini(fatal={TRADE, PORT})
    _upstream(clean, ((TRADE, "a.com"), (PORT, "c.com")), web)
    with pytest.raises(SystemExit, match="Gemini rejected the request .*403"):
        steps_layer3.run_day(MON, call=gem, transport=web.transport)
    assert sum(gem.calls.values()) == 1                                      # one call, then the day stops
    assert steps_layer3.current(MON) is None and runs.history(steps_layer3.day_dir(MON)) == []


def test_runaway_guard(clean, monkeypatch):
    web, gem = FakeWeb(), FakeGemini()
    _upstream(clean, ROWS, web)
    monkeypatch.setattr(config, "LLM_MAX_NEW_CALLS_PER_DAY", 3)
    with pytest.raises(SystemExit, match="4 new Gemini calls, more than LLM_MAX_NEW_CALLS_PER_DAY"):
        steps_layer3.run_day(MON, call=gem, transport=web.transport)
    assert gem.calls == {}


def test_needs_layer2_and_refuses_stale_layer2(clean):
    web = FakeWeb()
    with pytest.raises(SystemExit, match="layer 2 has not processed 20261019"):
        steps_layer3.run_day(MON, call=FakeGemini(), transport=web.transport)
    _upstream(clean, ((TRADE, "a.com"),), web)
    _batch(clean, f"{MON}120000", [(PORT, "c.com")])                         # a backfilled batch
    steps.run_day(MON, allow_missing=True)                                   # layer 1 reruns Monday on it
    with pytest.raises(SystemExit, match="layer 1 changed since layer 2 processed it"):
        steps_layer3.run_day(MON, call=FakeGemini(), transport=web.transport)
    steps_layer2.run_day(MON, call=FakeJev())
    p = steps_layer2.current(MON)[0] / "scores.parquet"
    pd.read_parquet(p).iloc[:0].to_parquet(p, index=False)
    with pytest.raises(SystemExit, match="differs from its manifest"):
        steps_layer3.run_day(MON, call=FakeGemini(), transport=web.transport)


def test_a_new_layer2_run_with_the_same_kept_set_is_not_stale(clean, monkeypatch):
    web, gem = FakeWeb(), FakeGemini()
    _upstream(clean, ROWS, web)
    first = steps_layer3.run_day(MON, call=gem, transport=web.transport)
    monkeypatch.setattr(config, "THRESHOLD_VERSION", "test")                 # layer 2 writes a new run, same kept set
    steps_layer2.run_day(MON, call=FakeJev())
    assert not steps_layer3.stale(MON, first)
    again = steps_layer3.run_day(MON, call=gem, transport=web.transport)
    assert again["run_id"] == first["run_id"]


def test_normalise():
    a = {"note": " n ", "text_ok": True, "label": "relevant", "category": "policy", "borderline_type": "other",
         "sectors": ["metals", "metals", "energy_fuel", "machinery", "other"], "summary": "s",
         "policy": {"implementers": ["us", "EU", "XX", "UK"], "affected": ["ALL", "CN"], "instrument": "sanctions",
                    "direction": "restrictive", "stage": "rumor", "evidence": "signal", "products": " oil ",
                    "hs_codes": ["2709", "270900", "7", "77", "9999", "01"], "effective_date": "2026-02-30",
                    "measure_name": None, "more_measures": True},
         "disruption": {"disruption_type": "strike", "countries": [], "place": None, "chokepoint": "none",
                        "status": "ongoing"}}
    out, rep = layer3.normalise(a)
    assert out["implementers"] == ["US", "EU", "GB"] and out["affected"] == ["ALL"] and out["products"] == "oil"
    assert out["hs_codes"] == ["2709", "01"] and out["effective_date"] is None and out["note"] == "n"
    assert out["sectors"] == ["metals", "energy_fuel", "machinery"] and out["borderline_type"] is None
    assert out["disruption_type"] is None and out["disruption_countries"] is None
    assert rep == ["borderline_type dropped", "sectors: cut to 3", "implementers: dropped 'XX'",
                   "affected: ALL with other codes", "hs_codes: '270900' cut to 2709", "hs_codes: dropped '7'",
                   "hs_codes: dropped '77'", "hs_codes: dropped '9999'", "effective_date: dropped '2026-02-30'",
                   "disruption fields dropped"]
    none = layer3.normalise(NONE | {"category": "policy", "sectors": ["metals"], "summary": "x"})
    assert none[0]["category"] == "none" and none[0]["sectors"] == [] and none[0]["summary"] is None
    assert none[1] == ["category policy dropped (label none)", "sectors and summary dropped (label none)"]
    b = layer3.normalise(ANSWERS[GRAIN] | {"borderline_type": None})
    assert b[0]["borderline_type"] == "other" and b[1] == ["borderline_type missing: other"]
    assert layer3.normalise(ANSWERS[TRADE] | {"policy": None})[1] == ["policy fields missing"]
    assert layer3.problem({"label": "relevant", "category": "none"}) and not layer3.problem(ANSWERS[TRADE])
    assert layer3._date("2026-11", []) == "2026-11" and layer3._date("2026-13", []) is None
    rep = []
    assert [layer3._rate(v, rep) for v in (25, "12.5%", 0, None, "", -3, 1500, "high")] == [
        25.0, 12.5, 0.0, None, None, None, None, None]                  # 0: duty-free access under a trade deal
    assert rep == ["announced_rate: dropped -3", "announced_rate: dropped 1500", "announced_rate: dropped 'high'"]
    pol = ANSWERS[TRADE] | {"policy": ANSWERS[TRADE]["policy"] | {"announced_rate": None}}
    assert layer3.normalise(pol)[0]["announced_rate"] is None


def test_v5_is_v1_plus_the_announced_rate():
    """Step 5 of docs/official-verification/PLAN.md: one bullet and one schema field; v1's labels rules untouched."""
    from trade_risk_processor import layer3_prompts
    v1, v5 = layer3_prompts.load("v1"), layer3_prompts.load("v5")
    assert v5.INSTRUCTIONS.replace(v5.RATE_RULE, "") == v1.INSTRUCTIONS
    p1 = v1.Answer.model_json_schema()["$defs"]["Policy"]["properties"]
    p5 = v5.Answer.model_json_schema()["$defs"]["Policy"]["properties"]
    assert list(p5) == [*list(p1)[:9], "announced_rate", *list(p1)[9:]]
    assert {k: v for k, v in p5.items() if k != "announced_rate"} == p1
    assert v5.render is v1.render and v5.Disruption is v1.Disruption


def test_usd():
    assert layer3.usd("gemini-3.5-flash-lite", 3000, 1000, 100, 50) == pytest.approx(
        (2000 * 0.30 + 1000 * 0.03 + 150 * 2.50) / 1e6)
    assert layer3.usd("fake", 3000, 0, 100, 0) == 0.0


def test_week_record_and_alerts(clean, monkeypatch):
    web, gem = FakeWeb(), FakeGemini()
    _upstream(clean, ROWS, web)
    steps_layer3.run_day(MON, call=gem, transport=web.transport)
    w = json.loads(steps_layer3.weekly_path(MON).read_text())
    assert w["days_processed"] == [MON] and not w["complete"] and w["alerts"] == []
    assert w["articles"] == 4 and w["full_text_share"] == 0.75 and w["fetch_status"] == {"ok": 3, "http_error": 1}
    assert w["label_shares"] == {"borderline": 0.25, "none": 0.25, "relevant": 0.5}
    assert w["relevant_category_shares"] == {"disruption": 0.5, "policy": 0.5}
    assert w["model_versions"] == ["fake-1"] and w["fingerprints"] == [config.LAYER3_FINGERPRINT]
    monkeypatch.setattr(config, "FETCH_OK_MIN_SHARE", 0.9)
    monkeypatch.setattr(config, "WEEK_BUDGET_USD", 0.0)
    monkeypatch.setattr(steps_layer3, "ALERT_MIN_ARTICLES", 1)
    alerts = steps_layer3.week_record(MON)["alerts"]
    assert any("full text for 75%" in a for a in alerts) and any("above $0.00" in a for a in alerts)


def test_cli_plan_fetches_and_calls_nothing(clean, monkeypatch, capsys):
    _upstream(clean, ROWS)
    monkeypatch.setattr(sys, "argv", ["processor", "layer3", f"{MON}000000", f"{MON}120000", "--plan"])
    monkeypatch.setattr(fulltext, "fetch_all", lambda *a, **k: pytest.fail("--plan must not fetch"))
    monkeypatch.setattr(gemini, "_gemini_calls", lambda *a, **k: pytest.fail("--plan must not call Gemini"))
    cli.main()
    out = json.loads(capsys.readouterr().out)
    assert out["to_call"] == 4 and out["to_fetch"] == 4 and out["days"][MON]["articles"] == 4
    price = config.PRICES["gemini-3.8-flash"]
    assert (price["in"], price["cached_in"], price["out"]) == (1.50, 0.15, 7.50)      # standard online, not batch
    assert out["usd"] == round(4 * (config.TOKENS_IN_PER_CALL * 1.50 + config.TOKENS_OUT_PER_CALL * 7.50) / 1e6, 2)
    assert not steps_layer3.day_dir(MON).exists()


def test_the_processor_does_not_load_the_sdks_or_the_evaluations():
    code = ("import sys, trade_risk_processor.cli; "
            "assert not {m for m in sys.modules if m.startswith(('google.genai', 'trafilatura', "
            "'trade_risk_processor.layer3_eval', 'trade_risk_processor.layer2_eval'))}")
    subprocess.run([sys.executable, "-c", code], check=True)


def test_shares_and_usage_helpers():
    assert layer3.shares(pd.Series(["a", "b", "a", None])) == {"a": 2 / 3, "b": 1 / 3}
    assert layer3.add_usage(layer3.zero_usage(), {"prompt": 2, "output": np.int64(3)}) == {
        "prompt": 2, "cached": 0, "output": 3, "thoughts": 0}


def test_the_evaluations_input_is_productions(clean, tmp_path):
    """layer3_eval builds Gemini's input from the frozen frame; production from layer 1's articles. The same article
    with the same fetch attempt must give the same input, so the evaluation asked exactly what production asks."""
    from trade_risk_processor.layer1_eval import frame
    from trade_risk_processor.layer3_eval import config as l3c
    _upstream(clean, ROWS)
    out = tmp_path / "frame.parquet"
    frame.build(MON, clean, out, allow_missing=True)
    F = pd.read_parquet(out).set_index("GKGRECORDID")
    f, _ = steps_layer3.articles(MON)
    attempt = {"status": "ok", "text": "Body " * 200, "attempt_at": "2026-10-19T12:00:00+00:00"}
    texts = {g: (attempt if i % 2 else None) for i, g in enumerate(f["GKGRECORDID"])}   # half text, half card
    ours = layer3.states(f, texts)
    theirs = layer3.states(F.loc[f["GKGRECORDID"], [c for c in l3c.FRAME_COLUMNS if c != "GKGRECORDID"]]
                           .reset_index(), texts)
    assert ours == theirs and len(ours) == 4
    assert {"text" in s for s in ours} == {True, False}


def test_mentions_us():
    assert layer3.mentions_us("US raises tariffs on steel", None, None)
    assert layer3.mentions_us("Trump signs order", None, None) and layer3.mentions_us("U.S. Commerce Finds Dumping", None, None)
    assert layer3.mentions_us("Malaysia, Indonesia Dumping Fatty Acids, Commerce Finds", None, None)
    assert not layer3.mentions_us("Latin America's exports rise", None, None)
    assert not layer3.mentions_us("Give us a break on rice duties", None, None)          # the pronoun
    assert layer3.mentions_us("Rice duties", "4#Houston, Texas, United States#US#USTX#29.7#-95.3#1", None)
    assert not layer3.mentions_us("Rice duties", "1#Australia#AS#AS#-25#135#AS", "world trade organization")
    assert layer3.mentions_us("Rice duties", None, "reuters;us department of commerce")


def test_the_us_policy_input_sends_only_us_policy_articles(clean, monkeypatch):
    """LAYER3_INPUT=us_policy (the backfill): layer 3 reads only the kept articles that layer 2 calls policy and that
    mention the US; the run records the mode and the rule, and --plan follows it."""
    class Categories(FakeJev):     # strikes and droughts are disruptions here, the rest as FakeJev says
        async def __call__(self, st, qs):
            a, n, model = await super().__call__(st, qs)
            if any(w in st.get("title", "").lower() for w in ("strike", "drought")):
                p = {"policy": 0.1, "disruption": 0.8, "none": 0.1}
                a["category"] = {"choice": "disruption", "confidence": 0.8, "probabilities": p}
            return a, n, model

    from test_layer2 import _batch
    _batch(clean, f"{MON}000000", [(TRADE, "a.com"), (PORT, "c.com"), (GRAIN, "d.com"), (OIL, "e.com")])
    f = clean / f"{MON}000000.parquet"
    rows = pd.read_parquet(f)
    rows.loc[rows["title"] == OIL, "Locations"] = "1#China#CH#CH#35#105#CH"      # no US anywhere
    rows.to_parquet(f, index=False)
    _batch(clean, f"{MON}120000", [])
    steps.run_day(MON, allow_missing=True)
    steps_layer2.run_day(MON, call=Categories())
    web, gem = FakeWeb(), FakeGemini()
    web.titles |= {"a.com": TRADE, "c.com": PORT, "d.com": GRAIN, "e.com": OIL}
    monkeypatch.setattr(config, "LAYER3_INPUT", "us_policy")
    plan = steps_layer3.plan(MON, MON)
    assert plan["input"]["mode"] == "us_policy" and plan["days"][MON]["articles"] == 1
    m = steps_layer3.run_day(MON, call=gem, transport=web.transport)
    assert len(_judgments()) == 1 and m["counts"]["articles"] == 1 and m["layer2"]["kept"] == 4
    assert m["input"]["mode"] == "us_policy" and m["input"]["articles"] == 1 and len(m["input"]["rule_sha256"]) == 12
    assert gem.calls == {TRADE: 1}                                    # only the US policy article was sent
    monkeypatch.setattr(config, "LAYER3_INPUT", "all")                # the live path: every kept article, a new run
    m2 = steps_layer3.run_day(MON, call=gem, transport=web.transport)
    assert m2["counts"]["articles"] == 4 and m2["input"] == {"mode": "all", "articles": 4,
                                                              "articles_sha256": m2["input"]["articles_sha256"]}
    assert m2["run_id"] != m["run_id"]

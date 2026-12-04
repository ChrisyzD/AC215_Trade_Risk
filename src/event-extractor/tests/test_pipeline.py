# ruff: noqa: F811  the imported fixtures are test parameters by design
"""Layer 3 -> event mentions end to end, offline, on a layer-3 day on disk (layer3_fixture): one `day` call routes the
articles to both extractors (fake model), and unifies them into one schema-checked table with stable ids and
provenance. A second call is answered from the cache (nothing sent) and keeps every run; the CLI runs the same day
cache-only. Also: pins (both dir conventions, tampering refused) and the OpenAI-compatible fallback transport."""

import json

import httpx
import pandas as pd
import pyarrow.parquet as pq
import pytest
from test_disruption import answer as d_answer, dev
from test_event_extraction import FakeClient, answer as p_answer, ev
from test_inputs import L3, data  # noqa: F401  fixture used by name

from trade_risk_event_extractor import cli, config, llm, pins, pipeline, runs, schema

TRADE, TALKS, PORT, STORM = list(L3.ROWS)[:4]
ANSWERS = {TRADE: [p_answer(ev())], TALKS: [p_answer(reason="no policy event")], PORT: [d_answer(dev())],
           STORM: [d_answer(reason="a forecast, nothing happened")]}


def _day(data, client, live=True):
    return pipeline.day(L3.MON, live=live, events_dir=data / "events", gold_dir=data / "no_gold",
                        cache_dir=data / "cache", client_factory=lambda: client, sleep=lambda s: None)


def test_one_layer3_day_becomes_one_unified_event_mention_table(data):
    fake = FakeClient(ANSWERS)
    out = _day(data, fake)
    assert len(fake.calls) == 4                                   # every eligible A/B/D/E article, once
    d, m = runs.current(data / "events/l3_event" / L3.MON / "event_mentions")
    assert pq.read_schema(d / "event_mentions.parquet").equals(schema.EVENT_MENTIONS)
    U = pd.read_parquet(d / "event_mentions.parquet").set_index("title")
    assert U["event_type"].to_dict() == {TRADE: "policy", PORT: "disruption"}
    assert U.loc[TRADE, "mention_id"].endswith(":m00") and U.loc[PORT, "mention_id"].endswith(":d00")
    assert U.loc[PORT, "disruption_type"] == "strike" and pd.isna(U.loc[TRADE, "disruption_type"])
    assert set(U["model"]) == {config.LLM["model"]} and set(U["prompt_version"]) == {"extract-v2",
                                                                                      "extract-disruption-v1"}
    assert {s["event_type"] for s in m["sources"]} == {"policy", "disruption"} and "limitations" not in m
    assert out["counts"]["by_type"] == {"policy": 1, "disruption": 1}
    for scope, tiers in pipeline.TIERS.items():                  # each extractor saw only its own tiers
        R = pd.read_parquet(runs.current(data / "events/l3_event" / L3.MON / (
            "llm_extraction" if scope == "policy" else "llm_extraction_disruption"))[0] / "article_results.parquet")
        assert len(R) == 2 and set(R["status"]) <= {"ok", "no_events"}, (scope, tiers)

    again = FakeClient({})                                        # answered from the cache: nothing is sent
    out2 = _day(data, again, live=False)
    assert again.calls == [] and out2["event_mentions_run"] == out["event_mentions_run"]
    assert out2["extraction_runs"] == out["extraction_runs"]      # same inputs: every run kept, ids stable


def test_the_cli_runs_a_cached_day_and_checks_pins(data, monkeypatch, capsys, tmp_path):
    _day(data, FakeClient(ANSWERS))
    monkeypatch.setattr(config, "LLM_CACHE_DIR", data / "cache")
    monkeypatch.setattr(config, "GOLD_DIR", data / "no_gold")
    cli.main(["day", L3.MON])                                     # no --live: cache only
    assert json.loads(capsys.readouterr().out)["counts"]["mentions"] == 2
    p = tmp_path / "pins.json"
    pins.write(p, {L3.MON: data / "events/l3_event" / L3.MON / "llm_extraction_disruption"}, data_dir=data)
    cli.main(["pins", "check", str(p)])
    assert json.loads(capsys.readouterr().out)[L3.MON]["ok"]


def test_pins_accept_both_dir_conventions_and_refuse_tampering(data, monkeypatch, tmp_path):
    _day(data, FakeClient(ANSWERS))
    folder = data / "events/l3_event" / L3.MON / "llm_extraction_disruption"
    p = tmp_path / "pins.json"
    pin = pins.write(p, {L3.MON: folder}, data_dir=data)[L3.MON]
    assert pin["dir"] == f"events/l3_event/{L3.MON}/llm_extraction_disruption"        # canonical: under the data dir
    with pytest.raises(SystemExit, match="never overwritten"):
        pins.write(p, {L3.MON: folder}, data_dir=data)
    monkeypatch.setattr(config, "REPO_ROOT", data.parent)        # an older pin: relative to the repository root
    old = tmp_path / "old.json"
    old.write_text(json.dumps({L3.MON: pin | {"dir": f"{data.name}/{pin['dir']}"}}))
    assert pins.read(old, data_dir=data)[L3.MON][1]["run_id"] == pin["run_id"] == pins.read(p, data_dir=data)[L3.MON][1]["run_id"]
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({L3.MON: pin | {"manifest_sha256": "0" * 64}}))
    with pytest.raises(SystemExit, match="does not hash"):
        pins.read(bad, data_dir=data)
    with pytest.raises(SystemExit, match="neither under"):
        pins.resolve("events/nowhere", data_dir=data)


def _openapi(handler) -> llm.OpenAPIClient:
    c = object.__new__(llm.OpenAPIClient)                        # no credentials: the transport only
    c.http = httpx.Client(transport=httpx.MockTransport(handler))
    c.endpoint, c.min_interval_s, c._last = "https://example.test/chat/completions", 0.0, 0.0

    class Creds:
        valid, token = True, "t"

    import threading
    c._creds, c._mu = Creds(), threading.Lock()
    return c


def test_the_fallback_transport_sends_the_scope_schema_and_reads_usage():
    from trade_risk_event_extractor import disruption

    sent = []

    def ok(req):
        sent.append(json.loads(req.content))
        return httpx.Response(200, json={"model": "m-1", "id": "r1", "choices": [{
            "message": {"content": "{}"}, "finish_reason": "length"}], "usage": {
            "prompt_tokens": 10, "completion_tokens": 5, "completion_tokens_details": {"reasoning_tokens": 3}}})

    s = config.FALLBACK_MODELS["deepseek"]
    r = _openapi(ok).generate("sys", "prompt", disruption.LLMExtraction, s)
    body = sent[0]
    assert body["model"] == s["model"] and body["reasoning_effort"] == "high" and body["seed"] == s["seed"]
    assert body["response_format"]["json_schema"]["schema"] == disruption.LLMExtraction.model_json_schema()
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert r["finish_reason"] == "MAX_TOKENS" and r["usage"]["thinking_tokens"] == 3 and r["model_version"] == "m-1"
    with pytest.raises(llm.StatusError) as e:
        _openapi(lambda req: httpx.Response(429, text="quota")).generate("s", "p", disruption.LLMExtraction, s)
    assert e.value.code == 429 and llm.retryable(e.value) and 429 in llm.NOT_BILLED

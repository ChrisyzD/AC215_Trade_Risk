"""The Gemini client for layer 3 without the network: how the client is built (Vertex AI with the quota project, the
API key as fallback), the call settings, how a response becomes an outcome, retries, and the cache lines."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from trade_risk_processor import config, gemini, layer3

GOOD = {"note": "n", "text_ok": True, "label": "none", "category": "none", "borderline_type": None, "sectors": [],
        "summary": None, "policy": None, "disruption": None}


def _resp(text=None, finish="STOP", block=None, candidates=True, version="gemini-3.5-flash-lite-001"):
    parts = [SimpleNamespace(text=text, thought=False)] if text is not None else []
    cand = SimpleNamespace(finish_reason=SimpleNamespace(value=finish), content=SimpleNamespace(parts=parts))
    usage = SimpleNamespace(prompt_token_count=3000, cached_content_token_count=1024, candidates_token_count=90,
                            thoughts_token_count=None)
    return SimpleNamespace(candidates=[cand] if candidates else [], usage_metadata=usage, model_version=version,
                           prompt_feedback=SimpleNamespace(block_reason=block) if block else None)


class APIError(Exception):
    def __init__(self, code):
        super().__init__(f"{code} error")
        self.code = code


def test_vertex_client_sets_the_quota_project(monkeypatch):
    import google.auth
    from google import genai
    seen = {}
    monkeypatch.setattr(config, "GCP_PROJECT", "proj")
    monkeypatch.setattr(config, "GCP_LOCATION", "global")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "/no/such/file.json")
    monkeypatch.setattr(google.auth, "default", lambda **kw: (seen.setdefault("auth", kw) and "creds", "proj"))
    monkeypatch.setattr(genai, "Client", lambda **kw: seen.setdefault("client", kw))
    client, backend = gemini.make_client()
    assert backend == "vertex" and seen["auth"]["quota_project_id"] == "proj"
    assert {k: seen["client"][k] for k in ("vertexai", "project", "location", "credentials")} == {
        "vertexai": True, "project": "proj", "location": "global", "credentials": "creds"}
    assert seen["client"]["http_options"].timeout == int(config.LLM_TIMEOUT_S * 1000)
    import os
    assert "GOOGLE_APPLICATION_CREDENTIALS" not in os.environ              # the placeholder path was dropped


def test_api_key_fallback_and_clear_errors(monkeypatch):
    import google.auth
    from google import genai
    from google.auth.exceptions import DefaultCredentialsError
    monkeypatch.setattr(genai, "Client", lambda **kw: kw)
    monkeypatch.setattr(config, "GCP_PROJECT", "")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "key")
    client, backend = gemini.make_client()
    assert backend == "gemini_api" and client["api_key"] == "key" and client["vertexai"] is False

    def no_adc(**kw):
        raise DefaultCredentialsError("none")

    monkeypatch.setattr(google.auth, "default", no_adc)
    monkeypatch.setattr(config, "GCP_PROJECT", "proj")
    assert gemini.make_client()[1] == "gemini_api"                          # project without ADC: the key
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    with pytest.raises(SystemExit, match="gcloud auth application-default login"):
        gemini.make_client()
    monkeypatch.setattr(config, "GCP_PROJECT", "")
    with pytest.raises(SystemExit, match="set GOOGLE_CLOUD_PROJECT .* or GEMINI_API_KEY"):
        gemini.make_client()


def test_generate_config():
    cfg = gemini.generate_config(layer3.PROMPT)
    assert cfg.system_instruction == layer3.PROMPT.INSTRUCTIONS and cfg.response_schema is layer3.PROMPT.Answer
    assert cfg.response_mime_type == "application/json" and cfg.temperature == 0.0
    assert cfg.max_output_tokens == config.LLM_MAX_OUTPUT_TOKENS and str(cfg.thinking_config.thinking_level.value) == \
        "LOW"
    assert not cfg.tools and len(cfg.safety_settings) == 4
    assert {s.threshold.value for s in cfg.safety_settings} == {"OFF"}


@pytest.mark.parametrize("code,fatal,retry", [(400, True, False), (403, True, False), (404, True, False),
                                              (402, True, False), (429, False, True), (503, False, True),
                                              (500, False, True), (418, False, False)])
def test_fatal_and_retryable(code, fatal, retry):
    e = APIError(code)
    assert (gemini.fatal(e), gemini.retryable(e)) == (fatal, retry)


def test_transport_errors_are_retryable():
    assert gemini.retryable(TimeoutError("timed out")) and gemini.retryable(ConnectionError("connect failed"))
    assert not gemini.retryable(ValueError("bad"))


def test_outcomes():
    P = layer3.PROMPT
    ok = gemini.outcome(_resp(json.dumps(GOOD)), P)
    assert ok[0] == "ok" and ok[1]["label"] == "none" and ok[2] == "STOP"
    assert gemini.outcome(_resp(json.dumps(GOOD), finish="MAX_TOKENS"), P)[:3] == ("invalid", None, "MAX_TOKENS")
    assert gemini.outcome(_resp(None, finish="SAFETY"), P)[:3] == ("blocked", None, "SAFETY")
    assert gemini.outcome(_resp(None, block=SimpleNamespace(value="OTHER")), P)[0] == "blocked"
    assert gemini.outcome(_resp(candidates=False), P)[0] == "blocked"
    bad = gemini.outcome(_resp('{"label": "maybe"}'), P)
    assert bad[0] == "invalid" and bad[3] == '{"label": "maybe"}'
    odd = gemini.outcome(_resp(json.dumps(GOOD | {"label": "relevant"})), P)
    assert odd[0] == "invalid" and "category none" in odd[2]
    assert gemini.usage(_resp("x")) == {"prompt": 3000, "cached": 1024, "output": 90, "thoughts": 0}


class FakeModels:
    """client.aio.models.generate_content returning (or raising) the next item of a script."""

    def __init__(self, script):
        self.script, self.calls = list(script), []

    async def generate_content(self, model, contents, config):
        self.calls.append((model, contents))
        x = self.script.pop(0)
        if isinstance(x, Exception):
            raise x
        return x


def _one(script, monkeypatch):
    monkeypatch.setattr(gemini.asyncio, "sleep", _no_sleep)
    models = FakeModels(script)
    client = SimpleNamespace(aio=SimpleNamespace(models=models))
    st = {"title": "Port strike", "text": "..."}
    out = asyncio.run(gemini._one(client, None, "m", layer3.PROMPT, st, asyncio.Semaphore(1)))
    return out, models


async def _no_sleep(_):
    return None


def test_a_call_retries_transient_errors_and_asks_once_more_when_invalid(monkeypatch):
    out, models = _one([APIError(503), _resp("{oops"), _resp(json.dumps(GOOD))], monkeypatch)
    assert out["outcome"] == "ok" and len(models.calls) == 3
    assert out["usage"] == {"prompt": 6000, "cached": 2048, "output": 180, "thoughts": 0}   # both answers count
    assert out["model_version"] == "gemini-3.5-flash-lite-001"
    assert models.calls[0][1].startswith("<article>\nTitle: Port strike")
    out, models = _one([_resp("{oops"), _resp("{still")], monkeypatch)
    assert out["outcome"] == "invalid" and len(models.calls) == 2           # cached as invalid after one more try
    with pytest.raises(gemini.Fatal):
        _one([APIError(403)], monkeypatch)
    with pytest.raises(APIError):
        _one([APIError(503)] * config.LLM_CALL_ATTEMPTS, monkeypatch)


def test_ask_caches_outcomes_but_not_failures(tmp_path):
    ident = {"prompt": "v1", "fingerprint": "fp", "model": "m"}

    async def call(st):
        if st["title"] == "down":
            raise RuntimeError("503 UNAVAILABLE")
        if st["title"] == "denied":
            raise gemini.Fatal("403 PERMISSION_DENIED")
        return {"outcome": "blocked" if st["title"] == "attack" else "ok",
                "answer": None if st["title"] == "attack" else GOOD, "finish_reason": "STOP",
                "model_version": "v", "usage": {"prompt": 10, "cached": 0, "output": 2, "thoughts": 0}}

    sts = [{"title": t} for t in ("a", "attack", "down", "denied")]
    cache = tmp_path / "c.jsonl"
    r = gemini.ask(sts, cache, ident, 4, call)
    assert r["new_calls"] == 4 and r["errors"] == 2 and r["fatal"].startswith("Fatal: 403")
    assert r["usage"] == {"prompt": 20, "cached": 0, "output": 4, "thoughts": 0}
    lines = [json.loads(x) for x in cache.read_text().splitlines()]
    assert [x["outcome"] for x in lines] == ["ok", "blocked"]
    assert all((x["prompt"], x["fingerprint"], x["model"], x["backend"]) == ("v1", "fp", "m", "fake") for x in lines)
    got, skipped = gemini.read([cache], {layer3.key(s) for s in sts}, ident)
    assert len(got) == 2 and skipped == 0
    got, skipped = gemini.read([cache], {layer3.key(s) for s in sts}, ident | {"model": "other"})
    assert got == {} and skipped == 2


class FakeCaches:
    def __init__(self, fail=False):
        self.created, self.deleted, self.fail = [], [], fail

    async def create(self, model, config):
        if self.fail:
            raise APIError(400)
        self.created.append((model, config.system_instruction))
        return SimpleNamespace(name="cachedContents/123")

    async def delete(self, name):
        self.deleted.append(name)


def _calls_with_cache(monkeypatch, fail=False):
    monkeypatch.setattr(config, "LLM_EXPLICIT_CACHE", True)
    models, caches = FakeModels([_resp(json.dumps(GOOD))] * 2), FakeCaches(fail)
    seen = []

    async def generate(model, contents, config):
        seen.append(config)
        return await FakeModels.generate_content(models, model, contents, config)

    models.generate_content = generate
    closed = []

    async def aclose():
        closed.append(True)

    client = SimpleNamespace(aio=SimpleNamespace(models=models, caches=caches, aclose=aclose))
    monkeypatch.setattr(gemini, "make_client", lambda: (client, "vertex"))
    out = asyncio.run(gemini._gemini_calls([{"title": "a"}, {"title": "b"}], 2))
    assert closed == [True]                       # the SDK's async client is closed inside the event loop
    return out, caches, seen


def test_explicit_cache_holds_the_instruction_and_is_deleted(monkeypatch):
    out, caches, seen = _calls_with_cache(monkeypatch)
    assert caches.created == [(config.LLM_MODEL, layer3.PROMPT.INSTRUCTIONS)]
    assert caches.deleted == ["cachedContents/123"]
    assert all(c.cached_content == "cachedContents/123" and c.system_instruction is None for c in seen)
    assert all(r["outcome"] == "ok" and r["explicit_cache"] for r in out)


def test_without_a_cache_the_instruction_is_sent(monkeypatch, caplog):
    with caplog.at_level("WARNING"):
        out, caches, seen = _calls_with_cache(monkeypatch, fail=True)
    assert caches.deleted == [] and "no explicit cache" in caplog.text
    assert all(c.cached_content is None and c.system_instruction == layer3.PROMPT.INSTRUCTIONS for c in seen)
    assert all(r["outcome"] == "ok" and not r["explicit_cache"] for r in out)

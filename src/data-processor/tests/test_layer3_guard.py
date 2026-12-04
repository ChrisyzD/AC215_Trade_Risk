# ruff: noqa: F811  the imported fixture `clean` is a test parameter by design
"""layer3_guard, offline: refusals before anything is sent, a cap that stops before the first chunk, a ledger that a
second run resumes (cached answers reused, the cap shared), retried and failed calls charged but a 429 not, a chunk
of timeouts that stops the run when asked, and everything patched restored. Layer 1-3 run on fake Jev, web and
Gemini (test_layer3's and test_gemini's fixtures); no network."""

import json
from types import SimpleNamespace

import pytest
from test_gemini import GOOD, APIError, FakeModels, _no_sleep, _resp
from test_layer3 import MON, ROWS, STUCK, TRADE, FakeGemini, FakeWeb, _upstream
from test_layer3 import clean  # noqa: F401  the fixture, used by name

from trade_risk_processor import config, gemini, layer3_guard, steps_layer3

USAGE_USD = (3000 * 1.50 + 120 * 7.50) / 1e6           # FakeGemini's usage per call at the list price


def go(tmp, cap, call, web, chunk=1, max_calls=100):
    return layer3_guard.main([MON, "--cap-usd", str(cap), "--max-calls", str(max_calls), "--ledger",
                              str(tmp / "guards/l3.jsonl"), "--chunk", str(chunk)], call=call, transport=web.transport)


def ledger(tmp) -> list[dict]:
    p = tmp / "guards/l3.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


@pytest.fixture
def fixed(monkeypatch):
    """Round reservation and worst case, so the cap arithmetic is exact."""
    monkeypatch.setattr(layer3_guard.Guard, "reservation", lambda self, states: 0.01 * len(states))
    monkeypatch.setattr(layer3_guard.Guard, "worst_call", lambda self, st: 0.005)


def test_refusals_before_anything_is_sent(clean, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    argv = [MON, "--cap-usd", "1", "--max-calls", "10", "--ledger", str(clean.parent / "g/l.jsonl")]
    with pytest.raises(SystemExit, match="GOOGLE_CLOUD_PROJECT"):
        layer3_guard.main(argv)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "p")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    with pytest.raises(SystemExit, match="GEMINI_API_KEY"):
        layer3_guard.main(argv)
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "LLM_EXPLICIT_CACHE", True)
    with pytest.raises(SystemExit, match="explicit context caching"):
        layer3_guard.main(argv)
    monkeypatch.setattr(config, "LLM_MODEL", "gemini-3.5-flash-lite")         # no list price here
    with pytest.raises(SystemExit, match="no list price"):
        layer3_guard.main(argv, call=FakeGemini())
    assert not (clean.parent / "g/l.jsonl.lock").exists()


def test_cap_stops_before_the_first_chunk(clean, fixed):
    web, fake = FakeWeb(), FakeGemini()
    _upstream(clean, ROWS, web)
    with pytest.raises(SystemExit, match="exceeds the cap"):
        go(clean.parent, 0.005, fake, web)
    assert fake.calls == {} and ledger(clean.parent) == [] and steps_layer3.current(MON) is None


def test_ledger_is_resumed_and_cached_answers_reused(clean, fixed):
    web, fake = FakeWeb(), FakeGemini()
    _upstream(clean, ROWS, web)
    with pytest.raises(SystemExit, match="exceeds the cap"):
        go(clean.parent, 0.012, fake, web)                   # room for one chunk of one call
    first = ledger(clean.parent)
    assert len(first) == 1 and first[0]["charged_usd"] == pytest.approx(USAGE_USD)
    assert steps_layer3.current(MON) is None                  # stopped mid-day: nothing published
    out = go(clean.parent, 1.0, fake, web)
    L = ledger(clean.parent)
    n = out["counts"]["articles"]
    assert sum(r["calls"] for r in L) == n and max(fake.calls.values()) == 1    # the first answer came from the cache
    assert out["guard_spent_usd"] == pytest.approx(n * USAGE_USD, abs=1e-4)
    assert L[-1]["spent_usd"] == pytest.approx(sum(r["charged_usd"] for r in L), abs=1e-5)


def test_retried_and_failed_calls_are_charged(clean, fixed):
    web = FakeWeb()
    _upstream(clean, ((TRADE, "a.com"), (STUCK, "f.com")), web)

    class Retrying(FakeGemini):
        async def __call__(self, st):
            if st["title"] == TRADE:
                assert gemini.retryable(RuntimeError("503 UNAVAILABLE"))   # one retried attempt, then the answer
            return await super().__call__(st)
    with pytest.raises(SystemExit, match="no Gemini answer"):          # STUCK never answers: layer 3 publishes nothing
        go(clean.parent, 5.0, Retrying(), web)
    L = ledger(clean.parent)
    trade = [r for r in L if r["errors"] == 0 and r["calls"] == 1]
    stuck = [r for r in L if r["errors"] == 1]
    assert trade and trade[0]["retried_attempts"] == 1
    assert trade[0]["charged_usd"] == pytest.approx(USAGE_USD + 0.005)
    assert stuck and all(r["charged_usd"] == pytest.approx(config.LLM_CALL_ATTEMPTS * 0.005) for r in stuck)


def test_allow_unjudged_publishes_the_day(clean, fixed):
    web = FakeWeb()
    _upstream(clean, ((TRADE, "a.com"), (STUCK, "f.com")), web)
    out = layer3_guard.main([MON, "--cap-usd", "5", "--max-calls", "100", "--ledger",
                             str(clean.parent / "guards/l3.jsonl"), "--allow-unjudged"],
                            call=FakeGemini(), transport=web.transport)
    assert out["counts"]["unjudged"] == 1 and out["counts"]["judged"] == out["counts"]["articles"] - 1
    assert steps_layer3.current(MON) is not None                      # published, the unanswered row marked failed


N = config.LLM_CALL_ATTEMPTS


@pytest.mark.parametrize("script,refused,worst", [
    ([APIError(429)] * N, N, 0),                        # refused every time: nothing billed, nothing charged
    ([APIError(503)] * N, 0, N),                        # each failed attempt may have been billed
    ([_resp("{oops")] + [APIError(429)] * (N - 1), N - 1, 1),   # an invalid answer asked again, then refused: the
])                                                              # answer was billed and its usage lost with the call
def test_through_gemini_a_429_is_not_charged(clean, fixed, monkeypatch, script, refused, worst):
    """The real path (gemini._one, scripted client): the call fails in pass 1 and is answered in pass 2."""
    web = FakeWeb()
    _upstream(clean, ((TRADE, "a.com"),), web)
    client = SimpleNamespace(aio=SimpleNamespace(models=FakeModels(script + [_resp(json.dumps(GOOD))])))
    monkeypatch.setattr(gemini, "make_client", lambda: (client, "vertex"))
    monkeypatch.setattr(gemini.asyncio, "sleep", _no_sleep)
    monkeypatch.setattr(config, "LLM_EXPLICIT_CACHE", False)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "p")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    out = layer3_guard.main([MON, "--cap-usd", "5", "--max-calls", "10", "--ledger",
                             str(clean.parent / "guards/l3.jsonl"), "--chunk", "1"], transport=web.transport)
    failed, answered = ledger(clean.parent)
    assert (failed["errors"], failed["retried_attempts"], failed["refused_429"], failed["worst_case_calls"]) == \
        (1, sum(isinstance(x, Exception) for x in script), refused, worst)
    assert failed["charged_usd"] == pytest.approx(worst * 0.005)
    assert (answered["errors"], answered["worst_case_calls"]) == (0, 0)
    assert answered["charged_usd"] == pytest.approx((3000 * 1.50 + 90 * 7.50) / 1e6)
    assert out["counts"]["articles"] == 1 and out["guard"] == "v3"


def test_a_chunk_of_timeouts_stops_the_run(clean, fixed, monkeypatch):
    """--stop-failed-per-call: a chunk whose call timed out on every attempt ends the run (charged, nothing
    published); the next run, Gemini answering, goes on; 429s are not counted."""
    web = FakeWeb()
    _upstream(clean, ((TRADE, "a.com"),), web)
    script = [APIError(504)] * N + [APIError(429)] * N + [_resp(json.dumps(GOOD))]
    client = SimpleNamespace(aio=SimpleNamespace(models=FakeModels(script)))
    monkeypatch.setattr(gemini, "make_client", lambda: (client, "vertex"))
    monkeypatch.setattr(gemini.asyncio, "sleep", _no_sleep)
    monkeypatch.setattr(config, "LLM_EXPLICIT_CACHE", False)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "p")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    argv = [MON, "--cap-usd", "5", "--max-calls", "10", "--ledger", str(clean.parent / "guards/l3.jsonl"), "--chunk",
            "1", "--stop-failed-per-call", "0.5"]
    with pytest.raises(SystemExit, match="4 charged failed attempts for 1 calls"):
        layer3_guard.main(argv, transport=web.transport)
    assert [r["worst_case_calls"] for r in ledger(clean.parent)] == [N] and steps_layer3.current(MON) is None
    out = layer3_guard.main(argv, transport=web.transport)      # 429s only, then the answer: not stopped
    assert [r["worst_case_calls"] for r in ledger(clean.parent)] == [N, 0, 0]
    assert out["counts"]["articles"] == 1 and out["counts"]["unjudged"] == 0


def test_patches_and_settings_are_restored(clean, fixed):
    web = FakeWeb()
    _upstream(clean, ROWS, web)
    ask, retryable, make, one = gemini.ask, gemini.retryable, gemini.make_client, gemini._one
    chunk, conc, timeout = config.LLM_CHUNK, config.LLM_CONCURRENCY, config.LLM_TIMEOUT_S
    seen = []

    class Watching(FakeGemini):
        async def __call__(self, st):
            seen.append((config.LLM_CONCURRENCY, config.LLM_TIMEOUT_S))
            return await super().__call__(st)
    layer3_guard.main([MON, "--cap-usd", "1", "--max-calls", "100", "--ledger", str(clean.parent / "guards/l3.jsonl"),
                       "--concurrency", "3", "--timeout-s", "180"], call=Watching(), transport=web.transport)
    assert seen and set(seen) == {(3, 180.0)}                           # the run used the settings given
    assert (gemini.ask, gemini.retryable, gemini.make_client, gemini._one, config.LLM_CHUNK, config.LLM_CONCURRENCY,
            config.LLM_TIMEOUT_S) == (ask, retryable, make, one, chunk, conc, timeout)
    assert not (clean.parent / "guards/l3.jsonl.lock").exists()

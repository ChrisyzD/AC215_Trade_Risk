"""The day's limit on the API's own model calls: past it no call is made and the rule-based paths answer."""

from types import SimpleNamespace

import pytest

from trade_risk_api import config, nl, spend
from trade_risk_api.v2 import stories


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setitem(spend._STATE, "day", "")
    monkeypatch.setattr(config, "API_DAY_BUDGET_USD", 0.001)


def answer(n_in: int, n_out: int):
    return SimpleNamespace(usage_metadata=SimpleNamespace(prompt_token_count=n_in, candidates_token_count=n_out,
                                                          thoughts_token_count=None))


def test_calls_are_counted_at_list_price_and_stop_at_the_limit():
    assert spend.left()
    spend.add(answer(1000, 100))                       # 1000 * 0.30 + 100 * 2.50 per million = $0.00055
    assert spend.today()["usd"] == pytest.approx(0.00055, abs=1e-4) and spend.left()
    spend.add(answer(1000, 100))
    assert not spend.left() and spend.today()["calls"] == 2


def test_a_new_day_starts_at_zero(monkeypatch):
    spend.add(answer(10_000, 1000))
    assert not spend.left()
    monkeypatch.setattr(spend, "_today", lambda: "20991231")
    assert spend.left() and spend.today()["usd"] == 0


def test_past_the_limit_no_model_is_called(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "k")
    monkeypatch.setattr(config, "GOOGLE_CLOUD_PROJECT", "p")
    monkeypatch.setattr(config, "RELEVANCE_ENDPOINT", "projects/p/locations/us/endpoints/1")
    monkeypatch.setattr(config, "adc_available", lambda: True)
    monkeypatch.setattr(nl, "_generate_with", lambda *a: pytest.fail("Gemini was called"))
    assert stories.endpoint() == "projects/p/locations/us/endpoints/1"
    spend.add(answer(10_000, 1000))
    assert stories.endpoint() is None
    with pytest.raises(RuntimeError, match="budget"):
        nl._generate("prompt", dict)
    assert stories._judge_one(None, "system", "a message never asked before") is None


class _Busy(Exception):
    code = 429


def _fake_client(fails: int, calls: list):
    class Models:
        def generate_content(self, **_):
            calls.append(1)
            if len(calls) <= fails:
                raise _Busy("busy")
            return type("R", (), {"text": '{"relevance": "direct", "urgency": "high", "touches": "", "why": "w"}',
                                  "usage_metadata": None})()
    return type("C", (), {"models": Models()})()


def test_a_busy_model_is_asked_again_and_a_story_is_not_lost(monkeypatch):
    monkeypatch.setattr(stories, "RETRY_WAITS", (0.0, 0.0))
    calls: list = []
    out = stories._judge_one(_fake_client(2, calls), "system", "asked while the model is busy")
    assert out is not None and out.relevance == "direct" and len(calls) == 3


def test_a_model_that_stays_busy_gives_no_answer(monkeypatch):
    monkeypatch.setattr(stories, "RETRY_WAITS", (0.0, 0.0))
    calls: list = []
    assert stories._judge_one(_fake_client(9, calls), "system", "asked while the model stays busy") is None
    assert len(calls) == 3

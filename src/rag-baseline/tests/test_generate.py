from datetime import date
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from trade_risk_baseline import config, generate, retrieve
from trade_risk_baseline.schema import LLMAlertBatch
from conftest import make_candidates, make_index


def alert_dict(**over):
    return dict(
        implementer="US", affected_markets=["US"], instrument_group="import_barrier",
        direction="restrictive", stage="proposal", product_text="steel", hs_codes=["72"],
        product_scope="specific", severity="high", measure_summary="tariff on steel",
        expected_effective_date=None, prob_in_force_within_8w=0.4,
        probability_rationale="announced", already_in_force_at_issue=False,
        citation_ids=["doc-0"],
    ) | over


def batch(*alerts):
    return LLMAlertBatch.model_validate({"alerts": list(alerts)})


class FakeResponse:
    def __init__(self, b):
        self.parsed = b
        self.text = b.model_dump_json()
        self.model_version = "gemini-3.8-flash-001"
        self.usage_metadata = SimpleNamespace(
            prompt_token_count=100, candidates_token_count=50, total_token_count=150)


class FakeClient:
    """Returns a canned batch; optionally raises a given number of times first."""

    def __init__(self, b, fail_times=0, error=None):
        self.calls = 0
        self.errors = 0

        def generate_content(**kw):
            self.calls += 1
            if self.errors < fail_times:
                self.errors += 1
                raise (error or RuntimeError("429 RESOURCE_EXHAUSTED"))
            return FakeResponse(b)

        self.models = SimpleNamespace(generate_content=generate_content)


def docs_frame():
    df = make_candidates([
        {"GKGRECORDID": "doc-0", "crawl_time": "2026-10-10 09:00:00",
         "url": "https://real.example/a", "source": "real.example", "card": "TITLE: card text A"},
        {"GKGRECORDID": "doc-1", "crawl_time": "2026-10-11 09:00:00",
         "url": "https://real.example/b", "source": "real.example", "card": "TITLE: card text B"},
    ])
    df["score"] = [0.9, 0.8]
    return df


# --- citation verification -------------------------------------------------

def test_alert_citing_an_unknown_id_is_dropped():
    b = batch(alert_dict(citation_ids=["doc-0"]),
              alert_dict(citation_ids=["doc-0", "hallucinated-9"], measure_summary="fake"))
    kept, dropped = generate.verify_citations(b, {"doc-0", "doc-1"})
    assert len(kept) == 1
    assert dropped[0]["ids"] == ["hallucinated-9"]
    assert dropped[0]["reason"] == "unknown_citation_ids"


def test_all_valid_citations_are_kept():
    kept, dropped = generate.verify_citations(batch(alert_dict()), {"doc-0"})
    assert len(kept) == 1 and dropped == []


# --- hydration -------------------------------------------------------------

def test_urls_come_from_our_data_not_the_model():
    docs = docs_frame()
    kept, _ = generate.verify_citations(batch(alert_dict()), set(docs["GKGRECORDID"]))
    alerts, _ = generate.to_alerts(kept, docs, {"doc-0": "full_text"}, as_of=date(2026, 10, 18),
                                   run_index=1, query_id="q", model_version="v1")
    c = alerts[0].citations[0]
    assert c.url == "https://real.example/a"
    assert c.source == "real.example"
    assert c.available_at == pd.Timestamp("2026-10-10 09:00", tz="UTC")
    assert c.text_source == "full_text"


def test_malformed_hs_codes_are_dropped_and_recorded():
    docs = docs_frame()
    kept, _ = generate.verify_citations(batch(alert_dict(hs_codes=["72", "720851", "steel"])),
                                        set(docs["GKGRECORDID"]))
    alerts, bad = generate.to_alerts(kept, docs, {}, as_of=date(2026, 10, 18), run_index=1,
                                     query_id="q", model_version="v1")
    assert alerts[0].hs_codes == ["72"]
    assert sorted(bad[0]["rejected"]) == ["720851", "steel"]


def test_duplicate_citation_ids_collapse():
    docs = docs_frame()
    kept, _ = generate.verify_citations(batch(alert_dict(citation_ids=["doc-0", "doc-0"])),
                                        set(docs["GKGRECORDID"]))
    alerts, _ = generate.to_alerts(kept, docs, {}, as_of=date(2026, 10, 18), run_index=1,
                                   query_id="q", model_version="v1")
    assert len(alerts[0].citations) == 1


def test_horizon_and_run_metadata_are_set():
    docs = docs_frame()
    kept, _ = generate.verify_citations(batch(alert_dict()), set(docs["GKGRECORDID"]))
    alerts, _ = generate.to_alerts(kept, docs, {}, as_of=date(2026, 10, 18), run_index=2,
                                   query_id="us_tariff", model_version="gemini-3.8-flash-001")
    a = alerts[0]
    assert a.horizon_end == date(2026, 12, 13)
    assert (a.run_index, a.query_id, a.model_version) == (2, "us_tariff", "gemini-3.8-flash-001")


# --- prompt ----------------------------------------------------------------

def test_prompt_carries_as_of_horizon_and_ids():
    docs = docs_frame()
    prompt, sources = generate.build_prompt("tariffs?", date(2026, 10, 18), docs, {})
    assert "AS-OF DATE: 2026-10-18" in prompt
    assert "2026-12-13" in prompt
    assert "[doc-0]" in prompt and "[doc-1]" in prompt
    assert sources == {"doc-0": "gkg_card", "doc-1": "gkg_card"}


def test_prompt_prefers_full_text_and_records_which_was_used():
    docs = docs_frame()
    bodies = {"https://real.example/a": "The body of article A.", "https://real.example/b": ""}
    prompt, sources = generate.build_prompt("q", date(2026, 10, 18), docs, bodies)
    assert "The body of article A." in prompt
    assert "card text B" in prompt, "a failed fetch must fall back to the card"
    assert sources == {"doc-0": "full_text", "doc-1": "gkg_card"}


# --- transport -------------------------------------------------------------

def test_rate_limit_is_retried(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    client = FakeClient(batch(alert_dict()), fail_times=2)
    _, meta = generate.call_model("prompt", client=client)
    assert client.calls == 3
    assert meta["attempts"] == 3


def test_non_retryable_error_is_raised(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    client = FakeClient(batch(alert_dict()), fail_times=1, error=ValueError("bad schema"))
    with pytest.raises(ValueError):
        generate.call_model("prompt", client=client)
    assert client.calls == 1


def test_model_version_comes_from_the_response_not_the_config():
    _, meta = generate.call_model("prompt", client=FakeClient(batch(alert_dict())))
    assert meta["model_version"] == "gemini-3.8-flash-001"
    assert meta["usage"]["total_tokens"] == 150


# --- retry classification --------------------------------------------------

class StatusError(Exception):
    def __init__(self, code, msg):
        super().__init__(f"{code} {msg}")
        self.code = code


@pytest.mark.parametrize("code", [408, 429, 500, 502, 503, 504])
def test_transient_statuses_are_retryable(code):
    assert generate._retryable(StatusError(code, "RESOURCE_EXHAUSTED")) is True


@pytest.mark.parametrize("code", [400, 401, 402, 403, 404, 422])
def test_billing_and_client_errors_are_not_retryable(code):
    assert generate._retryable(StatusError(code, "RESOURCE_EXHAUSTED")) is False


def test_depleted_credits_fails_immediately(monkeypatch):
    """402 says RESOURCE_EXHAUSTED like a rate limit does, but waiting never helps."""
    monkeypatch.setattr("time.sleep", lambda s: None)
    err = StatusError(402, "Your prepayment credits are depleted.")
    client = FakeClient(batch(alert_dict()), fail_times=1, error=err)
    with pytest.raises(StatusError):
        generate.call_model("prompt", client=client)
    assert client.calls == 1, "a billing error must not be retried"


def test_status_code_is_parsed_from_the_message_when_absent():
    assert generate._status_code(RuntimeError("429 Too Many Requests")) == 429
    assert generate._status_code(RuntimeError("no code here")) is None

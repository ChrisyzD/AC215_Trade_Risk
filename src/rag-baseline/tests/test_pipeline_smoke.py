"""Whole pipeline, no network and no API spend: retrieve -> prompt -> parse -> trace."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from trade_risk_baseline import config, corpus, embed, generate, report, retrieve, trace
from conftest import make_candidates, make_index
from test_generate import FakeClient, alert_dict, batch


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setattr(config, "FULLTEXT_ENABLED", False)
    monkeypatch.setattr(config, "GEN_SLEEP_S", 0)
    monkeypatch.setattr(embed, "encode_query", lambda t: np.ones(4, dtype="float32") / 2)


@pytest.fixture
def index():
    candidates = make_candidates([
        {"GKGRECORDID": "doc-0", "crawl_time": "2026-10-10 09:00:00"},
        {"GKGRECORDID": "doc-1", "crawl_time": "2026-10-14 09:00:00"},
        {"GKGRECORDID": "doc-late", "crawl_time": "2026-10-19 09:00:00"},  # after as-of
    ])
    return retrieve.Index(candidates, make_index(candidates))


def test_run_query_produces_alerts_and_a_complete_trace(offline, index, isolated_dirs):
    client = FakeClient(batch(alert_dict(citation_ids=["doc-0"])))
    alerts, rec = generate.run_query("us_tariff", "tariffs on steel", "2026-10-18",
                                     lookback_days=14, run_index=1, index=index, client=client)

    assert len(alerts) == 1
    a = alerts[0]
    assert a.as_of == date(2026, 10, 18) and a.horizon_end == date(2026, 12, 13)
    assert a.citations[0].gkg_record_id == "doc-0"

    for key in ("call_id", "as_of", "lookback_days", "query_id", "run_index", "prompt_version",
                "model", "model_version", "embed_model", "temperature", "retrieved", "prompt",
                "raw_output", "parsed_alerts", "dropped_alerts", "usage", "latency_ms"):
        assert key in rec, f"trace line is missing {key}"
    assert rec["model_version"] == "gemini-3.8-flash-001"
    assert rec["error"] is None


def test_trace_never_contains_a_document_from_after_the_as_of(offline, index, isolated_dirs):
    client = FakeClient(batch(alert_dict(citation_ids=["doc-0"])))
    _, rec = generate.run_query("q", "query", "2026-10-18", lookback_days=14,
                                run_index=1, index=index, client=client)
    ids = {h["gkg_record_id"] for h in rec["retrieved"]}
    assert "doc-late" not in ids
    assert ids == {"doc-0", "doc-1"}


def test_audit_is_clean_for_a_correct_run(offline, index, isolated_dirs):
    client = FakeClient(batch(alert_dict(citation_ids=["doc-0"])))
    _, rec = generate.run_query("q", "query", "2026-10-18", lookback_days=14,
                                run_index=1, index=index, client=client)
    trace.append(rec, "2026-10-18")
    assert report.audit("2026-10-18") == []


def test_audit_catches_a_leaked_document(isolated_dirs):
    """Hand-built trace line standing in for a misconfigured run."""
    trace.append({"call_id": "bad", "retrieved": [
        {"gkg_record_id": "doc-late", "available_at": "2026-10-19T09:00:00+00:00"},
    ]}, "2026-10-18")
    violations = report.audit("2026-10-18")
    assert len(violations) == 1 and violations[0]["gkg_record_id"] == "doc-late"


def test_empty_model_output_is_not_an_error(offline, index, isolated_dirs):
    alerts, rec = generate.run_query("q", "query", "2026-10-18", lookback_days=14, run_index=1,
                                     index=index, client=FakeClient(batch()))
    assert alerts == [] and rec["error"] is None


def test_window_with_no_documents_short_circuits(offline, index, isolated_dirs):
    alerts, rec = generate.run_query("q", "query", "2026-01-05", lookback_days=1, run_index=1,
                                     index=index, client=FakeClient(batch(alert_dict())))
    assert alerts == []
    assert rec["error"] == "no_documents_visible"
    assert "prompt" not in rec, "no prompt should be built when nothing is retrievable"


def test_a_model_failure_is_recorded_not_raised(offline, index, isolated_dirs, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    client = FakeClient(batch(alert_dict()), fail_times=99)
    alerts, rec = generate.run_query("q", "query", "2026-10-18", lookback_days=14,
                                     run_index=1, index=index, client=client)
    assert alerts == []
    assert "RESOURCE_EXHAUSTED" in rec["error"]

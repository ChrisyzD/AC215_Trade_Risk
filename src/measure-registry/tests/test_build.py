"""End to end on the recorded fixtures: raw FR pages -> the four outputs and the manifest. No network."""

import json
from datetime import date

import pandas as pd
import pytest

from trade_risk_registry import build


@pytest.fixture
def out(fixture_data, tmp_path):
    build.build(fixture_data, tmp_path)
    return tmp_path


def _docs(out):
    return pd.read_parquet(out / "documents.parquet").set_index("document_number")


def test_outputs_and_manifest(out, fixture_data):
    for name in ["documents.parquet", "stage_events.parquet", "candidates.parquet", "adjudication_queue.csv",
                 "manifest.json"]:
        assert (out / name).exists()
    m = json.loads((out / "manifest.json").read_text())
    assert m["counts"]["fr_documents"] == 17
    assert all(len(i["sha256"]) == 64 for i in m["inputs"])
    assert all(i["fetched_at"] for i in m["inputs"])
    assert m["outputs"]["documents.parquet"]["rows"] == 17
    assert m["publication_window"][1] < "2025-01-01"
    assert m["code_version"]


def test_scope(out):
    d = _docs(out)
    assert not d.loc["2018-28319", "in_scope"]          # Special 301
    assert d.loc["2019-08543", "scope_rule"] == "out.procurement_waiver"
    assert d.loc["2018-01125", "scope_rule"] == "out.no_301_signal"
    assert d.loc["2018-28277", "in_scope"]              # a product-exclusion notice that names the investigation


def test_point_in_time_columns(out):
    d = _docs(out)
    r = d.loc["2024-31306"]
    assert r["available_at_source"] == "public_inspection"
    assert r["available_at"].date() < r["publication_date"]   # filed 2024-12-27, published 2024-12-30
    assert r["fetched_at"]


def test_dockets_and_candidates(out):
    d = _docs(out)
    # Two dockets in one API field are one candidate, named by the lower
    assert list(d.loc["2024-31306", "api_docket_ids"]) == ["USTR-2024-0024", "USTR-2024-0025"]
    assert d.loc["2024-31306", "candidate_id"] == "USTR-2024-0024"
    # No API docket, one docket in the body
    assert d.loc["2021-01173", "docket_rule"] == "docket.text_single"
    assert d.loc["2021-01173", "candidate_id"] == "USTR-2020-0022"
    # No API docket, two in the body: its own candidate, queued
    assert d.loc["2018-17709", "candidate_id"] == "FR-2018-17709"
    # Exclusion grant without a docket: pooled per investigation
    assert d.loc["2018-28277", "candidate_id"] == "china_tech_transfer:undocketed-exclusions"


def test_stage_events_name_their_rule(out):
    ev = pd.read_parquet(out / "stage_events.parquet")
    assert ev["rule"].notna().all()
    e = ev[ev.document_number == "2018-17709"].set_index("stage")
    assert e.loc["final", "rule"] == "final.title_notice_of_action"
    assert e.loc["scheduled_effective", "date"] == date(2018, 8, 23)
    assert "on or after August 23, 2018" in e.loc["scheduled_effective", "evidence"]


def test_scheduled_dates(out):
    d = _docs(out)
    assert list(d.loc["2018-27458", "scheduled_effective_dates"]) == [date(2019, 3, 2)]
    assert list(d.loc["2018-20610", "scheduled_effective_dates"]) == [date(2018, 9, 24), date(2019, 1, 1)]
    # A suspension is not a scheduled effective date
    assert list(d.loc["2021-14550", "scheduled_effective_dates"]) == []
    # The solar exclusion date in the four-year review is not the action's date; 2025/2026 steps have no year
    assert list(d.loc["2024-21217", "scheduled_effective_dates"]) == [date(2024, 9, 27)]


def test_adjudication_queue(out):
    q = pd.read_csv(out / "adjudication_queue.csv")
    reasons = set(zip(q.document_number, q.reason))
    assert ("2018-13248", "conflicting_stages") in reasons          # List 1 final + List 2 proposed
    assert ("2018-17709", "multiple_body_dockets") in reasons
    assert ("2018-20610", "multiple_scheduled_dates") in reasons
    assert ("2021-11856", "final_without_date") in reasons          # DST action, duties suspended
    assert ("2021-14550", "suspension") in reasons
    assert ("2024-21217", "date_without_year") in reasons
    assert q[["resolution", "resolved_by", "resolved_at"]].isna().all().all()


def test_candidate_status(out):
    c = pd.read_parquet(out / "candidates.parquet").set_index("candidate_id")
    assert c.loc["FR-2021-26116", "status"] == "terminated"
    assert c.loc["FR-2021-14550", "status"] == "suspended"
    assert c.loc["USTR-2024-0024", "status"] == "investigation_open"
    assert c.loc["china_tech_transfer:undocketed-exclusions", "kind"] == "exclusion"

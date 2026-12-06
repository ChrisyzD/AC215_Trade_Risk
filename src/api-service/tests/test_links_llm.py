"""The LLM linker experiment (scripts/links_llm.py, tests/eval/links/README.md): a call is sent the record only as it
stood at the time asked, an id the model copied with a slip is read as its candidate, a report the linker does not
read gets no shortlist and costs no call, and the instructions are the labellers' guideline."""

import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path

from trade_risk_api.v2 import official

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "links_llm.py"
spec = importlib.util.spec_from_file_location("links_llm", SCRIPT)
L = importlib.util.module_from_spec(spec)
spec.loader.exec_module(L)


def doc(at: str, title: str, stage: str, hs4=()) -> dict:
    return {"at": at, "date": at[:10], "stage": stage, "source": "federal_register", "source_label": "Federal Register",
            "doc_id": f"fr:{title[:12]}", "title": title, "url": "https://www.federalregister.gov/d/x", "note": None,
            "countries": [], "all_partners": False, "hs4": list(hs4), "shared": False}


POLY = {"measure_id": "s232-poly", "aliases": [], "instrument": "s232", "instrument_label": "Section 232",
        "title": "Adjusting Imports of Polysilicon and Its Derivatives Into the United States",
        "product": "Polysilicon and Its Derivatives", "kind": None, "countries": [], "all_partners": True,
        "stage": "in_force", "status": "active", "first_seen_at": "2025-07-14T12:00:00+00:00",
        "passed_at": "2026-10-15T20:00:00+00:00", "effective_at": "2026-12-04T05:01:00+00:00", "ended_at": None,
        "next_date": None, "next_date_kind": None, "hs": [], "hs_shared": [],
        "timeline": [doc("2025-07-14T12:00:00+00:00", "Notice of Request for Public Comments on Section 232 National "
                         "Security Investigation of Imports of Polysilicon and its Derivatives", "proposal"),
                     doc("2026-10-15T20:00:00+00:00", "Adjusting Imports of Polysilicon and Its Derivatives Into the "
                         "United States", "passed", hs4=["2804", "3818"])]}


def test_a_candidate_is_shown_as_the_record_stood_then():
    before = L.measure_text(official.view(POLY, datetime(2026, 9, 1, tzinfo=UTC)))
    assert "decided -; effective -" in before and "stage then proposal" in before
    assert "Notice of Request" in before and "2026-10-15" not in before
    after = L.measure_text(official.view(POLY, datetime(2026, 11, 1, tzinfo=UTC)))
    assert "decided 2026-10-15; effective 2026-12-04" in after and "stage then passed" in after
    assert "2026-10-15 Federal Register: Adjusting Imports" in after


def test_an_id_copied_with_a_slip_is_read_as_its_candidate():
    cands = ["s232-wh-2025-02-addressing-the-threat-to-nationalsecurity-from-imports-of-co-8e6b5b2a",
             "s232-wh-2025-02-adjusting-imports-of-steel-into-the-united-states-3c464772"]
    rec = {"outcome": "ok", "candidates": cands,
           "answer": {"measures": ["s232-wh-2025-02-addressing-threat-to-nationalsecurity-from-imports-of-co-8e6b5b2a",
                                   "s301-not-a-candidate", cands[1]], "evidence": ""}}
    assert L.answer_of(rec) == set(cands)
    assert L.answer_of({**rec, "outcome": "invalid"}) == set()
    assert L.answer_of(None) == set()


def test_a_report_the_linker_does_not_read_costs_no_call():
    data = official.prepare({"built_at": "2026-12-02T00:00:00+00:00", "as_of": "2026-12-02T00:00:00+00:00",
                             "measures": [json.loads(json.dumps(POLY))]})
    r = {"id": "r1", "crawl_time": "2026-11-20 12:00:00+00:00", "title": "US tariffs on polysilicon start in December",
         "summary": "", "category": "policy", "implementers": ["US"], "affected": [], "instrument": "import_barrier",
         "stage": "passed", "products": "polysilicon", "hs_codes": [], "effective_date": None, "measure_name": None}
    at = datetime(2026, 11, 21, tzinfo=UTC)
    assert [h.view.id for h in L.shortlist(r, data, at)] == ["s232-poly"]
    assert L.shortlist({**r, "implementers": ["CN"]}, data, at) == []         # another government's measure
    assert L.shortlist(r, data, datetime(2026, 11, 1, tzinfo=UTC)) == []       # not seen yet at that time


def test_the_instructions_are_the_labellers_guideline():
    text = L.instructions("v1")
    assert "**The evidence must be in the report.**" in text and "## What to write" not in text
    assert L.NOTES not in text and L.NOTES in L.instructions("v2")

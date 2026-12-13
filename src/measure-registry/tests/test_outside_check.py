"""The official record against two public trackers (scripts/outside_check.py, docs/evaluation/README.md): what counts
as agreeing, and that the committed key is one a reader can check row by row."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("outside_check", ROOT / "scripts" / "outside_check.py")
oc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oc)


def measure(mid: str = "m1", **over) -> dict:
    return {"measure_id": mid, "aliases": [], "stage": "in_force", "status": "active",
            "effective_at": "2025-03-12T04:01:00+00:00", "ended_at": None, "passed_at": "2025-02-10T17:00:00+00:00",
            "rates": [25.0], "rates_shared": [], "read": {}, "timeline": [], **over}


def row(**over) -> dict:
    return {"id": "r", "kind": "start", "action": "Steel", "basis": "Section 232", "date": "2025-03-12", "rates": [25],
            "measure_id": "m1", "sources": [{"page": "reed_smith", "quote": "effective Mar. 12, 2025"}], **over}


def test_a_start_is_compared_as_a_us_eastern_day():
    # 12:01 a.m. Eastern on 12 March is 04:01 UTC the same day; 03:59 UTC is still the 11th there
    assert oc.day("2025-03-12T04:01:00+00:00") == "2025-03-12"
    assert oc.day("2025-03-12T03:59:00+00:00") == "2025-03-11"
    got = oc.check(row(), [measure()])
    assert got["held"] and got["record"] == "2025-03-12" and got["date_agrees"] is True
    assert oc.check(row(date="2025-03-13"), [measure()])["date_agrees"] is False
    assert oc.check(row(date="2025-03-13", alt_date="2025-03-12"), [measure()])["date_agrees"] is True


def test_a_measure_that_is_not_in_force_has_no_start_to_agree():
    got = oc.check(row(), [measure(stage="passed")])
    assert got["record"] is None and got["date_agrees"] is False


def test_a_missing_measure_is_not_held_and_an_alias_finds_it():
    assert oc.check(row(measure_id="gone"), [measure()])["held"] is False
    assert oc.check(row(measure_id="old-id"), [measure(aliases=["old-id"])])["held"] is True


def test_a_part_of_a_measure_is_held_but_its_date_is_never_counted():
    got = oc.check(row(date="2025-05-03", part_of="m1"), [measure()])
    assert got["held"] and got["part_of"] and got["date_agrees"] is None
    result = oc.run({"measures": [measure()]}, [row(), row(id="part", date="2025-05-03", part_of="m1")])
    assert result["start"] == {"agree": 1, "of": 1, "differ": []} and result["parts"] == ["part"]
    assert result["held"]["agree"] == 2


def test_an_end_is_compared_with_the_day_the_record_ended_the_measure():
    m = measure(status="ended", ended_at="2026-02-20T17:00:00+00:00")
    assert oc.check(row(end="2026-02-20"), [m])["end_agrees"] is True
    assert oc.check(row(end="2026-02-07"), [m])["end_agrees"] is False
    assert oc.check(row(), [m])["end_agrees"] is None                       # the trackers give no end


def test_a_rate_agrees_by_the_rules_or_only_with_the_models_reading():
    assert oc.check(row(rates=[25]), [measure()])["rate_agrees"] is True
    assert oc.check(row(rates=[50]), [measure(rates_shared=[50.0])])["rate_agrees"] is True
    m = measure(rates=[], read={"rates": {"added": [{"rate": 20.0}], "agrees": []}})
    got = oc.check(row(rates=[20]), [m])
    assert got["rate_agrees"] is False and got["rate_shown"] is True
    assert oc.check(row(rates=[]), [m])["rate_agrees"] is None


def test_every_measure_of_a_row_must_agree():
    ms = [measure("m1"), measure("m2", effective_at="2025-04-01T04:01:00+00:00")]
    assert oc.check(row(also=["m2"]), ms)["date_agrees"] is False
    assert oc.check(row(also=["m2"]), [ms[0], measure("m2")])["date_agrees"] is True


def test_suspended_decided_and_opened():
    sus = row(kind="suspended", date="2025-11-10")
    assert oc.check(sus, [measure()])["date_agrees"] is False                # the record shows it in force
    assert oc.check(sus, [measure(status="ended")])["date_agrees"] is True
    dec = row(kind="decision", date="2025-02-10")
    assert oc.check(dec, [measure(stage="passed")])["date_agrees"] is True
    assert oc.check(dec, [measure()])["date_agrees"] is False                # a start is on record: not "no start yet"
    opened = row(kind="opened", date="2025-05-13")
    m = measure(timeline=[{"date": "2025-05-09", "source": "federal_register"}, {"date": "2025-01-01", "source": "derived"}])
    assert oc.check(opened, [m])["record"] == "2025-05-09"
    assert oc.check(opened, [m])["date_agrees"] is True
    assert oc.check(row(kind="opened", date="2025-05-01"), [m])["date_agrees"] is False


def test_the_committed_key_can_be_checked_row_by_row():
    rows, pages = oc.load_key()
    assert len({r["id"] for r in rows}) == len(rows) >= 30
    for r in rows:
        assert r["kind"] in ("start", "suspended", "decision", "opened")
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["date"])
        assert r["measure_id"] and r["action"] and r["basis"]
        assert r["sources"], r["id"]
        for s in r["sources"]:
            assert s["page"] in pages and len(s["quote"]) >= 10, r["id"]
    for p in pages.values():
        assert p["url"].startswith("https://") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p["read"])


def test_the_tables_name_each_row_and_mark_what_differs():
    rows = [row(), row(id="b", action="Copper", date="2025-08-01"),
            row(id="c", kind="opened", action="Aircraft", date="2025-05-13")]
    m = measure(timeline=[{"date": "2025-05-09", "source": "federal_register"}])
    result = oc.run({"measures": [m], "built_at": "2026-12-13T01:48:35+00:00"}, rows)
    assert result["start"] == {"agree": 1, "of": 2, "differ": ["b"]}
    text = oc.markdown(result, {"reed_smith": {"name": "Reed Smith, tracker"}})
    assert "| Steel | Section 232 | 2025-03-12 | 2025-03-12 | yes |" in text
    assert "| Copper | Section 232 | 2025-08-01 | 2025-03-12 | **no** |" in text
    assert "| Aircraft | Section 232 | investigation opened | 2025-05-13 | 2025-05-09 | yes |" in text
    json.dumps(result)                                                       # the result is plain data

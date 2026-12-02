"""`processor stories START END --out FILE`: every day's stories with a layer 3 run in one JSONL, the news history the
API's base rates replay (step 3 of docs/official-verification/PLAN.md); days without a run are listed, not written."""

import json

from trade_risk_processor import cli, stories


def test_days_with_stories_are_written_in_order_and_the_rest_listed(tmp_path, monkeypatch):
    have = {"20260901": [{"id": "a", "crawl_time": "2026-09-01 00:15:00+00:00"}],
            "20260903": [{"id": "b", "crawl_time": "2026-09-03 10:00:00+00:00"},
                         {"id": "c", "crawl_time": "2026-09-03 11:00:00+00:00"}]}
    monkeypatch.setattr(stories, "rows", lambda day: have.get(day, []))
    out = tmp_path / "h" / "stories.jsonl"
    got = cli.export_stories("20260901000000", "20260903234500", str(out))
    assert got == {"out": str(out), "stories": 3, "days": ["20260901", "20260903"], "missing": ["20260902"]}
    assert [json.loads(x)["id"] for x in out.read_text().splitlines()] == ["a", "b", "c"]
    assert not out.with_name(out.name + ".tmp").exists()

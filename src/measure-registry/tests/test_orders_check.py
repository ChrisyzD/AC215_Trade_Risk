"""Each duty case in force against its own order (scripts/orders_check.py, docs/evaluation/README.md): what counts as
agreeing, and that a case started by another country's order is caught."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("orders_check", ROOT / "scripts" / "orders_check.py")
oc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oc)

PUBLISHED = {"fr:2026-00092": "2026-01-07", "fr:2025-18440": "2025-09-23"}


def case(mid: str = "adcvd-a-428-854", start: str | None = "2026-01-07T12:00:00+00:00", **over) -> dict:
    return {"measure_id": mid, "instrument": "adcvd", "stage": "in_force", "title": "Hexamine from Germany",
            "effective_at": start,
            "timeline": [{"source": "federal_register", "stage": "passed", "doc_id": "fr:2025-18440"},
                         {"source": "federal_register", "stage": "in_force", "doc_id": "fr:2026-00092"},
                         {"source": "derived", "stage": "in_force", "doc_id": None},
                         {"source": "usitc", "stage": "in_force", "doc_id": "usitc:701-TA-737:final"}],
            "read": {"dates": {"agrees": ["determination_due 2025-04-29", "effective 2026-01-07"], "added": [],
                               "held": [{"kind": "effective", "date": "2025-02-21"}]}}, **over}


def test_a_case_starts_on_the_day_its_own_order_was_published():
    got = oc.run([case()], PUBLISHED)
    assert got["in_force"] == 1
    assert got["order"] == {"of": 1, "agree": 1, "differ": []}
    assert got["read"] == {"of": 1, "agree": 1, "differ": []}


def test_a_case_started_by_another_countrys_order_is_caught():
    # the record of 2026-12-13 before the fix: every country's case took the investigation's first order
    got = oc.run([case(start="2025-09-11T12:00:00+00:00")], PUBLISHED)
    assert got["order"] == {"of": 1, "agree": 0, "differ": ["adcvd-a-428-854"]}
    assert got["read"]["agree"] == 0


def test_only_the_order_notice_counts_and_only_duty_cases_in_force():
    # a final determination's day is not an order's; a notice the build does not hold gives nothing to compare
    assert oc.order_days(case(), PUBLISHED) == {"2026-01-07"}
    assert oc.order_days(case(), {"fr:2025-18440": "2025-09-23"}) == set()
    no_notice = case(timeline=[{"source": "usitc", "stage": "in_force", "doc_id": "usitc:701-TA-737:final"}], read={})
    others = [case("s232-steel", instrument="s232"), case("adcvd-a-1", stage="passed"), no_notice]
    got = oc.run(others, PUBLISHED)
    assert got["in_force"] == 1 and got["order"]["of"] == 0
    assert got["no_order_notice"] == ["adcvd-a-428-854"] and got["read"]["agree"] == 0


def test_a_models_own_effective_date_counts_as_a_reading():
    m = case(read={"dates": {"agrees": [], "added": [{"kind": "effective", "date": "2026-01-07"},
                                                     {"kind": "end", "date": "2025-11-01"}], "held": []}})
    assert oc.read_starts(m) == {"2026-01-07"}
    assert oc.run([m], PUBLISHED)["read"]["agree"] == 1


def test_strict_fails_a_build_with_a_case_on_another_day(tmp_path, monkeypatch):
    import json

    (tmp_path / "measures.json").write_text(json.dumps({"measures": [case(start="2025-09-11T12:00:00+00:00")]}))
    monkeypatch.setattr(oc, "published_days", lambda record: PUBLISHED)
    assert oc.main(["--record", str(tmp_path), "--strict"]) == 1
    assert oc.main(["--record", str(tmp_path)]) == 0

import json
from datetime import date, datetime, timezone

from trade_risk_baseline import trace


def test_one_line_per_call(isolated_dirs):
    for i in range(3):
        trace.append({"call_id": f"c{i}", "retrieved": []}, "2026-10-18")
    lines = trace.path_for("2026-10-18").read_text().splitlines()
    assert len(lines) == 3
    assert [json.loads(l)["call_id"] for l in lines] == ["c0", "c1", "c2"]


def test_datetimes_survive_serialisation(isolated_dirs):
    trace.append({"ts": datetime(2026, 10, 18, tzinfo=timezone.utc), "d": date(2026, 10, 18)},
                 "2026-10-18")
    rec = trace.load("2026-10-18")[0]
    assert rec["ts"].startswith("2026-10-18T00:00:00")
    assert rec["d"] == "2026-10-18"


def test_load_of_a_missing_file_is_empty(isolated_dirs):
    assert trace.load("2099-01-01") == []


def test_date_object_and_string_address_the_same_file(isolated_dirs):
    trace.append({"a": 1}, date(2026, 10, 18))
    assert len(trace.load("2026-10-18")) == 1

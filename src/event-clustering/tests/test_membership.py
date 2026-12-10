"""The membership export (event-membership-v1): joins, coverage, refusals and the exit-code contract."""

import gzip
import json

import pytest

import pandas as pd

from trade_risk_event_clustering import io, membership, production_cli as job
from test_production_job import setup  # noqa: F401  (fixture)

STORY = "story-" + "a" * 16


def stories(path, *ids, category="policy"):
    path.write_text("".join(json.dumps({"id": i, "category": category, "crawl_time": "2026-10-12T00:01:00Z"}) + "\n"
                            for i in ids))
    return path


def read(path):
    with gzip.open(path, "rt") as fh:
        lines = [json.loads(x) for x in fh]
    return lines[0]["meta"], lines[1:]


@pytest.fixture
def snap(setup, tmp_path):  # noqa: F811
    # the extractor's unified table carries the primary flag and salience; the shared fixture does not
    home = setup["data"] / "events/l3_event/20261012/event_mentions"
    run = sorted((home / "runs").iterdir())[-1]
    U = pd.read_parquet(run / "event_mentions.parquet").assign(is_primary=True, salience_score=3)
    io.publish(home, {"event_mentions.parquet": U}, {"sources": json.loads((run / "manifest.json").read_text())["sources"]})
    job.run_job(**setup)
    return {"data": setup["data"], "run": setup["out"] / "policy/bge-pretrained", "tmp": tmp_path}


def test_export_joins_served_stories_and_reports_coverage(snap):
    s = stories(snap["tmp"] / "stories.jsonl", STORY, "other-story")
    out = snap["tmp"] / "m.jsonl.gz"
    assert membership.main(["--stories", str(s), "--policy", str(snap["run"]), "--data", str(snap["data"]),
                            "--out", str(out)]) == 0
    meta, rows = read(out)
    assert meta["schema"] == "event-membership-v1"
    assert meta["stories"]["n"] == 2 and meta["stories"]["ids_sha256"] == membership.ids_sha256([STORY, "other-story"])
    assert meta["runs"]["policy"]["method"] == "bge-pretrained" and meta["runs"]["policy"]["manifest_sha256"]
    assert meta["coverage"]["policy"] == {"stories": 2, "assigned": 1, "unassigned": 1, "multi_cluster": 0,
                                        "mentions": 1, "exported": 1, "unmatched_mentions": 0,
                                        "category_mismatch": 0, "clusters": 1}
    assert meta["guards"]["oversized_policy"] == "report_only" and meta["guards"]["largest"][0]["stories"] == 1
    (r,) = rows
    assert r["story_id"] == STORY and r["scope"] == "policy" and r["mention_id"].endswith(":m00")
    assert r["is_primary"] is True and r["salience_score"] == 3 and r["mention_index"] == 0 and r["via"] == "gkg"
    assert r["cluster_id"].startswith("ev-") and r["description"]


def test_a_story_file_none_of_the_mentions_join_is_refused(snap, capsys):
    s = stories(snap["tmp"] / "stories.jsonl", "unrelated")
    out = snap["tmp"] / "m.jsonl.gz"
    assert membership.main(["--stories", str(s), "--policy", str(snap["run"]), "--data", str(snap["data"]),
                            "--out", str(out)]) == 2
    assert not out.exists() and "wrong story export" in capsys.readouterr().err


def test_a_tampered_snapshot_or_wrong_scope_is_refused(snap):
    s = stories(snap["tmp"] / "stories.jsonl", STORY)
    out = snap["tmp"] / "m.jsonl.gz"
    args = ["--stories", str(s), "--data", str(snap["data"]), "--out", str(out)]
    assert membership.main(args + ["--disruption", str(snap["run"])]) == 2
    run = sorted((snap["run"] / "runs").iterdir())[-1]
    (run / "assignments.parquet").write_bytes(b"tampered")
    assert membership.main(args + ["--policy", str(run)]) == 2
    assert membership.main(args + ["--policy", str(snap["run"])]) == 2
    assert not out.exists() and not list(out.parent.glob(".m.jsonl.gz.*"))


def test_mentions_without_the_primary_flag_are_refused(setup, tmp_path):  # noqa: F811
    job.run_job(**setup)                       # the fixture's unified table has no is_primary/salience_score
    s = stories(tmp_path / "stories.jsonl", STORY)
    assert membership.main(["--stories", str(s), "--policy", str(setup["out"] / "policy/bge-pretrained"),
                            "--data", str(setup["data"]), "--out", str(tmp_path / "m.jsonl.gz")]) == 2


def test_duplicate_or_empty_story_files_are_refused(snap):
    base = ["--policy", str(snap["run"]), "--data", str(snap["data"]), "--out", str(snap["tmp"] / "m.jsonl.gz")]
    dup = stories(snap["tmp"] / "dup.jsonl", STORY, STORY)
    empty = snap["tmp"] / "empty.jsonl"
    empty.write_text("")
    assert membership.main(["--stories", str(dup)] + base) == 2
    assert membership.main(["--stories", str(empty)] + base) == 2

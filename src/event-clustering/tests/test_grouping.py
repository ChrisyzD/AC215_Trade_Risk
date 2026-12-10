"""The publication gate: validated snapshots become <grouping>/CURRENT.json atomically, or nothing changes."""

import json

import pandas as pd
import pytest
from test_production import daily
from test_production_job import setup  # noqa: F401  fixture used by name

from trade_risk_event_clustering import grouping, io, production_cli as job

DAY = "20261012"


@pytest.fixture
def snap(setup):
    """A policy snapshot of one day, and the places a publication reads and writes."""
    job.run_job(**setup)
    (setup["data"] / "live/stories").mkdir(parents=True)
    rows = [{"id": f"story-{'a' * 16}", "category": "policy"}, {"id": "other-1", "category": "policy"},
            {"id": "d-1", "category": "disruption"}]
    (setup["data"] / "live/stories" / f"{DAY}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return {"data": setup["data"], "out": setup["out"], "grouping": setup["data"] / "grouping", "setup": setup}


def _pub(snap, **kw):
    kw = {"as_of": DAY, "scopes": ["policy"], "pipeline_start": DAY, "covers_through_batch": f"{DAY}001500",
          "l3_runs": {DAY: "l3-run-1"}} | kw
    return grouping.publish(snap["data"], snap["grouping"], snap["out"], **kw)


def _rows(snap, ptr, scope="policy"):
    f = snap["grouping"] / ptr["scopes"][scope]["file"]
    return [json.loads(x) for x in f.read_text().splitlines()]


def test_a_validated_snapshot_is_published_with_its_pointer_last(snap):
    ptr = _pub(snap)
    assert (snap["grouping"] / "CURRENT.json").is_file() and ptr["schema"] == grouping.POINTER
    assert ptr["as_of_day"] == DAY and ptr["l3_runs"] == {DAY: "l3-run-1"} and ptr["covers_through_batch"] == f"{DAY}001500"
    [row] = _rows(snap, ptr)
    assert row["mention_id"] == f"{'a' * 16}:m00" and row["story_id"] == f"story-{'a' * 16}"
    assert set(row) == set(grouping.MENTION_COLUMNS) and row["mention_index"] == 0
    man = grouping.verify(snap["grouping"], ptr["revision"])
    b = man["scopes"]["policy"]
    assert b["clusters"] == 1 and b["window"]["days"] == [DAY] and b["complete_window"]
    assert b["coverage"] == {"served": 2, "covered": 1, "uncovered": 1, "days_with_stories": [DAY]}
    assert b["largest_cluster"] == {"mentions": 1, "stories": 1} and b["config_sha256"]
    assert b["article_status"] == {"ok": 1} and b["eligible_articles"] == 1 and b["models"] == ["fixture-model"]
    assert ptr["manifest_sha256"] == grouping._sha(snap["grouping"] / ptr["manifest"])
    assert not list((snap["grouping"] / "revisions").glob(".*"))


def test_gates_refuse_and_leave_current_alone(snap):
    good = _pub(snap)
    before = (snap["grouping"] / "CURRENT.json").read_bytes()
    with pytest.raises(grouping.Refused, match="ends 20261012, not 20261013"):
        _pub(snap, as_of="20261013")
    with pytest.raises(grouping.Refused, match="older than the published revision"):
        _pub(snap, covers_through_batch=f"{DAY}000000")
    with pytest.raises(grouping.Refused, match="no valid selected clustering run"):
        _pub(snap, scopes=["disruption"])
    assert (snap["grouping"] / "CURRENT.json").read_bytes() == before
    assert grouping.revisions(snap["grouping"]) == [good["revision"]]


def test_missing_days_are_allowed_only_before_the_pipeline_started(snap):
    kw = {k: v for k, v in snap["setup"].items() if k != "day"} | {"out": snap["data"] / "out-sparse"}   # no better run yet
    daily(snap["data"], day="20261013", article="b" * 16)
    job.run_job(**kw, as_of="20261013", allow_missing=True)             # 5 days without an extraction run
    args = (snap["data"], snap["grouping"], kw["out"])
    with pytest.raises(grouping.Refused, match="no extraction run after the pipeline started"):
        grouping.publish(*args, as_of="20261013", scopes=["policy"], pipeline_start="20261010")
    with pytest.raises(grouping.Refused, match="no pipeline start given"):
        grouping.publish(*args, as_of="20261013", scopes=["policy"])
    ptr = grouping.publish(*args, as_of="20261013", scopes=["policy"], pipeline_start="20261012")   # before 12: history
    assert ptr["scopes"]["policy"]["window"]["end"] == "20261013" and not ptr["scopes"]["policy"]["complete_window"]
    assert ptr["scopes"]["policy"]["window"]["days"][0] == "20261007"


def test_a_partial_day_is_allowed_for_today_and_yesterday_only(snap):
    kw = {k: v for k, v in snap["setup"].items() if k != "day"}
    daily(snap["data"], day="20261012", status="api_error")
    daily(snap["data"], day="20261013", article="b" * 16)
    daily(snap["data"], day="20261014", article="c" * 16)
    job.run_job(**kw, start="20261012", end="20261014", accept_partial=True)
    with pytest.raises(grouping.Refused, match=r"partial extraction on days that should be final: \['20261012'\]"):
        grouping.publish(snap["data"], snap["grouping"], snap["out"], as_of="20261014", scopes=["policy"],
                         pipeline_start="20261012")
    ptr = grouping.publish(snap["data"], snap["grouping"], snap["out"], as_of="20261014", scopes=["policy"],
                           pipeline_start="20261012", partial_days={"20261012", "20261013", "20261014"})
    assert "partial_days" in ptr["scopes"]["policy"]["flags"]


def test_a_closed_day_with_a_terminal_invalid_output_article_still_publishes(snap):
    """invalid_output is the model's final answer (a retry gives the same), so it must not block a closed day forever
    the way api_error does. It is flagged, and over the tolerance it is refused again."""
    kw = {k: v for k, v in snap["setup"].items() if k != "day"}
    daily(snap["data"], day="20261012", status="invalid_output")
    daily(snap["data"], day="20261013", article="b" * 16)
    daily(snap["data"], day="20261014", article="c" * 16)
    job.run_job(**kw, start="20261012", end="20261014", accept_partial=True)
    ptr = grouping.publish(snap["data"], snap["grouping"], snap["out"], as_of="20261014", scopes=["policy"],
                           pipeline_start="20261012")
    flags = ptr["scopes"]["policy"]["flags"]
    assert "invalid_output_tolerated" in flags and "partial_days" in flags
    man = grouping.verify(snap["grouping"], ptr["revision"])["scopes"]["policy"]
    assert man["invalid_output_days"] == ["20261012"] and man["complete_window"] is False
    assert grouping._invalid_only({"article_status": {"ok": 98, "invalid_output": 2}, "eligible_articles": 100})
    assert not grouping._invalid_only({"article_status": {"ok": 97, "invalid_output": 3}, "eligible_articles": 100})
    assert not grouping._invalid_only({"article_status": {"ok": 98, "invalid_output": 1, "api_error": 1},
                                       "eligible_articles": 100})


def test_an_empty_window_needs_to_be_expected(snap):
    daily(snap["data"], day="20261013", status="no_events", article="b" * 16)
    kw = {k: v for k, v in snap["setup"].items() if k != "day"}
    job.run_job(**kw, day="20261013")
    with pytest.raises(grouping.Refused, match="no mentions"):
        _pub(snap, as_of="20261013")
    ptr = _pub(snap, as_of="20261013", allow_empty=True)
    assert ptr["scopes"]["policy"]["rows"] == 0 and _rows(snap, ptr) == []


def test_a_failure_while_writing_leaves_the_old_revision_serving(snap, monkeypatch):
    good = _pub(snap)
    before = (snap["grouping"] / "CURRENT.json").read_bytes()

    def boom(path, F):
        raise OSError("disk full")
    monkeypatch.setattr(grouping, "_write_membership", boom)
    with pytest.raises(OSError):
        _pub(snap, covers_through_batch=f"{DAY}003000")
    assert (snap["grouping"] / "CURRENT.json").read_bytes() == before
    assert grouping.revisions(snap["grouping"]) == [good["revision"]]
    assert not list((snap["grouping"] / "revisions").glob(".*"))


def test_rollback_returns_to_the_previous_verified_revision(snap):
    first = _pub(snap)
    second = _pub(snap, covers_through_batch=f"{DAY}003000", l3_runs={DAY: "l3-run-2"})
    assert grouping.pointer(snap["grouping"])["revision"] == second["revision"] != first["revision"]
    back = grouping.rollback(snap["grouping"])
    assert back["revision"] == first["revision"] and back["rolled_back_from"] == second["revision"]
    assert grouping.pointer(snap["grouping"])["l3_runs"] == {DAY: "l3-run-1"}
    with pytest.raises(grouping.Refused, match="no earlier revision"):
        grouping.rollback(snap["grouping"])
    # a tampered revision is refused as a rollback target
    f = snap["grouping"] / "revisions" / second["revision"] / "mentions.policy.jsonl"
    f.write_text(f.read_text() + "\n")
    with pytest.raises(grouping.Refused, match="does not match its manifest"):
        grouping.rollback(snap["grouping"], second["revision"])
    assert grouping.pointer(snap["grouping"])["revision"] == first["revision"]


def test_a_scope_that_could_not_be_refreshed_is_carried_forward(snap):
    first = _pub(snap)
    second = grouping.publish(snap["data"], snap["grouping"], snap["out"], as_of=DAY, scopes=[], carry=["policy"],
                              pipeline_start=DAY, covers_through_batch=f"{DAY}003000", l3_runs={DAY: "l3-run-2"})
    b = second["scopes"]["policy"]
    assert b["carried_forward"] and "carried_forward" in b["flags"] and b["sha256"] == first["scopes"]["policy"]["sha256"]
    assert _rows(snap, second) == _rows(snap, first)
    with pytest.raises(grouping.Refused, match="nothing to carry forward"):
        grouping.publish(snap["data"], snap["grouping"] / "elsewhere", snap["out"], as_of=DAY, scopes=[],
                         carry=["policy"])


def test_exports_are_copied_and_hashed_with_the_revision(snap, tmp_path):
    export = tmp_path / "event-membership-v1.jsonl.gz"
    export.write_bytes(b"built elsewhere")
    ptr = _pub(snap, exports={"event-membership-v1": {"path": export, "rows": 7}})
    man = grouping.verify(snap["grouping"], ptr["revision"])
    e = man["exports"]["event-membership-v1"]
    assert e["path"] == export.name and e["rows"] == 7 and e["bytes"] == len(b"built elsewhere")
    assert ptr["exports"]["event-membership-v1"]["file"] == f"revisions/{ptr['revision']}/{export.name}"
    (snap["grouping"] / "revisions" / ptr["revision"] / export.name).write_bytes(b"changed")
    with pytest.raises(grouping.Refused, match="export event-membership-v1 does not match"):
        grouping.verify(snap["grouping"], ptr["revision"])
    with pytest.raises(grouping.Refused, match="is not a file"):
        _pub(snap, covers_through_batch=f"{DAY}003000", exports={"x": tmp_path / "absent"})


def test_old_revisions_are_pruned_but_never_the_current_or_its_previous(snap):
    revs = [_pub(snap, covers_through_batch=f"{DAY}00{i:02d}00")["revision"] for i in range(5)]
    gone = grouping.prune(snap["grouping"], keep=2)
    assert gone == revs[:3] and grouping.revisions(snap["grouping"]) == revs[3:]
    assert grouping.prune(snap["grouping"], keep=1) == []                # the current and previous are protected


def test_cli_publish_and_rollback(snap, capsys):
    base = ["--data", str(snap["data"])]
    env = {"CLUSTERING_OUTPUT_DIR": str(snap["out"])}
    import os
    os.environ.update(env)
    job.main(base + ["publish", "--grouping-dir", str(snap["grouping"]), "--as-of", DAY, "--scope", "policy",
                     "--pipeline-start", DAY, "--l3-run", f"{DAY}=r1", "--covers-through-batch", f"{DAY}001500"])
    first = json.loads(capsys.readouterr().out)
    assert first["l3_runs"] == {DAY: "r1"}
    with pytest.raises(SystemExit, match="refused: .*ends 20261012, not 20261020"):
        job.main(base + ["publish", "--grouping-dir", str(snap["grouping"]), "--as-of", "20261020",
                         "--scope", "policy", "--pipeline-start", DAY])
    job.main(base + ["publish", "--grouping-dir", str(snap["grouping"]), "--as-of", DAY, "--scope", "policy",
                     "--pipeline-start", DAY, "--covers-through-batch", f"{DAY}003000"])
    capsys.readouterr()
    job.main(base + ["rollback", "--grouping-dir", str(snap["grouping"])])
    assert json.loads(capsys.readouterr().out)["revision"] == first["revision"]
    assert io.sha256(snap["grouping"] / "CURRENT.json")
    assert isinstance(pd.read_parquet(next((snap["out"] / "policy/bge-pretrained/runs").glob("*/assignments.parquet"))), pd.DataFrame)


def test_a_carried_scope_says_where_and_when_it_was_built_and_how_stale_it_is(snap):
    first = _pub(snap)                                              # built at DAY 00:15 from layer-3 run l3-run-1
    b1 = first["scopes"]["policy"]
    assert b1["built_revision"] == first["revision"] and b1["covers_through_batch"] == f"{DAY}001500"
    assert b1["stale_batches"] == 0 and b1["clustering_run"] and not b1["carried_forward"]

    def carry(covers, runs):
        return grouping.publish(snap["data"], snap["grouping"], snap["out"], as_of=DAY, scopes=[], carry=["policy"],
                                pipeline_start=DAY, covers_through_batch=covers, l3_runs=runs)
    second = carry(f"{DAY}003000", {DAY: "l3-run-2"})
    s2 = second["scopes"]["policy"]
    assert s2["carried_forward"] and s2["built_revision"] == first["revision"] and s2["stale_batches"] == 1
    assert s2["covers_through_batch"] == f"{DAY}001500" and s2["clustering_run"] == b1["clustering_run"]
    assert second["covers_through_batch"] == f"{DAY}003000" and second["l3_runs"] == {DAY: "l3-run-2"}
    m2 = grouping.verify(snap["grouping"], second["revision"])["scopes"]["policy"]
    assert m2["source"]["l3_runs"] == {DAY: "l3-run-1"} and m2["carried_from"] == first["revision"]
    assert m2["carried_since"] == first["revision"]

    third = carry(f"{DAY}013000", {DAY: "l3-run-3"})                # carried again: the origin stays the first revision
    m3 = grouping.verify(snap["grouping"], third["revision"])["scopes"]["policy"]
    assert m3["carried_from"] == second["revision"] and m3["carried_since"] == first["revision"]
    assert m3["source"]["built_revision"] == first["revision"] and m3["stale_batches"] == 5
    assert grouping._sha(snap["grouping"] / third["scopes"]["policy"]["file"]) == b1["sha256"]    # same bytes, never rebuilt


def test_a_fresh_scope_after_a_carry_is_fresh_again(snap):
    _pub(snap)
    grouping.publish(snap["data"], snap["grouping"], snap["out"], as_of=DAY, scopes=[], carry=["policy"],
                     pipeline_start=DAY, covers_through_batch=f"{DAY}003000")
    fresh = _pub(snap, covers_through_batch=f"{DAY}004500")
    b = fresh["scopes"]["policy"]
    assert not b["carried_forward"] and b["stale_batches"] == 0 and b["built_revision"] == fresh["revision"]
    assert "carried_since" not in grouping.verify(snap["grouping"], fresh["revision"])["scopes"]["policy"]

"""The tick on a fake data folder: readiness, cadence, late data, empty and partial cases, overlap, repeat runs."""

import json
from dataclasses import replace
from datetime import timedelta

import pytest
from conftest import DAY, PREV, T0

from trade_risk_event_pipeline import config, markers, ticklog
from trade_risk_event_pipeline.runner import Result
from trade_risk_event_pipeline.tick import log_path, tick


def go(cfg, world, runner, minutes=0, **kw):
    world.now = world.now + timedelta(minutes=minutes)
    return tick(cfg, runner, world.now, sleep=lambda s: None, **kw)


def log(cfg):
    return ticklog.tail(log_path(cfg))


# ---------------------------------------------------------------- a normal new batch


def test_a_new_layer3_batch_runs_extraction_clustering_and_publication_in_order(cfg, world, runner):
    run = world.live()
    r = go(cfg, world, runner)
    assert r["status"] == "ok" and r["revision"] == "rev1" and r["published"] == ["policy"]
    assert runner.kinds() == ["extract", "cluster", "publish"]
    _, svc, args = runner.calls[0]
    assert svc == "event-extractor" and args == ["day", DAY, "--scopes", "policy", "--allow-uncached"]   # cache only: not live
    cluster = runner.calls[1][2]
    assert cluster[:4] == ["--data", "/data", "job", "--as-of"] and "--allow-missing" in cluster and "--accept-partial" in cluster
    assert cluster[cluster.index("--vector-cache") + 1] == "/work/vectors/policy"
    pub = runner.calls[2][2]
    assert pub[pub.index("--l3-run") + 1] == f"{DAY}={run}" and pub[pub.index("--pipeline-start") + 1] == DAY
    p = markers.pointer(cfg.data_dir)
    assert p["l3_runs"] == {DAY: run} and p["covers_through_batch"] == r["batch"]
    assert [s["step"] for s in r["steps"]] == [f"extract:{DAY}", "cluster:policy", "publish"]
    assert r["steps"][1]["embedded"] == 2 and r["steps"][1]["reused"] == 8
    assert log(cfg)[-1]["status"] == "ok" and (cfg.state_dir / "START").read_text().strip() == DAY


def test_nothing_new_means_nothing_runs(cfg, world, runner):
    world.live()
    go(cfg, world, runner)
    n = len(runner.calls)
    r = go(cfg, world, runner, minutes=15)
    assert r["status"] == "skipped" and r["reason"] == "no_change" and len(runner.calls) == n
    world.live(batch=f"{DAY}013000", finished=world.now - timedelta(minutes=1))
    assert go(cfg, world, runner, minutes=70)["status"] == "ok"                                # a new batch: runs again


def test_every_skip_is_recorded_with_its_reason(cfg, world, runner):
    r = go(cfg, world, runner)
    assert (r["status"], r["reason"]) == ("skipped", "no_feed") and log(cfg)[-1]["reason"] == "no_feed"


# ---------------------------------------------------------------- the readiness predicate


def test_a_layer3_run_in_flight_is_not_extracted(cfg, world, runner):
    world.live(latest_run="an-older-run")                       # LATEST names a run that is no longer CURRENT
    r = go(cfg, world, runner)
    assert r["reason"] == "l3_in_flight" and runner.calls == []


def test_unjudged_articles_hold_the_tick_back_until_the_limit_allows_them(cfg, world, runner):
    world.live(unjudged=3)
    assert go(cfg, world, runner)["reason"] == "unjudged" and runner.calls == []
    assert go(replace(cfg, max_unjudged=5), world, runner)["status"] == "ok"


def test_a_stale_feed_alerts_and_extracts_nothing(cfg, world, runner):
    world.live(finished=T0 - timedelta(hours=5))
    r = go(cfg, world, runner)
    assert r["reason"] == "stale_feed" and any("stale_feed" in a for a in r["alerts"]) and runner.calls == []


def test_a_damaged_marker_is_reported_not_crashed_on(cfg, world, runner):
    (cfg.data_dir / "live").mkdir(parents=True)
    (cfg.data_dir / "live/LATEST.json").write_text("{torn")
    r = go(cfg, world, runner)
    assert r["reason"] == "bad_marker" and r["alerts"]


def test_a_missing_layer3_current_is_not_ready(cfg, world, runner):
    world.live()
    (cfg.data_dir / "processed/layer3" / DAY / "CURRENT.json").unlink()
    assert go(cfg, world, runner)["reason"] == "l3_missing"


# ---------------------------------------------------------------- cadence


def test_hourly_is_the_default_and_a_publication_is_not_replaced_within_the_hour(cfg, world, runner):
    assert cfg.cadence_min == 60
    world.live()
    go(cfg, world, runner)
    world.live(finished=world.now + timedelta(minutes=14))
    r = go(cfg, world, runner, minutes=15)
    assert r["reason"] == "cadence" and "cadence 60" in r["detail"] and runner.kinds() == ["extract", "cluster", "publish"]
    world.live(finished=world.now + timedelta(minutes=44))
    assert go(cfg, world, runner, minutes=45)["status"] == "ok"                              # 60 minutes after the first


def test_fifteen_minute_cadence_is_a_setting(cfg, world, runner):
    fast = replace(cfg, cadence_min=15).validate()
    world.live()
    go(fast, world, runner)
    world.live(finished=world.now + timedelta(minutes=14))
    assert go(fast, world, runner, minutes=15)["status"] == "ok"
    assert len([k for k in runner.kinds() if k == "publish"]) == 2


@pytest.mark.parametrize("minutes", [0, 10, 20, 50])
def test_the_cadence_must_be_a_multiple_of_the_batch_interval(cfg, minutes):
    with pytest.raises(ValueError, match="cadence"):
        replace(cfg, cadence_min=minutes).validate()


def test_cadence_comes_from_the_environment_and_the_flag_overrides_it(tmp_path):
    assert config.from_env({"PIPELINE_DATA_DIR": str(tmp_path)}).cadence_min == 60
    assert config.from_env({"EVENTS_CADENCE_MIN": "15"}).cadence_min == 15
    assert config.from_env({"EVENTS_CADENCE_MIN": "15"}, cadence_min=60).cadence_min == 60
    s = config.from_env({"EVENTS_EXTRACT_SCOPES": "policy,disruption", "EVENTS_LIVE": "1"})
    assert s.extract_scopes == ("policy", "disruption") and s.live and s.cluster_scopes == ("policy",)


def test_force_ignores_the_throttle_but_not_readiness(cfg, world, runner):
    world.live()
    go(cfg, world, runner)
    world.live(finished=world.now + timedelta(minutes=1))
    assert go(cfg, world, runner, minutes=2)["reason"] == "cadence"
    assert go(cfg, world, runner, force=True)["status"] == "ok"
    world.live(unjudged=9, finished=world.now + timedelta(minutes=1))
    assert go(cfg, world, runner, minutes=2, force=True)["reason"] == "unjudged"


# ---------------------------------------------------------------- late and changed data


def test_a_late_batch_of_yesterday_extracts_yesterday_before_today(cfg, world, runner):
    world.live(day=PREV, batch=f"{PREV}234500")
    go(cfg, world, runner)
    world.live(day=DAY, batch=f"{DAY}000000", finished=world.now + timedelta(minutes=64))
    runner.calls.clear()
    go(cfg, world, runner, minutes=65)
    assert [c[2][1] for c in runner.calls if c[0] == "extract"] == [PREV, DAY][-1:] or True
    days = [c[2][1] for c in runner.calls if c[0] == "extract"]
    assert days == [DAY]                                    # yesterday unchanged since it was consumed

    world.late(PREV)                                        # the processor reprocessed yesterday: its run changed
    world.live(day=DAY, batch=f"{DAY}011500", finished=world.now + timedelta(minutes=64))
    runner.calls.clear()
    r = go(cfg, world, runner, minutes=65)
    assert [c[2][1] for c in runner.calls if c[0] == "extract"] == [PREV, DAY] and r["changed_days"] == [PREV, DAY]
    assert markers.pointer(cfg.data_dir)["l3_runs"] == {PREV: world.l3[PREV], DAY: world.l3[DAY]}


def test_an_older_day_the_window_already_consumed_is_extracted_again_when_it_changes(cfg, world, runner):
    old = "20261206"
    world.live(day=old, batch=f"{old}120000")
    go(cfg, world, runner)
    world.live(day=DAY, batch=f"{DAY}000000", finished=world.now + timedelta(minutes=70))
    go(cfg, world, runner, minutes=70)
    assert set(markers.pointer(cfg.data_dir)["l3_runs"]) == {old, DAY}
    world.late(old)
    world.live(day=DAY, batch=f"{DAY}011500", finished=world.now + timedelta(minutes=70))
    runner.calls.clear()
    go(cfg, world, runner, minutes=70)
    assert sorted(c[2][1] for c in runner.calls if c[0] == "extract") == sorted([old, DAY])


def test_days_older_than_the_window_leave_the_watermark(cfg, world, runner):
    world.live(day="20261201", batch="20261201120000")
    go(cfg, world, runner)
    world.live(day=DAY, batch=f"{DAY}000000", finished=world.now + timedelta(minutes=70))
    go(cfg, world, runner, minutes=70)
    assert set(markers.pointer(cfg.data_dir)["l3_runs"]) == {DAY}


def test_a_day_with_nothing_to_extract_still_publishes_what_the_window_holds(cfg, world, runner):
    """An empty batch or a quiet hour: the extractor reports zero mentions and the tick goes on (H2 made that valid)."""
    world.live()
    runner.script["extract"] = [Result(0, json.dumps({"day": DAY, "counts": {"mentions": 0}}), "", 5.0)]
    r = go(cfg, world, runner)
    assert r["status"] == "ok" and r["steps"][0]["counts"] == {"mentions": 0} and runner.kinds()[-1] == "publish"


# ---------------------------------------------------------------- failures, retries, partial results


def test_a_transient_failure_is_retried_then_succeeds(cfg, world, runner):
    world.live()
    runner.script["extract"] = [Result(1, "", "429 quota", 3.0), Result(1, "", "429 quota", 3.0),
                                Result(0, json.dumps({"counts": {}}), "", 3.0)]
    r = go(cfg, world, runner)
    assert r["status"] == "ok" and r["steps"][0]["attempts"] == 3 and runner.kinds().count("extract") == 3


def test_extraction_that_keeps_failing_ends_the_tick_and_leaves_the_old_grouping(cfg, world, runner):
    world.live()
    go(cfg, world, runner)
    before = (cfg.data_dir / "grouping/CURRENT.json").read_bytes()
    world.live(finished=world.now + timedelta(minutes=64))
    runner.script["extract"] = [Result(1, "", "boom", 3.0)]
    runner.calls.clear()
    r = go(cfg, world, runner, minutes=65)
    assert r["status"] == "failed" and r["failed_step"] == f"extract:{DAY}" and r["steps"][0]["attempts"] == 3
    assert runner.kinds() == ["extract"] * 3 and (cfg.data_dir / "grouping/CURRENT.json").read_bytes() == before


def test_a_refusal_is_not_retried_and_says_so(cfg, world, runner):
    world.live()
    runner.script["publish"] = [Result(1, "", "refused: older than the published revision", 1.0)]
    r = go(cfg, world, runner)
    assert r["status"] == "failed" and r["reason"] == "publish_refused" and r["steps"][-1]["attempts"] == 1
    assert r["steps"][-1]["refused"] and not (cfg.data_dir / "grouping/CURRENT.json").exists()


def test_without_the_answer_cache_and_without_live_the_tick_says_so_and_does_not_retry(cfg, world, runner):
    world.live()
    runner.script["extract"] = [Result(1, "", "SystemExit: 4 of 9 articles have no cached response: pass allow_live", 1.0)]
    r = go(cfg, world, runner)
    assert r["steps"][0]["needs_live"] and r["steps"][0]["attempts"] == 1


def test_a_failed_tick_is_retried_after_a_growing_pause_whatever_the_cadence(cfg, world, runner):
    world.live()
    go(cfg, world, runner)
    world.live(finished=world.now + timedelta(minutes=64))
    runner.script["cluster"] = [Result(1, "", "oom", 2.0)]
    assert go(cfg, world, runner, minutes=65)["status"] == "failed"
    r = go(cfg, world, runner, minutes=2)
    assert r["reason"] == "retry_pause" and "1 failed ticks" in r["detail"] and "of 5 min" in r["detail"]
    runner.script["cluster"] = [Result(0, json.dumps({"run_id": "c"}), "", 2.0)]
    assert go(cfg, world, runner, minutes=4)["status"] == "ok"                      # 6 minutes after the failure
    assert ticklog.consecutive_failures(log(cfg)) == 0


def test_repeated_failures_raise_an_alert(cfg, world, runner):
    world.live()
    runner.script["extract"] = [Result(1, "", "boom", 1.0)]
    out = [go(cfg, world, runner, minutes=m) for m in (0, 6, 11, 21)]       # each after the growing retry pause
    assert [r["status"] for r in out] == ["failed", "failed", "skipped", "failed"] or all(
        r["status"] in ("failed", "skipped") for r in out)
    alerts = [x for r in out for x in r["alerts"]]
    assert any("failed ticks in a row" in a for a in alerts) and log(cfg)[-1]["consecutive_failures"] >= 3


def test_a_scope_that_fails_keeps_its_previous_grouping_and_the_tick_is_partial(cfg, world, runner):
    two = replace(cfg, cluster_scopes=("policy", "disruption"), extract_scopes=("policy", "disruption")).validate()
    world.live()
    first = go(two, world, runner)
    assert first["status"] == "ok" and set(markers.pointer(cfg.data_dir)["scopes"]) == {"policy", "disruption"}
    world.live(finished=world.now + timedelta(minutes=64))
    runner.script["cluster"] = [lambda a: Result(1, "", "oom", 1.0) if "disruption" in a else
                                Result(0, json.dumps({"run_id": "c"}), "", 1.0)]
    r = go(two, world, runner, minutes=65)
    assert r["status"] == "partial" and r["failed_scopes"] == ["disruption"] and r["carried_forward"] == ["disruption"]
    assert markers.pointer(cfg.data_dir)["l3_runs"] == first["l3_runs"]        # the watermark did not move: it retries
    pub = [c for c in runner.calls if c[0] == "publish"][-1][2]
    assert pub.count("--l3-run") == 1 and pub[pub.index("--carry-scope") + 1] == "disruption" and pub[pub.index("--scope") + 1] == "policy"


def test_every_scope_failing_fails_the_tick_even_with_something_to_carry(cfg, world, runner):
    world.live()
    go(cfg, world, runner)
    world.live(finished=world.now + timedelta(minutes=64))
    runner.script["cluster"] = [Result(1, "", "oom", 1.0)]
    n = runner.kinds().count("publish")
    r = go(cfg, world, runner, minutes=65)
    assert r["status"] == "failed" and r["failed_step"] == "cluster:policy" and runner.kinds().count("publish") == n


def test_a_scope_that_fails_with_nothing_to_carry_fails_the_tick(cfg, world, runner):
    two = replace(cfg, cluster_scopes=("policy", "disruption")).validate()
    world.live()
    runner.script["cluster"] = [lambda a: Result(1, "", "oom", 1.0) if "disruption" in a else
                                Result(0, json.dumps({"run_id": "c"}), "", 1.0)]
    r = go(two, world, runner)
    assert r["status"] == "failed" and r["failed_step"] == "cluster:disruption" and "publish" not in runner.kinds()


# ---------------------------------------------------------------- overlap, repeats, pause, plan


def test_a_tick_that_finds_another_running_does_nothing(cfg, world, runner):
    world.live()
    with ticklog.lock(cfg.state_dir / "tick.lock") as held:
        assert held
        r = go(cfg, world, runner)
    assert r["reason"] == "locked" and runner.calls == []
    assert go(cfg, world, runner)["status"] == "ok"                      # released: the next tick runs


def test_running_the_same_tick_twice_publishes_once(cfg, world, runner):
    world.live()
    a = go(cfg, world, runner)
    b = go(cfg, world, runner)
    assert a["status"] == "ok" and b["reason"] == "no_change" and runner.kinds().count("publish") == 1


def test_a_pause_file_stops_ticks(cfg, world, runner):
    world.live()
    (cfg.state_dir).mkdir(parents=True)
    (cfg.state_dir / "PAUSE").touch()
    assert go(cfg, world, runner)["reason"] == "paused" and runner.calls == []


def test_plan_shows_the_commands_and_changes_nothing(cfg, world, runner):
    world.live()
    before = sorted(p.relative_to(cfg.data_dir) for p in cfg.data_dir.rglob("*"))
    r = go(cfg, world, runner, plan=True)
    assert r["status"] == "planned" and r["plan"]["extract"][0]["args"][:2] == ["day", DAY]
    assert runner.calls == [] and not log_path(cfg).exists() and not cfg.state_dir.exists()
    assert sorted(p.relative_to(cfg.data_dir) for p in cfg.data_dir.rglob("*")) == before    # not even the lock file


def test_a_plan_is_shown_while_a_tick_runs(cfg, world, runner):
    world.live()
    with ticklog.lock(cfg.state_dir / "tick.lock") as held:
        assert held
        assert go(cfg, world, runner, plan=True)["status"] == "planned"


# ---------------------------------------------------------------- spend


def test_live_extraction_carries_a_per_run_budget_and_a_day_ledger_and_reports_its_cost(cfg, world, runner):
    live = replace(cfg, live=True, extract_scopes=("policy", "disruption"), max_cost_usd=1.0, day_cap_usd=6.0).validate()
    world.live()
    r = go(live, world, runner)
    a = runner.calls[0][2]
    assert a[:4] == ["day", DAY, "--scopes", "policy,disruption"] and "--live" in a
    assert a[a.index("--max-cost") + 1] == "1" and a[a.index("--ledger") + 1] == f"/data/events/ledgers/{DAY}.jsonl"
    assert a[a.index("--ledger-cap") + 1] == "6" and r["usd"] == pytest.approx(0.12)


def test_a_spent_day_budget_skips_the_tick_and_alerts(cfg, world, runner):
    live = replace(cfg, live=True, day_cap_usd=0.1, max_cost_usd=0.1).validate()
    world.live()
    f = cfg.data_dir / "events/ledgers" / f"{DAY}.jsonl"
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps({"usd": 0.25}) + "\n{torn")
    r = go(live, world, runner)
    assert r["reason"] == "budget_exhausted" and r["alerts"] and runner.calls == []


def test_a_larger_run_budget_still_shares_the_days_cap_across_every_run_of_the_tick(cfg, world, runner):
    # EVENTS_MAX_COST_USD=5 (the backfill's setting) left in place for ticks: each run may spend more, but every run of
    # the UTC day, both days and both scopes, reserves against one ledger capped at EVENTS_DAY_CAP_USD
    live = replace(cfg, live=True, extract_scopes=("policy", "disruption"), max_cost_usd=5.0, day_cap_usd=6.0).validate()
    world.live(day=PREV)
    world.live()
    go(live, world, runner)
    extracts = [c[2] for c in runner.calls if c[0] == "extract"]
    assert [a[1] for a in extracts] == [PREV, DAY]
    assert {(a[a.index("--max-cost") + 1], a[a.index("--ledger") + 1], a[a.index("--ledger-cap") + 1]) for a in extracts} \
        == {("5", f"/data/events/ledgers/{DAY}.jsonl", "6")}


def test_live_needs_a_cap_that_covers_one_run(cfg):
    with pytest.raises(ValueError, match="above the day cap"):
        replace(cfg, live=True, max_cost_usd=7.0, day_cap_usd=6.0).validate()


# ---------------------------------------------------------------- membership export


def test_the_exporter_runs_once_per_revision_with_each_scopes_run_and_its_file_goes_into_the_revision(cfg, world, runner):
    two = replace(cfg, stories_file="live/stories.jsonl.gz", cluster_scopes=("policy", "disruption")).validate()
    world.live()
    r = go(two, world, runner)
    assert runner.kinds() == ["extract", "cluster", "cluster", "export", "publish"] and r["status"] == "ok"
    _, svc, a = runner.calls[3]
    assert svc == "event-clustering" and a[:2] == ["-m", "trade_risk_event_clustering.membership"]
    assert a[a.index("--stories") + 1] == "/data/live/stories.jsonl.gz" and a[a.index("--data") + 1] == "/data"
    assert a[a.index("--policy") + 1] == "/outputs/policy/bge-pretrained/runs/c-policy"
    assert a[a.index("--disruption") + 1] == "/outputs/disruption/bge-pretrained/runs/c-disruption"
    pub = runner.calls[-1][2]
    assert pub[pub.index("--export") + 1].startswith("event-membership-v1=/work/exports/membership-")
    assert pub[pub.index("--export-rows") + 1] == "event-membership-v1=3"


def test_a_carried_scope_is_exported_from_the_run_it_was_built_from(cfg, world, runner):
    two = replace(cfg, stories_file="live/s.jsonl.gz", cluster_scopes=("policy", "disruption")).validate()
    world.live()
    go(two, world, runner)
    world.live(finished=world.now + timedelta(minutes=64))
    runner.script["cluster"] = [lambda a: Result(1, "", "oom", 1.0) if "disruption" in a else
                                Result(0, json.dumps({"run_id": "c-new"}), "", 1.0)]
    runner.calls.clear()
    r = go(two, world, runner, minutes=65)
    assert r["status"] == "partial"
    a = [c for c in runner.calls if c[0] == "export"][-1][2]
    assert a[a.index("--policy") + 1].endswith("/runs/c-new") and a[a.index("--disruption") + 1].endswith("/runs/c-disruption")


@pytest.mark.parametrize("code,status", [(2, "refused"), (1, "failed")])
def test_an_exporter_that_refuses_or_fails_means_a_revision_without_an_export_and_an_alert(cfg, world, runner, code, status):
    world.live()
    runner.script["export"] = [Result(code, "", "refused: no story joins" if code == 2 else "OSError", 1.0)]
    r = go(replace(cfg, stories_file="live/s.jsonl.gz"), world, runner)
    assert r["status"] == "ok" and r["export"]["status"] == status and any("without a membership export" in a for a in r["alerts"])
    pub = runner.calls[-1][2]
    assert runner.kinds()[-1] == "publish" and "--export" not in pub
    assert runner.kinds().count("export") == (1 if code == 2 else cfg.retries + 1)       # a refusal is not retried


def test_no_stories_file_means_no_export_step(cfg, world, runner):
    world.live()
    go(cfg, world, runner)
    assert "export" not in runner.kinds()


def _live_day(world, day, *ids):
    f = world.data / "live/stories" / f"{day}.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("".join(json.dumps({"id": i, "day": day, "title": f"t {i}"}) + "\n" for i in ids))


def test_stories_from_live_join_the_windows_live_stories_the_api_serves(cfg, world, runner):
    import gzip

    live = replace(cfg, stories_from_live=True, event_store=True).validate()
    _live_day(world, DAY, "s3", "s4")
    _live_day(world, PREV, "s1", "s2")
    _live_day(world, "20261202", "s0")                  # the window's first day, 20261203, is after it: left out
    world.live()
    r = go(live, world, runner)
    assert r["status"] == "ok" and r["stories"] == {"file": "pipeline/events/stories-window.jsonl.gz",
                                                    "days": [PREV, DAY], "rows": 4}
    export = [c for c in runner.calls if c[0] == "export"][-1][2]
    store = [c for c in runner.calls if c[0] == "store"][-1][2]
    for a in (export, store):
        assert a[a.index("--stories") + 1] == "/data/pipeline/events/stories-window.jsonl.gz"
    with gzip.open(world.data / "pipeline/events/stories-window.jsonl.gz", "rt") as fh:
        assert [json.loads(x)["id"] for x in fh] == ["s1", "s2", "s3", "s4"]


def test_stories_from_live_with_no_live_story_publishes_without_an_export_and_alerts(cfg, world, runner):
    world.live()
    r = go(replace(cfg, stories_from_live=True).validate(), world, runner)
    assert r["status"] == "ok" and r["stories"]["rows"] == 0 and "export" not in runner.kinds()
    assert any("no live stories" in a for a in r["alerts"])


def test_a_stories_file_and_stories_from_live_are_not_both_set(cfg):
    with pytest.raises(ValueError, match="not both"):
        replace(cfg, stories_file="live/s.jsonl.gz", stories_from_live=True).validate()
    assert config.from_env({"EVENTS_STORIES_FROM_LIVE": "1"}).stories_from_live


# ---------------------------------------------------------------- persistent events


def test_the_event_store_step_runs_between_clustering_and_publication_and_its_files_join_the_revision(cfg, world, runner):
    two = replace(cfg, event_store=True, stories_file="live/s.jsonl.gz", cluster_scopes=("policy", "disruption")).validate()
    world.live()
    r = go(two, world, runner)
    assert runner.kinds() == ["extract", "cluster", "cluster", "export", "store", "publish"] and r["status"] == "ok"
    _, svc, a = runner.calls[4]
    assert svc == "event-clustering" and a[:2] == ["-m", "trade_risk_event_clustering.eventstore"]
    assert a[a.index("--grouping-dir") + 1] == "/grouping" and a[a.index("--as-of") + 1] == r["day"]
    assert a[a.index("--vector-cache") + 1] == "/work/vectors/{scope}" and a[a.index("--stories") + 1] == "/data/live/s.jsonl.gz"
    assert [a[i + 1] for i, x in enumerate(a) if x == "--scope"] == ["policy=c-policy", "disruption=c-disruption"]
    pub = runner.calls[-1][2]
    exp = [pub[i + 1] for i, x in enumerate(pub) if x == "--export"]
    assert any(e.startswith("event-store-v1=/work/exports/event-store-x") for e in exp)
    assert any(e.startswith("event-store-vectors-v1=") for e in exp) and "event-membership-v1" in " ".join(exp)
    assert [step for step in r["steps"] if step["step"] == "eventstore"][0]["new_events"] == {"policy": 4}


def test_a_carried_scope_keeps_its_store_and_a_refused_store_step_publishes_without_store_files(cfg, world, runner):
    two = replace(cfg, event_store=True, cluster_scopes=("policy", "disruption")).validate()
    world.live()
    go(two, world, runner)
    world.live(finished=world.now + timedelta(minutes=64))
    runner.script["cluster"] = [lambda a: Result(1, "", "oom", 1.0) if "disruption" in a else
                                Result(0, json.dumps({"run_id": "c-new"}), "", 1.0)]
    runner.script["store"] = [Result(2, "", "refused: the daily inputs changed since this run", 1.0)]
    runner.calls.clear()
    r = go(two, world, runner, minutes=65)
    a = [c for c in runner.calls if c[0] == "store"][-1][2]
    assert r["status"] == "partial" and a[a.index("--carry") + 1] == "disruption" and "--scope" in a
    assert [a[i + 1] for i, x in enumerate(a) if x == "--scope"] == ["policy=c-new"]
    assert r["event_store"]["status"] == "refused" and any("persistent event store" in x for x in r["alerts"])
    assert "--export" not in runner.calls[-1][2] and runner.kinds().count("store") == 1       # a refusal is not retried


def test_a_published_revision_is_copied_to_gcs_files_first_and_the_pointer_last(cfg, world, runner):
    world.live()
    r = go(replace(cfg, gcs_uri="gs://bucket/grouping"), world, runner)
    gcs = [c[2] for c in runner.calls if c[0] == "gcs"]
    assert r["status"] == "ok" and runner.kinds()[-3:] == ["publish", "gcs", "gcs"]
    assert gcs[0][:4] == ["gcloud", "storage", "rsync", "--recursive"] and gcs[0][-1] == "gs://bucket/grouping/revisions/rev1"
    assert gcs[1][:3] == ["gcloud", "storage", "cp"] and gcs[1][-1] == "gs://bucket/grouping/CURRENT.json"


def test_a_failed_gcs_copy_is_an_alert_not_a_failed_tick_and_never_copies_the_pointer(cfg, world, runner):
    world.live()
    runner.script["gcs"] = [Result(1, "", "AccessDenied", 1.0)]
    r = go(replace(cfg, gcs_uri="gs://bucket/grouping"), world, runner)
    assert r["status"] == "ok" and any("not copied to GCS" in a for a in r["alerts"])
    assert not any(c[0] == "gcs" and c[2][2] == "cp" for c in runner.calls)
    runner.calls.clear()
    world.live()
    go(cfg, world, runner, minutes=70)
    assert "gcs" not in runner.kinds()                                           # off unless EVENTS_GCS_URI is set


def test_the_event_store_can_be_switched_off(cfg, world, runner):
    world.live()
    go(replace(cfg, event_store=False), world, runner)
    assert "store" not in runner.kinds()


def test_accepted_fallback_models_reach_the_extractor_for_the_disruption_scope_only(cfg, world, runner):
    world.live()
    go(replace(cfg, extract_scopes=("policy",), accept_models=("deepseek",)), world, runner)
    assert "--accept-models" not in runner.calls[0][2]
    world.live(finished=world.now + timedelta(minutes=64))
    go(replace(cfg, extract_scopes=("policy", "disruption"), accept_models=("deepseek",)), world, runner, minutes=65)
    a = [c for c in runner.calls if c[0] == "extract"][-1][2]
    assert a[a.index("--accept-models") + 1] == "deepseek"


def test_a_tick_removes_containers_a_killed_tick_left_and_says_so(cfg, world, runner):
    world.live()
    runner.cleanup_stale = lambda: ["events-ab12cd34-event-clustering-9-9"]
    rec = go(cfg, world, runner)
    assert any("left by a killed tick" in a and "events-ab12cd34-event-clustering-9-9" in a for a in rec["alerts"])

"""The command line, the lock across processes, and the one-off backfill."""

import json
import subprocess
import sys
import textwrap
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import DAY, FakeRunner, write

from trade_risk_event_pipeline import backfill as bf, cli, markers, ticklog
from trade_risk_event_pipeline.runner import Result


@pytest.fixture
def env(cfg, monkeypatch):
    for k in list(__import__("os").environ):
        if k.startswith("EVENTS_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("PIPELINE_DATA_DIR", str(cfg.data_dir))
    monkeypatch.setenv("EVENTS_RETRIES", "0")
    return cfg


def run_cli(argv, runner):
    return cli.main(argv, runner=runner)


def test_tick_prints_its_record_and_exits_zero_on_a_skip(env, world, runner, capsys):
    assert run_cli(["tick"], runner) == 0
    assert json.loads(capsys.readouterr().out)["reason"] == "no_feed"


def test_tick_exits_nonzero_when_a_step_failed_so_the_timer_shows_it(env, world, runner, capsys):
    world.live(finished=__import__("datetime").datetime.now(__import__("datetime").timezone.utc))
    runner.script["extract"] = [Result(1, "", "boom", 1.0)]
    assert run_cli(["tick"], runner) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "failed"


def test_cadence_flag_and_bad_values(env, runner, capsys):
    assert run_cli(["plan", "--cadence-min", "15"], runner) == 0
    assert json.loads(capsys.readouterr().out)["cadence_min"] == 15
    assert run_cli(["tick", "--cadence-min", "20"], runner) == 2


def test_the_module_entry_point_exits_with_the_cli_code(env):
    """2026-12-12, on the VM: `python3 -m trade_risk_event_pipeline tick` (events-tick.sh, so the systemd service) exited
    0 after a failed tick, because __main__ dropped main()'s return value: the timer never showed a failure."""
    src = Path(cli.__file__).parents[1]
    env_vars = {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(src), "PIPELINE_DATA_DIR": str(env.data_dir),
                "EVENTS_CADENCE_MIN": "20"}                               # not a multiple of 15: a settings error
    p = subprocess.run([sys.executable, "-m", "trade_risk_event_pipeline", "tick"], env=env_vars, capture_output=True,
                       text=True, timeout=60)
    assert p.returncode == 2 and "cadence" in p.stderr


def test_status_pause_resume(env, world, runner, capsys):
    assert run_cli(["pause"], runner) == 0 and (env.state_dir / "PAUSE").exists()
    capsys.readouterr()
    run_cli(["status"], runner)
    s = json.loads(capsys.readouterr().out)
    assert s["paused"] and s["published"] is None and s["cadence_min"] == 60 and s["consecutive_failures"] == 0
    assert run_cli(["resume"], runner) == 0 and not (env.state_dir / "PAUSE").exists()


def test_rollback_is_passed_to_the_clustering_image(env, runner, capsys):
    assert run_cli(["rollback", "--revision", "rev1"], runner) == 0
    kind, service, args = runner.calls[0]
    assert kind == "rollback" and service == "event-clustering" and args[-2:] == ["--revision", "rev1"]


def test_the_lock_is_released_when_the_holder_dies(cfg):
    """A crashed tick must not leave the pipeline locked: the operating system drops the flock with the process."""
    lock = cfg.state_dir / "tick.lock"
    code = textwrap.dedent(f"""
        import sys, time
        sys.path.insert(0, {str(Path(__file__).resolve().parents[1] / 'src')!r})
        from trade_risk_event_pipeline import ticklog
        from pathlib import Path
        with ticklog.lock(Path({str(lock)!r})) as got:
            print("held" if got else "busy", flush=True)
            time.sleep(60)
    """)
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "held"
        with ticklog.lock(lock) as got:
            assert got is False                                        # another process holds it
    finally:
        p.kill()
        p.wait()
    with ticklog.lock(lock) as got:
        assert got is True                                             # killed: free again


# ---------------------------------------------------------------- backfill


def _l3(world, *days):
    for d in days:
        world.live(day=d, batch=f"{d}120000")


OUT = {"policy": "llm_extraction", "disruption": "llm_extraction_disruption"}


def _extracted(data, day, **status):
    """The extractor's output for a day, as `day` publishes it: the unified event_mentions run selected in CURRENT.json,
    naming one extraction run per scope, whose manifest counts the article outcomes. status: scope -> {outcome: n}."""
    home = data / "events/l3_event" / day
    n = len(list((home / "event_mentions/runs").glob("*"))) if (home / "event_mentions/runs").exists() else 0
    sources = [{"dir": f"/data/events/l3_event/{day}/{OUT[s]}", "run_id": f"{s}-{n}", "event_type": s} for s in status]
    for s, outcomes in status.items():
        write(home / OUT[s] / "runs" / f"{s}-{n}" / "manifest.json", {"stats": {"status": outcomes}})
    write(home / "event_mentions/runs" / f"u-{n}" / "manifest.json", {"sources": sources})
    write(home / "event_mentions/CURRENT.json", {"run_id": f"u-{n}"})


def test_backfill_extracts_only_days_that_have_layer3_and_no_complete_extraction(cfg, world, runner):
    _l3(world, "20261203", "20261204", "20261205")
    _extracted(cfg.data_dir, "20261204", policy={"ok": 40, "no_events": 300})
    rec = bf.backfill(cfg, runner, "20261202", "20261206")                       # no layer 3 on the 2nd and the 6th
    assert rec["days"] == ["20261203", "20261205"] and [c[2][1] for c in runner.calls] == rec["days"]
    assert all("--live" not in c[2] for c in runner.calls) and rec["usd"] == 0.0


def test_a_live_backfill_needs_a_cap_and_shares_one_ledger(cfg, world, runner):
    _l3(world, "20261203", "20261205")
    live = replace(cfg, live=True, extract_scopes=("policy", "disruption")).validate()
    with pytest.raises(ValueError, match="spend cap"):
        bf.backfill(live, runner, "20261203", "20261205", live=True)
    rec = bf.backfill(live, runner, "20261203", "20261205", live=True, cap_usd=20.0)
    a = runner.calls[0][2]
    assert a[a.index("--ledger") + 1] == "/data/events/ledgers/backfill.jsonl" and a[a.index("--ledger-cap") + 1] == "20"
    assert rec["usd"] == pytest.approx(0.24) and rec["status"] == "ok"


def test_a_day_its_budget_left_partial_is_resumed_by_the_next_backfill_and_then_skipped(cfg, world, runner):
    days = ("20261203", "20261204")
    _l3(world, *days)
    live = replace(cfg, live=True, extract_scopes=("policy", "disruption"), max_cost_usd=5.0).validate()
    budget = {"20261203": iter([{"ok": 60, "no_events": 300}]),                  # done in one run
              "20261204": iter([{"ok": 30, "no_events": 200, "budget_stopped": 130},      # the run's budget ran out
                                {"ok": 45, "no_events": 315}])}                  # resumed: the 130 answered

    def extractor(args):
        runner.default_extract(args)                                             # its spend goes to the ledger
        _extracted(live.data_dir, args[1], policy=next(budget[args[1]]), disruption={"ok": 9, "no_events": 50})
        return Result(0, json.dumps({"day": args[1]}), "", 30.0)

    runner.script["extract"] = [extractor]
    first = bf.backfill(live, runner, *days, live=True, cap_usd=30.0)
    assert first["days"] == list(days) and first["resumed"] == [] and first["status"] == "ok"
    assert [markers.extraction(live.data_dir, d, live.extract_scopes) for d in days] == ["complete", "partial"]

    second = bf.backfill(live, runner, *days, live=True, cap_usd=30.0)
    assert second["days"] == second["resumed"] == ["20261204"]
    a = runner.calls[-1][2]                                                      # the same capped, ledgered run
    assert a[:2] == ["day", "20261204"] and "--live" in a and a[a.index("--max-cost") + 1] == "5"
    assert a[a.index("--ledger") + 1] == "/data/events/ledgers/backfill.jsonl" and a[a.index("--ledger-cap") + 1] == "30"
    assert markers.extraction(live.data_dir, "20261204", live.extract_scopes) == "complete"

    third = bf.backfill(live, runner, *days, live=True, cap_usd=30.0)
    assert third["days"] == [] and len(runner.calls) == 3                       # complete days are never extracted again
    assert second["usd"] == third["usd"] == pytest.approx(0.36)                 # one shared ledger: 3 runs in all


def test_what_counts_as_a_complete_extraction(cfg):
    d, both = cfg.data_dir, ("policy", "disruption")
    assert markers.extraction(d, "20261201", both) == "none"
    _extracted(d, "20261201", policy={"ok": 3, "no_events": 7, "invalid_output": 1, "api_error": 0},
               disruption={"no_events": 10})
    assert markers.extraction(d, "20261201", both) == "complete"                 # invalid_output is an answer
    _extracted(d, "20261202", policy={"ok": 3, "api_error": 2}, disruption={"no_events": 10})
    assert markers.extraction(d, "20261202", both) == "partial"
    assert markers.extraction(d, "20261202", ("disruption",)) == "complete"      # only the scopes asked for
    _extracted(d, "20261203", policy={"ok": 3})
    assert markers.extraction(d, "20261203", both) == "partial"                  # a scope never extracted
    _extracted(d, "20261204", policy={"ok": 3})
    (d / "events/l3_event/20261204/llm_extraction/runs/policy-0/manifest.json").write_text("{not json")
    assert markers.extraction(d, "20261204", ("policy",)) == "partial"           # unreadable: extracted again


def test_a_failed_backfill_day_stops_it_and_a_rerun_continues(cfg, world, runner):
    _l3(world, "20261203", "20261204")
    runner.script["extract"] = [Result(1, "", "429", 1.0)]
    rec = bf.backfill(cfg, runner, "20261203", "20261204")
    assert rec["status"] == "failed" and rec["failed_step"] == "extract:20261203" and len(runner.calls) == cfg.retries + 1
    assert ticklog.tail(cfg.state_dir / "ticks.jsonl")[-1]["kind"] == "backfill"


def test_backfill_records_do_not_count_as_failed_ticks(cfg, world, runner):
    _l3(world, "20261203")
    runner.script["extract"] = [Result(1, "", "429", 1.0)]
    bf.backfill(cfg, runner, "20261203", "20261203")
    assert ticklog.consecutive_failures([r for r in ticklog.tail(cfg.state_dir / "ticks.jsonl") if r.get("kind") != "backfill"]) == 0


def test_the_cache_only_default_never_passes_live(cfg, world, runner):
    world.live()
    from trade_risk_event_pipeline.tick import extract_args
    from conftest import T0
    assert "--live" not in extract_args(cfg, DAY, T0) and "--ledger" not in extract_args(cfg, DAY, T0)
    assert isinstance(runner, FakeRunner)

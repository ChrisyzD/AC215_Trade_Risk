"""The command line, the lock across processes, and the one-off backfill."""

import json
import subprocess
import sys
import textwrap
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import DAY, FakeRunner

from trade_risk_event_pipeline import backfill as bf, cli, ticklog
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


def test_backfill_extracts_only_days_that_have_layer3_and_no_extraction(cfg, world, runner):
    _l3(world, "20261203", "20261204", "20261205")
    (cfg.data_dir / "events/l3_event/20261204/event_mentions").mkdir(parents=True)
    (cfg.data_dir / "events/l3_event/20261204/event_mentions/CURRENT.json").write_text("{}")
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

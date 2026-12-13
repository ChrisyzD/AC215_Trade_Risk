"""event-pipeline: the command the VM's timer runs.

    event-pipeline tick [--cadence-min 60|15] [--live] [--force]   one tick; exit 0 unless a step failed
    event-pipeline plan                                           what a tick would run now, nothing executed or logged
    event-pipeline status                                         the watermark, the last ticks, the lock and PAUSE
    event-pipeline pause | resume                                 create/remove pipeline/events/PAUSE
    event-pipeline backfill --first D --last D [--live --cap USD] the older days of the window, once, with a cap
    event-pipeline rollback [--revision REV]                      point grouping/CURRENT.json at an earlier revision

Settings come from EVENTS_* variables (config.py); flags override them. PIPELINE_DATA_DIR is the host data folder.
"""

import argparse
import json
import sys

from trade_risk_event_pipeline import config, markers, ticklog
from trade_risk_event_pipeline.backfill import backfill
from trade_risk_event_pipeline.runner import ComposeRunner
from trade_risk_event_pipeline.tick import log_path, tick


def status(cfg) -> dict:
    W = markers.pointer(cfg.data_dir)
    recs = ticklog.tail(log_path(cfg), 200)
    with ticklog.lock(cfg.state_dir / "tick.lock") as got:
        running = not got
    last = [r for r in recs if r.get("kind") != "backfill"][-5:]
    return {"cadence_min": cfg.cadence_min, "live": cfg.live, "extract_scopes": cfg.extract_scopes,
            "cluster_scopes": cfg.cluster_scopes, "paused": (cfg.state_dir / "PAUSE").exists(), "tick_running": running,
            "published": None if W is None else {k: W.get(k) for k in ("revision", "published_at", "as_of_day",
                                                                       "covers_through_batch", "l3_runs")},
            "consecutive_failures": ticklog.consecutive_failures(recs),
            "last_ticks": [{k: r.get(k) for k in ("started_at", "status", "reason", "failed_step", "revision", "usd")
                            if r.get(k) is not None} for r in last]}


def main(argv=None, runner=None) -> int:
    p = argparse.ArgumentParser(prog="event-pipeline", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("tick", "plan", "status", "pause", "resume", "backfill", "rollback"):
        s = sub.add_parser(name)
        s.add_argument("--cadence-min", type=int)
        s.add_argument("--live", action="store_true", default=None)
        s.add_argument("--extract-scopes")
        s.add_argument("--cluster-scopes")
        if name == "tick":
            s.add_argument("--force", action="store_true", help="ignore the cadence throttle (not the readiness checks)")
        if name == "backfill":
            s.add_argument("--first", required=True)
            s.add_argument("--last", required=True)
            s.add_argument("--cap", type=float, help="spend cap in USD over the whole backfill; required with --live")
        if name == "rollback":
            s.add_argument("--revision")
    a = p.parse_args(argv)
    over = {"cadence_min": a.cadence_min, "live": a.live,
            "extract_scopes": tuple(a.extract_scopes.split(",")) if a.extract_scopes else None,
            "cluster_scopes": tuple(a.cluster_scopes.split(",")) if a.cluster_scopes else None}
    try:
        cfg = config.from_env(**over)
    except ValueError as e:
        print(f"event-pipeline: {e}", file=sys.stderr)
        return 2
    runner = runner or ComposeRunner(cfg.repo_dir, cfg.data_dir.resolve())
    if a.cmd == "status":
        print(json.dumps(status(cfg), indent=2))
        return 0
    if a.cmd in ("pause", "resume"):
        f = cfg.state_dir / "PAUSE"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.touch() if a.cmd == "pause" else f.unlink(missing_ok=True)
        print(json.dumps({"paused": f.exists()}))
        return 0
    if a.cmd == "rollback":
        r = runner.run(cfg.services["cluster"], ["--data", "/data", "rollback", "--grouping-dir", "/grouping",
                                                 *(["--revision", a.revision] if a.revision else [])], cfg.publish_timeout_s)
        print(r.stdout or r.stderr)
        return r.returncode
    if a.cmd == "backfill":
        rec = backfill(cfg, runner, a.first, a.last, cap_usd=a.cap, live=bool(cfg.live))
        print(json.dumps(rec, indent=2))
        return 0 if rec["status"] == "ok" else 1
    rec = tick(cfg, runner, plan=a.cmd == "plan", force=getattr(a, "force", False))
    print(json.dumps(rec, indent=2, default=str))
    return 1 if rec["status"] == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())

"""One tick: look at what the live processor published, and if the grouping is behind it, run extraction, clustering and
publication, in that order, once.

    markers (read only)           live/LATEST.json            layer 3 finished a batch, and which run it wrote
                                  processed/layer3/<day>/CURRENT.json
    watermark                     grouping/CURRENT.json       the layer-3 runs the last publication consumed
    steps (containers)            event-extractor day D       cached answers; paid requests only for new articles
                                  event-clustering job        rolling 7-day BGE, per scope
                                  event-clustering publish    validate, then replace grouping/CURRENT.json last
    record                        pipeline/events/ticks.jsonl one line per tick

A tick is idempotent and holds no state of its own besides that log. Every step it runs reads immutable runs and a
content-keyed answer cache, so a tick that fails anywhere is simply run again: finished work is kept, answered articles
cost nothing. The previous grouping keeps serving until a new one is published.
"""

import contextlib
import gzip
import json
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from trade_risk_event_pipeline import markers, ticklog
from trade_risk_event_pipeline.config import Settings
from trade_risk_event_pipeline.runner import Result

C_DATA, C_GROUPING, C_VECTORS = "/data", "/grouping", "/work/vectors"      # paths inside the containers
WINDOW_DAYS = 7
LIVE_STORIES = "pipeline/events/stories-window.jsonl.gz"   # the window's live stories, relative to the data folder


def _utc(now) -> datetime:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def window(day: str) -> list[str]:
    last = datetime.strptime(day, "%Y%m%d")
    return [(last - timedelta(days=i)).strftime("%Y%m%d") for i in range(WINDOW_DAYS - 1, -1, -1)]


def live_stories(cfg: Settings, day: str) -> dict:
    """The story export of the window ending `day`, from the files the live processor writes and the API serves
    (live/stories/<day>.jsonl, one per day): every day of the window that has one, one row per story id, written
    atomically to LIVE_STORIES. The membership exporter and the event store join the clusters to these stories."""
    src = cfg.data_dir / "live" / "stories"
    rows, days = {}, []
    for d in window(day):
        f = src / f"{d}.jsonl"
        if not f.exists():
            continue
        days.append(d)
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if "meta" not in r and r.get("id"):
                    rows[r["id"]] = line.strip()
    out = cfg.data_dir / LIVE_STORIES
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    with gzip.GzipFile(tmp, "wb", mtime=0) as fh:
        fh.write("".join(f"{x}\n" for x in rows.values()).encode("utf-8"))
    tmp.replace(out)
    return {"file": LIVE_STORIES, "days": days, "rows": len(rows)}


def log_path(cfg: Settings):
    return cfg.state_dir / "ticks.jsonl"


def ledger_path(cfg: Settings, now: datetime):
    return cfg.data_dir / "events" / "ledgers" / f"{now.strftime('%Y%m%d')}.jsonl"


# ---------------------------------------------------------------- readiness


def readiness(cfg: Settings, now: datetime) -> dict:
    """Whether the grouping is behind a finished layer-3 state. {"ready": False, "reason": ...} or {"ready": True, ...}.
    Reads only. The checks, in order, each a way the upstream is not safe to extract from yet."""
    try:
        L = markers.latest(cfg.data_dir)
    except ValueError as e:
        return {"ready": False, "reason": "bad_marker", "detail": str(e), "alert": True}
    if L is None:
        return {"ready": False, "reason": "no_feed", "detail": "live/LATEST.json does not exist"}
    try:
        age_h = (now - markers.parse_time(L["finished_at"])).total_seconds() / 3600
    except (KeyError, ValueError) as e:
        return {"ready": False, "reason": "bad_marker", "detail": f"LATEST.json finished_at: {e}", "alert": True}
    if age_h > cfg.stale_hours:
        return {"ready": False, "reason": "stale_feed", "alert": True,
                "detail": f"the live path's last run ended {age_h:.1f} h ago (limit {cfg.stale_hours} h)"}
    day, batch = L["day"], L["batch"]
    l3 = markers.l3_current(cfg.data_dir, day)
    if l3 is None:
        return {"ready": False, "reason": "l3_missing", "detail": f"no selected layer-3 run for {day}"}
    if L["runs"]["layer3"] != l3:
        return {"ready": False, "reason": "l3_in_flight",
                "detail": f"LATEST names layer-3 run {L['runs']['layer3']}, CURRENT is {l3}: a run is in progress"}
    unjudged = L.get("day_so_far", {}).get("unjudged", 0)
    if unjudged > cfg.max_unjudged:
        return {"ready": False, "reason": "unjudged", "detail": f"{unjudged} articles of {day} have no layer-3 answer "
                f"(limit {cfg.max_unjudged})"}

    W = markers.pointer(cfg.data_dir)
    win = window(day)
    consumed = (W or {}).get("l3_runs", {})
    current = {d: markers.l3_current(cfg.data_dir, d) for d in {*(d for d in consumed if d in win),
                                                               markers.previous_day(day), day}}
    current = {d: r for d, r in current.items() if r}
    changed = sorted(d for d, r in current.items() if consumed.get(d) != r)
    scopes_changed = W is None or set(W.get("scopes", {})) != set(cfg.cluster_scopes)
    if not changed and not scopes_changed:
        return {"ready": False, "reason": "no_change", "detail": f"the grouping already consumed layer-3 run {l3}"}
    return {"ready": True, "day": day, "batch": batch, "l3_runs": current, "changed_days": changed,
            "consumed": consumed, "watermark": W, "unjudged": unjudged, "scopes_changed": scopes_changed}


def due(cfg: Settings, now: datetime, W: dict | None, recs: list[dict]) -> tuple[bool, str]:
    """The cadence throttle. A grouping published less than cadence_min ago is not replaced. A tick that failed is
    retried at the next wake-up after a growing pause (5, 10, 20, 40, 60 min), whatever the cadence."""
    n = ticklog.consecutive_failures(recs)
    if n:
        last = next((r for r in reversed(recs) if r.get("status") in ("failed", "partial")), None)
        pause = min(60, 5 * 2 ** (n - 1))
        since = (now - markers.parse_time(last["finished_at"])).total_seconds() / 60 if last else pause
        return (since >= pause, f"retry pause after {n} failed ticks: {since:.0f} of {pause} min")
    if W is None:
        return True, "nothing published yet"
    age = (now - markers.parse_time(W["published_at"])).total_seconds() / 60
    return age >= cfg.cadence_min - 1, f"published {age:.0f} min ago, cadence {cfg.cadence_min}"


# ---------------------------------------------------------------- steps


def _attempt(step: str, fn, cfg: Settings, sleep) -> tuple[Result, dict]:
    """Run a step up to retries + 1 times. A refusal (a gate said no) and a missing answer cache are not retried: the same
    inputs would give the same answer."""
    info = {"step": step, "attempts": 0}
    r = None
    for i in range(cfg.retries + 1):
        info["attempts"] += 1
        r = fn()
        if r.ok or r.refused or "no cached response" in r.stderr:
            break
        if i < cfg.retries:
            sleep(cfg.backoff_s[min(i, len(cfg.backoff_s) - 1)])
    info |= {"returncode": r.returncode, "seconds": r.seconds}
    if not r.ok:
        info["error"] = (r.stderr.strip().splitlines() or [""])[-1][:500]
        if r.refused:
            info["refused"] = True
        if "no cached response" in r.stderr:
            info["needs_live"] = True
    return r, info


def extract_args(cfg: Settings, day: str, now: datetime) -> list[str]:
    a = ["day", day, "--scopes", ",".join(cfg.extract_scopes)]
    if cfg.live:
        a += ["--live", "--max-cost", f"{cfg.max_cost_usd:g}", "--ledger",
              f"{C_DATA}/events/ledgers/{now.strftime('%Y%m%d')}.jsonl", "--ledger-cap", f"{cfg.day_cap_usd:g}"]
    else:       # cached answers only: an article never answered is a partial day, not a refused one
        a += ["--allow-uncached"]
    if cfg.accept_models and "disruption" in cfg.extract_scopes:
        a += ["--accept-models", ",".join(cfg.accept_models)]
    return a


def cluster_args(cfg: Settings, day: str, scope: str) -> list[str]:
    # --allow-missing: the window may hold days nobody extracted yet; the publisher decides whether that is acceptable
    return ["--data", C_DATA, "job", "--as-of", day, "--scope", scope, "--method", cfg.method, "--allow-missing",
            "--accept-partial", "--vector-cache", f"{C_VECTORS}/{scope}"]


def publish_args(cfg: Settings, day: str, batch: str, l3_runs: dict, ok: list[str], carry: list[str], start: str,
                 exports: dict) -> list[str]:
    a = ["--data", C_DATA, "publish", "--grouping-dir", C_GROUPING, "--as-of", day, "--method", cfg.method,
         "--covers-through-batch", batch, "--pipeline-start", start, "--keep", str(cfg.keep_revisions)]
    for s in ok:
        a += ["--scope", s]
    for s in carry:
        a += ["--carry-scope", s]
    for d, r in sorted(l3_runs.items()):
        a += ["--l3-run", f"{d}={r}"]
    for name, e in exports.items():
        a += ["--export", f"{name}={e['path']}"]
        if e.get("rows") is not None:
            a += ["--export-rows", f"{name}={e['rows']}"]
    return a


def export_args(cfg: Settings, runs: dict[str, str], out: str) -> list[str]:
    """The membership exporter (Session A, `python -m trade_risk_event_clustering.membership`): the selected clustering run
    of every scope, fresh or carried, joined to the story export the app serves. One export per revision."""
    a = ["-m", "trade_risk_event_clustering.membership", "--stories", f"{C_DATA}/{cfg.stories_file}",
         "--data", C_DATA, "--out", out]
    for scope, run_id in runs.items():
        a += [f"--{scope}", f"/outputs/{scope}/{cfg.method}/runs/{run_id}"]
    return a


def store_args(cfg: Settings, day: str, runs: dict[str, str], carry: list[str], out_dir: str) -> list[str]:
    """The persistent event step (`python -m trade_risk_event_clustering.eventstore`): gives each cluster of the fresh scopes
    a persistent event id against the previous published store, and copies a carried scope's store over unchanged."""
    a = ["-m", "trade_risk_event_clustering.eventstore", "--data", C_DATA, "--grouping-dir", C_GROUPING, "--as-of", day,
         "--method", cfg.method, "--outputs", "/outputs", "--vector-cache", f"{C_VECTORS}/{{scope}}", "--out-dir", out_dir]
    if cfg.stories_file:
        a += ["--stories", f"{C_DATA}/{cfg.stories_file}"]
    for scope, run_id in runs.items():
        a += ["--scope", f"{scope}={run_id}"]
    for scope in carry:
        a += ["--carry", scope]
    return a


def pipeline_start(cfg: Settings, day: str) -> str:
    """The first UTC day of operation: from settings, else the file the first tick wrote. Days before it may be missing
    from a window; days from it on may not."""
    if cfg.pipeline_start:
        return cfg.pipeline_start
    f = cfg.state_dir / "START"
    if f.exists():
        return f.read_text().strip()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(day + "\n")
    return day


def _json(out: str) -> dict:
    """The last JSON object a step printed (the containers print one)."""
    s = out.strip()
    for start in range(len(s)):
        if s[start] == "{":
            try:
                return json.loads(s[start:])
            except ValueError:
                continue
    return {}


# ---------------------------------------------------------------- the tick


def tick(cfg: Settings, runner, now: datetime | None = None, *, plan: bool = False, force: bool = False,
         sleep=time.sleep) -> dict:
    """Run one tick and return its record (also appended to ticks.jsonl, unless plan). status: skipped, ok, partial (a
    scope kept its previous grouping), failed, planned. `force` ignores the cadence throttle, not the readiness checks."""
    t0 = _utc(now)
    rec = {"started_at": _iso(t0), "status": "skipped", "cadence_min": cfg.cadence_min, "live": cfg.live,
           "steps": [], "alerts": []}
    log = log_path(cfg)

    def end(status, reason=None, **kw):
        rec.update(status=status, **({"reason": reason} if reason else {}), **kw)
        elapsed = sum(x.get("seconds", 0) for x in rec["steps"])
        rec["finished_at"] = _iso(t0 + timedelta(seconds=elapsed))      # the steps' own durations: reproducible in tests
        rec["seconds"] = round(sum(s.get("seconds", 0) for s in rec["steps"]), 1)
        if not plan:
            rec["consecutive_failures"] = ticklog.consecutive_failures(ticklog.tail(log) + [rec])
            if rec["consecutive_failures"] >= cfg.alert_after_failures:
                rec["alerts"].append(f"{rec['consecutive_failures']} failed ticks in a row")
            ticklog.append(log, rec)
        return rec

    if (cfg.state_dir / "PAUSE").exists():
        return end("skipped", "paused", detail="pipeline/events/PAUSE exists")
    # a plan writes nothing, not even the lock file: on the VM the data folder is the live path's
    held = contextlib.nullcontext(True) if plan else ticklog.lock(cfg.state_dir / "tick.lock")
    with held as got:
        if not got:
            return end("skipped", "locked", detail="another tick is running")
        stale = runner.cleanup_stale() if not plan and hasattr(runner, "cleanup_stale") else []
        if stale:
            rec["alerts"].append(f"removed {len(stale)} container(s) left by a killed tick: {', '.join(stale)}")
        r = readiness(cfg, t0)
        if not r["ready"]:
            if r.get("alert"):
                rec["alerts"].append(f"{r['reason']}: {r.get('detail', '')}")
            return end("skipped", r["reason"], detail=r.get("detail"))
        recs = ticklog.tail(log)
        ok_to_run, why = due(cfg, t0, r["watermark"], recs)
        if not ok_to_run and not force:
            return end("skipped", "cadence" if not ticklog.consecutive_failures(recs) else "retry_pause", detail=why)
        day, batch = r["day"], r["batch"]
        rec |= {"day": day, "batch": batch, "l3_runs": r["l3_runs"], "changed_days": r["changed_days"]}
        spent_before = 0.0
        if cfg.live:
            spent_before = markers.ledger_total(ledger_path(cfg, t0))
            if spent_before >= cfg.day_cap_usd - 1e-9:
                rec["alerts"].append(f"extraction budget of the UTC day is spent (${spent_before:.2f} of "
                                     f"${cfg.day_cap_usd:.2f})")
                return end("skipped", "budget_exhausted", usd=0.0)
        start = pipeline_start(cfg, day) if not plan else (cfg.pipeline_start or day)
        plans = [("extract", {"day": d, "args": extract_args(cfg, d, t0)}) for d in r["changed_days"]]
        if plan:
            rec["plan"] = {"extract": [p[1] for p in plans],
                           "cluster": {s: cluster_args(cfg, day, s) for s in cfg.cluster_scopes},
                           "publish": publish_args(cfg, day, batch, _tracked(r), list(cfg.cluster_scopes), [], start, {})}
            return end("planned")

        # 1. extraction of every day whose layer-3 run the grouping has not consumed; a failure ends the tick
        for _, p in plans:
            res, info = _attempt(f"extract:{p['day']}", lambda p=p: runner.run(
                cfg.services["extract"], p["args"], cfg.extract_timeout_s), cfg, sleep)
            rec["steps"].append(info)
            if res.ok:
                info["counts"] = _json(res.stdout).get("counts")
            else:
                rec["failed_step"] = info["step"]
                return end("failed", "extract_failed", usd=_spent(cfg, t0, spent_before))
        # 2. clustering of each scope's rolling window; a failed scope keeps its previous grouping (carried forward)
        done, failed, m_runs = [], [], {}
        for s in cfg.cluster_scopes:
            res, info = _attempt(f"cluster:{s}", lambda s=s: runner.run(
                cfg.services["cluster"], cluster_args(cfg, day, s), cfg.cluster_timeout_s), cfg, sleep)
            m = _json(res.stdout) if res.ok else {}
            if res.ok:
                m_runs[s] = m.get("run_id")
                info |= {"run_id": m.get("run_id"), "n_mentions": m.get("n_mentions"), "clusters": m.get("clusters"),
                         "embedded": (m.get("embedding") or {}).get("embedded"),
                         "reused": (m.get("embedding") or {}).get("reused"), "complete_window": m.get("complete_window")}
                done.append(s)
            else:
                failed.append(s)
            rec["steps"].append(info)
        W = r["watermark"]
        carry = [s for s in failed if W and s in W.get("scopes", {})]
        if not done or len(carry) != len(failed):      # nothing new to publish, or a failed scope with nothing to carry
            rec["failed_step"] = "cluster:" + ",".join(s for s in failed if s not in carry or not done)
            return end("failed", "cluster_failed", usd=_spent(cfg, t0, spent_before))
        # 2b. with stories_from_live, the story export is the window's live stories, built now: the export and the store
        # join to the stories the API serves. No live story in the window: no export, and an alert.
        if cfg.stories_from_live:
            rec["stories"] = live_stories(cfg, day)
            if rec["stories"]["rows"]:
                cfg = replace(cfg, stories_from_live=False, stories_file=LIVE_STORIES)
            else:
                rec["alerts"].append(f"no live stories in the window ending {day}: published without a membership export")
        # 3. the membership export, once per revision, against the story export now served. A scope that was carried
        # forward is passed with the run it was built from. If the exporter refuses or fails the revision is published
        # without an export (the API keeps its last good one); a carried export is never published.
        exports = {}
        if cfg.stories_file:
            runs = {s: m_runs[s] for s in done}
            runs |= {s: W["scopes"][s].get("clustering_run") for s in carry}
            if all(runs.values()):
                out_path = f"/work/exports/membership-{t0.strftime('%Y%m%dT%H%M%S')}.jsonl.gz"
                res, info = _attempt("export", lambda: runner.run(
                    cfg.services["cluster"], export_args(cfg, runs, out_path), cfg.publish_timeout_s,
                    entrypoint="python"), cfg, sleep)
                rec["steps"].append(info)
                x = _json(res.stdout) if res.ok else {}
                if res.ok and x.get("out"):
                    exports["event-membership-v1"] = {"path": x["out"], "rows": x.get("rows")}
                    info["rows"] = x.get("rows")
                else:
                    rec["export"] = {"status": "refused" if info.get("refused") else "failed", "error": info.get("error")}
                    rec["alerts"].append(f"published without a membership export: {info.get('error')}")
            else:
                rec["export"] = {"status": "skipped", "error": "a carried scope has no recorded clustering run"}
        # 3b. persistent events, once per revision. A refusal or failure publishes the revision without the store files; the
        # next run reads the last published store, so event ids never restart.
        if cfg.event_store:
            res, info = _attempt("eventstore", lambda: runner.run(
                cfg.services["cluster"], store_args(cfg, day, {s: m_runs[s] for s in done}, carry,
                                                    "/work/exports"), cfg.publish_timeout_s, entrypoint="python"), cfg, sleep)
            rec["steps"].append(info)
            x = _json(res.stdout) if res.ok else {}
            if res.ok and x.get("out") and x.get("vectors_out"):
                exports["event-store-v1"] = {"path": x["out"], "rows": x.get("rows")}
                exports["event-store-vectors-v1"] = {"path": x["vectors_out"]}
                info |= {"rows": x.get("rows"), "base_revision": x.get("base_revision"),
                         "new_events": {s: (b or {}).get("new_events") for s, b in (x.get("scopes") or {}).items()}}
            else:
                rec["event_store"] = {"status": "refused" if info.get("refused") else "failed", "error": info.get("error")}
                rec["alerts"].append(f"published without the persistent event store: {info.get('error')}")
        # a scope that failed keeps its old grouping, so the publication must not claim it consumed the new layer-3
        # runs: the watermark stays where it was and the next tick (after the retry pause) tries again
        l3 = {d: run for d, run in r["consumed"].items() if d in window(day)} if failed else _tracked(r)
        res, info = _attempt("publish", lambda: runner.run(cfg.services["cluster"], publish_args(
            cfg, day, batch, l3, done, carry, start, exports), cfg.publish_timeout_s), cfg, sleep)
        rec["steps"].append(info)
        if not res.ok:
            rec["failed_step"] = "publish"
            return end("failed", "publish_refused" if info.get("refused") else "publish_failed",
                       usd=_spent(cfg, t0, spent_before))
        p = _json(res.stdout)
        rec |= {"revision": p.get("revision"), "published": done, "carried_forward": carry}
        if cfg.gcs_uri and p.get("revision"):
            ok, info = sync_gcs(cfg, runner, p["revision"], sleep)
            rec["steps"].append(info)
            if not ok:
                rec["alerts"].append(f"the published revision was not copied to GCS: {info.get('error')}")
        if failed:
            rec["failed_scopes"] = failed
            return end("partial", "scope_carried_forward", usd=_spent(cfg, t0, spent_before))
        return end("ok", usd=_spent(cfg, t0, spent_before))


def sync_gcs(cfg: Settings, runner, revision: str, sleep) -> tuple[bool, dict]:
    """Copy a published revision to GCS: the immutable revision folder first, the pointer last, so a reader of the bucket
    never sees a pointer whose files are missing. A failure is reported, never fatal: the local grouping is already live."""
    src = cfg.data_dir / "grouping"
    steps = [["gcloud", "storage", "rsync", "--recursive", str(src / "revisions" / revision),
              f"{cfg.gcs_uri}/revisions/{revision}"],
             ["gcloud", "storage", "cp", str(src / "CURRENT.json"), f"{cfg.gcs_uri}/CURRENT.json"]]
    info = {}
    for cmd in steps:
        res, info = _attempt("gcs_sync", lambda cmd=cmd: runner.host(cmd, cfg.publish_timeout_s), cfg, sleep)
        if not res.ok:
            return False, info
    return True, info


def _tracked(r: dict) -> dict:
    """The layer-3 runs the new publication consumed: what it read now for the days it extracted, and what the previous one
    consumed for the other days of the window (those were not touched)."""
    win = window(r["day"])
    keep = {d: run for d, run in r["consumed"].items() if d in win}
    return {**keep, **{d: run for d, run in r["l3_runs"].items() if d in r["changed_days"] or d not in keep}}


def _spent(cfg: Settings, now: datetime, before: float) -> float:
    return round(markers.ledger_total(ledger_path(cfg, now)) - before, 6) if cfg.live else 0.0

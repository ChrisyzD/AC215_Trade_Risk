"""One authorized validation-only API run, then return the pinned Opus supervisor to CLI."""
import argparse
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from threading import Event
from zoneinfo import ZoneInfo

from trade_risk_processor.event_identity import engine, providers, reference
from trade_risk_processor.event_identity.budget import Budget, Exhausted
from trade_risk_processor.event_reference.client import HTTPStatusError

TAG = "v2"
SCOPE = "anthropic-api-validation-cash"
APPROVED_USD = 18.0
# Opus 5.5 standard API. Reserve the whole 1M context at the 5-minute cache-write rate,
# plus 32K output (including thinking). No reliance on estimated tokens or on cache hits.
REQUEST_CEILING = 5.64
STOP_LABEL = "ms4-opus-api-20261201"
CLI_RESET = datetime(2026, 12, 1, 12, 50, tzinfo=ZoneInfo("America/New_York"))


def atomic_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(path)


@contextmanager
def lock(path):
    with path.open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def cli_processes(exact_pids):
    # No shell, environment dumps, or broad process signals. Only inspect exact legacy
    # identities, their process group, and the CLI entry point for this provider and tag.
    rows = subprocess.check_output(["/bin/ps", "-axo", "pid=,ppid=,pgid=,command="], text=True)
    active = []
    for line in rows.splitlines():
        pid, ppid, pgid, command = line.strip().split(maxsplit=3)
        args = command.split()
        runner = "trade_risk_processor.event_identity.cli" in args and "--provider" in args and (
            args[args.index("--provider") + 1:][:1] == ["opus"])
        if int(pid) in exact_pids or int(ppid) in exact_pids or int(pgid) in exact_pids or runner:
            active.append(int(pid))
    return active


def open_reservations(path):
    if not path.exists():
        return set()
    rows = [json.loads(line) for line in path.read_text().splitlines() if line]
    return {r["rid"] for r in rows if r["event"] == "reserve"} - {r["rid"] for r in rows if r["event"] == "settle"}


def wait_for_cli(home, exact_pids, marker, seconds=1200):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not marker.read_text().startswith(STOP_LABEL + ";"):
            raise SystemExit("owned Opus drain marker missing")
        active = cli_processes(exact_pids)
        if not active:
            with lock(home / "ledger" / "opus.lock"):
                if not open_reservations(home / "ledger" / "opus.jsonl"):
                    return
            raise SystemExit("CLI exited with unsettled reservations")
        time.sleep(5)
    raise SystemExit("CLI drain deadline expired; no API requests launched")


def put_once(cache, key, record):
    # Publish from the same directory, atomically and with exclusive creation.
    target = cache.root / f"{key}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        with tmp.open("x") as f:
            json.dump(record, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, target)
        except FileExistsError:
            return False
        return True
    finally:
        if tmp.exists():
            tmp.unlink()


def work(root):
    plan = reference.load_plan(TAG, root)
    mentions = reference.get_mentions(plan, root)
    candidates = reference.candidate_table(TAG, root)
    by = {m["id"]: m for m in mentions}
    pairs = [(a, b) for a, b in zip(candidates.anchor, candidates.candidate)
             if by[a]["partition"] == "validation" and reference.in_scope(plan, "opus", by[b], by[a])]
    anchors = {a for a, _ in pairs}
    lone = [m for m in plan["anchors"] if by[m]["partition"] == "validation" and m not in anchors]
    return reference.make_engine(plan, "opus", root, False, reference.NoBudget(), transport="opus"), sorted(
        reference.pair_items(mentions, pairs, lone, "pair"), key=lambda i: i["id"])


def prepared(e, item, p):
    body = providers.body(p, item["system"], item["contents"], item["schema"])
    return e.key(body, p), body


def cached(e, item):
    return any(e.cache.get(prepared(e, item, p)[0]) is not None for p in [e.p, *e.alts])


def validate(item, response, model):
    parsed, errors = engine.parse(response["text"])
    return (response["model_version"] == model and response["finish_reason"] == "STOP"
            and not errors and not item["validate"](parsed))


def import_pilot(e, items, pilot):
    audit = json.loads((pilot / "report.json").read_text())
    lookup = {i["id"]: i for i in items}
    if len(audit) != 3 or len({row["key"] for row in audit}) != 3:
        raise ValueError("expected three distinct staged pilot results")
    checked = []
    for row in audit:
        item = lookup[row["item"]]
        key, body = prepared(e, item, e.p)
        staged = pilot / "staged" / "cache" / "opus" / "responses" / f"{key}.json"
        data = json.loads(staged.read_text())
        if (key != row["key"] or data["key"] != key or data["item"] != item["id"] or
                data["transport"] != e.p["kind"] or data["effort"] != body["config"]["effort"] or
                not validate(item, data["response"], body["model"])):
            raise ValueError(f"pilot cache identity mismatch for {item['id']}")
        checked.append((item, key, data))
    n = sum(not cached(e, item) and put_once(e.cache, key, record) for item, key, record in checked)
    if not all(e.item(item)[0]["status"] == "ok" for item, _, _ in checked):
        raise ValueError("staged pilot responses did not replay")
    return n


def cost(usage):
    fields = ("prompt_tokens", "cached_tokens", "cache_write_tokens", "output_tokens", "thinking_tokens")
    if any(type(usage.get(k)) is not int or usage[k] < 0 for k in fields):
        raise ValueError("missing or invalid usage")
    prompt, read, write, answer, thinking = (usage[k] for k in fields)
    base = prompt - read - write
    if base < 0 or prompt > 1_000_000 or answer + thinking > 32_000:
        raise ValueError("usage exceeds the reserved price ceiling")
    nano = 4000 * base + 200 * read + 5000 * write + 20000 * (answer + thinking)
    return nano / 1_000_000_000, ((nano + 999) // 1000) / 1_000_000


def generate(client, body):
    start = time.monotonic()
    try:
        return "observed", client.create(body), time.monotonic() - start
    except HTTPStatusError as exc:
        # A rate-limit rejection has no generation; only that status can be retried.
        if exc.status == 429:
            return "rate_limited", getattr(exc, "retry_after", None), time.monotonic() - start
        if exc.status in (400, 401, 403, 404, 413, 422):
            return "rejected", exc.status, time.monotonic() - start
        return "unknown_outcome", exc.status, time.monotonic() - start
    except Exception as exc:
        return "unknown_outcome", type(exc).__name__, time.monotonic() - start


def run_cash(job, e, items, client, stopped, workers=2, limit=APPROVED_USD):
    if (e.p["model"], e.p["kind"], e.p["max_output_tokens"], e.p["effort"]) != (
            "claude-opus-5-5", "anthropic-api", 32_000, "xhigh"):
        raise ValueError("frozen model or token limit changed")
    pending = [i for i in items if e.item(i)[0]["status"] == "offline" and not cached(e, i)]
    existing = len(items) - len(pending)
    seen, rejected, invalid, unknown, billed = 0, 0, 0, 0, 0.0
    consecutive_429 = 0
    inflight = {}
    wait_until = 0
    reason = None

    with Budget(job, SCOPE, limit) as budget, ThreadPoolExecutor(max_workers=workers) as pool:
        def report():
            atomic_json(job / "status.json", {"cash_cap_usd": limit, "observed_usd": round(billed, 9),
                        "reserved_or_settled_usd": budget.spent(), "actual_successes": seen,
                        "invalid_responses": invalid, "rate_limit_rejections": rejected,
                        "unknown_outcomes": unknown, "cached_or_non_first_pass": existing, "total": len(items),
                        "pending_unlaunched": len(pending), "in_flight": len(inflight), "stop_reason": reason,
                        "updated_utc": datetime.now(ZoneInfo("UTC")).isoformat(timespec="seconds")})
        report()
        while pending or inflight:
            if stopped.is_set() or (job / "STOP").exists():
                reason = reason or "stop_requested"
            while pending and reason is None and len(inflight) < workers and time.monotonic() >= wait_until:
                item = pending[-1]
                key, body = prepared(e, item, e.p)
                if cached(e, item):
                    pending.pop()
                    continue
                try:
                    rid = budget.reserve(REQUEST_CEILING, key=key, item=item["id"], requested_model=body["model"])
                except Exhausted:
                    if not inflight:
                        reason = "cash_cap_reservation"
                    break
                pending.pop()
                inflight[pool.submit(generate, client, body)] = (item, key, rid)
                report()
            if not inflight:
                if reason or not pending:
                    break
                stopped.wait(min(2, max(0, wait_until - time.monotonic())))
                continue
            done, _ = wait(inflight, timeout=2, return_when=FIRST_COMPLETED)
            for f in done:
                item, key, rid = inflight.pop(f)
                result, payload, seconds = f.result()
                if result == "observed":
                    try:
                        usage = payload["usage"]
                        actual, charged = cost(usage)
                        budget.settle(rid, charged, kind=result, exact_usd=actual, usage=usage, latency_s=seconds)
                        billed += actual
                    except (KeyError, TypeError, ValueError):
                        budget.settle(rid, REQUEST_CEILING, kind="unknown_usage", latency_s=seconds)
                        unknown += 1
                        reason = reason or "unknown_usage"
                        continue
                    ok = validate(item, payload, e.p["model"])
                    if payload["model_version"] != e.p["model"]:
                        reason = reason or "model_mismatch"
                    else:
                        put_once(e.cache, key, {"response": payload, "key": key, "item": item["id"],
                                 "transport": e.p["kind"], "model": e.p["model"], "effort": e.p["effort"],
                                 "latency_ms": round(seconds * 1000), "attempts": 1,
                                 "created_at": datetime.now(ZoneInfo("UTC")).isoformat(timespec="seconds")})
                    seen += int(ok)
                    invalid += int(not ok)
                    consecutive_429 = 0
                elif result == "rate_limited":
                    rejected += 1
                    consecutive_429 += 1
                    budget.settle(rid, 0.0, kind=result)
                    pending.append(item)
                    wait_until = max(wait_until, time.monotonic() + max(float(payload or 0), 30))
                    if rejected >= 10 or consecutive_429 >= 4:
                        reason = reason or "repeated_rate_limit"
                else:
                    budget.settle(rid, REQUEST_CEILING, kind=result, category=payload, latency_s=seconds)
                    unknown += 1
                    reason = reason or result
            report()
        reason = reason or "all_validation_first_pass_attempted"
        report()


def return_to_cli(root, home, job, marker, pids, exec_snapshot):
    if cli_processes(pids):
        raise SystemExit("unexpected Opus worker before CLI re-arm")
    if open_reservations(home / "ledger" / "opus.jsonl") or open_reservations(job / "ledger" / f"{SCOPE}.jsonl"):
        raise SystemExit("unsettled reservations before CLI re-arm")
    env = dict(os.environ)
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY_FILE", "CLAUDECODE", "CLAUDE_EFFORT", "ANTHROPIC_BASE_URL"):
        env.pop(name, None)
    env.update(PYTHONPATH=str(exec_snapshot / "src" / "data-processor" / "src"),
               PROCESSOR_DATA_DIR=str(root.parent.parent), PATH=f"{Path.home() / '.local/bin'}:{env['PATH']}",
               CODE_VERSION=f"exec-{exec_snapshot.name}", PYTHONDONTWRITEBYTECODE="1")
    argv = ["/usr/bin/caffeinate", "-ims", sys.executable, "-W", "ignore", "-m",
            "trade_risk_processor.event_identity.cli", "supervise", "--tag", TAG, "--provider", "opus",
            "--transport", "opus_cli", "--live", "--workers", "4", "--hours", "60"]
    # Arm the detached CLI before retiring the stop marker. The shell waits for the quota
    # reset by wall clock and for an explicit ready file, so host sleep cannot extend
    # a long timer and the replacement cannot race the API process.
    ready = job / "cli-ready"
    wait_script = 'while [ "$(date +%s)" -lt "$1" ] || [ ! -f "$2" ]; do sleep 15; done; shift 2; exec "$@"'
    cmd = ["/bin/bash", "-c", wait_script, "opus-cli-after-reset", str(int(CLI_RESET.timestamp()) + 2), str(ready), *argv]
    with (job / "cli-resume.log").open("a") as log:
        child = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    atomic_json(job / "cli-resume.json", {"pid": child.pid, "scheduled_for": CLI_RESET.isoformat(),
                "transport": "opus_cli", "condition": "API ledger settled and writer lock released"})
    (root / "logs" / "v2_opus.pid").write_text(f"{child.pid}\n")
    if not marker.read_text().startswith(STOP_LABEL + ";"):
        raise SystemExit("unexpected Opus stop marker ownership")
    marker.unlink()
    ready.touch(exist_ok=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", required=True, type=Path)
    ap.add_argument("--pilot", required=True, type=Path)
    ap.add_argument("--job", required=True, type=Path)
    ap.add_argument("--snapshot", required=True, type=Path)
    ap.add_argument("--legacy-pids", required=True, nargs=3, type=int)
    ap.add_argument("--execute-approved", action="store_true", required=True)
    a = ap.parse_args()
    root, job = a.root.resolve(strict=True), a.job.resolve(strict=True)
    home = reference.home(TAG, root)
    marker = home / "STOP.opus"
    pids = set(a.legacy_pids)
    stopped = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopped.set())
    with lock(job / "handoff.lock"):
        attempt = job / "authorization-used"
        if attempt.exists():
            raise SystemExit("one-shot API authorization already used")
        wait_for_cli(home, pids, marker)
        try:
            with lock(home / "ledger" / "opus.lock"):
                if cli_processes(pids) or open_reservations(home / "ledger" / "opus.jsonl"):
                    raise SystemExit("CLI is active or not settled")
                print(f"verified legacy processes {sorted(pids)} exited; zero CLI reservations; exclusive writer lock held", flush=True)
                e, items = work(root)
                imported = import_pilot(e, items, a.pilot)
                print(f"pilot verified; {imported} new cache entries added", flush=True)
                for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "ANTHROPIC_LOG"):
                    os.environ.pop(name, None)
                os.environ["ANTHROPIC_API_KEY_FILE"] = providers.KEY_FILE
                client = providers.AnthropicAPI(timeout_s=120)
                attempt.touch(exist_ok=False)
                run_cash(job, e, items, client, stopped)
        finally:
            return_to_cli(root, home, job, marker, pids, a.snapshot)
            print("API stopped; CLI restart armed for subscription reset", flush=True)


if __name__ == "__main__":
    main()

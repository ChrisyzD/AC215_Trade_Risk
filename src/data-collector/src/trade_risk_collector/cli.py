"""Entry point: uv run collect [--ts latest|TIMESTAMP | --backfill START END]"""

import argparse
import logging
import signal
import time
from collections import Counter

import httpx

from trade_risk_collector import config, gdelt, metadata, parse, storage

log = logging.getLogger(__name__)


def collect(ts: str, client: httpx.Client, data: bytes | None = None, lookback: int = 0) -> str:
    """Workflow: Fetch->Archive->Parse->save one batch. Safe to re-run. Returns the attempt status.
    Every attempt, skipped and failed ones included, is recorded once it finishes."""
    start = time.monotonic()
    record = {"ts": ts, "lookback": lookback, "started_at": metadata.now()}
    try:
        if storage.clean_exists(ts):
            log.info("skip %s: already collected", ts)
            record |= {"status": "skipped", "clean_uri": storage.clean_uri(ts)}
            return "skipped"
        raw = None if data else _archived_raw(ts)
        data = data or raw or gdelt.fetch_gkg(ts, client)
        if data is None:
            record["status"] = "missing"
        else:
            if data is not raw:  # new bytes: check them before they can replace anything in the archive
                if not parse.zip_ok(data):
                    raise ValueError(f"corrupt GKG zip for {ts} ({len(data)} bytes); not saved")
                storage.save_raw(ts, data)
            record |= {"raw_uri": storage.raw_uri(ts), "raw_size_bytes": len(data)}
            df = parse.parse_gkg(data, ts)
            size = storage.save_clean(ts, df)
            record |= {"status": "ok", "n_articles": len(df), "clean_uri": storage.clean_uri(ts),
                       "clean_size_bytes": size}
            log.info("collected %s:%d articles", ts, len(df))
    except Exception as e:
        record |= {"status": "error", "error": repr(e)}
        raise
    finally:
        if "status" not in record:  # KeyboardInterrupt / SIGTERM before the attempt finished
            record |= {"status": "error", "error": "interrupted"}
        record |= {"finished_at": metadata.now(), "duration_s": round(time.monotonic() - start, 2)}
        metadata.record_attempt(record)
    return record["status"]


def _archived_raw(ts: str) -> bytes | None:
    """The archived raw zip for ts, or None if there is none or it is corrupt (it is then downloaded again)."""
    data = storage.load_raw(ts)
    if data is not None and not parse.zip_ok(data):
        log.warning("archived raw zip for %s is corrupt (%d bytes), downloading it again", ts, len(data))
        return None
    return data


def backfill_range(start: str, end: str) -> list[str]:
    """All 15-min timestamps from start to end, inclusive, oldest first. Both must be on the 15-min grid."""
    out, ts = [], end
    while ts >= start:
        out.append(ts)
        ts = gdelt.prev_ts(ts)
    return out[::-1]


def lookback_window(latest: str) -> list[str]:
    """The MAX_LOOKBACK+1 batches ending at latest, oldest first."""
    start = latest
    for _ in range(config.MAX_LOOKBACK):
        start = gdelt.prev_ts(start)
    return backfill_range(start, latest)


def run_batches(timestamps: list[str], client: httpx.Client, lookback_from_end: bool = False,
                deadline: float = float("inf")) -> Counter:
    """collect() every timestamp in order. A failing batch does not stop the others, except that the run aborts on
    HTTP 403, after BREAKER_THRESHOLD consecutive network/429/5xx failures, or once time.monotonic() passes deadline.
    Batches left over are counted as "not_attempted"; a later run resumes them (done batches are skipped).
    Returns status counts; each attempt is recorded by metadata.record_attempt, and the early stop by metadata."""
    counts: Counter = Counter()
    missing, errors, rest = [], [], []
    outages = 0  # consecutive outage failures; only an "ok" proves GDELT works again ("skipped" never contacts it)
    stop = None
    n = len(timestamps)
    for i, ts in enumerate(timestamps):
        if not stop and time.monotonic() > deadline:
            stop = f"run time budget ({config.RUN_BUDGET_S}s) used up"
        if stop:
            rest = timestamps[i:]
            break
        lookback = n - 1 - i if lookback_from_end else 0
        try:
            status = collect(ts, client, lookback=lookback)
        except Exception as e:
            log.exception("error collecting %s", ts)
            status = "error"
            if gdelt.is_forbidden(e):
                stop = "GDELT returned HTTP 403 (access denied); check BASE_URL and the egress IP"
            elif gdelt.is_outage(e):
                outages += 1
                if outages >= config.BREAKER_THRESHOLD:
                    stop = f"circuit breaker: {outages} consecutive batches failed with network/429/5xx errors"
        if status == "ok":
            outages = 0
        counts[status] += 1
        if status == "missing":
            missing.append(ts)
        elif status == "error":
            errors.append(ts)
    if rest:
        counts["not_attempted"] = len(rest)
        metadata.not_attempted = len(rest)
    log.info("summary: %s", dict(counts))
    if missing:
        log.warning("missing (not published by GDELT yet): %s", " ".join(missing))
    if errors:
        log.error("errors: %s", " ".join(errors))
    if stop:
        metadata.abort_reason = stop
        log.error("aborted: %s; %d batches not attempted%s", stop, len(rest),
                  f": {rest[0]}..{rest[-1]}" if rest else "")
    return counts


def _on_sigterm(signum, frame) -> None:
    """Cloud Run / docker stop: exit 143 via SystemExit, so collect()'s finally still records the attempt."""
    log.error("SIGTERM received, stopping")
    metadata.abort_reason = "SIGTERM received"
    raise SystemExit(128 + signum)


def _ts_arg(s: str) -> str:
    try:
        return gdelt.parse_ts(s)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))


def _ts_or_latest(s: str) -> str:
    return s if s == "latest" else _ts_arg(s)


def main() -> None:
    window_min = config.MAX_LOOKBACK * config.BATCH_MINUTES
    p = argparse.ArgumentParser(description="Collect GDELT GKG batches.")
    p.add_argument("--ts", default="latest", type=_ts_or_latest,
                   help=f"'latest' (collect every missing batch of the last {window_min} min) "
                        "or one batch timestamp like 20261016183000")
    p.add_argument("--backfill", nargs=2, metavar=("START", "END"), type=_ts_arg,
                   help="collect every batch in [START, END]")
    args = p.parse_args()
    if args.backfill and args.backfill[0] > args.backfill[1]:
        p.error(f"START {args.backfill[0]} is after END {args.backfill[1]}")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    signal.signal(signal.SIGTERM, _on_sigterm)
    metadata.start_run("backfill" if args.backfill else "latest" if args.ts == "latest" else "ts")
    # From here on every invocation ends with a run_summary, whatever the outcome; storing it never changes the exit
    exit_code, error = 0, None
    try:
        _run(args, window_min)
    except SystemExit as e:
        exit_code = 0 if e.code is None else e.code if isinstance(e.code, int) else 1
        error = e.code if isinstance(e.code, str) else None
        raise
    except KeyboardInterrupt:
        exit_code, error = 130, "interrupted"
        raise
    except Exception as e:
        exit_code, error = 1, repr(e)
        raise
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)  # a second SIGTERM must not cut the record short
        metadata.finish_run(exit_code, error)


def _run(args: argparse.Namespace, window_min: int) -> None:
    deadline = time.monotonic() + config.RUN_BUDGET_S
    with httpx.Client(follow_redirects=True) as client:
        if args.backfill:
            counts = run_batches(backfill_range(*args.backfill), client, deadline=deadline)
        elif args.ts == "latest":
            latest = gdelt.latest_ts(client)
            window = lookback_window(latest)
            counts = run_batches(window, client, lookback_from_end=True, deadline=deadline)
            if counts["missing"] == len(window):
                raise SystemExit(f"no GKG batch available in the {window_min} min up to {latest}")
        else:
            counts = run_batches([args.ts], client, deadline=deadline)

    if counts["error"] or counts["not_attempted"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

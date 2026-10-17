"""Entry point: uv run collect [--ts latest|TIMESTAMP | --backfill START END]"""

import argparse
import logging
import time
from collections import Counter

import httpx

from trade_risk_collector import config, gdelt, parse, storage

log = logging.getLogger(__name__)


def collect(ts: str, client: httpx.Client, data: bytes | None = None, lookback: int = 0) -> str:
    """Workflow: Fetch->Archive->Parse->save one batch. Safe to re-run. Returns the run status"""
    start = time.monotonic()
    record = {"ts": ts, "lookback": lookback}
    if storage.clean_exists(ts):
        log.info("skip %s: already collected", ts)
        return "skipped"

    try:
        data = data or storage.load_raw(ts) or gdelt.fetch_gkg(ts, client)
        if data is None:
            record["status"] = "missing"
        else:
            storage.save_raw(ts, data)
            df = parse.parse_gkg(data, ts)
            storage.save_clean(ts, df)
            record |= {"status": "ok", "n_articles": len(df)}
            log.info("collected %s:%d articles", ts, len(df))
    except Exception as e:
        record |= {"status": "error", "error": repr(e)}
        raise
    finally:
        record["duration_s"] = round(time.monotonic() - start, 2)
        storage.append_run(record)
    return record["status"]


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


def run_batches(timestamps: list[str], client: httpx.Client, lookback_from_end: bool = False) -> Counter:
    """collect() every timestamp in order. One failing batch never stops the others.
    Returns status counts; the per-batch outcome is in runs.jsonl."""
    counts: Counter = Counter()
    missing, errors = [], []
    n = len(timestamps)
    for i, ts in enumerate(timestamps):
        lookback = n - 1 - i if lookback_from_end else 0
        try:
            status = collect(ts, client, lookback=lookback)
        except Exception:
            log.exception("error collecting %s", ts)
            status = "error"
        counts[status] += 1
        if status == "missing":
            missing.append(ts)
        elif status == "error":
            errors.append(ts)
    log.info("summary: %s", dict(counts))
    if missing:
        log.warning("missing (not published by GDELT yet): %s", " ".join(missing))
    if errors:
        log.error("errors: %s", " ".join(errors))
    return counts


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

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    with httpx.Client(follow_redirects=True) as client:
        if args.backfill:
            start, end = args.backfill
            if start > end:
                p.error(f"START {start} is after END {end}")
            counts = run_batches(backfill_range(start, end), client)
        elif args.ts == "latest":
            latest = gdelt.latest_ts(client)
            counts = run_batches(lookback_window(latest), client, lookback_from_end=True)
            if not (counts["ok"] or counts["skipped"]):
                raise SystemExit(f"no GKG batch available in the {window_min} min up to {latest}")
        else:
            counts = run_batches([args.ts], client)

    if counts["error"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

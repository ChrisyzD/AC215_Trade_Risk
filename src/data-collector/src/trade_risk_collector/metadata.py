"""Operational metadata: one JSON line per batch attempt, written when the attempt finishes, and one run_summary line
when the CLI invocation ends. Each run has one destination, set by its storage backend:

    local disk   appended to DATA_DIR/runs.jsonl as each line is written
    GCS          kept in memory, then written once as gs://<bucket>/ops/collector/runs/<YYYY-MM-DD>/<run_id>.jsonl
                 (UTC start date of the run), a new object per run that is never replaced

Every line is also logged ("run {...}" / "run_summary {...}"), so Cloud Logging keeps it when a write fails.
Never raises: a metadata failure must not fail or repeat ingestion, which only trusts GCS / local disk."""

import json
import logging
import os
import time
import uuid
from collections import Counter
from datetime import datetime, timezone

from trade_risk_collector import config, storage

log = logging.getLogger(__name__)

run_id = str(uuid.uuid4())  # shared by every attempt of one CLI invocation; reset by start_run()
mode = "ts"
started_at = datetime.now(timezone.utc)
abort_reason: str | None = None  # why run_batches() stopped early, or the signal that ended the run
not_attempted = 0  # batches left over when the run stopped early
_t0 = time.monotonic()
_counts: Counter = Counter()  # attempt statuses of this run, as recorded
_lines: list[str] = []  # GCS runs only: this run's lines, written at the end


def now() -> datetime:
    return datetime.now(timezone.utc)


def start_run(run_mode: str) -> None:
    """Begin a CLI invocation: new run_id, nothing recorded yet."""
    global run_id, mode, started_at, abort_reason, not_attempted, _t0, _counts, _lines
    run_id, mode, started_at, abort_reason, not_attempted = str(uuid.uuid4()), run_mode, now(), None, 0
    _t0, _counts, _lines = time.monotonic(), Counter(), []


def record_attempt(record: dict) -> None:
    """Log one finished attempt and store it: appended to runs.jsonl, or kept for the run's GCS object."""
    record = {"attempt_id": str(uuid.uuid4()), "run_id": run_id, "mode": mode,
              "cloud_run_execution_id": os.environ.get("CLOUD_RUN_EXECUTION")} | record
    _counts[record["status"]] += 1
    _write("run", record)


def finish_run(exit_code: int, error: str | None = None) -> None:
    """End the invocation: log and store the run_summary line, then, on GCS, write the run's object."""
    try:
        counts = dict(_counts) | ({"not_attempted": not_attempted} if not_attempted else {})
        _write("run_summary", {
            "record": "run_summary", "run_id": run_id, "mode": mode, "started_at": started_at,
            "finished_at": now(), "duration_s": round(time.monotonic() - _t0, 2), "exit_code": exit_code,
            "counts": counts, "abort_reason": abort_reason, "error": error,
            "cloud_run_execution_id": os.environ.get("CLOUD_RUN_EXECUTION"),
            "storage_backend": "gcs" if config.GCS_BUCKET else "local", "bucket": config.GCS_BUCKET or None,
        })
        if config.GCS_BUCKET:
            data = "".join(line + "\n" for line in _lines).encode()
            uri = storage.save_run_record(started_at.strftime("%Y-%m-%d"), run_id, data)
            log.info("run record written to %s", uri)
    except Exception as e:
        log.warning("could not store the record of run %s (%r); its %d lines are only in the log above "
                    "(\"run {...}\" / \"run_summary {...}\")", run_id, e, len(_lines))


def _write(kind: str, record: dict) -> None:
    line = json.dumps(record, ensure_ascii=False, default=datetime.isoformat)
    log.info("%s %s", kind, line)  # kept by Cloud Logging, also when storing fails
    if config.GCS_BUCKET:
        _lines.append(line)
        return
    try:
        storage.append_run(line)
    except Exception as e:
        log.warning("could not append to %s (%r); this line is only logged", config.RUNS_LOG, e)

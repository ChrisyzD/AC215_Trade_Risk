"""Operational metadata: one record per batch attempt, written when the attempt finishes.
Goes to PostgreSQL (ops.collector_runs + ops.collector_batches) when COLLECTOR_DATABASE_URL is set, else runs.jsonl.
Never raises: a metadata failure must not fail or repeat ingestion, which only trusts GCS / local disk."""

import json
import logging
import os
import uuid
from datetime import datetime, timezone

from trade_risk_collector import config, storage

log = logging.getLogger(__name__)

run_id = str(uuid.uuid4())  # shared by every attempt of one CLI invocation; reset by start_run()
mode = "ts"
_conn = None
_db_down = False  # set after the first database failure; the rest of the run only logs

UPSERT_BATCH = """
INSERT INTO ops.collector_batches AS b (batch_ts, status, last_attempted_at, completed_at, raw_uri, clean_uri,
                                        raw_size_bytes, clean_size_bytes, article_count, last_run_id)
VALUES (%(batch_ts)s, %(batch_status)s, %(started_at)s, %(completed_at)s, %(raw_uri)s, %(clean_uri)s,
        %(raw_size_bytes)s, %(clean_size_bytes)s, %(n_articles)s, %(run_id)s)
ON CONFLICT (batch_ts) DO UPDATE SET
    -- complete is never downgraded; otherwise the most recent attempt wins, even if it commits first
    status = CASE WHEN 'complete' IN (b.status, EXCLUDED.status) THEN 'complete'
                  WHEN b.last_attempted_at > EXCLUDED.last_attempted_at THEN b.status
                  ELSE EXCLUDED.status END,
    last_attempted_at = GREATEST(b.last_attempted_at, EXCLUDED.last_attempted_at),
    last_run_id = CASE WHEN b.last_attempted_at > EXCLUDED.last_attempted_at THEN b.last_run_id
                       ELSE EXCLUDED.last_run_id END,
    completed_at = GREATEST(b.completed_at, EXCLUDED.completed_at),  -- only ok attempts set it
    -- URIs are fixed per batch, and only ok sets clean size and article count, so keep what is known
    raw_uri = COALESCE(EXCLUDED.raw_uri, b.raw_uri),
    clean_uri = COALESCE(EXCLUDED.clean_uri, b.clean_uri),
    raw_size_bytes = COALESCE(EXCLUDED.raw_size_bytes, b.raw_size_bytes),
    clean_size_bytes = COALESCE(EXCLUDED.clean_size_bytes, b.clean_size_bytes),
    article_count = COALESCE(EXCLUDED.article_count, b.article_count),
    updated_at = now()
"""

INSERT_ATTEMPT = """
INSERT INTO ops.collector_runs (attempt_id, run_id, batch_ts, mode, lookback, status, started_at, finished_at,
                                article_count, error_message, cloud_run_execution_id)
VALUES (%(attempt_id)s, %(run_id)s, %(batch_ts)s, %(mode)s, %(lookback)s, %(status)s, %(started_at)s,
        %(finished_at)s, %(n_articles)s, %(error)s, %(cloud_run_execution_id)s)
"""


def now() -> datetime:
    return datetime.now(timezone.utc)


def start_run(run_mode: str) -> None:
    """Begin a CLI invocation: new run_id, fresh database state."""
    global run_id, mode, _conn, _db_down
    if _conn is not None:
        _conn.close()
    run_id, mode, _conn, _db_down = str(uuid.uuid4()), run_mode, None, False


def batch_status(status: str, has_raw: bool) -> str:
    """Batch state after an attempt. The upsert never downgrades a 'complete' batch."""
    if status in ("ok", "skipped"):
        return "complete"
    if status == "missing":
        return "unavailable"
    return "incomplete" if has_raw else "failed"


def record_attempt(record: dict) -> None:
    """Log one finished attempt, then store it in PostgreSQL or, without a database URL, in runs.jsonl."""
    record = {"attempt_id": str(uuid.uuid4()), "run_id": run_id, "mode": mode,
              "cloud_run_execution_id": os.environ.get("CLOUD_RUN_EXECUTION")} | record
    line = json.dumps(record, ensure_ascii=False, default=datetime.isoformat)
    log.info("run %s", line)  # kept by Cloud Logging, also when the database is down
    if not config.DATABASE_URL:
        try:
            storage.append_run(line)
        except Exception as e:
            log.warning("could not append to %s (%r); this attempt is only logged", config.RUNS_LOG, e)
    elif not _db_down:
        _write_db(record)


def _write_db(record: dict) -> None:
    global _conn, _db_down
    try:
        params = {"raw_uri": None, "clean_uri": None, "raw_size_bytes": None, "clean_size_bytes": None,
                  "n_articles": None, "error": None} | record
        params |= {
            "batch_ts": datetime.strptime(record["ts"], config.TS_FORMAT).replace(tzinfo=timezone.utc),
            "batch_status": batch_status(record["status"], params["raw_uri"] is not None),
            "completed_at": record["finished_at"] if record["status"] == "ok" else None,
        }
        if _conn is None:
            import psycopg  # imported here so runs without a database never load it
            # prepare_threshold=None: no server-side prepared statements, so transaction poolers work too
            _conn = psycopg.connect(config.DATABASE_URL, connect_timeout=config.DB_TIMEOUT_S,
                                    autocommit=True, prepare_threshold=None)
            _conn.execute("SELECT set_config('statement_timeout', %s, false)", [f"{config.DB_TIMEOUT_S}s"])
        with _conn.transaction():
            _conn.execute(UPSERT_BATCH, params)
            _conn.execute(INSERT_ATTEMPT, params)
    except Exception as e:
        _db_down = True
        log.warning("metadata database unavailable (%r); the rest of this run is only logged, not stored", e)
        if _conn is not None:
            _conn.close()
            _conn = None

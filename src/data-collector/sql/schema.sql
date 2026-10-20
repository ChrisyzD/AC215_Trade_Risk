-- Collector operational metadata. Idempotent: safe to run again on an existing database.
-- GCS (or local disk) stays the source of truth for collected data; these tables only track it.

CREATE SCHEMA IF NOT EXISTS ops;

-- One row per 15-min GKG batch: its latest persistent state.
-- 'complete' is only replaced by another 'ok' attempt; skipped / missing / error never downgrade it.
CREATE TABLE IF NOT EXISTS ops.collector_batches (
    batch_ts          timestamptz PRIMARY KEY,
    status            text NOT NULL CHECK (status IN ('unavailable', 'incomplete', 'failed', 'complete')),
    last_attempted_at timestamptz,
    completed_at      timestamptz,  -- null if the batch was already complete before it was first tracked
    raw_uri           text,         -- gs://... or an absolute local path
    clean_uri         text,
    raw_size_bytes    bigint CHECK (raw_size_bytes >= 0),
    clean_size_bytes  bigint CHECK (clean_size_bytes >= 0),
    article_count     integer CHECK (article_count >= 0),
    last_run_id       uuid,
    updated_at        timestamptz NOT NULL DEFAULT now()
);

-- One row per batch attempt, written when the attempt finishes. Attempts of one CLI invocation share run_id.
CREATE TABLE IF NOT EXISTS ops.collector_runs (
    attempt_id             uuid PRIMARY KEY,
    run_id                 uuid NOT NULL,
    batch_ts               timestamptz NOT NULL REFERENCES ops.collector_batches (batch_ts),
    mode                   text NOT NULL CHECK (mode IN ('latest', 'ts', 'backfill')),
    lookback               smallint NOT NULL DEFAULT 0,
    status                 text NOT NULL CHECK (status IN ('ok', 'skipped', 'missing', 'error')),
    started_at             timestamptz NOT NULL,
    finished_at            timestamptz NOT NULL CHECK (finished_at >= started_at),
    article_count          integer CHECK (article_count >= 0),
    error_message          text,
    cloud_run_execution_id text     -- CLOUD_RUN_EXECUTION; null for local runs
);

CREATE INDEX IF NOT EXISTS collector_runs_run_id_idx ON ops.collector_runs (run_id);
CREATE INDEX IF NOT EXISTS collector_runs_batch_ts_idx ON ops.collector_runs (batch_ts, started_at);

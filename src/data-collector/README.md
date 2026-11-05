# Data Collector

Collects GDELT GKG 2.0 batches (every 15 min), archives the raw zip, and writes one cleaned Parquet file per batch. No filtering and no Jev calls here — those belong in `data-processor`.

## Run

```bash
uv sync
uv run collect                                        # every batch of the last 2h not collected yet (GKG often lags lastupdate.txt)
uv run collect --ts 20261016170000                    # one specific batch
uv run collect --backfill 20261016170000 20261016180000   # every batch in range, inclusive
```

No uv or Python on the host? The same commands run in Docker: see [Development container](#development-container).

Re-running is safe: a batch whose Parquet already exists is skipped. An archived raw zip is reused only if it passes an integrity check (zip structure, decompression, CRC); a corrupt one is downloaded again, and a downloaded zip is checked before it is saved, so invalid bytes never replace an archived file. Timestamps must be on the 15-minute grid (`YYYYMMDDHHMMSS`, minutes 00/15/30/45); anything else is rejected before any download (exit 2).

One failing batch does not stop the others: every run ends with a `summary` log line, and the `missing` / `errors` timestamps are listed. `missing` batches (GDELT 404) are retried by any later run that covers them, which the default 2h sweep does automatically. The run aborts early, logging `aborted: <reason>` and counting the rest as `not_attempted`, when:

- `BREAKER_THRESHOLD` (5) batches in a row fail with network / 429 / 5xx errors (circuit breaker). Only an `ok` batch resets the count; `skipped` and `missing` do not.
- GDELT returns HTTP 403 (access/configuration problem; never retried).
- The run has used `RUN_BUDGET_S` (420 s, env `COLLECTOR_RUN_BUDGET_S`); no new batch starts after that, so the run ends before the 10 min Cloud Run task timeout.

Re-running the same command resumes: finished batches are skipped. Exit code is 1 if any batch errored, any batch was not attempted, or every batch in the default sweep was `missing`; otherwise `missing` batches exit 0.

## Development container

The same commands, in Docker, with nothing installed on the host but Docker. Run from the repo root:

```bash
docker compose build dev-collector                                   # once, and after every dependency change
docker compose run --rm dev-collector collect --ts 20260921000000    # any collect arguments
docker compose run --rm dev-collector pytest -q                      # the tests, on the mounted source
docker compose run --rm dev-collector bash                           # a shell; the venv is already on PATH
```

The `Dockerfile` has two targets built from one base (same Python image, same uv, same `uv.lock`):

| Target | Built by | Python environment | Code |
|---|---|---|---|
| `prod` | `deploy/gcp.sh build` (`--target prod`), compose's `data-collector` (`target: prod`) | `/app/.venv`: runtime dependencies only | Copied into the image |
| `dev` | `docker compose build dev-collector` | `/opt/venv`: runtime + the `dev` group (pytest) | `src/data-collector` bind-mounted over `/app` |

- **Dependencies are installed at build time.** The dev container never installs anything when it starts (`UV_NO_SYNC=1`; the tests pass with `--network none`). The venv lives in `/opt/venv`, so the mount hides neither the venv nor the editable install of the collector, which points at `/app/src`: code edits under `src/` and `tests/` are live in the next `docker compose run`. A host `.venv` is never used.
- **What needs a rebuild:** a change to `pyproject.toml` / `uv.lock` (dependencies, or a new `[project.scripts]` entry point) or to the `Dockerfile`. Update the lock in the container, then rebuild:

  ```bash
  docker compose run --rm dev-collector uv add <package>   # or edit pyproject.toml, then: ... uv lock
  docker compose build dev-collector
  ```

- **Data**: written to `/data` in the container, which is `${PIPELINE_DATA_DIR:-./data}` on the host (the same folder as the compose pipeline). To keep development data apart, set it first, e.g. `export PIPELINE_DATA_DIR=./data/dev`; `dev-processor` reads the same folder.
- **GCS is off by default**: `dev-collector` gets no credentials and an empty `COLLECTOR_GCS_BUCKET`. `dev-collector-gcp` is the same container with your Application Default Credentials mounted read-only (from `~/.config/gcloud/application_default_credentials.json`, or `GCP_ADC_FILE`). Name the bucket explicitly; without `-e COLLECTOR_GCS_BUCKET` it still writes to local disk:

  ```bash
  gcloud auth application-default login     # on the host, once
  docker compose run --rm -e COLLECTOR_TEST_BUCKET=trade-risk-data dev-collector-gcp pytest -q tests/test_gcs_integration.py
  ```

- **PostgreSQL stays optional**: `docker compose up -d postgres`, then `-e COLLECTOR_DATABASE_URL=postgresql://<user>:<password>@postgres:5432/<db> -e COLLECTOR_DEV_DATABASE=1`. The PostgreSQL tests (`COLLECTOR_TEST_DATABASE_URL`) only accept a loopback host, so run them on the host as below.

**Dependency groups**: `dev` (pytest, the default group) is all the tests need. `research` (sentence-transformers, trafilatura, typesafe-sdk) is opt-in, for the scripts under `dev/` only, and no image installs it: sentence-transformers pulls PyTorch and, on Linux, CUDA wheels. The scripts that call Jev or embed (those importing `typesafe_sdk` or `sentence_transformers`) need it on the host:

```bash
uv run --group research python dev/try_jev_all.py --limit 200   # or once: uv sync --group research
```

A plain `uv sync` installs only `dev`, so it removes the research packages from an existing `.venv`; `uv run` alone does not remove them.

## GCS and Cloud Run

Set `COLLECTOR_GCS_BUCKET` to write raw + clean to `gs://<bucket>/` (same layout as below) instead of local disk. Auth uses Application Default Credentials, no key files.

```bash
gcloud auth application-default login
COLLECTOR_GCS_BUCKET=trade-risk-data uv run collect --ts 20260901001500
COLLECTOR_TEST_BUCKET=trade-risk-data uv run pytest tests/test_gcs_integration.py   # writes + deletes one object under test/
```

Cloud Run Job `trade-risk-collector` (project `dulcet-record-511903-t2`, region `us-east4`) runs as its own service account, which only has `roles/storage.objectUser` on the bucket.

```bash
PROJECT=dulcet-record-511903-t2
IMAGE=us-east4-docker.pkg.dev/$PROJECT/trade-risk/data-collector:gcs-test-1
SA=trade-risk-collector@$PROJECT.iam.gserviceaccount.com

# One-time setup (done)
gcloud services enable run.googleapis.com artifactregistry.googleapis.com iam.googleapis.com
gcloud artifacts repositories create trade-risk --repository-format=docker --location=us-east4
gcloud iam service-accounts create trade-risk-collector
gcloud storage buckets add-iam-policy-binding gs://trade-risk-data --member=serviceAccount:$SA --role=roles/storage.objectUser

# Build (Cloud Run needs amd64) and deploy
gcloud auth configure-docker us-east4-docker.pkg.dev
docker build --platform linux/amd64 -t $IMAGE . && docker push $IMAGE
gcloud run jobs create trade-risk-collector --region=us-east4 --image=$IMAGE --service-account=$SA \
  --set-env-vars=COLLECTOR_GCS_BUCKET=trade-risk-data --max-retries=0 --task-timeout=10m --memory=1Gi
# (later images: gcloud run jobs update trade-risk-collector --region=us-east4 --image=$IMAGE)

# Run and check
gcloud run jobs execute trade-risk-collector --region=us-east4 --args=--ts,20260901001500 --wait
gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="trade-risk-collector"' --freshness=1h --format='value(textPayload)'
```

Without `COLLECTOR_DATABASE_URL`, attempt records go to `runs.jsonl` on local disk, so on Cloud Run they are lost after each execution (see [Operational metadata](#operational-metadata-postgresql)). Every attempt record is also logged; Cloud Logging is for monitoring and debugging, not permanent structured run storage. `missing` batches exit 0, so check the logged `status`, not just the execution result.

### Image updates and the 15-min schedule (`deploy/gcp.sh`)

Images are tagged with the short git SHA they were built from; `gcs-test-1` predates PR #2 and must not be scheduled. Prefix any step with `DRY_RUN=1` to print the commands that would change GCP instead of running them.

```bash
deploy/gcp.sh build                  # build + push data-collector:<sha> from the committed tree; never overwrites a tag
TAG=<sha> deploy/gcp.sh update-job   # only the image changes; prints the previous image for rollback
deploy/gcp.sh execute                # one manual run of the default command (collect --ts latest), waits for it
deploy/gcp.sh scheduler              # enable API, create invoker SA, grant IAM, create the Scheduler job PAUSED
deploy/gcp.sh resume                 # start the schedule once the manual run checks out (pause to stop it)
deploy/gcp.sh status                 # job image, recent executions, Scheduler state, newest Parquet files
```

- **Scheduler job** `trade-risk-collector-every-15m` (`us-east4`): `*/15 * * * *`, `Etc/UTC`, HTTP `POST https://run.googleapis.com/v2/projects/<project>/locations/us-east4/jobs/trade-risk-collector:run` with an OAuth token (scope `cloud-platform`). The empty body means no overrides, so every run uses the image's `ENTRYPOINT collect` + `CMD --ts latest`.
- **Service accounts**: Scheduler authenticates as `trade-risk-scheduler@<project>.iam.gserviceaccount.com`, which only has `roles/run.invoker` on this job (no storage access). The job keeps running as `trade-risk-collector@...` with `roles/storage.objectUser` on the bucket.
- **Retries**: 0 in Scheduler and 0 in the job. A failed run's batches are picked up by the next run's 2h sweep. Scheduled runs cannot overlap (10 min task timeout < 15 min interval), but nothing stops a manual run from overlapping one. Overlapping runs may both collect a batch of the last 2h: each GCS write is atomic and both produce the same files, and metadata keeps both attempts, but nothing coordinates them. Pause the Scheduler job for manual runs over the last 2h.

Verification checks three separate things:

1. **Triggered**: the Scheduler job's `lastAttemptTime` advances with no error `status.code`, and `executions list` shows `RUN BY trade-risk-scheduler@...`.
   `gcloud logging read 'resource.type="cloud_scheduler_job" AND resource.labels.job_id="trade-risk-collector-every-15m"' --freshness=1h`
2. **Execution succeeded**: `gcloud run jobs executions list --job=trade-risk-collector --region=us-east4` shows it completed. Exit 1 means errors, an `aborted:` run, or nothing published.
3. **Data collected**: `summary:` lines show `ok` batches over time and no `aborted:`; the newest `gs://trade-risk-data/clean/gkg/` Parquet is at most ~1h old, and a full UTC day has ~96 files. Exit 0 alone does not prove new data.
   `gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="trade-risk-collector" AND (textPayload:"summary:" OR textPayload:"aborted:")' --freshness=2h --format='value(timestamp,textPayload)'`

**Rollback**: `ROLLBACK_IMAGE=<previous image> deploy/gcp.sh rollback` pauses the Scheduler job and points the job back at that image (default `gcs-test-1`). GCS data is never deleted, and re-running later resumes from what is already stored.

## Operational metadata (PostgreSQL)

Optional. With `COLLECTOR_DATABASE_URL` set, every batch attempt is recorded in PostgreSQL instead of `runs.jsonl`:

- `ops.collector_runs`: one row per batch attempt (ok / skipped / missing / error); the attempts of one invocation share a `run_id`.
- `ops.collector_batches`: one row per batch with its latest state (complete / unavailable / incomplete / failed), file URIs and sizes. Later attempts never downgrade a `complete` batch.

The tables only track the data: a batch is done when its Parquet exists in GCS (or on local disk), whatever the database says.

| Variable | Meaning |
|---|---|
| `COLLECTOR_DATABASE_URL` | libpq URL: `postgresql://user:pass@localhost:5432/db`, or `postgresql://user:pass@/db?host=/cloudsql/<project>:<region>:<instance>` on Cloud Run |
| `COLLECTOR_DEV_DATABASE=1` | Lets local-disk runs record into a development database |

Local setup from the repo root (`docker-compose.yml` defines `postgres`; credentials come from the untracked `.env`):

```bash
docker compose up -d postgres
docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < src/data-collector/sql/schema.sql   # safe to re-apply
cd src/data-collector
COLLECTOR_DATABASE_URL=postgresql://mlops_user:<password>@localhost:5432/mlops_db COLLECTOR_DEV_DATABASE=1 uv run collect
COLLECTOR_TEST_DATABASE_URL=postgresql://mlops_user:<password>@localhost:5432/mlops_db uv run pytest   # each test creates and drops its own database; non-local or Cloud SQL servers fail
```

In production, also apply `sql/production.sql` (batches may only reference `gs://trade-risk-data`), and the collector logs in as a user whose only role is `collector_writer` from `sql/grants.sql`.

If PostgreSQL is unreachable, collection goes on: the run logs one `metadata database unavailable` warning, keeps logging each attempt (`run {...}`) but stores nothing more, and its exit code does not change. A failed `runs.jsonl` write likewise only logs a warning. Attempts lost this way, or cut off by SIGKILL or OOM, are not recreated; GCS still decides what is collected.

**Local disk vs production**: a run with `COLLECTOR_DATABASE_URL` but without `COLLECTOR_GCS_BUCKET` exits 2 before doing anything unless `COLLECTOR_DEV_DATABASE=1`, so local files never appear as collected in production metadata. Never set that flag for the production database.

## Output (under `$COLLECTOR_DATA_DIR`, default `./data`, or `gs://$COLLECTOR_GCS_BUCKET`)

| Path | Content |
|---|---|
| `raw/gkg/{ts}.gkg.csv.zip` | Original GDELT file, untouched |
| `clean/gkg/{ts}.parquet` | One row per article: the 27 GKG columns (all strings) + `title`, `pub_time` (UTC, ~40% null), `crawl_time` (UTC), `batch_ts`. Both timestamps are always `timestamp[us, tz=UTC]`, even in empty batches |
| `runs.jsonl` | Only without `COLLECTOR_DATABASE_URL`; local disk, even with GCS enabled. One JSON line per batch attempt: `run_id`, `ts`, `status` (ok / skipped / missing / error), timestamps, and `n_articles` / URIs / sizes or `error` |

All timestamps are UTC (`YYYYMMDDHHMMSS`). Boston is UTC−4 (EDT) / UTC−5 (EST).

## Code

| File | Role |
|---|---|
| `config.py` | Constants and env-driven settings |
| `gdelt.py` | Timestamp validation, latest timestamp, download one batch (404 → `None`, retries) |
| `parse.py` | zip bytes → DataFrame (pure, no I/O) |
| `storage.py` | All I/O: local disk or GCS |
| `metadata.py` | Attempt records: PostgreSQL or `runs.jsonl` |
| `cli.py` | `collect(ts)` pipeline + CLI |

## Known behaviour

- GKG often lags `lastupdate.txt` by 15–60 min; the default run sweeps the last 2h (`MAX_LOOKBACK`), so a batch that was not published yet is picked up by a later run.
- Each request makes up to 3 attempts (`HTTP_RETRIES`) on network errors, 429 and 5xx, with 1s/2s backoff; a 429 `Retry-After` (seconds) is honoured up to 30 s. Timeouts are 10 s to connect and 30 s per read, so one batch fails in at most ~95 s. 403 and 404 are never retried.
- `pub_time` comes from `<PAGE_PRECISEPUBTIMESTAMP>` in `Extras` and is missing for ~40% of articles; fall back to `crawl_time`.

## TODO (handoff)

- [x] `storage.py`: write raw + clean to local disk or GCS (`COLLECTOR_GCS_BUCKET`)
- [x] Attempt metadata in PostgreSQL (`ops.collector_runs`, `ops.collector_batches`), validated locally
- [ ] Connect the Cloud Run Job to Cloud SQL for PostgreSQL
- [x] Schedule `collect` every 15 min (Cloud Scheduler → Cloud Run Job)
- [ ] Backfill the evaluation window (Aug–Sep 2026); consider BigQuery for large ranges
- [x] `tests/test_parse.py` with a small fixture

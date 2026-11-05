# Data Collector

Collects GDELT GKG 2.0 batches (one every 15 min), archives each raw zip, and writes one cleaned Parquet file per
batch, to local disk or GCS. In the cloud it runs every 15 minutes as a Cloud Run Job. Filtering happens in
[data-processor](../data-processor/README.md).

## Local development

You only need Docker. From the repo root, open a shell in the development container:

```bash
cd src/data-collector
./docker-shell.sh
```

The first run builds the image; later runs reuse it. Inside the container:

```bash
collect --ts 20260921000000                              # one batch
collect --backfill 20260921000000 20260921010000         # every batch in a range, inclusive
collect                                                  # every batch of the last 2h not collected yet
pytest -q
exit
```

- **Data**: the container's `/data` is `data/dev/` at the repo root, apart from the pipeline's `data/`. Set
  `PIPELINE_DATA_DIR` before `./docker-shell.sh` to use another folder.
- **Code**: the source is mounted into the container, so edits take effect at once, with no rebuild.
- **Dependencies**: the image has them installed, and they are synced with `pyproject.toml` and `uv.lock` each time
  the container starts. To add one, run `uv add <package>` (`uv add --dev` for tests) inside the container, then
  commit `pyproject.toml` and `uv.lock`.
- **Rebuild** with `./docker-shell.sh --build` after a change to the `Dockerfile`, or to reset a broken environment.
- `./docker-shell.sh pytest -q` runs one command instead of opening a shell.

The scripts under `dev/` (Jev experiments, embeddings) need the opt-in `research` dependency group, which no image
installs because it pulls in PyTorch (see `pyproject.toml`).

### Cleanup

From `src/data-collector`, with no development shell running:

```bash
rm -rf ../../data/dev                              # development data (the processor's shell uses it too)
docker volume rm trade-risk-dev-collector-venv     # the packages installed in the container
docker image rm trade-risk/data-collector:dev      # the development image
```

`./docker-shell.sh` creates them again on the next run. `make clean` removes none of them.

## Re-runs and failures

- Timestamps are UTC, `YYYYMMDDHHMMSS`, on the 15-minute grid (minutes 00/15/30/45); anything else exits 2 before
  any download.
- Re-running is safe and resumes: a batch whose Parquet exists is skipped, and an archived zip is reused only if it
  passes an integrity check.
- GDELT often publishes a batch 15-60 min after `lastupdate.txt` names it. A batch it does not have yet (404) is
  `missing`, and any later run covering it retries it; plain `collect` covers the last 2h.
- One failing batch does not stop the others; each run ends with a `summary` log line. The run stops early
  (`aborted: <reason>`) after 5 network/429/5xx failures in a row, on HTTP 403, or once it has used 420 s
  (`COLLECTOR_RUN_BUDGET_S`), within the Cloud Run 10 min timeout.
- Exit code 1 means a batch errored or was not attempted, or every batch of a plain `collect` was `missing`.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `COLLECTOR_DATA_DIR` | `data` (`/data` in the containers) | Local output folder |
| `COLLECTOR_GCS_BUCKET` | unset | Write to `gs://<bucket>/` instead of local disk |
| `COLLECTOR_RUN_BUDGET_S` | `420` | No new batch starts after this many seconds |
| `COLLECTOR_DATABASE_URL` | unset | Record attempts in PostgreSQL instead of `runs.jsonl` |
| `COLLECTOR_DEV_DATABASE` | unset | `1` lets a local-disk run record into a development database |

### GCS access

The default shell has no Google Cloud credentials. `--gcp` mounts your Application Default Credentials read-only
(from `~/.config/gcloud/application_default_credentials.json`, or `GCP_ADC_FILE`):

```bash
gcloud auth application-default login      # on the host, once
./docker-shell.sh --gcp
```

The bucket stays unset, so the shell still writes to local disk until you name one. Inside the container:

```bash
COLLECTOR_TEST_BUCKET=trade-risk-data pytest -q tests/test_gcs_integration.py   # writes and deletes one object under test/
COLLECTOR_GCS_BUCKET=trade-risk-data collect --ts 20260901001500                # the production bucket
```

### PostgreSQL (optional)

With `COLLECTOR_DATABASE_URL`, each attempt is recorded in `ops.collector_runs` (one row per attempt) and
`ops.collector_batches` (each batch's latest state; a `complete` batch is never downgraded). The files decide what is
collected, not the tables. If the database is unreachable, collection goes on and logs a warning.

- **Safety**: with `COLLECTOR_DATABASE_URL` but no `COLLECTOR_GCS_BUCKET`, a run exits 2 unless
  `COLLECTOR_DEV_DATABASE=1`, so local files never appear as collected in production metadata. Never set that flag
  for the production database.
- **Schema**: `sql/schema.sql` (safe to re-apply). Production also applies `sql/production.sql` (batches may only
  reference `gs://trade-risk-data`), and the collector logs in with only the `collector_writer` role of
  `sql/grants.sql`.
- **Local database**: `docker compose up -d postgres` from the repo root (credentials come from `.env`), apply the
  schema, then in the container run `collect` with
  `COLLECTOR_DATABASE_URL=postgresql://<user>:<password>@postgres:5432/<db> COLLECTOR_DEV_DATABASE=1`. The
  PostgreSQL tests (`COLLECTOR_TEST_DATABASE_URL`) only accept a server on a loopback host.

## Cloud deployment

Cloud Run Job `trade-risk-collector` (project `dulcet-record-511903-t2`, region `us-east4`) runs `collect --ts latest`,
started every 15 minutes by Cloud Scheduler job `trade-risk-collector-every-15m`. It writes to `gs://trade-risk-data`
as its own service account, which only has `roles/storage.objectUser` on the bucket. It does not use PostgreSQL yet,
so its attempt records exist only in Cloud Logging.

`deploy/gcp.sh` makes every change. Prefix a command with `DRY_RUN=1` to print the commands that would change GCP
instead of running them:

```bash
deploy/gcp.sh build                  # build and push data-collector:<commit sha> from the committed tree
TAG=<sha> deploy/gcp.sh update-job   # point the job at that image; prints the previous one
deploy/gcp.sh execute                # one manual run, waits for it
deploy/gcp.sh status                 # job image, recent executions, Scheduler state, newest Parquet files
deploy/gcp.sh pause                  # stop the schedule; deploy/gcp.sh resume starts it again
ROLLBACK_IMAGE=<image> deploy/gcp.sh rollback   # pause the schedule and point the job at an earlier image
```

- **Retries**: none, in the job or in Scheduler; the next run's 2h sweep picks up a failed run's batches. Pause the
  schedule before a manual run over the last 2h, since nothing coordinates overlapping runs.
- **Checking a run**: exit 0 alone does not prove new data, because `missing` batches exit 0. Check the `summary:`
  log lines for `ok` batches and no `aborted:`, and that the newest `gs://trade-risk-data/clean/gkg/` file is at most
  about an hour old (a full UTC day has about 96):

  ```bash
  gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="trade-risk-collector" AND (textPayload:"summary:" OR textPayload:"aborted:")' --freshness=2h --format='value(timestamp,textPayload)'
  ```

- **Rollback** pauses the schedule first and never deletes GCS data. Without `ROLLBACK_IMAGE` it uses `gcs-test-1`,
  which predates PR #2: resume the schedule only on a current image.

<details>
<summary>One-time setup (already done)</summary>

`deploy/gcp.sh scheduler` creates the Scheduler job (paused) and its invoker account
`trade-risk-scheduler@<project>.iam.gserviceaccount.com`, which only has `roles/run.invoker` on the job. The rest was
created by hand:

```bash
PROJECT=dulcet-record-511903-t2
SA=trade-risk-collector@$PROJECT.iam.gserviceaccount.com
gcloud services enable run.googleapis.com artifactregistry.googleapis.com iam.googleapis.com
gcloud artifacts repositories create trade-risk --repository-format=docker --location=us-east4
gcloud iam service-accounts create trade-risk-collector
gcloud storage buckets add-iam-policy-binding gs://trade-risk-data --member=serviceAccount:$SA --role=roles/storage.objectUser
gcloud run jobs create trade-risk-collector --region=us-east4 --image=<image> --service-account=$SA \
  --set-env-vars=COLLECTOR_GCS_BUCKET=trade-risk-data --max-retries=0 --task-timeout=10m --memory=1Gi
```

</details>

## Output

Under `COLLECTOR_DATA_DIR`, or `gs://$COLLECTOR_GCS_BUCKET/`:

| Path | Content |
|---|---|
| `raw/gkg/{ts}.gkg.csv.zip` | The original GDELT file |
| `clean/gkg/{ts}.parquet` | One row per article: the 27 GKG columns (strings), `title`, `pub_time` (UTC, null for ~40%; fall back to `crawl_time`), `crawl_time` (UTC), `batch_ts` |
| `runs.jsonl` | Without `COLLECTOR_DATABASE_URL` only, always on local disk: one line per batch attempt (`run_id`, `ts`, `status`: ok / skipped / missing / error, and its details) |

## Code

| File | Role |
|---|---|
| `config.py` | Constants and settings from the environment |
| `gdelt.py` | Timestamps, the latest batch, downloading one batch with retries |
| `parse.py` | Zip bytes to a DataFrame (no I/O) |
| `storage.py` | All I/O: local disk or GCS |
| `metadata.py` | Attempt records: PostgreSQL or `runs.jsonl` |
| `cli.py` | The `collect` command |

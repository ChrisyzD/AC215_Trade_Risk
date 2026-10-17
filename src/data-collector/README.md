# Data Collector

Collects GDELT GKG 2.0 batches (every 15 min), archives the raw zip, and writes one cleaned Parquet file per batch. No filtering and no Jev calls here — those belong in `data-processor`.

## Run

```bash
uv sync
uv run collect                                        # every batch of the last 2h not collected yet (GKG often lags lastupdate.txt)
uv run collect --ts 20261016170000                    # one specific batch
uv run collect --backfill 20261016170000 20261016180000   # every batch in range, inclusive
```

Re-running is safe: a batch whose Parquet already exists is skipped. Timestamps must be on the 15-minute grid (`YYYYMMDDHHMMSS`, minutes 00/15/30/45); anything else is rejected before any download (exit 2).

One failing batch never stops the others: every run ends with a `summary` log line, and the `missing` / `errors` timestamps are listed. `missing` batches (GDELT 404) are retried by any later run that covers them, which the default 2h sweep does automatically. Exit code is 1 if any batch errored, or if the default sweep found nothing at all; `missing` alone exits 0.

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

`runs.jsonl` is always written to local disk, even with GCS enabled, so on Cloud Run it is lost after each execution. Every run record is also logged; Cloud Logging is for monitoring and debugging, not permanent structured run storage. `missing` batches exit 0, so check the logged `status`, not just the execution result.

## Output (under `$COLLECTOR_DATA_DIR`, default `./data`, or `gs://$COLLECTOR_GCS_BUCKET`)

| Path | Content |
|---|---|
| `raw/gkg/{ts}.gkg.csv.zip` | Original GDELT file, untouched |
| `clean/gkg/{ts}.parquet` | One row per article: the 27 GKG columns (all strings) + `title`, `pub_time` (UTC, ~40% null), `crawl_time` (UTC), `batch_ts` |
| `runs.jsonl` | Local disk only, even with GCS enabled. One line per run: `ts`, `status` (ok / missing / error), `lookback`, `n_articles`, `duration_s`, `error` |

All timestamps are UTC (`YYYYMMDDHHMMSS`). Boston is UTC−4 (EDT) / UTC−5 (EST).

## Code

| File | Role |
|---|---|
| `config.py` | Constants and env-driven settings |
| `gdelt.py` | Timestamp validation, latest timestamp, download one batch (404 → `None`, retries) |
| `parse.py` | zip bytes → DataFrame (pure, no I/O) |
| `storage.py` | All I/O: local disk or GCS |
| `cli.py` | `collect(ts)` pipeline + CLI |

## Known behaviour

- GKG often lags `lastupdate.txt` by 15–60 min; the default run sweeps the last 2h (`MAX_LOOKBACK`), so a batch that was not published yet is picked up by a later run.
- Network errors and 5xx responses are retried 3 times with backoff (`HTTP_RETRIES`); 404 is never retried.
- `pub_time` comes from `<PAGE_PRECISEPUBTIMESTAMP>` in `Extras` and is missing for ~40% of articles; fall back to `crawl_time`.

## TODO (handoff)

- [x] `storage.py`: write raw + clean to local disk or GCS (`COLLECTOR_GCS_BUCKET`)
- [ ] `append_run`: write to Postgres `ops.collector_runs` instead of `runs.jsonl`
- [ ] Schedule `collect` every 15 min (Cloud Scheduler → Cloud Run Job)
- [ ] Backfill the evaluation window (Aug–Sep 2026); consider BigQuery for large ranges
- [ ] `tests/test_parse.py` with a small fixture

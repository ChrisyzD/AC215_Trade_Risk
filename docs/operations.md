# Operations reference

How the pipeline containers run, what they need, what they keep and what is known not to work. The
[root README](../README.md) is the overview and the quick start; each service's README has its own details.

## Pipeline containers

```
data-collector ──> data-processor ──────────────> data-processor-layer2 ───────────> data-processor-layer3
GDELT → raw zip     layer 1: dedupe the week so far,  layer 2: the student (or Jev)       layer 3: fetch the page, Gemini
+ clean Parquet     keep each day's candidates        scores them, keeps about 12%        reads it: label and tags
```

| Container | Image | Reads | Writes |
|---|---|---|---|
| `data-collector` | `trade-risk/data-collector:local` | GDELT, every batch in the window | `data/raw/gkg/{ts}.gkg.csv.zip`, `data/clean/gkg/{ts}.parquet` |
| `data-processor` | `trade-risk/data-processor:local` | clean Parquet from the Monday of each day's week to the day | `data/processed/layer1/<YYYYMMDD>/runs/<run_id>/{articles.parquet,manifest.json}`, selected by `CURRENT.json` |
| `data-processor-layer2` | `trade-risk/data-processor:local` | layer 1's selected run of each day; the student API (`LAYER2_STUDENT_URL`), or Jev with `LAYER2_SCORER=jev` (`TYPESAFE_API_KEY`) | `data/processed/layer2/<YYYYMMDD>/runs/<run_id>/{scores.parquet,manifest.json}`, selected by `CURRENT.json`; `data/processed/layer2/weekly/<monday>.json` |
| `data-processor-layer3` | `trade-risk/data-processor:local` | layer 2's kept articles of each day; the articles' pages; Gemini on Vertex AI | `data/processed/layer3/<YYYYMMDD>/runs/<run_id>/{judgments.parquet,texts.parquet,manifest.json}`, selected by `CURRENT.json` |
| `processor-live` (profile `live`) | `trade-risk/data-processor:local` | the day in progress, up to its newest batch, through the three layers | the same runs, marked partial until the day's last batch; `data/live/` for the API |
| `official-live` (profile `live`) | `trade-risk/measure-registry:local` | the public US sources, every hour | `data/official/` (`measures.json`, `documents.parquet`, `manifest.json`), which the API reads |
| `forecast-live` (profile `live`) | `trade-risk/api-service:local` | `data/live/` and `data/official/`, every hour | `data/forecasts/issued/<YYYYMMDD>.jsonl` once a UTC day; `data/forecasts/settled.jsonl` |
| `event-extractor` (profile `events`) | `trade-risk/event-extractor:local` | layer 3's selected runs; Gemini on Vertex AI, or cached answers only | `data/events/l3_event/<YYYYMMDD>/` (event mentions) |
| `event-clustering` (profile `events`) | `trade-risk/event-clustering:cpu-local` | the event mentions, read-only, with no network | `data/clustering-results/` (snapshots); `publish` writes `data/grouping/CURRENT.json`, which the API reads |

The two event containers are started by [event-pipeline](../src/event-pipeline/README.md) (or by hand with
`docker compose --profile events run`), not by `make run`. Each batch step is a one-shot container that starts only
after the previous one exits 0 (`depends_on: service_completed_successfully`), so a failed step stops the pipeline
instead of feeding bad data forward. Details per service: [data-collector](../src/data-collector/README.md),
[data-processor](../src/data-processor/README.md).

## Running the batch pipeline

Prerequisites: Docker with Compose v2.24+ (Docker Desktop: give it at least 2 GB of memory; 4 GB is comfortable),
`make`, and [uv](https://docs.astral.sh/uv/) for `make test` and `make api`.

```bash
make run                                   # build images, run the pipeline once, log saved to logs/
make status                                # containers, exit codes, processed days on disk
make down                                  # stop containers (data/ and volumes kept); make clean also deletes volumes
```

`docker compose up --build` runs the same pipeline, and also starts the `postgres` and `chromadb` containers, which
have no profile and which the pipeline does not use (`make run` starts only the pipeline). The processor takes whole
days only, so the first run downloads one day of GKG batches (96 batches, about 530 MB); it took under 2 minutes here,
image builds included. Collection and layer 1 need internet access but no GCP credentials; layer 2 calls the public
student API, and layer 3 calls Gemini and needs credentials
([data-processor](../src/data-processor/README.md#configuration-and-credentials)). Reruns skip the batches already
collected.

Settings come from environment variables; `cp .env.example .env` to change them. The pipeline ones:

| Variable | Default | Meaning |
|---|---|---|
| `PIPELINE_START`, `PIPELINE_END` | `20260921000000`, `20260921234500` | Window of GKG batches (UTC). The processor needs whole days, and the batches since the Monday of each day's week |
| `PIPELINE_DATA_DIR` | `./data` | Host folder for raw, clean and processed data (gitignored) |

Sample outputs from the milestone-2 pipeline (with the archived Chroma indexer) are in [milestone2/](milestone2/).
Milestone-3 evidence (the deployed API answering `curl`) is in [milestone3/](milestone3/).

## The live path, the official record and the forecasts

```bash
make live           # the app, the live path (each new batch in data/clean/gkg reaches the page), the official record and the forecasts
```

`make live` calls the scoring model and Gemini for new articles ($0.02 to $0.17 a batch at list price; it stops at
`LIVE_DAY_BUDGET_USD`, default $12 a day, and at `LIVE_TOTAL_BUDGET_USD`, default $150 in all) and needs Google Cloud
credentials. With `LIVE_SOURCE=gs://trade-risk-data/clean/gkg` it copies the week's batches from the cloud collector
itself; a week is read from its Monday (UTC), so start it on a Monday or collect the earlier days first.

The official record is not committed (`data/` is gitignored): until `data/official/` is built, Explore's official
record is empty and the cards show no official stage. `docker compose --profile live up --build official-live` builds
it from the public sources, with no credentials (about 30 minutes the first time, then again every hour); the API picks
it up without a restart. The Track Record page's news forecasts are read from `data/forecasts/`, which `forecast-live`
writes once a day.

## Memory

Measured on `make run` with the default window (one day, 96 batches) with `docker stats`, which counts page cache, so
an upper bound; and on the host as peak RSS of `processor layer1` over whole weeks (20261019, 20260928).

| Container | Peak | Limit in compose |
|---|---|---|
| `data-processor`, one day | 997 MiB in `docker stats`; ~600 MB RSS on the host | 2 GiB |
| `data-processor`, a Sunday (deduplicates the six days before it too) | ~720 MB RSS on the host | 2 GiB |
| `data-collector` | 223 MiB | 512 MiB |

The steps run one after another, and `make run` starts no database. An 8 GB machine is enough. The processor reads one
batch at a time, so its memory grows with the week so far, not with the window.

## Environments

**Local development of the pipeline services.** The collector and the processor each come with a development
container; Docker is all you need:

```bash
cd src/data-collector        # or src/data-processor
./docker-shell.sh
```

See [data-collector](../src/data-collector/README.md#local-development) and
[data-processor](../src/data-processor/README.md#local-development) for the commands to run inside.

**Dependencies.** Each Python service has its own `pyproject.toml` and committed `uv.lock`, and its Dockerfile installs
exactly those versions (`uv sync --frozen`) into `python:3.12-slim`. The web app pins `package-lock.json` (Node 22).

**Cloud VM.** A Compute Engine VM (`trade-risk-vm`, Debian 12, `e2-standard-2`) runs the live path, the hourly official
record, the daily forecasts and the event pipeline, and serves its own copy of the app over HTTPS at
`https://<a-b-c-d>.sslip.io/` (the VM's IP is ephemeral, so the name changes when it does); see
[deployment](../src/deployment/README.md). It copies what it serves to the serving bucket every 2 minutes, which the
Kubernetes pods mount read-only.

**Kubernetes (the app), deployed on every merge to `main`.** See [deployment/k8s](../src/deployment/k8s/README.md).

**Other cloud pieces.** The collector runs every 15 minutes as a Cloud Run Job
([data-collector](../src/data-collector/README.md)). The layer-2 student is served on Cloud Run
([model-deploy](../src/model-deploy/README.md)). The ML workflow trains and registers it on Vertex AI
([ml-workflow](../src/ml-workflow/README.md)). The API's earlier Cloud Run service (`trade-risk-api`) is no longer
deployed automatically; `src/api-service/deploy/gcp.sh` still deploys it by hand.

## Data versioning

**Implemented**

- **Raw / Clean:** each GKG batch is named by its timestamp: `raw/gkg/{ts}.gkg.csv.zip` and `clean/gkg/{ts}.parquet`,
  on local disk or in `gs://trade-risk-data`. GDELT never changes a published batch, and the collector skips batches
  already collected. Each run's attempt records and summary go to `runs.jsonl` on local disk, or to one object per run
  under `gs://trade-risk-data/ops/collector/runs/` (operational records, not data lineage).
- **Compose pipeline:** the processor writes one immutable run per processing of a UTC day,
  `data/processed/layer{1,2,3}/<YYYYMMDD>/runs/<run_id>/`, and selects it in `<YYYYMMDD>/CURRENT.json` only after
  checking it; earlier runs are kept. Each run's `manifest.json` records every input batch since the week's Monday
  (SHA-256 and row count), the layer-1 method and the fingerprints it was accepted with, the output's hash and
  `code_version` (git commit). A day is refused when an earlier day of its week saw different batches, so a backfill
  reprocesses the week. Dependencies are pinned by `uv.lock`.
- **Events:** each clustering run is an immutable snapshot under `data/clustering-results/`; the published grouping
  (`data/grouping/CURRENT.json`) names its revision and SHA-256, and `event-clustering rollback` selects an earlier one
  ([event-clustering](../src/event-clustering/README.md)).
- **Official record and forecasts:** `data/official/raw/` keeps every document as pulled (the CBP CSMS feed keeps only
  its last 100 messages, so it is the only copy of older ones). Each build replaces the tables and writes
  `manifest.json` last, with its inputs, coverage, counts, each output's SHA-256 and `code_version`. Forecasts are
  written once a UTC day to `data/forecasts/issued/` and settled into `data/forecasts/settled.jsonl`, append-only.

**Planned (not built yet)**

- **Filter cascade** (metadata filter → scorer → LLM → clustering): each stage writes a small JSON manifest per run
  with its input and output object references (GCS path and generation), git SHA, filter configuration or model
  version, and timestamps.
- **Dataset snapshots:** the exact data behind each evaluation and training run is recorded as a fixed list of object
  references. DVC may track these snapshots in Git; it will not track the 15-minute runs.
- GCS object versioning is not enabled, and Iceberg is not planned.

## Credentials

No credentials are needed for the app's offline demo or for collecting GDELT, which is public. Where GCP is used,
nothing relies on key files:

- **Laptop**: `gcloud auth application-default login`; client libraries read those Application Default Credentials.
- **Cloud Run Job** (collector), **Cloud Run service** (API) and **VM**: each runs as its own service account and gets
  short-lived tokens from the metadata server. The collector's account only has `roles/storage.objectUser` on
  `gs://trade-risk-data`; the Cloud Run API's account has no roles; the VM's may read `gs://trade-risk-data`, call
  Vertex AI and write the serving bucket.
- **Kubernetes**: the API's pods act as the Kubernetes service account `api-service` through Workload Identity
  Federation for GKE (read on the serving bucket, Vertex AI use); the web app's pods have no GCP identity. GitHub
  Actions deploys as `trade-risk-deployer` through Workload Identity Federation, accepted only for this repository's
  `main`.
- **The layer-2 student**: its Vertex AI jobs and pipeline steps run as `trade-risk-train`, which has Vertex AI use
  (jobs, pipelines, the Model Registry), read/write on `gs://trade-risk-ml`, read on `gs://trade-risk-data`, read on
  the `trade-risk-ml` image repository, and read on the `wandb-api-key` secret (the only copy of the W&B key in GCP).
  The student API runs as `trade-risk-student-api`, which may read the registered models
  (`gs://trade-risk-ml/models/student/`, through an IAM condition) and nothing else.

Never commit `.env` or service account keys (both are gitignored).

## Known issues and limitations

- **The live news depends on the VM.** If `processor-live` on the VM stops, the app keeps serving the last stories it
  copied and `/v2/live` shows how old they are. Reading the news costs about $7 a day in model calls, capped at
  `LIVE_DAY_BUDGET_USD` ($12) and `LIVE_TOTAL_BUDGET_USD` ($150); past a cap it stops until someone raises it.
- **Plain HTTP on the cluster.** No domain and no certificate; the VM's copy of the app has HTTPS through sslip.io.
- **Per-pod state.** Each API replica has its own model budget ($1.50 a day: $3 at 2 replicas, $6 at the
  autoscaler's 4, and a pod added during the day starts at $0), its own in-memory `/profiles` (the older v1 routes;
  the web app uses only `/v2`) and its own story feedback file, which a restart or a scale-down loses. Nothing is
  stored in a database.
- **Slow autoscaling.** Each app's autoscaler keeps 2 to 4 pods by CPU, but the API's adds pods only after 10 minutes
  above its target and removes them after 15 below. So it answers load that lasts, not a burst, and a new pod is
  slow for its first requests. CPU is its only measure, and requests waiting on Vertex AI use almost none. Not yet
  observed scaling on the cluster ([kubernetes.md](milestone5/kubernetes.md#autoscaling)).
- **Model fallbacks.** Past the day's budget, or when Vertex AI answers 429 (rate limit), profiles are read by rules
  and the news is the matched shortlist; the answer says which (`method`).
- **Event grouping quality.** The served grouping uses pretrained BGE embeddings, the cheapest and the least accurate
  method in the offline comparison; it has not been scored on labels from the live feed
  ([event-clustering-model](../src/event-clustering-model/README.md)). Until a grouping is published to the serving
  bucket, the news cards fall back to storylines.
- **Scope of the data.** The official record covers US measures from 2025 on; the duty cases end in 2024 (2025 on is
  sealed for evaluation). A live week is read from its Monday (UTC).
- **Untested code.** What the tests do not cover, per service: [milestone5/testing.md](milestone5/testing.md).
- **Branch.** Deploys follow `main`, the repository's default branch (formerly `milestone5`).

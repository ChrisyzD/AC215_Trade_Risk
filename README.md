# Trade Risk

Trade Risk Weekly reads GDELT news every 15 minutes and tells a small importer or exporter which of it matters to
their business. The user describes
the business in one sentence; the app returns the few developing stories that touch it, each with what happened, why
it matters to them, its official stage and documents when it is linked to a US measure, how likely the next step is,
and what an experienced trader would check.

It has four parts:

- **A news pipeline.** It collects GDELT GKG 2.0 every 15 minutes and filters it in three layers: keyword rules
  (layer 1, keeps 10 to 15%), a scoring model (layer 2, keeps about 12% of those: our own model distilled from Jev,
  or Jev itself), and Gemini reading the full
  article (layer 3: who acts on whom, on which goods, at what stage). It runs one UTC day at a time, or after each
  batch (`make live`). After layer 3, `event-extractor` turns the policy and disruption articles into event mentions
  and `event-clustering` groups them into events (compose profile `events`; the app does not read them yet).
- **An official record.** Every US trade measure from 2025 on, built by rules from six public sources (Federal
  Register, public inspection, White House, CBP CSMS, USITC HTS and investigations) and rebuilt every hour
  (`official-live`). The news is linked to it, the cards take their stage from it, and the forecasts issued each day
  (`forecast-live`) are settled against it.
- **An app.** A FastAPI service and a React web app: describe your business, the brief, the news matched to you,
  alerts, the measure explorer (the official record, and the US duty cases to 2024) and the track record.
- **An ML workflow.** Training, evaluation and registration of the models the pipeline uses, on Vertex AI.

Milestone 4 documents: [application design](docs/milestone4/design.md) (architecture, data flow, sequence diagram, API
contract, code organization), [testing](docs/milestone4/testing.md) (strategy, how to run, CI), and the
[plan and progress](docs/milestone4/README.md) of the live path. The official record, the links to it and the
forecasts: [docs/official-verification/PLAN.md](docs/official-verification/PLAN.md). The product covers policy measures and supply
disruptions ([docs/policy-and-disruption.md](docs/policy-and-disruption.md)); the news line is the main one
([docs/ambition/PLAN.md](docs/ambition/PLAN.md), top section).

## Run the app

Prerequisites: Docker with Compose v2.24+ and `make`. Nothing else: no credentials, no data download, no `.env`.

```bash
make app            # builds and starts the API and the web app
```

| | Address |
|---|---|
| Web app | http://localhost:3000 |
| API | http://localhost:8000 (interactive docs at http://localhost:8000/docs) |

Open the web app, describe a business (or press "Try the worked example"), and confirm the profile to get a brief.
The app serves committed data, so it works offline. With Google Cloud credentials on the machine
(`gcloud auth application-default login`) profiles are read by Gemini and the news is judged by the fine-tuned
relevance model; without them a rule-based parser and the matched shortlist are used.

The official record is not committed (`data/` is gitignored): until `data/official/` is built, Explore's official
record is empty and the cards show no official stage. `docker compose --profile live up --build official-live` builds
it from the public sources, with no credentials (about 30 minutes the first time, then again every hour); the API picks
it up without a restart. The Track Record page's news forecasts are read from `data/forecasts/`, which `forecast-live`
(`make live`) writes once a day.

```bash
make live           # the app, the live path (each new batch in data/clean/gkg reaches the page), the official record and the forecasts
make test           # unit and integration tests of every service
make down           # stop the containers
```

`make live` calls our scoring model and Gemini for new articles ($0.02 to $0.17 a batch at list price; it stops at
`LIVE_DAY_BUDGET_USD`, default $12 a day, and at `LIVE_TOTAL_BUDGET_USD`, default $150 in all) and needs Google Cloud
credentials. With `LIVE_SOURCE=gs://trade-risk-data/clean/gkg` it copies the week's batches from the cloud collector
itself; a week is read from its Monday (UTC), so start it on a Monday or collect the earlier days first. Tests, lint and the browser tests: [docs/milestone4/testing.md](docs/milestone4/testing.md).

## Pipeline

```
data-collector ──> data-processor ──────────────> data-processor-layer2 ───────────> data-processor-layer3
GDELT → raw zip     layer 1: dedupe the week so far,  layer 2: Jev scores every layer-1    layer 3: fetch the page, Gemini
+ clean Parquet     keep each day's articles for Jev   article, keeps score >= 0.605        reads it: label and tags
```

| Container | Image | Reads | Writes |
|---|---|---|---|
| `data-collector` | `trade-risk/data-collector:local` | GDELT, every batch in the window | `data/raw/gkg/{ts}.gkg.csv.zip`, `data/clean/gkg/{ts}.parquet` |
| `data-processor` | `trade-risk/data-processor:local` | clean Parquet from the Monday of each day's week to the day | `data/processed/layer1/<YYYYMMDD>/runs/<run_id>/{articles.parquet,manifest.json}`, selected by `CURRENT.json` |
| `data-processor-layer2` | `trade-risk/data-processor:local` | layer 1's selected run of each day; Jev (`TYPESAFE_API_KEY`) | `data/processed/layer2/<YYYYMMDD>/runs/<run_id>/{scores.parquet,manifest.json}`, selected by `CURRENT.json`; `data/processed/layer2/weekly/<monday>.json` |
| `data-processor-layer3` | `trade-risk/data-processor:local` | layer 2's kept articles of each day; the articles' pages; Gemini on Vertex AI | `data/processed/layer3/<YYYYMMDD>/runs/<run_id>/{judgments.parquet,texts.parquet,manifest.json}`, selected by `CURRENT.json` |
| `processor-live` (profile `live`) | `trade-risk/data-processor:local` | the day in progress, up to its newest batch, through the three layers | the same runs, marked partial until the day's last batch; `data/live/` for the API |
| `official-live` (profile `live`) | `trade-risk/measure-registry:local` | the six public US sources, every hour | `data/official/` (`measures.json`, `documents.parquet`, `manifest.json`), which the API reads |
| `forecast-live` (profile `live`) | `trade-risk/api-service:local` | `data/live/` and `data/official/`, every hour | `data/forecasts/issued/<YYYYMMDD>.jsonl` once a UTC day; `data/forecasts/settled.jsonl` |

Each step is a one-shot container that starts only after the previous one exits 0 (`depends_on: service_completed_successfully`), so a failed step stops the pipeline instead of feeding bad data forward. Details per service: [data-collector](src/data-collector/README.md), [data-processor](src/data-processor/README.md).

## Run the pipeline

Prerequisites: Docker with Compose v2.24+ (Docker Desktop: give it at least 2 GB of memory; 4 GB is comfortable), `make`, and [uv](https://docs.astral.sh/uv/) for `make test` and `make api`.

```bash
make run                                   # build images, run the pipeline once, log saved to logs/
make status                                # containers, exit codes, processed days on disk
make test                                  # unit tests of every service
make down                                  # stop containers (data/ and volumes kept); make clean also deletes volumes
```

The app, locally (uv for the API, Node 22 for the web app):

```bash
make api                                   # API on http://localhost:8000, docs at /docs
make web                                   # web app on http://localhost:3000 (second terminal)
make app                                   # or both in Docker: docker compose --profile app up --build
```

The API serves a committed demo seed built from the 2026-10-18 baseline run, so it needs no data download. With `GOOGLE_CLOUD_PROJECT` in `.env` and gcloud ADC on the machine, Gemini parses profiles and searches through Vertex AI; `GEMINI_API_KEY` in `.env` is the fallback; with neither, a keyword parser runs.

`docker compose up --build` runs the same pipeline. The processor takes whole days only, so the first run downloads one day of GKG batches (96 batches, about 530 MB); it took under 2 minutes here, image builds included. It needs internet access but **no GCP credentials**. Reruns skip the batches already collected.

Settings come from environment variables; `cp .env.example .env` to change them. The pipeline ones:

| Variable | Default | Meaning |
|---|---|---|
| `PIPELINE_START`, `PIPELINE_END` | `20260921000000`, `20260921234500` | Window of GKG batches (UTC). The processor needs whole days, and the batches since the Monday of each day's week |
| `PIPELINE_DATA_DIR` | `./data` | Host folder for raw, clean and processed data (gitignored) |

Sample outputs from the milestone-2 pipeline (with the archived Chroma indexer) are in [docs/milestone2/](docs/milestone2/). Milestone-3 evidence (the deployed API answering `curl`) is in [docs/milestone3/](docs/milestone3/).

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

**Local development of the pipeline services.** The collector and the processor each come with a development container; Docker is all you need:

```bash
cd src/data-collector        # or src/data-processor
./docker-shell.sh
```

See [data-collector](src/data-collector/README.md#local-development) and [data-processor](src/data-processor/README.md#local-development) for the commands to run inside.

**Dependencies.** Each Python service has its own `pyproject.toml` and committed `uv.lock`, and its Dockerfile installs exactly those versions (`uv sync --frozen`) into `python:3.12-slim`.

**Cloud VM.** A Compute Engine VM (`trade-risk-vm`, Debian 12, `e2-standard-2`) serves the app at https://8-234-132-92.sslip.io/ with the live path, the hourly official record and the daily forecasts (`vm.sh live`), and can run the same `make run`; see [src/deployment/README.md](src/deployment/README.md). The collector also runs on its own every 15 minutes as a Cloud Run Job (see its README).

**Cloud Run service (API), deployed on every merge.** The API runs as `trade-risk-api` in `us-east4`, public. Each push to `milestone4` whose CI passes is built, deployed and smoke-tested by `.github/workflows/deploy.yml`, which logs in through Workload Identity Federation (no key in GitHub) and runs the same `src/api-service/deploy/gcp.sh` a person would. It serves the committed seed; the official record is not on it yet. See [testing.md](docs/milestone4/testing.md#continuous-deployment) and [src/api-service/README.md](src/api-service/README.md#cloud-run).

**The Jev student (milestone 3's ML workflow).** A small model trained to imitate layer 2 (Jev, `v2_mean`) from Jev's cached answers. Since 2026-11-28 the student scores layer 2 by default (`LAYER2_SCORER=student`, `src/data-processor/src/trade_risk_processor/student.py`); Jev is one setting away (`LAYER2_SCORER=jev`). Its parts:

- [model-training](src/model-training/README.md): trains on Vertex AI, MiniLM on a Spot T4 in our own image, with every run tracked in W&B.
- [ml-workflow](src/ml-workflow/README.md): Vertex AI pipelines that build the snapshot (in data-processor's image), train one model, evaluate it, and register it in the Vertex AI Model Registry as the `champion` only past a gate. Each step also runs as a pipeline of its own. Data collection is not in them: the collector's Cloud Run Job runs every 15 minutes on its own.
- [model-deploy](src/model-deploy/README.md): the champion behind a Cloud Run API, with structured logs.

Data, metrics and decision rules are in [experiments/student](src/data-processor/experiments/student/README.md).

## Data versioning

**Implemented**

- **Raw / Clean:** each GKG batch is named by its timestamp: `raw/gkg/{ts}.gkg.csv.zip` and `clean/gkg/{ts}.parquet`, on local disk or in `gs://trade-risk-data`. GDELT never changes a published batch, and the collector skips batches already collected. Each run's attempt records and summary go to `runs.jsonl` on local disk, or to one object per run under `gs://trade-risk-data/ops/collector/runs/` (operational records, not data lineage).
- **Compose pipeline:** the processor writes one immutable run per processing of a UTC day, `data/processed/layer{1,2,3}/<YYYYMMDD>/runs/<run_id>/`, and selects it in `<YYYYMMDD>/CURRENT.json` only after checking it; earlier runs are kept. Each run's `manifest.json` records every input batch since the week's Monday (SHA-256 and row count), the layer-1 method and the fingerprints it was accepted with, the output's hash and `code_version` (git commit). A day is refused when an earlier day of its week saw different batches, so a backfill reprocesses the week. Dependencies are pinned by `uv.lock`.
- **Official record and forecasts:** `data/official/raw/` keeps every document as pulled (the CBP CSMS feed keeps only its last 100 messages, so it is the only copy of older ones). Each build replaces the tables and writes `manifest.json` last, with its inputs, coverage, counts, each output's SHA-256 and `code_version`. Forecasts are written once a UTC day to `data/forecasts/issued/` and settled into `data/forecasts/settled.jsonl`, append-only.

**Planned (not built yet)**

- **Filter cascade** (metadata filter → Jev → LLM → clustering): each stage writes a small JSON manifest per run with its input and output object references (GCS path and generation), git SHA, filter configuration or model version, and timestamps.
- **Dataset snapshots:** the exact data behind each evaluation and training run is recorded as a fixed list of object references. DVC may track these snapshots in Git; it will not track the 15-minute runs.
- GCS object versioning is not enabled, and Iceberg is not planned.

## Credentials

No credentials are needed for the default pipeline: GDELT is public and data stays on local disk. Where GCP is used, nothing relies on key files:

- **Laptop**: `gcloud auth application-default login`; client libraries read those Application Default Credentials.
- **Cloud Run Job** (collector), **Cloud Run service** (API) and **VM**: each runs as its own service account and gets short-lived tokens from the metadata server. The collector's account only has `roles/storage.objectUser` on `gs://trade-risk-data`; the VM's and the API's accounts have no roles.
- **The Jev student**: its Vertex AI jobs and pipeline steps run as `trade-risk-train`, which has Vertex AI use (jobs, pipelines, the Model Registry), read/write on `gs://trade-risk-ml`, read on `gs://trade-risk-data`, read on the `trade-risk-ml` image repository, and read on the `wandb-api-key` secret (the only copy of the W&B key in GCP). The student API runs as `trade-risk-student-api`, which may read the registered models (`gs://trade-risk-ml/models/student/`, through an IAM condition) and nothing else.

Never commit `.env` or service account keys (both are gitignored).

## Project structure

```
.
├── Makefile                  # make app / live / run / status / test / down / clean
├── docker-compose.yml        # Pipeline, app (profile "app"), live path (profile "live"), event steps (profile "events"), dev and model containers
├── .env.example              # Environment variables template
├── .github/workflows/        # ci.yml: lint, tests, coverage, browser tests; deploy.yml: the API to Cloud Run after CI passes on milestone4
├── docs/milestone4/          # Application design, testing, plan and screenshots
├── docs/official-verification/ # The official record, the links to it and the forecasts: plans and results
├── docs/milestone2/          # Evidence: run log, manifests, retrieval example, memory
├── docs/milestone3/          # Evidence: screenshots of the deployed API
├── docs/app-mockup/          # Wireframes, user flows and API contract for the app
└── src/
    ├── data-collector/       # GDELT GKG ingestion (also a Cloud Run Job)
    ├── data-processor/       # Layers 1 to 3 of the news filter, the live path, and each layer's evaluation
    ├── event-extractor/      # Event mentions (policy and disruption) from layer 3's articles
    ├── event-clustering/     # Event mentions grouped into events (batch inference)
    ├── event-clustering-model/ # The clustering model: datasets, training, evaluation
    ├── deployment/           # GCP: the team VM (pipeline, app, live path)
    ├── rag-baseline/         # RAG + Gemini baseline: alerts with an 8-week probability
    ├── api-service/          # FastAPI app backend: profiles, brief, alerts, explorer, official record, links, forecasts, track record (an earlier build on Cloud Run)
    ├── mcp-service/          # MCP server (not built yet)
    ├── frontend-app/         # React web app (Vite + TypeScript); component tests and browser tests (e2e/)
    ├── relevance-tuner/      # The fine-tuned relevance judge: data, teacher labels, Vertex AI tuning, evaluation
    ├── measure-registry/     # The registry behind the measure pages, and the official record of US measures from 2025 on
    ├── forecaster/           # The forecasts on the measure pages and the track record
    ├── model-training/       # The Jev student: training (local or a Vertex AI job), evaluation, registry, W&B
    ├── model-deploy/         # The Jev student API (Cloud Run, ONNX Runtime on CPU)
    └── ml-workflow/          # The Jev student's Vertex AI pipelines: build snapshot, train, evaluate, register past a gate
```

Each service follows the same layout: `Dockerfile`, `pyproject.toml` + `uv.lock`, `README.md`, source code, `tests/`. `api-service` and `frontend-app` are in compose under the `app` profile, so they do not block `docker compose up`. Start the app with `make app`, which is `docker compose --profile app up --build api-service frontend-app`: name the two services, since a bare `up` also starts the pipeline. The live path, the official record and the forecasts are under the `live` profile (`make live`), the event steps under `events`. `mcp-server` has its own `mcp` profile because it has no Dockerfile yet. The frontend follows the same idea with `package.json` + `package-lock.json` in place of `pyproject.toml` + `uv.lock`.

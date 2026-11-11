# Trade Risk

Detects trade-risk signals in global news. The product has two lines (a working decision, [docs/policy-and-disruption.md](docs/policy-and-disruption.md)):

- **Policy line, the main line:** forecasts trade-policy measures, checked against Global Trade Alert.
- **Disruption line, a lighter add-on:** detects and summarises supply and transport disruptions.

The data pipeline collects GDELT GKG 2.0 batches every 15 min and runs the first two layers of the news filter, one UTC day at a time:

- **Layer 1** keeps the articles worth sending to Jev, about 15% of them.
- **Layer 2** asks Jev about each of those articles. It keeps about 12% of them, and stores every article's score and category (policy, disruption or none).

The LLM layer and the steps after it are not built yet. Every step runs in its own container, and the whole pipeline runs with one command.

The app (milestone 3 skeleton) is a FastAPI service and a React web app: profile setup, the weekly brief, alerts, the event explorer and the report card. Wireframes and the API contract are in [docs/app-mockup/](docs/app-mockup/).

## Pipeline

```
data-collector ──> data-processor ──────────────> data-processor-layer2
GDELT → raw zip     layer 1: dedupe the week so far,  layer 2: Jev scores every layer-1 article,
+ clean Parquet     keep each day's articles for Jev   keeps score >= 0.605
```

| Container | Image | Reads | Writes |
|---|---|---|---|
| `data-collector` | `trade-risk/data-collector:local` | GDELT, every batch in the window | `data/raw/gkg/{ts}.gkg.csv.zip`, `data/clean/gkg/{ts}.parquet` |
| `data-processor` | `trade-risk/data-processor:local` | clean Parquet from the Monday of each day's week to the day | `data/processed/layer1/<YYYYMMDD>/runs/<run_id>/{articles.parquet,manifest.json}`, selected by `CURRENT.json` |
| `data-processor-layer2` | `trade-risk/data-processor:local` | layer 1's selected run of each day; Jev (`TYPESAFE_API_KEY`) | `data/processed/layer2/<YYYYMMDD>/runs/<run_id>/{scores.parquet,manifest.json}`, selected by `CURRENT.json`; `data/processed/layer2/weekly/<monday>.json` |

Each step is a one-shot container that starts only after the previous one exits 0 (`depends_on: service_completed_successfully`), so a failed step stops the pipeline instead of feeding bad data forward. Details per service: [data-collector](src/data-collector/README.md), [data-processor](src/data-processor/README.md).

## Quick start

Prerequisites: Docker with Compose v2.24+ (Docker Desktop: give it at least 2 GB of memory; 4 GB is comfortable), `make`, and [uv](https://docs.astral.sh/uv/) for local development.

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

The API serves a committed demo seed built from the 2026-10-18 baseline run, so it needs no data download. Set `GEMINI_API_KEY` in `.env` to parse profiles and searches with Gemini; without it a keyword parser runs.

`docker compose up --build` runs the same pipeline. The processor takes whole days only, so the first run downloads one day of GKG batches (96 batches, about 530 MB); it took under 2 minutes here, image builds included. It needs internet access but **no GCP credentials**. Reruns skip the batches already collected.

Settings come from environment variables; `cp .env.example .env` to change them. The pipeline ones:

| Variable | Default | Meaning |
|---|---|---|
| `PIPELINE_START`, `PIPELINE_END` | `20260921000000`, `20260921234500` | Window of GKG batches (UTC). The processor needs whole days, and the batches since the Monday of each day's week |
| `PIPELINE_DATA_DIR` | `./data` | Host folder for raw, clean and processed data (gitignored) |

Sample outputs from the milestone-2 pipeline (with the archived Chroma indexer) are in [docs/milestone2/](docs/milestone2/).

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

**Local development, one virtual environment per service.** Each service has its own `pyproject.toml` and committed `uv.lock`:

```bash
cd src/data-processor
uv sync                 # creates .venv with the exact locked versions (Python >= 3.12)
uv run pytest
```

**Containers.** Each Dockerfile installs the same lockfile (`uv sync --frozen --no-dev`) into a `python:3.12-slim` image, so the container runs the same versions as your `.venv`. The uv cache is a BuildKit cache mount, so it stays out of the image.

**Development containers** (pipeline services). The collector's and the processor's Dockerfiles also have a `dev` target with the test dependencies baked in, and compose runs them with the source bind-mounted (profile `dev`), so code edits need no rebuild, a dependency change needs one, and the host needs only Docker: `docker compose run --rm dev-collector pytest -q`, `docker compose run --rm dev-processor pytest -q`. Neither gets credentials; `dev-collector-gcp` and `dev-processor-jev` opt in to GCS and Jev. Set `PIPELINE_DATA_DIR` (e.g. `./data/dev`) to keep development data apart from the pipeline's. See [data-collector](src/data-collector/README.md#development-container) and [data-processor](src/data-processor/README.md#development-container).

**Cloud VM.** A Compute Engine VM (`trade-risk-vm`, Debian 12, `e2-standard-2`) runs the same `make run`; see [src/deployment/README.md](src/deployment/README.md). The collector also runs on its own every 15 minutes as a Cloud Run Job (see its README).

## Data versioning

**Implemented**

- **Raw / Clean:** each GKG batch is named by its timestamp: `raw/gkg/{ts}.gkg.csv.zip` and `clean/gkg/{ts}.parquet`, on local disk or in `gs://trade-risk-data`. GDELT never changes a published batch, and the collector skips batches already collected. Attempt metadata goes to `runs.jsonl` (PostgreSQL support is in a separate PR, not merged yet); the scheduled Cloud Run Job keeps no structured run record, only Cloud Logging.
- **Compose pipeline:** the processor writes one immutable run per processing of a UTC day, `data/processed/layer{1,2}/<YYYYMMDD>/runs/<run_id>/`, and selects it in `<YYYYMMDD>/CURRENT.json` only after checking it; earlier runs are kept. Each run's `manifest.json` records every input batch since the week's Monday (SHA-256 and row count), the layer-1 method and the fingerprints it was accepted with, the output's hash and `code_version` (git commit). A day is refused when an earlier day of its week saw different batches, so a backfill reprocesses the week. Dependencies are pinned by `uv.lock`.

**Planned (not built yet)**

- **Filter cascade** (metadata filter → Jev → LLM → clustering): each stage writes a small JSON manifest per run with its input and output object references (GCS path and generation), git SHA, filter configuration or model version, and timestamps.
- **Dataset snapshots:** the exact data behind each evaluation and training run is recorded as a fixed list of object references. DVC may track these snapshots in Git; it will not track the 15-minute runs.
- GCS object versioning is not enabled, and Iceberg is not planned.

## Credentials

No credentials are needed for the default pipeline: GDELT is public and data stays on local disk. Where GCP is used, nothing relies on key files:

- **Laptop**: `gcloud auth application-default login`; client libraries read those Application Default Credentials.
- **Cloud Run Job** (collector) and **VM**: each runs as its own service account and gets short-lived tokens from the metadata server. The collector's account only has `roles/storage.objectUser` on `gs://trade-risk-data`; the VM's account has no roles.

Never commit `.env` or service account keys (both are gitignored).

## Project structure

```
.
├── Makefile                  # make run / status / test / down / clean
├── docker-compose.yml        # Pipeline + ChromaDB + PostgreSQL (neither used by it yet); app services under profile "app"
├── .env.example              # Environment variables template
├── docs/milestone2/          # Evidence: run log, manifests, retrieval example, memory
├── docs/app-mockup/          # Wireframes, user flows and API contract for the app
└── src/
    ├── data-collector/       # GDELT GKG ingestion (also a Cloud Run Job)
    ├── data-processor/       # Layer 1 of the news filter; the Jev lab and layer-1 evaluation
    ├── deployment/           # GCP: pipeline VM
    ├── rag-baseline/         # RAG + Gemini baseline: alerts with an 8-week probability
    ├── api-service/          # FastAPI app backend: profiles, brief, alerts, explorer, report card
    ├── mcp-service/          # MCP server (not built yet)
    ├── frontend-app/         # React web app (Vite + TypeScript)
    ├── model-training/       # (placeholder)
    ├── model-deploy/         # (placeholder)
    └── ml-workflow/          # (placeholder)
```

Each service follows the same layout: `Dockerfile`, `pyproject.toml` + `uv.lock`, `README.md`, source code, `tests/`. `api-service`, `frontend-app` and `mcp-server` are in compose under the `app` profile, so they do not block `docker compose up`. Start the app with `docker compose --profile app up --build api-service frontend-app` (`mcp-server` has no Dockerfile yet). The frontend follows the same idea with `package.json` + `package-lock.json` in place of `pyproject.toml` + `uv.lock`.

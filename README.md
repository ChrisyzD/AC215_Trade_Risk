# Trade Risk

Detects trade-risk signals in global news. The data pipeline collects GDELT GKG 2.0 batches (every 15 min), keeps trade-related articles, chunks and embeds them, and indexes them in ChromaDB for retrieval (RAG). Every step runs in its own container, and the whole pipeline runs with one command.

The app (milestone 3 skeleton) is a FastAPI service and a React web app: profile setup, the weekly brief, alerts, the event explorer and the report card. Wireframes and the API contract are in [docs/app-mockup/](docs/app-mockup/).

## Pipeline

```
data-collector ──> data-processor ──> vector-indexer ──> rag-query
GDELT → raw zip     filter, dedupe,      embed chunks        question →
+ clean Parquet     docs, chunks         → ChromaDB          top-k chunks
```

| Container | Image | Reads | Writes |
|---|---|---|---|
| `data-collector` | `trade-risk/data-collector:local` | GDELT, every batch in the window | `data/raw/gkg/{ts}.gkg.csv.zip`, `data/clean/gkg/{ts}.parquet` |
| `data-processor` | `trade-risk/data-processor:local` | clean Parquet in the window | `data/processed/<snapshot>/` docs, chunks, `manifest.json` |
| `vector-indexer` | same image, `index` step | `chunks.parquet` | Chroma collection `<snapshot>-all-minilm-l6-v2`, `index.json` |
| `rag-query` | same image, `query` step | that collection | top-k chunks as JSON in the log |
| `chromadb` | `chromadb/chroma:1.5.9` | | volume `chroma_data` |

Each step is a one-shot container that starts only after the previous one exits 0 (`depends_on: service_completed_successfully`), so a failed step stops the pipeline instead of feeding bad data forward. Details per service: [data-collector](src/data-collector/README.md), [data-processor](src/data-processor/README.md).

## Quick start

Prerequisites: Docker with Compose v2.24+ (Docker Desktop: give it at least 2 GB of memory; 4 GB is comfortable), `make`, and [uv](https://docs.astral.sh/uv/) for local development.

```bash
make run                                   # build images, run the pipeline once, log saved to logs/
make query Q="tariffs on Chinese steel"    # ask the indexed snapshot your own question
make status                                # containers, exit codes, snapshots on disk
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

`docker compose up --build` runs the same pipeline (it leaves Chroma running; stop it with Ctrl-C). The first run downloads 8 GKG batches (about 40 MB), so it needs internet access but **no GCP credentials**. It takes about 5 minutes with the image builds; reruns take under a minute because collected batches are skipped.

Settings come from environment variables; `cp .env.example .env` to change them. The pipeline ones:

| Variable | Default | Meaning |
|---|---|---|
| `PIPELINE_START`, `PIPELINE_END` | `20260901000000`, `20260901014500` | Window of GKG batches (UTC, 15-min grid); names the snapshot |
| `PIPELINE_DATA_DIR` | `./data` | Host folder for raw, clean and processed data (gitignored) |
| `SAMPLE_QUERY` | `Which countries face new tariffs or trade sanctions?` | Question `rag-query` asks |

Sample outputs from a real run are in [docs/milestone2/](docs/milestone2/).

## Memory

Measured on the default window (8 batches, 8,676 articles) on an 8 GB Mac. Steps: the container's cgroup `memory.peak` (includes page cache, so an upper bound); databases: `docker stats` while running.

| Container | Peak | Limit in compose |
|---|---|---|
| `vector-indexer` (ONNX embedding) | 635 MiB | 1 GiB |
| `data-collector` | 295 MiB | 512 MiB |
| `rag-query` (loads the model) | 288 MiB | 512 MiB |
| `data-processor` | 230 MiB | 512 MiB |
| `chromadb` | ~50 MiB | 512 MiB |
| `postgres` (idle, not used by the pipeline yet) | ~25 MiB | 256 MiB |

The steps run one after another, so the stack peaks at about **750 MB** (indexer + databases). An 8 GB machine is enough; Docker Desktop's default allocation (half of RAM) is plenty. Embeddings use `fastembed` (ONNX) instead of PyTorch, which keeps the indexer under 1 GB. Memory grows with the window: the processor holds the whole window in memory, so for multi-day backfills raise its limit or process day by day.

## Environments

**Local development, one virtual environment per service.** Each service has its own `pyproject.toml` and committed `uv.lock`:

```bash
cd src/data-processor
uv sync                 # creates .venv with the exact locked versions (Python >= 3.12)
uv run pytest
```

**Containers.** Each Dockerfile installs the same lockfile (`uv sync --frozen --no-dev`) into a `python:3.12-slim` image, so the container runs the same versions as your `.venv`. The uv cache is a BuildKit cache mount, so it stays out of the image.

**Cloud VM.** A Compute Engine VM (`trade-risk-vm`, Debian 12, `e2-standard-2`) runs the same `make run`; see [src/deployment/README.md](src/deployment/README.md). The collector also runs on its own every 15 minutes as a Cloud Run Job (see its README).

## Data versioning

**Implemented**

- **Raw / Clean:** each GKG batch is named by its timestamp: `raw/gkg/{ts}.gkg.csv.zip` and `clean/gkg/{ts}.parquet`, on local disk or in `gs://trade-risk-data`. GDELT never changes a published batch, and the collector skips batches already collected. Attempt metadata goes to `runs.jsonl` (PostgreSQL support is in a separate PR, not merged yet); the scheduled Cloud Run Job keeps no structured run record, only Cloud Logging.
- **Compose pipeline:** a snapshot is the window `gkg-<PIPELINE_START>-<PIPELINE_END>`. `data/processed/<snapshot>/manifest.json` records each input's SHA-256 and row count, filter and chunk settings, output hashes and `code_version` (git commit); `index.json` ties the Chroma collection to that manifest. Dependencies are pinned by `uv.lock`.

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
├── Makefile                  # make run / query / status / test / down / clean
├── docker-compose.yml        # Pipeline + ChromaDB + PostgreSQL; app services under profile "app"
├── .env.example              # Environment variables template
├── docs/milestone2/          # Evidence: run log, manifests, retrieval example, memory
├── docs/app-mockup/          # Wireframes, user flows and API contract for the app
└── src/
    ├── data-collector/       # GDELT GKG ingestion (also a Cloud Run Job)
    ├── data-processor/       # Filter, chunk, embed, index, query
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

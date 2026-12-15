# Event clustering

## Component overview

Production batch inference over daily Event Extractor mentions. The sibling [event-clustering-model](../event-clustering-model/README.md)
owns offline datasets, training and evaluation and depends on this package's single inference implementation. Production imports no
research package, partition reader, reference labels or training module. Development and execution entry points use Docker;
the tests also run on the host with uv, as CI and `make test` do (see Testing).

Key files (`src/trade_risk_event_clustering/`): `production_cli.py` (the `event-clustering` commands), `production.py`
(input loader and day windows), `encoder.py` (BGE), `grouping.py` (publish/rollback), `membership.py` and `eventstore.py`
(the exports the API reads).

## Input/output contract

Input: `<data>/events/l3_event/<YYYYMMDD>/event_mentions/CURRENT.json`. Pinned manifests identify extraction, dataset and full-text
runs. The loader validates hashes, row counts and source fields, then joins story ids and full cited passages. It applies no research
filtering. Inclusive date ranges and rolling `[D-6,D]` windows share this contract; missing/partial input requires explicit acceptance.
Conflicting duplicate mention ids fail. A valid empty day differs from a missing day.

Output: `<output-root>/<scope>/<method>/runs/<run_id>/` contains `assignments.parquet`, `clusters.parquet`, `inputs.parquet` and
`manifest.json`. Every mention has one assignment. The manifest records model version, resolved configuration, source hashes, input
provenance, coverage, runtime and cost. Each method has its own atomic `CURRENT.json`; failed attempts do not replace it. Backend
consumers can select an already published method snapshot without rerunning inference. Cluster ids are snapshot-local member hashes.
Field-level schema, examples and reader steps: [output schema](docs/output-schema.md).
Local compute cost is unavailable unless measured; inference API cost excludes historical extraction spend.

## Publication for the app

Consumers do not follow a method's `CURRENT.json`. After clustering, the [event pipeline](../event-pipeline/README.md)
runs three more steps on each tick to turn the snapshots into what the API serves:

- `python -m trade_risk_event_clustering.membership` (`membership.py`) joins the selected runs to the served stories and
  writes `event-membership-v1`, the story-to-event export the API reads.
- `python -m trade_risk_event_clustering.eventstore` (`eventstore.py`) gives each cluster a persistent event id across
  revisions and writes `event-store-v1` (events, members, lifecycle).
- `event-clustering publish --grouping-dir DIR --as-of D --scope policy [--scope disruption]` (`grouping.py`) validates
  each scope's selected run, writes an immutable `revisions/<rev>/` folder carrying those exports and only then moves
  `<grouping>/CURRENT.json`; `event-clustering rollback [--revision REV]` moves the pointer back. Cluster ids stay
  snapshot-local; persistent ids come from the event store.

## Docker quick start

From the repository root, with the pinned BGE cache at `CLUSTERING_MODEL_CACHE` (default
`src/event-clustering-model/models/hf_cache`, mounted read-only):

```bash
docker compose --profile events build event-clustering
docker compose --profile events run --rm --no-deps event-clustering methods
export CLUSTERING_INPUT_DIR=/absolute/path/to/daily-data
export CLUSTERING_RESULTS_DIR=/absolute/path/to/results
export CLUSTERING_WORK_DIR=/absolute/path/to/work
mkdir -p "$CLUSTERING_RESULTS_DIR" "$CLUSTERING_WORK_DIR"
docker compose --profile events run --rm --no-deps event-clustering job \
  --method bge-pretrained --day 20261012 --vector-cache /work/vectors
```

Use `--start YYYYMMDD --end YYYYMMDD` or `--as-of YYYYMMDD [--window-days 7]` instead of `--day`.
`--dry-run` verifies input/configuration without loading weights or publishing. `--allow-missing` and `--accept-partial` are explicit
policies, recorded in the manifest. An entirely missing window never publishes. `--out` selects an output root, not a shared method
folder. CPU runtime dependencies are independently locked under `runtime/`. Inputs/model cache are read-only; output/work mounts
are separate. Compose has no network, credentials, shared annotation volume or startup dependency sync.

| Variable (host) | Mounted at | Compose default |
|---|---|---|
| `CLUSTERING_INPUT_DIR` | `/data` (read-only) | `./data` |
| `CLUSTERING_RESULTS_DIR` | `/outputs` (`CLUSTERING_OUTPUT_DIR`, the method snapshots) | `./data/clustering-results` |
| `CLUSTERING_WORK_DIR` | `/work` (vector cache, scratch) | `./data/clustering-work` |
| `GROUPING_DIR` | `/grouping` (`publish`/`rollback` target) | `./data/grouping` |
| `CLUSTERING_MODEL_CACHE` | `/models` (read-only BGE cache) | `./src/event-clustering-model/models/hf_cache` |

On the pipeline VM, `events-tick` sets `CLUSTERING_MODEL_CACHE` to `$PIPELINE_DATA_DIR/models/hf_cache` (a copy under `data/`).

## Method configuration

| `--method` | Inference | Bundled profile |
|---|---|---|
| `bge-pretrained` | Pinned BGE weights + existing embedding algorithm | [config](configs/production/bge-pretrained.json) |
| `bge-finetuned` | Exported encoder checkpoint; **unavailable** until one exists | [config](configs/production/bge-finetuned.json) |
| `full-llm` | Existing batch Full LLM | [config](configs/production/full-llm.json) |
| `hybrid-pretrained` | Existing cluster-level Hybrid V2 + pinned BGE | [config](configs/production/hybrid-pretrained.json) |
| `hybrid-finetuned` | Hybrid V2 + exported checkpoint; **unavailable** until one exists | [config](configs/production/hybrid-finetuned.json) |

Omit `--config` for the bundled profile, or pass a JSON `event-clustering-method-v1` contract with `method`, `model_version`, `encoder`,
`clustering` and `llm`. Encoder configuration specifies pinned name/revision or checkpoint path, plus text variant. Checkpoint metadata
and weight fingerprints must match; `--model-version` must identify the exported artifact. Relative checkpoint paths resolve beside the
configuration file. LLM configuration specifies provider, model/version, existing prompt version, reasoning, token cap, seed and location.
The manifest also records provider-reported response model versions, including cached responses.
Custom LLM model ids require explicit `price.input`/`price.output` USD per million tokens for budget accounting.
LLM methods require an explicit `--cache`; an offline miss fails. Live inference additionally requires explicit `--live --budget`,
credentials and network configuration. No fine-tuned result or checkpoint is substituted when unavailable.

## Testing

```bash
(cd src/event-clustering && uv run --frozen pytest -q)   # on the host, as CI and `make test` run it
docker compose --profile dev build dev-clustering      # or in the dev container
src/event-clustering/docker-shell.sh python -m pytest -q -p no:cacheprovider
```

Tests cover loader contracts, window/duplicate policies, shared inference, method/version configuration, snapshot isolation and atomic
publication. The [Docker integration procedure](experiments/production_smoke/README.md) replays all 462 eligible Policy articles from
20261012 using existing cache only, then checks 731 mention assignments, snapshot integrity and frozen-source compatibility. Rolling
seven-day windows on real data run through the event pipeline; its local validation is in
[src/event-pipeline](../event-pipeline/README.md). Validation quality results are in the
[MS4 validation report](../event-clustering-model/experiments/validation_baselines/policy_validation_v1/REPORT.md).

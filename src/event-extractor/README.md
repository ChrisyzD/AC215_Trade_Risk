# Event extractor

Event extraction as its own component. It sits between the data processor, which ends at layer 3, and event
clustering, which starts from event mentions. It reads layer 3's output files and routes each article by tier to a
policy or a disruption extractor. It then writes one table of event mentions of both types. In production it runs on
the pipeline VM: [src/event-pipeline](../event-pipeline/README.md) (`events-tick`) starts `event-extractor day` through
compose, then event clustering.

```
data-processor: layer 3 run + fetch log          (read as files: upstream.py; no processor code is imported)
  └─ inputs.py      event-input-v1: A/B policy, D/E disruption                        ->  events/event_input/<day>
     └─ l3input.py  dataset run + full-text run (cleaned text in chunks)              ->  events/l3_event/<day>/{dataset,fulltext}
        └─ extractrun.py --scope policy      extraction.py  extract-v2 (FROZEN)       ->  .../llm_extraction
           extractrun.py --scope disruption  disruption.py  extract-disruption-v1     ->  .../llm_extraction_disruption
           └─ unified.py  event_mentions (schema.EVENT_MENTIONS)                      ->  .../event_mentions  ->  clustering
```

`pipeline.day` (`event-extractor day DAY`) runs the whole chain for one day. Every step writes an immutable run
(`runs/<run_id>/` plus `CURRENT.json`), and its manifest holds the output SHA-256 values and an input fingerprint. A step
whose inputs and settings have not changed keeps its selected run.

## Layer 3 input contract

The extractor reads files under `$PROCESSOR_DATA_DIR`:

- the selected layer-3 run, `processed/layer3/<day>/`. It holds `judgments.parquet` and `texts.parquet`, plus a manifest
  naming the layer-1 and layer-2 runs and `prompt.text_cap`;
- the fetch log, `processed/layer3/text/<week>/*.jsonl`.

The event input records the layer-3 run id and manifest SHA-256. The dataset, text and extraction runs record their
parent run ids. Article ids are layer 3's; text is identified by `text_sha256`, chunks by `chunk_id` and character span.

| Input version | Tiers | Notes |
|---|---|---|
| `event-input-v1` (the default; used by `day`) | A relevant policy, B borderline policy, D relevant disruption, E borderline disruption | A/B rows equal policy-input-v1's |
| `policy-input-v1` | A, B, and a 15-article C sample of disruption | The input of the frozen policy mentions |

## Policy and disruption

**Shared by both extractors:**
- the input, dataset and full-text runs;
- the runner, `extractrun.run`, with its selection, cache, budget, ledger, validation and run manifest;
- the chunked prompt layout;
- the mention schema and the unified table.

**Different:**

| | Policy | Disruption |
|---|---|---|
| Tiers | `A_core`, `B_adjacent` | `D_core`, `E_adjacent` |
| Prompt / schema | `extraction.py`, extract-v2 (**frozen**: prompt SHA `c96251d8…`, schema `0b524535…`) | `disruption.py`, extract-disruption-v1 |
| Extra fields | none | `disruption_type`, `disruption_status`, `place`, `countries`, `chokepoint` (layer 3's vocabularies) |
| Mention id | `<article_id>:m<NN>` | `<article_id>:d<NN>` |
| Fallback model | refused (policy is frozen) | `--model deepseek` |

## Running a day

Use the Docker commands below. `day` accepts a date with a selected layer-3 run. Its single steps remain available as
`input`, `l3input build|dry-run`, `extract`, `unify`, `compat-check` and `pins check` inside the container. Cache-only is the default;
paid requests require explicit live/budget settings.

## Docker

The image follows data-collector and data-processor: one `Dockerfile` with a `prod` target (runtime dependencies from
the frozen `uv.lock`, code baked in, entrypoint `event-extractor`) and a `dev` target (plus pytest, venv in
`/opt/venv`, source bind-mounted). The container path needs Docker only, not Python or uv; the tests also run on the host
with uv, as CI and `make test` do (see Tests). Compose services, from the repo root:
`event-extractor` (profile `events`, prod) and `dev-extractor` (profile `dev`).

```
docker compose --profile events build event-extractor                 # trade-risk/event-extractor:local
docker compose --profile dev build dev-extractor                      # trade-risk/event-extractor:dev

export PIPELINE_DATA_DIR=./data/dev                                   # host data dir -> /data (PROCESSOR_DATA_DIR)
docker compose run --rm event-extractor pins check /data/events/extraction_campaigns/disruption-v1/pins.json
docker compose run --rm event-extractor day 20261123                  # cache only
docker compose run --rm event-extractor day 20261123 --live --max-cost 5 \
    --ledger /data/events/extraction_campaigns/<campaign>/spend_ledger.jsonl --ledger-cap 12
docker compose run --rm event-extractor extract --scope policy --select tiers --tiers A_core,B_adjacent --allow-large \
    --dataset-dir /data/events/l3_event/<day>/dataset --text-dir /data/events/l3_event/<day>/fulltext \
    --out-dir /data/events/l3_event/<day>/llm_extraction
docker compose run --rm event-extractor extract --scope disruption --select tiers --tiers D_core,E_adjacent \
    --allow-large --model deepseek --live --allow-cost --max-cost 5 ...      # the same dirs, llm_extraction_disruption
src/event-extractor/docker-shell.sh pytest -q                          # the tests, in dev-extractor
```

- **Data.** `$PIPELINE_DATA_DIR` (default `./data`) is mounted at `/data`. Inputs are read there: layer 3's
  `processed/`, the event runs, the answer cache and the pins. New runs are written there too. The code lives at its
  repo path, `/repo/src/event-extractor`, and `/repo/data/dev` links to `/data`. The frozen runs link each other as
  `../../data/dev/events/...` and disruption-v1's pins name `data/dev/events/...`; both resolve unchanged.
- **Credentials.** Only `--live` needs them. `event-extractor` passes `GOOGLE_CLOUD_PROJECT` from the shell or `.env`,
  and mounts `~/.config/gcloud` read-only for Application Default Credentials (`gcloud auth application-default
  login`). The same credentials serve Gemini and the DeepSeek fallback. Without the project, a run that would send a
  request stops before sending it. `dev-extractor` has no credentials.
- **Not in the image:** data, cache, logs, `.env` and credentials (`.dockerignore`, mounts only).
- **Settings.** Read from the environment (`config.py`, `extractrun.py`):

  | Variable | Default | Image value | Use |
  |---|---|---|---|
  | `PROCESSOR_DATA_DIR` | `data` | `/data` | Data folder: layer 3's runs are read there, `events/` is written there |
  | `TRADE_RISK_REPO_ROOT` | the checkout the code is in | `/repo` | Repository root (repo-root `.env`, older pins) |
  | `CODE_VERSION` | `dev` | the build's `GIT_SHA` (prod) | Stamped into run manifests |
  | `GOOGLE_CLOUD_PROJECT` | none (environment, else repo-root `.env`) | from compose | Vertex AI project; read only with `--live` |

  The model (`gemini-3.8-flash` on Vertex AI, `global`) is fixed in `config.LLM` and is part of each run's fingerprint;
  `--model deepseek` (disruption only) is the one override.
- **Cloud Run.** The prod image is a one-shot CLI like the collector's Cloud Run Job image, configured by environment
  and `/data`. Scheduling runs on the pipeline VM through [src/event-pipeline](../event-pipeline/README.md)
  (`events-tick.timer`, `vm.sh events`), which starts `event-extractor day` through compose. Not implemented: a Cloud
  Run Job, a GCS-backed `/data`, its service account and deploy script.

## Output

`event_mentions.parquet` (`schema.EVENT_MENTIONS`) has one row per mention:

- the ids: `mention_id`, `article_id`;
- `event_type`: `policy` or `disruption`;
- the shared fields: description, salience, primary, confidence, modality, dates, chunk ids, `content_sha256`;
- the disruption fields, null on policy rows;
- the article's `title`, `source_name` and `crawl_time`;
- provenance: `model`, `prompt_version`, `request_key`, `extraction_run`.

Each extraction run also writes `article_results.parquet`, with one row per selected article: status, model,
mention count and cost.

The manifest of the unified run records:
- its source runs;
- `counts.by_type` and `counts.by_type_and_model`;
- `limitations.mixed_model_extraction`, when an event type was extracted by more than one model.

Event clustering's contract (`mention_id`, `article_id`, `description`, ...) is a subset of this table.

## Cache, resume, budget and fallback

- **Cache and resume.** Every answer is cached as it arrives, keyed by a hash of the full request (provider, model,
  settings, prompt, schema). Rerunning a command resumes after an interrupt, an error or a budget stop, and answered
  articles cost nothing. Without `--live` only cached answers are used.
- **Budget.** Each run has a hard cap: `config.LLM_MAX_COST_USD` ($1.00) or `--max-cost`. A run whose high estimate
  exceeds the cap also needs `--allow-cost`.
- **Shared ledger.** `--ledger FILE --ledger-cap USD` makes the runs of one campaign share a cumulative cap. The ledger
  uses a file lock, so parallel workers are safe:
  - every HTTP attempt is reserved against the cap before it is sent, then settled;
  - a failure with a never-billed status (400–404, 413, 422, 429) is charged 0; any other failure is charged its worst
    case.
- **Retry.** Rate-limit and server errors are retried with backoff. A read timeout is not retried.
- **Endpoint.** `--endpoint us` sends new Gemini requests to the Vertex US multi-region endpoint. The request and the
  cache key are unchanged. The endpoint that answered is recorded in:
  - the cache record;
  - the ledger;
  - the manifest's `response_endpoints`.
- **Fallback model (disruption only).** `--model deepseek` sends new requests to DeepSeek v4.1 Flash on Vertex Model
  Garden, through the OpenAI-compatible endpoint (`config.FALLBACK_MODELS`).
  - The prompt, schema, taxonomy and validation are unchanged.
  - The request has its own cache key.
  - Each article is answered by exactly one model: a cached Gemini answer first, then the fallback.
  - Per-article and per-mention `model` columns, plus the manifest's `response_models`, record which model answered.
- **Cache-only runs with fallback answers.** These need `--accept-models deepseek`. Add `--allow-uncached` to finish a
  run with the still-unanswered articles recorded as `api_error`. A run with `--allow-uncached` sends nothing.

## Frozen datasets

All paths are under `data/dev/events/` (local; nothing is uploaded). The `extract-v2` Policy prompt/schema and existing ids
are frozen. Policy ids end in `:mNN`, Disruption ids in `:dNN`.

| Dataset | Run (manifest SHA-256) | Rows | Consumers |
|---|---|---|---|
| Policy mentions, `identity_v2/mentions` | `20261130T205933629918Z-0a6a99` (`02d5b785…`) | 1,803: 617 / 397 / 266 / 523 by day | clustering, reference annotation |
| Disruption-v1 per day, `l3_event/<day>/llm_extraction_disruption` | pinned in `extraction_campaigns/disruption-v1/pins.json` (`e426415f…`) | 495 / 282 / 264 / 330 | reference annotation |
| Disruption mentions, `disruption_mentions` | `20261203T022754607734Z-15eef3` (`3a291385…`) | 1,371: train 495, validation 546, test 330 | clustering |
| Unified, `event_mentions` | `20261203T022755060257Z-e8034c` (`d34d44e9…`) | 3,174 (1,803 policy + 1,371 disruption) | clustering |

- **Days and partitions.** 20261012 is train, 20261026 and 20261109 are validation, and 20261116 is test, following the
  policy partition. Both event types read the same layer-3 run per day (`…c42cd4`, `…16c498`, `…18cbf3`, `…9cdfd0`).
  The research cohort is a filtered view of extraction; production applies no research splits or exclusions.
- **Disruption-v1.** 1,065 eligible D/E articles: 852 with mentions, 209 without, 4 failed (no mentions, recorded in the
  campaign QC). Gemini 3.8 Flash answered 701 articles (794 mentions) and DeepSeek v4.1 Flash 364 (577 mentions), with
  different granularity, so keep the per-article `model` when comparing counts or quality. Campaign ledger spend $9.45;
  `article_models.csv`, `final_qc.json` and `finalize.sh` sit next to the pins and rebuild the runs byte for byte from cache.
- **Pins.** Older pins (disruption-v1's) give each dir relative to the repository root, new ones (`pins.write`) relative to
  the data dir; `event-extractor pins check FILE` accepts both and checks each run's manifest SHA-256.
- **Versioning.** Dataset versions (Cloud Storage and W&B references) are made by the processor's `event_versions`.

[`test_frozen_datasets.py`](tests/test_frozen_datasets.py) reads the pinned releases without rewriting them (it skips
without the data). The daily CLI/container path is implemented; [src/event-pipeline](../event-pipeline/README.md) schedules it, and its mentions reach the API through event-clustering's published grouping.

## Tests

```
(cd src/event-extractor && uv run --frozen pytest -q)   # on the host, as CI and `make test` run it
src/event-extractor/docker-shell.sh pytest -q            # in dev-extractor
```

The tests run offline, with a fake model client and a mocked HTTP transport. With `data/dev` present they include the
frozen-dataset checks; without it, those checks skip. They cover:
- the layer-3 fixture end to end through `day`, both scopes, the cached rerun, the CLI and pins;
- prompt and schema freezes;
- the fallback and ledger;
- parity with the processor's source.

## Limitations

- **Mixed-model extraction (disruption-v1).** On 2026-12-02/03 Gemini capacity ran out on every Vertex endpoint,
  including Priority PayGo. The rest went to DeepSeek with the same prompt and schema. DeepSeek is more granular: 1.93
  mentions per article with mentions, against Gemini's 1.44. It splits sub-incidents and lists more salience-1
  background. Compare per model, not pooled.
- **4 failed articles.**
  - `dcbaba8d24c77d49` and `dacd48cdb24213f0`: `invalid_output`, one per model.
  - `7fb88c3cea87c1a5` and `12ac62113225d880`: `api_error`. Gemini was out of capacity and DeepSeek timed out after
    600 s. The rows name the run's model, Gemini.

  They have no mentions and were not retried.
- **extract-disruption-v1's behaviour.** From the 40-article canary review (run `20261202T163438692275Z-1fe7aa`):
  - threats, and attacks that only cancel passenger flights, are answered `no_events`;
  - background and commentary are sometimes extracted, mostly at salience 1;
  - there is no type for attacks on infrastructure;
  - `event_date` is filled only when the text gives a full date.
- **Cross-type overlap.** An article in both inputs can have a policy (`:mNN`) and a disruption (`:dNN`) mention of the
  same incident. Both are kept; disruption-v1 has none.
- **Production integration.** See the table below.

| Capability | Status |
|---|---|
| Layer 3 → event mentions for one day (`day`), both scopes | Implemented and tested: offline fixture, and the frozen days reproduced from the cache |
| A new date | Implemented and tested offline; not yet run live |
| Fallback model, ledger, resume, pins | Implemented and tested (mocked transport) |
| Dataset versioning and upload (processor `event_versions`) | Implemented in the processor; not part of this package |
| Docker image (prod and dev targets, compose services) | Implemented and tested: the tests, pins, compat-check and a cached layer-3 day in the container |
| Scheduling | Implemented by src/event-pipeline (`events-tick.timer` on the VM), which runs `event-extractor day` through compose |
| Processor CLI, daily Cloud Run pipeline, Cloud Run Job | Not implemented: the processor's pipeline ends at layer 3 |

## Boundaries

- **No processor code is imported.**
  - `upstream.py` restates the processor helpers that read its files.
  - `runs.py` is copied verbatim from the processor.
  - The disruption vocabularies are layer 3's.

  `tests/test_upstream_parity.py` fails if any of these differ from the processor's source. The library versions are
  the processor's (`[tool.uv] constraint-dependencies`), so pydantic writes the same response schema.
- **The processor's older names still resolve.** The processor's reference annotation (event_identity, event_reference,
  event_protocol) imports `trade_risk_processor.event_data.*`, aliases supplied through the processor's optional events
  dependency group. The `policy_input` alias was removed with the processor's Milestone 3 clustering code; run
  `event-extractor input DAY --version policy-input-v1` instead.
- **The earlier gold-dataset path.** `build.py`, `fulltext.py` and `textrun.py` are kept because those experiments
  still import them. The layer-3 path does not use them.

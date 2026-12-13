# Testing (milestone 5)

Milestone 5 requires line coverage of at least 70% for the API and backend code, and a list of what is not tested.
Every Python service is now held to 70% in CI, and every one of them passes it. The strategy, tools and rules are those
of milestone 4 ([../milestone4/testing.md](../milestone4/testing.md)): unit and integration tests in
`src/<service>/tests/`, system tests in a browser in `src/frontend-app/e2e/`. No test calls a paid or external service:
model calls, Google Cloud, W&B and web pages are replaced by fakes at the boundary, and everything inside the service is
the real code.

## Coverage per service

Measured locally on 2026-12-10 with the CI command (below), on branch `test/coverage-70` (based on `milestone5` at
`618429a`). "Before" is the same command on `618429a`, before the tests added for this milestone.

| Service | Tests passed (skipped) | Line coverage | Before |
|---|---|---|---|
| api-service | 406 (17) | **94%** | 94% |
| data-collector | 100 | **96%** | 96% |
| data-processor | 345 | **72%** | 72% |
| rag-baseline | 158 | **76%** | 71% |
| measure-registry | 106 | **82%** | 82% |
| forecaster | 45 | **80%** | 80% |
| model-training | 33 (3) | **78%** | 66% |
| model-deploy | 15 | **88%** | 88% |
| ml-workflow | 8 | **73%** | 73% |
| relevance-tuner | 14 | **72%** | 72% |
| event-extractor | 112 (8) | **91%** | 91% |
| event-clustering | 105 | **89%** | 63% |
| event-clustering-model | 103 (8) | **82%** | 67% |
| event-pipeline | 66 (1) | **96%** | new |

Skipped tests: api-service and model-training skip the tests that need scikit-learn or torch when the optional group
is not installed (as in CI); event-extractor and event-clustering-model skip the tests that read frozen local datasets,
which are not in the repository. event-pipeline (added to CI after this table was measured) was measured on
2026-12-12 with the same command; its skipped test needs the clustering package (`trade_risk_event_clustering`), which its environment does not install. The web app (`frontend-app`) is outside the Python gate; CI reports its line coverage
(84.6% on 2026-12-08).

No file is excluded from coverage: every number above counts all of `src/` in the service.

### Tests added for milestone 5

| Service | File | What it covers |
|---|---|---|
| event-clustering | `tests/test_methods.py` (34 tests) | Every clustering method behind `run_method` on hand-placed vectors with a scripted LLM: BGE online and average linkage, the batch Full LLM (both stages, small reconciliation windows, unanswered mentions), Hybrid V2 cluster and mention routing (a cross-cluster merge confirmed and refused), Hybrid V1 cannot-links, the sequential baselines, prompt rendering, `make_judge`, checkpoint fingerprints |
| model-training | `tests/test_serving_paths.py` (12 tests) | The MiniLM bundle as serving loads it (a hand-built ONNX graph and tokenizer: the check, batching, truncation, a split's prediction) without torch; create-once GCS writes, uploads and bundle downloads on an in-memory bucket; the Model Registry wrapper (versions, the `champion` alias move) and Vertex AI job submission against stand-ins; every CLI command |
| event-clustering-model | `tests/test_pipeline_export.py` (7 tests) | Through the CLI on a small labelled fixture: the training-data gate, validation-only tuning, low-data consent, train/validation overlap, the atomic checkpoint with its metadata, and export to a serving artifact with its refusals. Only the torch training loop is replaced |
| rag-baseline | `tests/test_fulltext.py` (5), `tests/test_embed.py` (+5) | Full-text fetching on an `httpx.MockTransport` (extraction, truncation, the cache, failures cached and not retried); device resolution, the query prefix only on the query side, one model load per process |

## The 70% gate

`.github/workflows/ci.yml`, job `python`, runs for each of the 13 services, from `src/<service>`:

```bash
uv sync --frozen $GROUPS                    # GROUPS is --group events for data-processor, empty otherwise
uvx ruff check --isolated --select E9,F --exclude '**/legacy_rag/**' --per-file-ignores '**/tests/**:F811' .
uv run --frozen $GROUPS --with pytest-cov pytest -q --ignore=tests/test_gcs_integration.py \
  --cov=src --cov-report=term --cov-fail-under=70
```

A service whose line coverage falls under 70% fails its job. Add `--cov-report=term-missing` to see the lines that no
test runs. `tests/test_gcs_integration.py` (data-collector) needs a real bucket and is run by hand.

## What is not tested

Per service, the modules with low or no coverage and why. Modules not listed are at 80% or more.

**api-service (94%)**
- `cli.py` (0%): starts uvicorn or prints the configuration; the app it serves is tested through `TestClient`.

**data-collector (96%)**
- Nothing significant. `tests/test_gcs_integration.py` (a real bucket) is excluded from CI and run by hand.

**data-processor (72%)**
The production path is at 89% to 100% per file: `steps.py`, `steps_layer2.py`, `steps_layer3.py`, `layer1.py`,
`layer2.py`, `layer3.py`, `layer3_guard.py`, `live.py`, `stories.py`, `gemini.py`, `fulltext.py`, `runs.py`, `cli.py`.
The total is pulled down by research and evaluation code that runs once per experiment against real data and paid
models:
- `legacy_rag/` (0%): the milestone 2 RAG pipeline, kept for reference and also excluded from lint.
- `layer3_eval/` (27%), `layer1_eval/` (68%; its `cli.py` 12%), `jev_lab/` (75%; `cli.py` 46%, `gold.py` 52%): the
  layer evaluations and the Jev question lab. Their metrics and data checks are tested; their command lines and
  reports, which call Gemini or Jev on the gold weeks, are not.
- `layer3_prompts/v3.py`, `v4.py` (0%): prompt versions kept for the experiment record; production uses another one.
- `event_identity/` (65%): building the event reference. `exports.py` (22%), `cohort.py` (30%), `mentions.py` (30%),
  `providers.py` (54%), and `cli.py`, `extract.py`, `retest.py`, `smoke.py` (0%) drive annotation runs against paid
  LLMs and the frozen cohort; the reference rules themselves are tested.
- `event_protocol/cli.py`, `event_reference/cli.py` (0%): command lines over tested modules.
- `event_versions.py` (61%): the upload to Cloud Storage and W&B (`push --execute`); the plan is tested.

**rag-baseline (76%)**
- `cli.py` (0%): the `baseline` command line that wires the tested steps together; the pipeline itself is tested end to
  end in `test_pipeline_smoke.py`.
- `corpus.py` (66%): building the candidate corpus from the full GDELT download (lines 136–168); its filters and card
  rendering are tested.

**measure-registry (82%)**
- `adcvd_fetch.py` (0%), `fetch.py` (41%): download notices from the Federal Register API. The registry is built and
  tested from saved responses.
- `adcvd.py` (56%): `build_adcvd` over the downloaded notices and the linking of Commerce notices to ITC cases
  (`link_commerce`, `split_title`, `commerce_stage`); notice parsing, case grouping and stage events are tested.
- `official/measures.py` (77%): less common branches of the measure builder.

**forecaster (80%)**
- `cli.py` (58%): the experiment commands (`cutoff-probe`, `h1`, `train-path-a`, `experiment`) that run on the full
  registry; their modules are tested directly.
- `tracks.py` (61%): loading the weekly panels from the registry's output folders (`registry_dirs`, `panel_301`,
  `panel_adcvd`, `load`), which are not in the repository.
- `app_export.py` (70%): `build`, the export the API reads, assembled from the real registry and experiment outputs.

**model-training (78%)**
- `transformer.py` (18%): the MiniLM training loop needs torch (the `gpu` group), which CI does not install. Its test
  (`test_transformer.py`, a tiny random BERT) runs where torch is installed and is skipped in CI. The ONNX bundle it
  exports is tested without torch (`test_serving_paths.py`).

**model-deploy (88%)**
- `cli.py` (0%): starts uvicorn. `logs.py` (58%): `setup`, which installs the JSON log handler at start-up, and the
  formatting of exceptions.

**ml-workflow (73%)**
- `pipeline.py` (72%): the bodies of the KFP components run inside Vertex AI Pipelines; that every pipeline compiles
  and its steps run in order is tested.
- `images.py` (62%): asks git and Artifact Registry for image tags.
- `cli.py` (77%): submitting a pipeline run to Vertex AI, and `compile_all`.

**relevance-tuner (72%)**
- `llm.py` (42%): the concurrent Gemini calls on Vertex AI; the steps are tested with a fake model.
- `tune.py` (32%): the Vertex AI supervised tuning job.
- `cli.py` (54%): the commands that call those two or read what they produced (`chains`, `label`, `dataset`, `train`,
  `evaluate`, `review`); `events`, `profiles`, `pairs` and `export` are tested on a fake processor output.

**event-extractor (91%)**
- `cli.py` (69%): the `input`, `unify`, `compat-check` and `l3input` command lines over tested modules.
- `unified.py` (71%): `check_frozen`, the compatibility check against the frozen policy reference (local data only).

**event-clustering (89%)**
- `judge.py` (69%): the Vertex AI and Model Garden HTTP clients (`vertex`, `vertex_openapi`); the cache, budget and
  retry logic around them are tested with a fake client.
- `registry.py`, `io.py` (75%): rarer configuration and manifest errors.

**event-clustering-model (82%)**
- `finetune.py` (38%): the torch training loop and losses (`train`, `batch_loss`, `validation_loss`,
  `freeze_lower_layers`) need torch and model weights; triple and batch construction are tested, and the pipeline
  around the loop is tested with the loop replaced.
- `track.py` (50%): W&B runs and artifacts (`WANDB_MODE` is disabled in tests).

**event-pipeline (96%)**
- `runner.py` (91%): the `docker compose run` runner itself; the tick is tested with a fake runner, and the compose
  steps were run by hand on the 2026-11-30 to 12-06 week (cache-only).

Across services, also not covered by automated tests: calls to the real model services (Jev, Gemini, the tuned
endpoint), live web pages, and cloud resources themselves (GKE, Cloud Run jobs, Vertex AI pipelines). The deployment
is checked by the smoke test in `.github/workflows/deploy.yml` after every merge to `milestone5`.

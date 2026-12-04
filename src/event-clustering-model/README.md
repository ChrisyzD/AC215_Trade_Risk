# Event clustering model development

Offline reference/dataset preparation, annotation, fine-tuning, evaluation, model selection, experiments and model artifact export.
This project declares an editable package dependency on [event-clustering](../event-clustering/README.md) and reuses its inference
algorithms; production has no reverse dependency.

## Ownership

`cli.py`, `io.py`, `pipeline.py`, `finetune.py`, `training_data.py`, `select.py`, `evaluate.py`, `track.py` and `artifacts.py` live in
`trade_risk_event_clustering_model`. `app_export.py` retains the historical research overlay export. Research scripts/tests are here;
shared mention/encoder/representation, clustering algorithms and judge/prompts remain in the production package.

Reference construction/annotation still resides in processor `event_identity` and its pinned execution snapshots. Its source, workers,
caches, ledgers, data splits and v2/v3 artifacts are not migrated while annotation is active. Future relocation requires explicit approval.
Recorded experiment payloads live under `experiments/` (read-only root `CLUSTERING_RESEARCH_ARTIFACTS`); the pinned BGE download cache
is `models/hf_cache/` (`CLUSTERING_MODEL_CACHE`, shared read-only with production serving). Both are untracked, except the
configurations and final reports of `policy_validation_v1`.
See [dataset/reference contracts](docs/reference.md), [research source index](experiments/README.md) and the
[MS4 validation report](experiments/validation_baselines/policy_validation_v1/REPORT.md).

## Docker workflow

The model Dockerfile/lock defines an independent training environment, with an explicit sibling package dependency. It does not reuse
production's CPU runtime lock or any host/annotation venv. No startup sync or credentials are configured. Dataset/model inputs and legacy
research artifacts are read-only; new outputs go to `/work`. The training image's hardware/dependencies are separate from CPU serving.

```bash
# Repository root
docker compose --profile model build dev-clustering-model
src/event-clustering-model/docker-shell.sh python -m pytest -q -p no:cacheprovider
src/event-clustering-model/docker-shell.sh event-clustering-model --help
```

`CLUSTERING_MODEL_DATA`, `CLUSTERING_MODEL_WORK`, `CLUSTERING_MODEL_CACHE` and `CLUSTERING_RESEARCH_ARTIFACTS` configure host mounts.
The local image installs `runtime-cpu/uv.lock`: the research package versions with CPU PyTorch wheels. A GPU training host builds
with `CLUSTERING_MODEL_TORCH=cuda`, which installs the CUDA `uv.lock` instead. Docker builds validate the selected lock before
installing. Serving uses production's own CPU lock.

## Research commands and artifacts

The internal CLI retains `embed`, `cluster`, `evaluate`, `gate`, `tune`, `train`, `compare`, `check-hosted` and `export-app`.
Research-only historical method ids/configurations remain accepted. Test labels require explicit unsealing at final scoring; unknown
pairs are not negatives. Do not rewrite frozen inputs to adapt a model or scorer.

The legacy `gate/tune/train` commands require compatible `published_train`/`published_validation` reference layouts. The released
`train-bge-v1` explicit-pair dataset is instead consumed by `experiments/pairwise_finetune/train_pairwise.py`; these contracts are not
silently converted. Processor-backed reference audits still require the protected processor dependency and are deferred until that
boundary can be migrated or bridged with approval.

A completed checkpoint can be exported from inside the model container:

```bash
src/event-clustering-model/docker-shell.sh event-clustering-model export-model \
  --checkpoint /work/checkpoint --out /work/artifacts/my-bge-v1 --model-version my-bge-v1
```

The create-only export contains encoder weights, training provenance, hashes and a `serving.json` profile. Production loads this artifact
without importing training code. No completed fine-tuned checkpoint is currently configured; both fine-tuned serving methods remain
`unavailable`. Functional test fixtures are not trained models or scientific results.

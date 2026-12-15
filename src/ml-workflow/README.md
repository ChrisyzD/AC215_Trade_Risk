# ML Workflow: the Jev student's pipelines

Vertex AI pipelines (KFP v2) that build the Jev student's training data, train it, evaluate it, and register it as the
model serving deploys. The Jev student is a small model that imitates layer 2: see
[src/model-training](../model-training/README.md) and [experiments/student](../data-processor/experiments/student/README.md).

**Status: run by hand.** Nothing schedules it: a pipeline runs only when someone submits it (`--yes`). Its output is
the registered model `jev-student@champion`, which [src/model-deploy](../model-deploy/README.md) serves on Cloud Run
and the data processor's layer 2 calls by default (`LAYER2_SCORER=student`). Key files in
`src/trade_risk_ml_workflow/`: `cli.py` (the `ml-workflow` command: plan, cost, compile, submit), `pipeline.py` (the
steps and the five pipelines), `images.py` (the images, tagged by the commit that last changed their files).

```
build snapshot --> train --> evaluate (20261005) --> gate --[passed]--> register
```

| Step | Image | What it does |
|---|---|---|
| build snapshot | data-processor, target `pipeline` (a container component, stopped after 1 h) | Downloads the frozen inputs from `gs://trade-risk-ml/frozen/layer1/` and checks each against the repo manifest's sha256. Builds the training snapshot (training weeks 20260921 and 20260928, validation week 20261005) and checks the data: Jev's probabilities sum to 1, each training week keeps 10-15% at 0.605, the validation week has labels and a retention sample. If `gs://trade-risk-ml/snapshots/<id>/` already holds that snapshot, every file must have the same sha256 (the build is reproducible); otherwise the snapshot is uploaded there |
| train | model-training `cpu` | One Vertex AI custom job for the `model` parameter, launched and awaited by the step: `minilm` (default) on a Spot T4 in the `<commit>-gpu` image, or `tfidf` on CPU. The job's timeout caps it |
| evaluate | model-training `cpu` | The run's numbers on the validation week only: `metrics_val.json`, the W&B run, the step's Metrics in the console |
| gate | model-training `cpu` | Recall under the 12% budget at least 0.90, and not below the champion's on the same week. The rule was written before any student result |
| register | model-training `cpu` | Only past the gate: copies the run to `gs://trade-risk-ml/models/student/runs/<run_id>/`, uploads it as a new version of `jev-student` in the Vertex AI Model Registry, and moves the alias `champion` to it |

One model per run. TF-IDF and MiniLM were compared before the pipeline existed (W&B, `experiments/student/results/`);
the pipeline trains the one you name. The test week, 20261019, is not in the bucket, so no pipeline can build or score it.

## What is not in the pipeline

The pipeline starts from frozen data and ends at the registry. The rest of the system runs on its own:

- **Data collection.** The collector runs as a Cloud Run Job every 15 minutes ([src/data-collector](../data-collector/README.md)).
  The pipeline never collects: it reads layer 2's frozen evaluation weeks, which do not change.
- **Processing.** Layers 1-3 run over a window with `make run`, on a laptop or the VM, and batch by batch on the VM's
  live path (`make live`, `src/deployment/vm/vm.sh live`) ([root README](../../README.md)).
- **Deployment.** The student API is deployed with `src/model-deploy/deploy/gcp.sh` ([src/model-deploy](../model-deploy/README.md)).
  It serves the version marked `champion`, so a registration reaches the API at the next `deploy`. Deployment stays out
  of the pipeline so that what is served changes only when someone deploys.

## Run

```bash
cd src/ml-workflow
uv sync
uv run pytest -q                                           # all five pipelines compile; steps, images, gate (offline)
uv run ml-workflow --compile                               # the five pipelines' YAML in compiled/, nothing sent
uv run ml-workflow --pipeline --model tfidf                # the plan: images, account, parameters, cost; nothing sent
uv run ml-workflow --pipeline --model tfidf --yes          # run it (after the plan has been agreed)
```

Every step is also a pipeline of its own, to redo one step after a failure:

```bash
uv run ml-workflow --snapshot                                        # build (or reproduce) the snapshot
uv run ml-workflow --train --model minilm [--snapshot-uri gs://...]  # train on a snapshot (default: sdbfc578052)
uv run ml-workflow --evaluate --run gs://trade-risk-ml/runs/<run id> # evaluate a run on 20261005
uv run ml-workflow --register --run gs://trade-risk-ml/runs/<run id> # gate, then register: the gate always runs first
```

Each prints its plan and writes its YAML (`compiled/<pipeline name>.yaml`); `--yes` submits it, `--wait` waits for
the end. A submission refuses uncommitted changes to an image's files, and images missing from Artifact Registry. It
needs `gcloud auth application-default login` as a team member who may act as `trade-risk-train`.

**Images.** Every image is in `us-central1-docker.pkg.dev/<project>/trade-risk-ml/`, tagged with the commit that last
changed its files: `data-processor:<commit>`, `student-train:<commit>-cpu|gpu` and `student-api:<commit>`, the
student API that each registry version names as its serving container. Push them first:

```bash
src/data-processor/deploy/gcp.sh build
src/model-training/deploy/gcp.sh build
src/model-deploy/deploy/gcp.sh build
```

The snapshot's inputs are copied to the bucket once, from a machine that has the frozen data
(`cd src/data-processor && uv sync --group gcp && uv run layer2-eval student-inputs`, then again with `--upload`):
about 4.8 GB, the three weeks' frames, their Jev caches, the pass sets, the validation week's labels and sample.

## Permissions

Pipelines run in us-central1 as the `trade-risk-train` service account, with the pipeline root
`gs://trade-risk-ml/pipeline-root`. Caching is off: a run always does the work again.

| Needs | Has |
|---|---|
| create custom jobs and pipeline runs; upload Model Registry versions and move aliases | `roles/aiplatform.user` |
| launch the training job as itself | `roles/iam.serviceAccountUser` on itself |
| read and write gs://trade-risk-ml (inputs, snapshots, runs, models, pipeline root) | `roles/storage.objectUser` + `legacyBucketReader` on the bucket |
| the W&B key; write logs | `secretAccessor` on `wandb-api-key`; `roles/logging.logWriter` |
| read the trade-risk-ml images | `roles/artifactregistry.reader` on the repository. Vertex AI's service agents pull the images; this covers the serving image Model.upload names |

## Cost

Vertex AI Pipelines charges $0.03 a run. Each step runs on a small machine (e2-standard-4, about $0.16 an hour). The
train step waits for its job, so it lasts as long as the job. `--plan` prints the expected cost and an upper bound, at
on-demand prices:

| Run | Expected | At most |
|---|---|---|
| `--pipeline --model tfidf` | about $0.29 | about $1.05 |
| `--pipeline --model minilm` | about $0.68 (Spot: less) | about $2.27 |
| `--snapshot`, `--evaluate`, `--register` | $0.05-0.08 | under $0.25 |

The bounds come from the snapshot step's 1-hour `timeout` and the training jobs' timeouts (1 h TF-IDF, 2 h MiniLM).
Evaluate, gate and register take minutes and have no hard limit: KFP v2 has no per-step timeout.

## Monitoring

- **Console:** Vertex AI → Pipelines → `jev-student-<tag>`: the graph, each step's state, logs, inputs and outputs.
  The `stats` output of build snapshot, and the Metrics of evaluate and gate, are shown there.
- **Model Registry:** Vertex AI → Model Registry → `jev-student`: the versions, the alias `champion`, each version's
  labels (run id, kind, snapshot, commit) and description (its recall).
- **Logs:** each step and job writes to Cloud Logging:
  - `resource.type="aiplatform.googleapis.com/PipelineJob"`: pipeline events
  - `resource.type="ml_job"`: the steps' and the training jobs' output, including each epoch's validation loss
- **W&B:** each training run, with the same run id: https://forge.coreweave.com/wandb/woohorin-harvard-university/trade-risk-student

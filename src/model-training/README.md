# Model Training: the Jev student

A small model trained to imitate layer 2 of the news filter (Jev, question set `v2_mean`) from the same article fields,
learning only from Jev answers that are already cached: no new Jev calls. It exists for AC215 milestone 3 (experiment
tracking, training on Vertex AI, a pipeline, a deployed model API). **Since 2026-11-28 the
student scores layer 2 by default (`LAYER2_SCORER=student`); Jev is one setting away.** Data, metrics and the decision rules, written before any result, are in
[data-processor/experiments/student](../data-processor/experiments/student/README.md).

**Status: offline.** Training runs only when started by hand: here, as a Vertex AI job (`student submit`), or as a step
of [src/ml-workflow](../ml-workflow/README.md). Nothing here is deployed; the registered champion
(`jev-student@champion`) is served by [src/model-deploy](../model-deploy/README.md).

| Student | What it is | Where it trains |
|---|---|---|
| `tfidf` | TF-IDF (words, 1-2 grams) and two logistic regressions: the baseline | CPU, about a minute |
| `minilm` | `microsoft/MiniLM-L12-H384-uncased` (33M parameters), mean-pooled, one four-way head, fp16 | one GPU: a Spot T4 on Vertex AI, or a local card |

Both learn **soft labels**: Jev's category probabilities (policy, disruption, none) and its P(trade effect). The
score is computed the way layer 2 computes it: mean of 1 - P(none) and P(trade effect). The input is one line,
`title | source | url words | locations | organizations`. That is what Jev was shown, minus the date: the training
weeks are September and October, and the student scores later articles.

## Run

```bash
cd src/model-training
uv sync                                  # CPU: TF-IDF, evaluation, tests
uv sync --group gpu --group vertex       # + torch (CUDA 12.8) for MiniLM, + the Vertex AI SDK for submitting
uv run pytest -q                         # offline: synthetic snapshot, tiny random BERT, no GCP, W&B off

uv run student train --model tfidf --evaluate                 # train here; the run goes to gs://trade-risk-ml/runs/
uv run student train --model minilm --evaluate                # needs a GPU (uv sync --group gpu)
uv run student evaluate --run gs://trade-risk-ml/runs/<id>    # numbers on the validation week again
uv run student submit --model minilm --plan                   # a Vertex AI job: machine, Spot, cost; nothing sent
uv run student submit --model minilm --yes                    # submit it (after the plan has been agreed)
uv run student champion                                       # the Model Registry's champion and its numbers
uv run student register --run gs://trade-risk-ml/runs/<id> --serving-image <student-api image>
                                                              # a new champion, only past the gate
```

Reading GCS needs `gcloud auth application-default login`; W&B needs `wandb login`. `--param key=value` changes a
model parameter, for example `--param epochs=4 lr=3e-5`. The defaults are `PARAMS` in `tfidf.py` and
`transformer.py`.

Settings come from the environment (`config.py`); `student submit` passes the snapshot, bucket and W&B ones to the job.

| Variable | Default | What it sets |
|---|---|---|
| `STUDENT_SNAPSHOT` | `sdbfc578052` | The training snapshot, `gs://<bucket>/snapshots/<id>` |
| `STUDENT_BUCKET` | `trade-risk-ml` | Bucket for snapshots, runs and registered models |
| `STUDENT_REGION` | `us-central1` | Vertex AI region (where the Spot T4 quota is) |
| `STUDENT_CACHE_DIR` | `~/.cache/trade-risk-student` | Local cache: downloaded snapshots and bundles, run work folders, W&B's folder |
| `WANDB_ENTITY` | `woohorin-harvard-university` | W&B entity |
| `WANDB_PROJECT` | `trade-risk-student` | W&B project |
| `STUDENT_REQUIRE_GPU` | unset | `1`: MiniLM training stops if no GPU is visible (set on GPU jobs by `student submit`) |
| `GOOGLE_CLOUD_PROJECT` | `dulcet-record-511903-t2` | GCP project |

## What a run writes

A run is immutable. It lives in `gs://trade-risk-ml/runs/<run_id>/` and is one W&B run with the same id.

| File | Content |
|---|---|
| `run.json` | Kind, parameters, the snapshot and its sha256s, the code's commit, the environment (GPU, torch, Vertex job id), times |
| `bundle/` | What serving needs. For MiniLM: `model.onnx`, the tokenizer, `student.json`, `check.json` (texts and the numbers training's ONNX gave them) and `metadata.json` (run id, text version, the threshold that keeps 12% of the validation week). For TF-IDF: `model.joblib` |
| `predictions.parquet` | Every pass row of the validation week: score, the three category probabilities, P(trade effect) |
| `metrics_val.json` | From `student evaluate`: the student and Jev on the same rows, and their agreement |
| `checkpoints/last.pt` | MiniLM only: the last epoch's state, so a preempted Spot job resumes |

**Metrics.** Recall under the 12% retention budget is computed exactly as layer2_eval does: the test reproduces
v2_mean's published 20261005 numbers to the sixth decimal. Intervals and the paired difference to v2_mean come from
data-processor (`layer2-eval student-eval`), which runs the same code as every question set.

**Reproducible run.** A run records its commit and its snapshot's sha256s. A job on Vertex AI runs the image of its
commit, so `student submit` from the same commit trains the same thing again. The snapshot is checked file by file
before use.

## Training on Vertex AI

Vertex AI's prebuilt training containers are all past their end of availability. The newest, PyTorch 2.4 and
scikit-learn 1.6, ended in July 2026. So the jobs run this service's own image, from
`us-central1-docker.pkg.dev/dulcet-record-511903-t2/trade-risk-ml/student-train`:

| Tag | Target | Used by |
|---|---|---|
| `<commit>-gpu` | torch with CUDA 12.8 (T4 = sm_75 is supported) | the MiniLM job |
| `<commit>-cpu` | no torch; kfp and the Vertex AI SDK | the TF-IDF job and the pipeline's steps except build snapshot |

```bash
deploy/gcp.sh repo      # once: the Artifact Registry repository
deploy/gcp.sh build     # build both targets of the committed tree and push them (needs Docker)
deploy/gcp.sh images    # the pushed tags
```

The build argument `GIT_SHA` is declared after the dependency layers, so a new commit rebuilds and pushes only the
small layers on top: the 4 GB torch layer of the gpu image is reused.

| Job | Machine | Timeout (cost cap) | Upper bound of the cost |
|---|---|---|---|
| `tfidf` | n1-standard-8, on demand | 1 h | about $0.11 expected, $0.44 at most |
| `minilm` | n1-standard-4 + 1 T4, **Spot** | 2 h | about $0.45 expected, $1.50 at most (Spot is billed less) |

Jobs run in us-central1, where the project's only GPU quota is (one Spot T4), as the service account
`trade-risk-train`. That account can use Vertex AI, read and write `gs://trade-risk-ml`, read `gs://trade-risk-data`,
read the `wandb-api-key` secret and write logs. A job reads the W&B key from Secret Manager, never from its spec.
Submission refuses a commit with uncommitted changes, or one whose image is not pushed.

The pipeline that runs all of this automatically is in [src/ml-workflow](../ml-workflow/README.md). The API that
serves the registered student is in [src/model-deploy](../model-deploy/README.md).

## Monitoring

- **W&B:** https://forge.coreweave.com/wandb/woohorin-harvard-university/trade-risk-student. Training loss every 50
  steps, the validation loss per epoch, the validation numbers, the environment, and the bundle as an artifact.
- **Vertex AI console:** Training → Custom jobs.
- **Cloud Logging:** `resource.type="ml_job"` with `resource.labels.job_id="<id>"`. Example:
  `gcloud logging read 'resource.type="ml_job" AND resource.labels.job_id="<id>"' --freshness=1d`.

## The registry

Registered students are versions of the model `jev-student` in the Vertex AI Model Registry (us-central1). The alias
`champion` marks the version serving deploys (src/model-deploy). Each version's files are copied once to
`gs://trade-risk-ml/models/student/runs/<run_id>/`: `bundle/` (the version's artifact URI), `run.json` and
`metrics_val.json`. Its labels name the run, kind, snapshot, commit and validation week; its description gives its recall.

A run is registered only past the gate written before any student result: recall at 12% on the validation week at
least 0.90, and not below the champion's on the same week (`registry.gate`). Registering uploads the new version and
moves `champion` from the old version to it, in two steps. A run registered before is not uploaded again.

Vertex AI requires a serving container for each version. Each names the student API image of src/model-deploy: it
loads the version's files from `AIP_STORAGE_URI` and answers Vertex AI's `/v1/predict`, so a version could be deployed
on a Vertex AI endpoint as it is. We serve the champion on Cloud Run instead, which costs nothing while idle.

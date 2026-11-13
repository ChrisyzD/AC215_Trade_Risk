# Milestone 3: the Jev student (the ML workflow)

The Jev student is a small model (MiniLM, 33M parameters) trained to imitate layer 2 of the news filter: Jev with the
question set `v2_mean`. It learns only from Jev answers that are already cached, and it is how this project meets
milestone 3's ML requirements. For now it is a learning exercise: production layer 2 is Jev, and the student's results
are not used to change it. Data, metrics and the decision rules, written before any result, are in
[experiments/student](../../src/data-processor/experiments/student/README.md).

## Requirements and evidence

| Requirement | What we built | Evidence |
|---|---|---|
| Experiment tracking | Weights & Biases project `trade-risk-student`. Every training run logs its config (commit, snapshot id and sha256s, seed, parameters) and environment (machine, GPU, torch, Vertex AI job id). It also logs the training loss, the validation loss per epoch, its numbers on the validation week, and its model bundle as an artifact. A run has the same id in W&B, in `gs://trade-risk-ml/runs/` and in the Model Registry's labels | [the W&B project](https://forge.coreweave.com/wandb/woohorin-harvard-university/trade-risk-student); screenshots 1-2 |
| Serverless training | Vertex AI custom jobs in our own images, because Vertex AI's prebuilt training containers are past their end of availability. MiniLM trains on one Spot T4 (n1-standard-4), TF-IDF on n1-standard-8. A job runs as `trade-risk-train` and reads the W&B key from Secret Manager. It saves a checkpoint every epoch, so a preempted Spot job resumes, and stops at its timeout, which caps its cost | [the jobs](#training-jobs-on-vertex-ai); screenshot 3 |
| Vertex AI Pipelines | Five KFP v2 pipelines, compiled to YAML. The full one is build snapshot → train → evaluate → gate → register; each step also runs as a pipeline of its own. Build snapshot is data-processor's image as a container component. It rebuilds the training snapshot from the frozen inputs and checks that it matches the copy in the bucket byte for byte | [the runs](#pipeline-runs); [student/pipeline-runs.json](student/pipeline-runs.json); screenshot 4 |
| Model registry | Vertex AI Model Registry, model `jev-student`. Each registered run is a version, and the alias `champion` marks the one to serve. The gate compares a new run with the champion | [student/registry-champion.json](student/registry-champion.json); screenshot 5 |
| Deployment | Cloud Run service `trade-risk-student-api` (us-central1, public). It runs ONNX Runtime on CPU and loads the champion's files at start-up. `src/model-deploy/deploy/gcp.sh` builds and deploys it | [student/api-smoke.txt](student/api-smoke.txt); screenshot 6 |
| Monitoring | Structured JSON logs in Cloud Logging: one line at start-up, one per scoring call, one per error. Also Cloud Run's metrics, the pipeline console and W&B | [Monitoring](#monitoring); screenshots 6-7 |
| A documented, tested API | The [README](../../src/model-deploy/README.md) (endpoints, inputs, outputs, errors, deploy, logs), OpenAPI docs at `/docs`, and 15 tests | screenshots 8-9 |

## The workflow

```
gs://trade-risk-ml/frozen/layer1   the frozen inputs of the training snapshot (4.8 GB, copied once)
  └─ build snapshot                data-processor image; reproduces snapshot sdbfc578052
       └─ train                    a Vertex AI custom job: MiniLM on a Spot T4, or TF-IDF on CPU
            └─ evaluate            20261005 only: metrics_val.json, W&B, the step's Metrics
                 └─ gate           recall at the 12% budget >= 0.90, and >= the champion's
                      └─ register  a new version of jev-student, which becomes the champion

src/model-deploy/deploy/gcp.sh deploy: a Cloud Run revision serving jev-student@champion
```

The pipelines do not collect data or deploy. The collector runs as a Cloud Run Job every 15 minutes, and layers 1-3
run daily with `make run`. Deployment is a person running `deploy/gcp.sh`, so what is served changes only when someone
deploys. The README of [src/ml-workflow](../../src/ml-workflow/README.md) has the commands, permissions and costs.

## Pipeline runs

Two runs of the full pipeline on 2026-11-13. Both ran as the `trade-risk-train` service account, and each step's
record is in [student/pipeline-runs.json](student/pipeline-runs.json).

| Pipeline run | Model | Minutes | Build snapshot | Train | Recall at 12% on 20261005 | Gate | Register |
|---|---|---|---|---|---|---|---|
| `jev-student-20261113085714` | tfidf | 18.5 | reproduced `sdbfc578052` | job of 2.5 min on n1-standard-8 | 0.8704 | not passed: 0.8704 < 0.9 | not run |
| `jev-student-20261113091728` | minilm | 26.2 | reproduced `sdbfc578052` | job of 8.6 min on a Spot T4 | 0.9362 | passed, no champion yet | version 1, the `champion` |

### Training jobs on Vertex AI

| Job | Machine | Minutes | Result |
|---|---|---|---|
| `jev-student-minilm-20261112T171103Z-3caa3a` | n1-standard-4 + T4, Spot | 19.3 | Cancelled: the container did not see the GPU. Fixed with the NVIDIA settings in the image; a GPU job now stops at once when it has no GPU |
| `jev-student-tfidf-20261112T171103Z-baa555` | n1-standard-8 | 2.5 | recall 0.8704 |
| `jev-student-minilm-20261112T175100Z-4919e8` | n1-standard-4 + T4, Spot | 8.6 | recall 0.9362 |
| `jev-student-tfidf-20261113t135708z-d6350d` (pipeline) | n1-standard-8 | 2.5 | recall 0.8704, the same as baa555 |
| `jev-student-minilm-20261113t141720z-4cfd88` (pipeline) | n1-standard-4 + T4, Spot | 8.6 | recall 0.9362, the same as 4919e8 |

## Results

Full tables are in [experiments/student](../../src/data-processor/experiments/student/README.md#results).

- **Validation week, 20261005.** Recall at the 12% budget: MiniLM 0.936 [0.897, 0.973], TF-IDF 0.870 [0.807, 0.922],
  v2_mean 0.969. The final candidate is `minilm-20261113t141720z-4cfd88`, the champion.
- **Test week, 20261019, scored once.** MiniLM 0.953 [0.923, 0.984], v2_mean 0.967. The difference is −0.014, with a
  95% interval of [−0.045, +0.025]. The test week was scored with the ONNX model the API serves.

## The student API

`https://trade-risk-student-api-462709302248.us-central1.run.app`. The service is public since 2026-11-13: anyone
can call it, with no credentials. Its OpenAPI docs are at
[/docs](https://trade-risk-student-api-462709302248.us-central1.run.app/docs). `deploy/gcp.sh private` makes it
private again.

```bash
curl https://trade-risk-student-api-462709302248.us-central1.run.app/health
curl -H 'Content-Type: application/json' \
  -d '{"title": "US raises tariffs on steel imports from China", "source": "reuters.com", "locations": ["United States", "China"]}' \
  https://trade-risk-student-api-462709302248.us-central1.run.app/v1/score
```

The answer gives the score (0.966), the keep decision at the model's threshold (true), the category (`policy`), the
three category probabilities, P(trade effect) and the model's run id. [student/api-smoke.txt](student/api-smoke.txt)
calls every endpoint: `/health`, `/v1/model`, `/v1/score`, `/v1/score/batch`, and `/v1/predict`, which takes
Vertex AI's request format.

## Monitoring

- **API logs** (Logs Explorer): `resource.type="cloud_run_revision" AND resource.labels.service_name="trade-risk-student-api"`.
  Add `jsonPayload.event="score"` for one line per scoring call (articles, kept, mean score, latency, model run id) or
  `jsonPayload.event="start"` for the model each instance loaded. `deploy/gcp.sh logs` prints them.
- **Measured on the first deploy:** the start-up download (134 MB) took 5.0 s, and the self-check differed from
  training's numbers by 1.2e-7. A call with one or two articles took 15-30 ms, and memory peaked at 47% of 1 GiB (p99).
- **Pipelines and jobs:** `resource.type="aiplatform.googleapis.com/PipelineJob"` and `resource.type="ml_job"`. The
  pipeline console shows each step's state, logs, inputs and outputs.
- **Training:** W&B, as above.

## Cost

Spent on 2026-11-12 and 2026-11-13, at on-demand prices. These are upper bounds; the billing report has the exact
figures.

| Item | Amount |
|---|---|
| Training jobs (the five above; the T4 jobs are Spot, billed less) | at most about $0.50 |
| Pipeline steps (9 step jobs on small machines, 32 minutes in all) and the pipelines' fee ($0.03 a run) | about $0.12 |
| Storage: `gs://trade-risk-ml` (about 5 GB) and the images (about 10 GB) | about $0.10 + $1 a month |
| Cloud Run (scales to zero), Model Registry, Cloud Logging | $0 so far (free tier) |

## Reproduce

```bash
cd src/data-processor && uv sync --group gcp && uv run layer2-eval student-inputs --upload   # once: 4.8 GB of inputs
src/data-processor/deploy/gcp.sh build      # the images, tagged by commit (Docker running)
src/model-training/deploy/gcp.sh build
src/model-deploy/deploy/gcp.sh build
cd src/ml-workflow && uv run ml-workflow --pipeline --model minilm         # the plan and its cost; --yes runs it
src/model-deploy/deploy/gcp.sh deploy && src/model-deploy/deploy/gcp.sh smoke
```

## Screenshots

1. W&B: the project's seven runs (MiniLM and TF-IDF), with the three MiniLM runs' training curves overlaid.

   ![W&B runs of trade-risk-student](screenshots/student-wandb-runs.jpeg)

2. W&B: the MiniLM pipeline run `minilm-20261113t141720z-4cfd88`, its training curves and its validation loss per epoch.

   ![W&B charts of the MiniLM run](screenshots/student-wandb-minilm.jpeg)

3. Vertex AI → Training → Custom jobs: the MiniLM job of the pipeline run, on n1-standard-4 with one NVIDIA T4, Spot,
   in the image `student-train:7c4943c-gpu`.

   ![The MiniLM training job on a T4](screenshots/student-vertex-job.jpeg)

4. Vertex AI → Pipelines: `jev-student-20261113091728` (MiniLM). Every step succeeded; register ran inside the
   `gate passed` branch.

   ![The MiniLM pipeline run](screenshots/student-pipeline-minilm.jpeg)

5. Vertex AI → Model Registry: the model `jev-student`, default version 1, with the version's labels (commit, kind, run
   id, snapshot, validation week).

   ![The jev-student model in the Model Registry](screenshots/student-model-registry.jpeg)

6. Cloud Run → `trade-risk-student-api` → Observability: a day of requests, latencies, instances, CPU and memory.

   ![Metrics of the student API on Cloud Run](screenshots/student-cloud-run.jpeg)

7. Logs Explorer: the API's six `score` lines, from the two smoke runs.

   ![Structured score logs of the student API](screenshots/student-logs.jpeg)

8. The API's OpenAPI docs (`/docs`). Taken from the API run locally from source (`uv run student-api`) with the
   champion's files; the code is the same as the deployed image `student-api:b1adabd`.

   ![The student API's OpenAPI docs](screenshots/student-api-docs.png)

9. `POST /v1/score` called from `/docs` on that local run: the champion's answer for a tariff story.

   ![A scoring call from the OpenAPI docs](screenshots/student-api-docs-score.png)

# ML Workflow: the Jev student's pipeline

A Vertex AI pipeline (KFP v2) that trains and registers the Jev student, the small model that imitates layer 2
(see [src/model-training](../model-training/README.md) and
[experiments/student](../data-processor/experiments/student/README.md)). It is the automated version of what
`student train`, `student evaluate` and `student register` do by hand.

```
check snapshot --> train tfidf  --> evaluate tfidf  --\
               --> train minilm --> evaluate minilm --> choose --> [gate passed] --> register
```

| Step | What it does | Where it runs |
|---|---|---|
| check snapshot | Every file of the snapshot against its manifest's sha256. Then the data: every training row has Jev's answer, Jev's probabilities sum to 1, the training weeks keep what layer 2 keeps at 0.605 | pipeline step |
| train tfidf, train minilm | One Vertex AI custom job per student, launched and awaited by the step: MiniLM on a Spot T4 (`<commit>-gpu` image), TF-IDF on CPU (`<commit>-cpu`) | custom job |
| evaluate | The run's numbers on the validation week: `metrics_val.json`, the W&B run, and the step's Metrics in the console | pipeline step |
| choose | The student with the higher recall under the 12% budget, and whether it passes the gate | pipeline step |
| register | Only when the gate passes: copies the run into `gs://trade-risk-ml/models/student/` and moves `CURRENT.json` to it | pipeline step |

**The gate** was written before any student result (data-processor `experiments/student/README.md`). Recall under the
12% retention budget on the validation week must be at least 0.90, and not below the registered student's recall.
Serving builds from `CURRENT.json` (src/model-deploy), so a model that fails the gate never reaches the API.

Every step runs src/model-training's code in its `cpu` image of one commit, and the pipeline passes that commit to
the training jobs, so a pipeline run is reproducible from its commit. Steps and jobs run as the `trade-risk-train`
service account in us-central1, with the pipeline root `gs://trade-risk-ml/pipeline-root`. Caching is off: a run
always trains again.

## Run

```bash
cd src/ml-workflow
uv sync
uv run pytest -q                      # compiles the pipeline and checks its steps, images, gate (offline)
uv run ml-workflow compile            # jev_student_<commit>.yaml, nothing sent
uv run ml-workflow submit --plan      # what would run, as whom, and what it can cost; nothing sent
uv run ml-workflow submit --yes       # run it (after the plan has been agreed)
```

`submit` refuses a commit with uncommitted changes in src/model-training, or whose images are not in Artifact
Registry. Push them first with `src/model-training/deploy/gcp.sh build`. Needs `gcloud auth application-default login`
as a team member who may act as `trade-risk-train`.

## Cost

Vertex AI Pipelines charges $0.03 a run. Each step runs on its default machine (e2-standard-4). The two train steps
wait for their jobs, so they account for most of the steps' time. Then come the two jobs (see src/model-training):
`submit --plan` prints the expected cost and its upper bound, at on-demand prices. The MiniLM job is Spot, so it is
billed less.

## Monitoring

- **Console:** Vertex AI → Pipelines → `jev-student-<tag>`: the graph, each step's state, logs, inputs and outputs. The
  Metrics of `check snapshot`, `evaluate` and `choose` are shown there.
- **Logs:** each step and job writes to Cloud Logging:
  - `resource.type="aiplatform.googleapis.com/PipelineJob"`: pipeline events
  - `resource.type="ml_job"`: the custom jobs' output, including each epoch's validation loss
- **W&B:** each training run, with the same run id: https://forge.coreweave.com/wandb/woohorin-harvard-university/trade-risk-student

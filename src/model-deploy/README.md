# Model Deploy: the Jev student API

An HTTP API that scores a news article the way layer 2 of the filter would. It serves the registered **Jev student**,
a small model trained to imitate Jev (`v2_mean`); see [src/model-training](../model-training/README.md). Since
2026-11-28 the data processor calls this API to score layer 2 (`LAYER2_SCORER=student`, its default).
**Status: production**, as the Cloud Run service `trade-risk-student-api` (us-central1).

The image holds the code only. At start, the API downloads the Model Registry version it is given (Cloud Run:
`STUDENT_MODEL_URI`, the artifact URI of `jev-student@champion` that `deploy/gcp.sh deploy` sets; Vertex AI:
`AIP_STORAGE_URI`). So a Cloud Run revision always serves one known version, a new champion needs a deploy but no
build, and one image serves any version. Inference is ONNX Runtime on CPU with the `tokenizers` library; there is no
torch. After loading, the API scores the texts in the bundle's `check.json` and refuses to start if its numbers are
not the ones training wrote. So the tokenizer, ONNX Runtime and the arithmetic here are checked against the trained
student every time an instance starts.

## Endpoints

Interactive docs are at `/docs`, and the OpenAPI schema at `/openapi.json`.

| Method and path | What it does |
|---|---|
| `GET /health` | Liveness, and which model is loaded |
| `GET /v1/model` | The model: its Model Registry version and URI, run id, kind, threshold, training snapshot, code version, its numbers on the validation week, the start-up check |
| `POST /v1/score` | One article → its score and keep decision |
| `POST /v1/score/batch` | `{"articles": [...]}`, up to 256 articles per call |
| `POST /v1/predict` | The same in Vertex AI's format, `{"instances": [...]}` → `{"predictions": [...]}`: the predict route each registry version names, so a version could be deployed on Vertex AI as it is |

**Input** (an article): the fields layer 2's Jev is shown, without the date.

| Field | Type | |
|---|---|---|
| `title` | string, 1-1000 characters | required |
| `source` | string | the outlet's domain, e.g. `reuters.com` |
| `url` | string | the URL words are taken from it, as for Jev |
| `locations`, `organizations` | lists of strings (at most 50) | names, e.g. `["China"]` |

**Output**:

| Field | Meaning |
|---|---|
| `score` | Mean of 1 − P(none) and P(trade effect), as layer 2 scores |
| `kept` | `score >= threshold`: layer 2 would pass the article on |
| `category` | The most likely of `policy`, `disruption`, `none` |
| `p_policy`, `p_disruption`, `p_none` | The three category probabilities |
| `trade_effect` | P(the story affects trade in goods) |
| `threshold`, `model_run_id` | The model's keep threshold: it keeps 12% of the validation week, like production's 0.605 |

Wrong input returns 422 with the reason, for example a missing title, a list given as a string, or more than 256
articles. An unexpected error returns 500 with a `ref` that is also in the error's log line.

## Run locally

```bash
cd src/model-deploy
uv sync
uv run pytest -q          # the API on a tiny test bundle: download, loading, self-check, endpoints, validation, logs
STUDENT_MODEL_DIR=/path/to/bundle uv run student-api                       # a bundle on disk; http://localhost:8080/docs
STUDENT_MODEL_URI=gs://trade-risk-ml/models/student/runs/<run_id>/bundle uv run student-api   # a registered one
```

A bundle is a registered run's `bundle/` folder. With `STUDENT_MODEL_URI` the API downloads it into
`STUDENT_MODEL_DIR` (default `/tmp/model`) with your application default credentials, together with the run's
`metrics_val.json`.

| Variable | Default | What it sets |
|---|---|---|
| `AIP_STORAGE_URI`, else `STUDENT_MODEL_URI` | none | The bundle to download at start (Vertex AI sets the first; `deploy/gcp.sh deploy` the second). Neither: the bundle already in `STUDENT_MODEL_DIR` |
| `STUDENT_MODEL_DIR` | `/tmp/model` | Where the bundle is, or is downloaded to |
| `STUDENT_MODEL_VERSION` | none | The Model Registry version deployed, shown by `/health` and `/v1/model` |
| `STUDENT_API_HOST` | `0.0.0.0` | Address to listen on |
| `AIP_HTTP_PORT`, else `PORT` | `8080` | Port (Vertex AI, else Cloud Run) |
| `STUDENT_MAX_BATCH` | `256` | Most articles per batch call |
| `STUDENT_THREADS` | `1` | ONNX Runtime intra-op threads |
| `STUDENT_LOG_LEVEL` | `INFO` | Log level |
| `GOOGLE_CLOUD_PROJECT` | `dulcet-record-511903-t2` | Project for the trace links in the logs |

## Call the deployed API

The service runs at `https://trade-risk-student-api-462709302248.us-central1.run.app` and is public since
2026-11-13, so a call needs no credentials. The OpenAPI docs are at
[/docs](https://trade-risk-student-api-462709302248.us-central1.run.app/docs).

```bash
URL=https://trade-risk-student-api-462709302248.us-central1.run.app
curl $URL/health                                   # status and the model version it serves
curl $URL/v1/model                                 # the model: registry version, run id, threshold, validation numbers
curl -H 'Content-Type: application/json' \
  -d '{"title": "US raises tariffs on steel imports from China", "source": "reuters.com", "locations": ["United States", "China"]}' \
  $URL/v1/score                                    # one article
curl -H 'Content-Type: application/json' \
  -d '{"articles": [{"title": "Port strike halts container shipping in Rotterdam"}, {"title": "Local football club wins the cup"}]}' \
  $URL/v1/score/batch                              # up to 256 articles
```

If the service is made private again (`deploy/gcp.sh private`), add
`-H "Authorization: Bearer $(gcloud auth print-identity-token)"` with an account that may call it
(`deploy/gcp.sh grant <email>`).

## Deploy and redeploy (Cloud Run)

```bash
deploy/gcp.sh build     # image student-api:<commit> from the committed tree (code only)
deploy/gcp.sh deploy    # a revision serving jev-student@champion; the first deploy creates the service (private)
deploy/gcp.sh public    # anyone may call it (allUsers gets roles/run.invoker); `private` undoes it
deploy/gcp.sh status    # URL, who may call it, serving revision, image and model version
deploy/gcp.sh smoke     # curl /health, /v1/model, /v1/score, /v1/score/batch, /v1/predict; prints each command
```

How to redeploy:

| What changed | Run |
|---|---|
| A new champion (the pipeline registered one) | `deploy/gcp.sh deploy`: same image, the new version's files |
| The API's code | `deploy/gcp.sh build`, then `deploy/gcp.sh deploy` |
| Roll back the model | `VERSION=<older version> deploy/gcp.sh deploy` (versions: Vertex AI → Model Registry → jev-student) |
| Roll back everything | Cloud Run → the service → Revisions: send the traffic to an older revision |

- **Needs:** Docker running for `build`, and `gcloud auth login` as a team member who may deploy.
- **Pushing:** goes through a throwaway Docker config that hands registry auth to gcloud, as in the API's script.
- **What `build` refuses:** uncommitted changes to the image's files. An existing tag is kept, not rebuilt.
- **Access:** a deploy never changes who may call the service.
- **Deployment is not in the pipeline:** what is served changes only when someone deploys.

| Setting | Value | Why |
|---|---|---|
| Service, region | `trade-risk-student-api`, us-central1 | With the bucket and the Model Registry, so the start-up download stays in the region |
| Image | `us-central1-docker.pkg.dev/dulcet-record-511903-t2/trade-risk-ml/student-api:<commit>` | The code; the model version is in the revision's environment (`STUDENT_MODEL_URI`, `STUDENT_MODEL_VERSION`) and its `model-version` label |
| Instances | min 0, max 2 | Stateless; zero costs nothing when idle. Two caps the compute traffic can use (about $4.6 a day if both stay busy); request charges, $0.40 per million calls after 2 million a month, still grow with traffic |
| CPU, memory | 1 vCPU, 1 GiB | MiniLM in ONNX is 128 MiB, downloaded at start (5 s on the first deploy); one article takes milliseconds |
| Concurrency, timeout | 20 requests per instance, 60 s | |
| Runtime account | `trade-risk-student-api` | `roles/storage.objectViewer` on gs://trade-risk-ml with a condition: objects under `models/student/` only. The API fetches files by name and needs nothing else |

## Monitoring and logs

The API writes one JSON object per log line on stdout. Cloud Run sends these to Cloud Logging as `jsonPayload`,
with the `severity` field setting each entry's level.

- **`event: start`**: the model loaded: its run id and registry version, what was downloaded (files, bytes,
  milliseconds), the threshold, and the start-up check (texts checked, largest difference).
- **`event: score`**: one line per scoring call, with `articles`, `kept`, `score_mean`, `latency_ms`, `model_run_id`
  and the request's trace, so the line links to its request log.
- **`event: error`**: an unexpected error, with its `ref` and the stack trace (severity ERROR).

Cloud Run also logs one request line per call (status, latency, size). Its **Metrics** tab charts request count by
status, latency percentiles, instances, CPU and memory.

```bash
deploy/gcp.sh logs                              # newest 30 entries of the past hour
SCORES=1 FRESHNESS=1d deploy/gcp.sh logs        # the scoring lines only: articles, kept, latency per call
ERRORS=1 FRESHNESS=1d deploy/gcp.sh logs        # errors and 5xx only
```

In the Logs Explorer: `resource.type="cloud_run_revision" AND resource.labels.service_name="trade-risk-student-api"`,
plus `jsonPayload.event="score"` for the scoring lines.

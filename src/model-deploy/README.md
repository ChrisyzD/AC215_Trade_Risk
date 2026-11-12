# Model Deploy: the Jev student API

An HTTP API that scores a news article the way layer 2 of the filter would. It serves the registered **Jev student**,
a small model trained to imitate Jev (`v2_mean`); see [src/model-training](../model-training/README.md). It is a
learning exercise for AC215 milestone 3: production layer 2 is Jev.

The model is baked into the image when it is built. A Cloud Run revision therefore always serves one known model, and
the API needs no credentials at run time. Inference is ONNX Runtime on CPU with the `tokenizers` library; there is no
torch. At start, the API scores the texts in the bundle's `check.json` and refuses to start if its numbers are not the
ones training wrote. So the tokenizer, ONNX Runtime and the arithmetic here are checked against the trained student
every time an instance starts.

## Endpoints

Interactive docs are at `/docs`, and the OpenAPI schema at `/openapi.json`.

| Method and path | What it does |
|---|---|
| `GET /health` | Liveness, and which model is loaded |
| `GET /v1/model` | The model: run id, kind, threshold, training snapshot, code version, its numbers on the validation week, the start-up check |
| `POST /v1/score` | One article → its score and keep decision |
| `POST /v1/score/batch` | `{"articles": [...]}`, up to 256 articles per call |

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
uv run pytest -q          # the API on a tiny test bundle: loading, self-check, endpoints, validation, logs
STUDENT_MODEL_DIR=/path/to/bundle uv run student-api      # http://localhost:8080/docs
```

A bundle is a registered run's `bundle/` folder, for example from
`gcloud storage cp -r gs://trade-risk-ml/models/student/runs/<run_id>/bundle .`.

## Deploy and redeploy (Cloud Run)

```bash
deploy/gcp.sh build     # image <commit>-<model run>: the committed tree + the registered model (CURRENT.json)
deploy/gcp.sh deploy    # new revision; the first deploy creates the service (private) and its runtime account
deploy/gcp.sh public    # anyone may call it (allUsers gets roles/run.invoker); `private` undoes it
deploy/gcp.sh status    # URL, who may call it, serving revision and image
deploy/gcp.sh smoke     # curl /health, /v1/model, /v1/score, /v1/score/batch; prints each command and response
```

- **Needs:** Docker running, and `gcloud auth login` as a team member who may deploy.
- **Pushing:** goes through a throwaway Docker config that hands registry auth to gcloud, as in the API's script.
- **What `build` refuses:** uncommitted changes to the image's files, and a tag that exists already.
- **Another model:** to serve a different registered run, use `RUN=<run_id> deploy/gcp.sh build`.
- **Roll back:** `TAG=<older tag> deploy/gcp.sh deploy`.
- **Access:** a deploy never changes who may call the service.

| Setting | Value | Why |
|---|---|---|
| Service, region | `trade-risk-student-api`, us-east4 | Next to the product API; the image is in the `trade-risk` repository there |
| Image | `us-east4-docker.pkg.dev/dulcet-record-511903-t2/trade-risk/student-api:<commit>-<model run>` | Code and model both named by the tag |
| Instances | min 0, max 2 | Stateless; zero costs nothing when idle, two caps what public traffic can cost |
| CPU, memory | 1 vCPU, 1 GiB | MiniLM in ONNX is 130 MB; one article takes milliseconds |
| Concurrency, timeout | 20 requests per instance, 60 s | |
| Runtime account | `trade-risk-student-api`, no roles | The model is in the image; the API reads nothing else |

## Monitoring and logs

The API writes one JSON object per log line on stdout. Cloud Run sends these to Cloud Logging as `jsonPayload`,
with the `severity` field setting each entry's level.

- **`event: start`**: the model loaded, its run id, threshold, and the start-up check (texts checked, largest
  difference).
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

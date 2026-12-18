# Trade Risk Weekly

Trade Risk Weekly tells a small importer or exporter which trade news matters to their business. The user describes
the business in one sentence; the app returns the developing events that touch their goods and countries, each with its
supporting articles, its official stage when it is linked to a US measure, and what to check next.

**Live app: http://8.234.166.203/** (GKE, deployed on every merge to `main`)

**Demo video:** [Trade Risk: trade news checked against the official record](https://youtu.be/RJw6WYluOSI)

<a href="https://youtu.be/RJw6WYluOSI"><img src="https://img.youtube.com/vi/RJw6WYluOSI/maxresdefault.jpg" alt="Demo video of Trade Risk Weekly" width="640"></a>

## Project Overview

**Problem.** Tariffs, anti-dumping duties, export controls and supply disruptions can change the landed cost of an
order within days. The news about them is abundant, repetitive and early but unreliable; the official record is
authoritative but late, scattered across agencies and written for lawyers. A small firm has no one to read both every
day.

**Target users.** The owner or sourcing manager of a small or mid-sized importer, who spends minutes a week on trade
policy and needs to know whether it hits their goods from their origins and from what date; and the trade compliance
specialist who checks the basis and wants the primary documents
([user research](docs/design/USER_RESEARCH.md)).

**Solution and value.** The system reads worldwide news every 15 minutes, keeps the trade-relevant articles, groups the
reports of the same real-world event, and links them to an official record of US measures that it rebuilds every hour
from public sources. For each user it ranks what touches their lanes (product × origin), says whether a story is
confirmed by an official document, raises alerts only from official documents, and publishes forecasts with a track
record. Profile parsing and news ranking fall back to rules when models are unavailable or the API budget runs out.

## Solution Architecture

![Solution architecture](docs/milestone5/architect/solution_architecture.png)

The [data flow diagram](docs/milestone5/architect/data_flow_diagram.png) shows each step and the model it calls; both
diagrams are drawn as deployed on 2026-12-13 (draw.io source:
[architecture.drawio](docs/milestone5/architect/architecture.drawio)).

1. **Ingest.** A Cloud Run Job collects each GDELT GKG 2.0 batch every 15 minutes into Cloud Storage.
2. **Filter.** On the pipeline VM, three layers run after each batch: keyword rules, a distilled MiniLM scorer, and
   Gemini reading the full article (label, category, actors, goods).
3. **Events.** A timer checks for new data every 15 minutes. When a refresh is due (hourly by default),
   `event-pipeline` extracts mentions with Gemini, groups them with pretrained BGE embeddings over a rolling
   7-day window and publishes a stable ID for each event.
4. **Official verification.** Every hour the official record is rebuilt from US government sources; a linking job
   decides which measure each new US-policy report is about, and daily forecasts are frozen and later settled against
   the record.
5. **Serving.** The VM copies its outputs to a serving bucket every 2 minutes. On GKE, the FastAPI service mounts that
   bucket read-only and answers the React web app; per request it reads the profile, recalls stories by rules, ranks
   them with a tuned relevance model and builds the event cards.

## Key Features & Technical Highlights

### Automated Data Pipeline

- **Batch-by-batch processing with immutable runs.** Each of the three filter layers writes a new run with a manifest
  (input hashes, method, `code_version`) and switches `CURRENT.json` only after checks pass
  ([data-processor](src/data-processor/README.md), [operations](docs/operations.md#data-versioning)).
- **A three-layer filter with measured recall.** Layer 1 rules keep 14.7% of a week at 96.0% recall on a sealed test
  week ([layer 1](src/data-processor/experiments/layer1/FINAL.md)). Layer 2, a MiniLM student distilled from the Jev
  API, keeps about 12% at 95.3% test recall against Jev's 96.7%, and has scored production since 2026-11-28
  ([student](src/data-processor/experiments/student/README.md)). Layer 3 uses Gemini 3.8 Flash (88.4% precision and
  recall on a sealed week with an earlier prompt).
- **Live operation with cost guards.** `processor-live` runs the layers after each batch under a daily and a total
  budget; the event pipeline runs on a systemd timer with completion markers, publication gates and its own spending
  caps ([event-pipeline](src/event-pipeline/README.md)).

### Machine Learning & Event Intelligence

- **Event extraction.** Gemini 3.8 Flash turns each policy or disruption article into structured event mentions
  ([event-extractor](src/event-extractor/README.md)).
- **Production clustering: pretrained BGE.** `BAAI/bge-small-en-v1.5` embeddings with online grouping (threshold
  0.75), on CPU with no network and no per-run model cost ([event-clustering](src/event-clustering/README.md)).
  Relation rules in the API link events across stages without changing their members.
- **Offline comparison** (367 policy mentions, B³ F1 against LLM-made silver labels,
  [report](src/event-clustering-model/experiments/validation_baselines/policy_validation_v1/REPORT.md)):

  | Method | B³ F1 (Opus / Grok labels) | Status |
  |---|---|---|
  | Embedding-based (pretrained BGE) | 0.919 / 0.922 | **production** |
  | Full LLM clustering | 0.985 / 0.980 | experiment only |
  | Cluster-level Hybrid (BGE + LLM) | 0.986 / 0.981 | experiment only; LLM calls on every run |

  Fine-tuning BGE gave no gain over the pretrained model, and no fine-tuned checkpoint is served.
- **Production validation.** The production profile replayed on a real day (2026-10-12, $0, cached answers) reached
  pair precision 0.82 and recall 0.94 for policy, and 0.64 and 0.66 for disruption
  ([report](src/event-clustering-model/experiments/ms5_production_validation/REPORT.md)). A separate
  [seven-day run](src/event-clustering-model/experiments/ms5_production_validation/RESULTS_7DAY.md) used production
  data offline. The live grouping has not yet been scored against labels.
- **Tuned relevance judge.** Gemini 3.1 Flash-Lite, supervised-tuned on a Gemini 3.8 Flash teacher: relevance
  accuracy 0.946 against 0.444 for the base model on 1,101 held-out pairs
  ([relevance-tuner](src/relevance-tuner/README.md)).
- **Model lifecycle.** The layer-2 student is trained on Vertex AI, tracked in W&B, registered as `champion` only past
  a recall gate, and served on Cloud Run with ONNX Runtime ([ml-workflow](src/ml-workflow/README.md),
  [model-training](src/model-training/README.md), [model-deploy](src/model-deploy/README.md)).

### Personalization & Official Verification

- **Profile from one sentence.** Gemini reads goods, origins and role into HS × country lanes, with a rule-based parser
  as fallback; news is recalled by rules and the top 60 are ranked by the tuned judge
  ([api-service](src/api-service/README.md)).
- **Official record.** US trade measures from 2025 on, built by rules from seven public sources (Federal Register and
  its public inspection, White House, CBP CSMS, USITC HTS and investigations, USTR press releases) and rebuilt every
  hour: 359 measures from 5,632 documents on 2026-12-13 ([measure-registry](src/measure-registry/README.md)).
- **Linking news to measures.** The stored LLM linker scores precision 0.87–0.91 and recall 0.79–0.83 offline; on the
  live feed's first day, 37 of 40 stored links were judged right in a blind model reading
  ([evaluation](docs/evaluation/README.md)).
- **Forecasts with a track record.** A walk-forward replay over 92 Mondays scored 8,960 forecasts across 258 measures.
  For entry into force within eight weeks, stage-based rates achieved a Brier score of 0.039 versus 0.091 for a
  single base rate. Live forecasts are issued daily, with the first due on 2027-01-01 ([evaluation](docs/evaluation/README.md)).
- **Check a report.** A Gemini 3.8 Flash agent finds the official measure behind a news report; code verifies every id
  and quote it returns ([verify evaluation](src/api-service/tests/eval/verify/README.md)).

The linking evaluation uses model judgments. Forecast outcomes come from the official record.

### Testing & Quality Assurance

- CI runs service tests and system tests without paid model calls.
- CI enforces at least 70% line coverage per Python service (72–96% measured on 2026-12-10); the web app's coverage is
  reported (84.6%).
- CI runs HTTP integration and Playwright browser tests against Compose. After deployment, the HTTP tests run
  against the public URL and can call paid models.
- Evaluation scripts score profile parsing, recall, links, storylines and the verify agent.

Details: [milestone5/testing.md](docs/milestone5/testing.md).

### CI/CD & Cloud Deployment

- **CI** ([ci.yml](.github/workflows/ci.yml)) on every push and pull request: lint (Ruff, ESLint), type checks, tests
  with coverage for 14 Python services and the web app, and a system job that starts the app in Compose and runs the
  HTTP and browser tests.
- **CD** ([deploy.yml](.github/workflows/deploy.yml)) after CI passes on `main`: build both images tagged with
  the commit, push to Artifact Registry, apply the Kubernetes manifests on GKE Autopilot (`us-east4`), wait for the
  rollouts, smoke-test and run the HTTP integration tests. Only rollout or smoke-test failures trigger automatic rollback.
  It authenticates through Workload Identity Federation, with no key in GitHub.
- **Runtime.** API and web app run 2 to 4 replicas each, set by autoscalers on CPU
  ([kubernetes.md](docs/milestone5/kubernetes.md#autoscaling)), behind a load balancer on a reserved address; the API
  mounts the serving bucket through Cloud Storage FUSE. The pipeline VM runs the live path, the official record, the
  forecasts and the event pipeline ([deployment](src/deployment/README.md)).
- **Status.** Observed on 2026-12-14: the GKE app serves the live feed and an event grouping published that day. Not
  automated or not yet verified: autoscaling under load (built, not yet observed scaling), HTTPS on the cluster,
  scheduled retraining (the ML workflow is started by hand), scoring of the live grouping, and settlement of the live
  forecasts.

## Getting Started

### Try the Deployed Application

Open **http://8.234.166.203/**, describe your business in one sentence (for example *"We import flat-rolled steel and
aluminum sheet from China and Vietnam for auto parts"*) or start from the worked example, and confirm the profile.
The home page lists news events for your lanes; **Explore** searches the official record, **Alerts** lists official
changes to your measures, **Track record** shows how forecasts turned out, and **Check a report** traces a news report
to its official measure.

The API is under `/api` (its interactive docs work on a local run, at `/docs`):

```bash
curl -s http://8.234.166.203/api/health
curl -s http://8.234.166.203/api/v2/live                     # the live feed and the event grouping it serves
curl -s 'http://8.234.166.203/api/v2/measures?country=CN&limit=3'
```

### Run Locally

You need Docker with Compose v2.24+ and `make`. Host runs and tests also need [uv](https://docs.astral.sh/uv/) and Node 22.
No data download is needed: the API serves committed seed data.

```bash
git clone https://github.com/ChrisyzD/AC215_Trade_Risk.git && cd AC215_Trade_Risk
test -e .env || cp .env.example .env                          # optional, preserves an existing .env

# Use rule-based profiles and ranking. Disable model spending and report checks even with an existing .env.
GOOGLE_GENAI_USE_VERTEXAI=false RELEVANCE_ENDPOINT= API_DAY_BUDGET_USD=0 API_VERIFY_DAY_RUNS=0 make app
```

| | Address |
|---|---|
| Web app | http://localhost:3000 |
| API | http://localhost:8000 (docs at http://localhost:8000/docs) |

Without Docker, run the following in one terminal and `make web` in a second terminal:

```bash
GOOGLE_GENAI_USE_VERTEXAI=false RELEVANCE_ENDPOINT= GEMINI_API_KEY= GOOGLE_CLOUD_PROJECT= API_DAY_BUDGET_USD=0 API_VERIFY_DAY_RUNS=0 make api
```

With credentials and default Compose settings, profile parsing and ranking can use paid models
(`API_DAY_BUDGET_USD`, $3 a day). Report checks have a separate budget.

Offline, the news is the committed seed (late September 2026) shown as storylines, and Explore's official record stays
empty until `data/official/` is built
([operations](docs/operations.md#the-live-path-the-official-record-and-the-forecasts)).

```bash
(cd src/frontend-app && npm ci)  # install host test dependencies first
make test           # unit and integration tests, offline (CI also runs event-pipeline and event-clustering-model)
make down           # stop the containers (data/ is kept)
```

The batch pipeline, the live path, memory needs and credentials are described in
[docs/operations.md](docs/operations.md).

### Deploy to GCP

Merges to `main` deploy the app automatically ([CI/CD](#cicd--cloud-deployment)). Prerequisites, one-time setup,
deploying by hand and rolling back:

- The app on GKE: [src/deployment/k8s](src/deployment/k8s/README.md#commands)
- The pipeline VM (live path, official record, forecasts, event pipeline): [src/deployment](src/deployment/README.md)
- The collector's Cloud Run Job: [src/data-collector](src/data-collector/README.md#cloud-deployment)
- The layer-2 student API on Cloud Run: [src/model-deploy](src/model-deploy/README.md#deploy-and-redeploy-cloud-run)

## Known Issues & Limitations

Listed with their causes and workarounds in
[docs/operations.md](docs/operations.md#known-issues-and-limitations); among them the live news's dependence on the
pipeline VM, plain HTTP and slow autoscaling on the cluster, per-replica state and budgets, and the event grouping's
accuracy.

## Repository Structure

**Active modules** (run in production)

| Module | Role |
|---|---|
| [data-collector](src/data-collector/README.md) | GDELT GKG ingestion; Cloud Run Job every 15 minutes |
| [data-processor](src/data-processor/README.md) | Filter layers 1–3 and the live path (`processor-live`) |
| [event-extractor](src/event-extractor/README.md) | Event mentions from layer 3's articles |
| [event-clustering](src/event-clustering/README.md) | Mentions grouped into events (BGE); grouping publication |
| [event-pipeline](src/event-pipeline/README.md) | Runs extraction and clustering on new data and publishes the grouping (VM timer) |
| [measure-registry](src/measure-registry/README.md) | The official record of US measures (`official-live`) and the duty-case registry |
| [api-service](src/api-service/README.md) | FastAPI backend: profiles, news cards, measures, alerts, links, forecasts, verify |
| [frontend-app](src/frontend-app/README.md) | React web app (Vite, TypeScript) |
| [model-deploy](src/model-deploy/README.md) | The layer-2 student API on Cloud Run |

**Offline training, experiments and baselines**

| Module | Role |
|---|---|
| [event-clustering-model](src/event-clustering-model/README.md) | Clustering datasets, method comparison, fine-tuning and validation reports |
| [relevance-tuner](src/relevance-tuner/README.md) | Data, teacher labels and Vertex AI tuning of the relevance judge |
| [model-training](src/model-training/README.md), [ml-workflow](src/ml-workflow/README.md) | Training and Vertex AI pipelines of the layer-2 student |
| [forecaster](src/forecaster/README.md) | Hazard models and baselines for the duty cases; exports the app's measure data |
| [rag-baseline](src/rag-baseline/README.md) | Milestone-2 RAG baseline; source of the API's v1 demo seed |

**Deployment and documentation**

| Path | Contents |
|---|---|
| [src/deployment](src/deployment/README.md) | GKE manifests and `k8s.sh`; the pipeline VM (`vm.sh`, systemd units) |
| [.github/workflows](.github/workflows/) | CI and CD |
| [docker-compose.yml](docker-compose.yml), [Makefile](Makefile) | Local pipeline, app and dev containers |
| [docs/operations.md](docs/operations.md) | Pipeline containers, live path, data versioning, credentials, known issues |
| [docs/](docs/) | Milestone documents, evaluation, design research, official-verification plans; superseded plans in [docs/archive](docs/archive/README.md) |

## Team & Acknowledgments

Team: Chuqing Qiao, Cindy Ren, Haolin Wan, Yizhe Dai.

Built for [AC215](https://harvard-iacs.github.io/2026-AC215/) at Harvard University, Fall 2026.
News data from the [GDELT Project](https://www.gdeltproject.org/); official documents from the Federal Register, the
White House, CBP, USITC and USTR.

# Testing (milestone 4)

What is tested, with which tools, how to run it, and what CI does on every push.

## Strategy

Three levels, each catching what the one below cannot:

| Level | What it checks | Where | Needs |
|---|---|---|---|
| **Unit** | One function or module: a rule, a parser, a metric, a formatter | `src/<service>/tests/`, `src/frontend-app/tests/` | Nothing: no network, no credentials |
| **Integration** | Several modules of a service together, through its real entry point: an HTTP route with the real app, a pipeline step reading the step before it from disk | The same folders (see the table below) | Nothing: model services and the web are replaced by fakes |
| **System** | The app as it ships: the API and web containers started by Docker Compose, driven through a browser | `src/frontend-app/e2e/` | Docker and Chrome |

Rules the tests follow:

- **No test calls a paid or external service.** Jev, Gemini and web pages are replaced by fakes that answer by
  title (`FakeJev`, `FakeGemini`, `httpx.MockTransport`), so the suite is free, fast and the same on every machine.
- **The fakes sit at the boundary.** Everything inside the service is the real code, including caches, retries
  and file layouts.
- **A claim in the documentation has a test.** For example "a day processed batch by batch ends as the day
  processed whole" is `test_batch_by_batch_ends_as_the_whole_day`.

## Tools

| Tool | Used for |
|---|---|
| pytest, pytest-cov | Python unit and integration tests, coverage |
| FastAPI `TestClient` | The API's routes with the real app, in process |
| Vitest, Testing Library, jsdom, `@vitest/coverage-v8` | Web components with a stubbed `fetch`, line coverage |
| Playwright (the machine's Chrome) | System tests in a browser |
| Ruff | Python lint |
| ESLint, TypeScript | Web lint and types |
| GitHub Actions | Runs all of the above on every push and pull request; deploys the API after a green run on `milestone4` |

## What each service's tests cover

Measured by CI on 2026-11-30, on `08d77b2` (the head of `milestone4` then); the three event services were measured
locally with the CI commands on 2026-12-03. The same commands run locally are below.

| Service | Tests | Line coverage | Unit | Integration |
|---|---|---|---|---|
| api-service | 326 | 93% | matching rules, lanes, odds, playbook, profile parser, storylines | every route through `TestClient`; the live feed reloading from disk (`test_live.py`); the model replaced by a stub (`test_stories.py`) |
| data-processor | 339 (1 skipped) | 74% | layer 1 rule, Jev input, layer 3 normalisation, run bookkeeping | layers 1, 2 and 3 chained on synthetic batches with a fake web, Jev and Gemini (`test_layer2.py`, `test_layer3.py`); the live path batch by batch (`test_live.py`); the cloud smoke wrapper |
| data-collector | 100 | 96% | timestamps, record parsing, error classification | downloads against a fake GDELT (retries on 5xx and 429, no retry on 403 and 404); run records on disk and in a fake bucket; the CLI |
| rag-baseline | 148 | 69% | corpus, embedding, schema, point-in-time rules, citation checks | the pipeline end to end on a small corpus (`test_pipeline_smoke.py`) |
| measure-registry | 71 | 73% | notice parsers, stage rules, date extraction | the registry built from saved notices, with its outputs and manifest; sealed 2025 documents refused at every entry |
| forecaster | 45 | 80% | hazard model, baselines, log loss and Brier | the point-in-time panel; the experiment loop; the export the API reads |
| model-training | 21 (3 skipped) | 65% | metrics, text rendering, the Vertex AI job spec | a run end to end (TF-IDF; MiniLM trains, resumes and exports ONNX); the registry gate with a fake Vertex AI |
| model-deploy | 15 | 88% | bundle loading and its checks | the student API through `TestClient`: one article, a batch, Vertex AI's request format, bad requests, log lines |
| ml-workflow | 8 | 73% | image tags, cost estimates | every pipeline compiles and runs its steps in order; each command's plan |
| relevance-tuner | 14 | 72% | pairs, dataset split, evaluation | its file-to-file steps on a fake processor output (`test_cli.py`) |
| event-extractor | 112 (8 skipped) | 91% | input routing, text cleaning and chunking, extraction schema, campaign pins, parity with the processor | daily input → dataset → extraction → unified mentions on fixtures; frozen datasets (skipped without local data) |
| event-clustering | 71 | 63% | loader contracts, window and duplicate policies, method configuration | jobs publishing snapshots with an atomic `CURRENT`; failed jobs leave it unchanged |
| event-clustering-model | 104 | – | B-cubed evaluation, training-set selection, boundaries | method and fine-tuning paths on small frozen fixtures (run in its Docker image) |
| frontend-app | 31 | not measured | formatting, components with a stubbed API | – |

System tests (`src/frontend-app/e2e/`, 6 tests): a new user describes their business and gets a brief; a user
browses the official record (where Explore opens), searches it and reads a measure's dated documents; a user goes to
the past duty cases and opens one; the news section shows the feed's state at desktop and phone width; the API
answers through the web server and an unknown page says so. They save screenshots to `docs/milestone4/screenshots/`.
The official-record test needs a built record: CI serves the ten measures in `e2e/fixtures/official/`; a machine
with its own `data/official` runs it on that.

The 50% coverage threshold applies to the API and backend code. Every Python service is held to it in CI.

## Run the tests

Prerequisites: [uv](https://docs.astral.sh/uv/) for Python, Node 22 for the web app, Docker for the system tests.

```bash
make test                                   # every Python service, each in its own locked environment

cd src/api-service                          # one service, with coverage
uv run --with pytest-cov pytest -q --cov=src --cov-report=term-missing
uv run pytest tests/test_live.py -q         # one file
uv run pytest -k "storyline" -q             # by name

cd src/frontend-app
npm ci
npm run lint                                # ESLint
npm run typecheck                           # TypeScript
npm test -- --run                           # component tests (omit --run to watch)
```

System tests need the app running:

```bash
make app                                    # terminal 1: the API on :8000, the web app on :3000
cd src/frontend-app && npm run e2e          # terminal 2: Chrome, about 5 seconds
E2E_URL=http://localhost:5173 npm run e2e   # against another address, e.g. `npm run dev`
```

To run them as CI does, with no credentials and the fixture record (skip the `cp` if `data/official` is already
built):

```bash
mkdir -p data/official && cp src/frontend-app/e2e/fixtures/official/*.json data/official/
GOOGLE_GENAI_USE_VERTEXAI=false RELEVANCE_ENDPOINT= \
  docker compose --profile app up --build --detach --wait api-service frontend-app
cd src/frontend-app && npm run e2e
```

Without Python or Node on the host, `make test-docker` runs the Python suites inside their development containers.

## Continuous integration

`.github/workflows/ci.yml` runs on every push and pull request. Three jobs:

| Job | Steps | Fails when |
|---|---|---|
| `python` (one per service, 13 services) | install from the lockfile; Ruff (syntax errors and all of pyflakes: undefined names, unused imports and variables); pytest with coverage | a test fails, any lint error, or line coverage is under 50% |
| `frontend-app` | `npm ci`; ESLint; typecheck; component tests with line coverage (`npm run coverage`); production build | any step fails |
| `system (browser)` | build and start the API and web containers with Docker Compose; Playwright user flows in Chrome | a container does not become healthy, or a flow fails |

Results: each job's summary shows the service's coverage, the web app's included (84.6% of lines on 2026-12-08). `coverage.xml` and `junit.xml` are uploaded as artifacts
per service, and the system job uploads its screenshots.

## Continuous deployment

`.github/workflows/deploy.yml` runs when CI passes on a push to `milestone4` (a merge), or by hand from the Actions
tab. It builds the API's image from the commit CI tested, pushes it to Artifact Registry tagged with that commit,
deploys it to Cloud Run (`trade-risk-api`, us-east4), sends all traffic to that revision and fails unless it is the
one serving, and calls the deployed API (`/health`, `/profiles/parse`,
`/events`); a failed call fails the run. The commands are those of `src/api-service/deploy/gcp.sh`, the same a person
runs by hand.

GitHub holds no GCP key. The run exchanges its OIDC token through Workload Identity Federation (pool `github`, provider
`github-actions`), which accepts only this repository's `milestone4`, for the account `trade-risk-deployer`. That
account may push to the `trade-risk` image repository, deploy Cloud Run services without changing who may call them
(`roles/run.developer`), and run them as `trade-risk-api`. Roll back: `TAG=<older sha> src/api-service/deploy/gcp.sh
deploy`.

Not deployed by it yet: the web app and the live path, which run on the team VM (`src/deployment/vm/vm.sh`). Milestone
5 moves the app to Kubernetes and this workflow's deploy step with it.

## Not covered by tests

- Calls to the real model services (Jev, Gemini, the tuned endpoint) and to live web pages: replaced by fakes. They
  were checked by hand on eight real batches (see [README.md](README.md)).
- Cloud resources: the Cloud Run jobs and services, Vertex AI pipelines.
- `data-processor` is at 74% because its evaluation scripts (`layer*_eval/`, run once per experiment) are counted;
  the production path (`steps*.py`, `layer*.py`, `live.py`, `stories.py`, `gemini.py`, `fulltext.py`) is at 92% to 100%
  per file (measured 2026-11-30).

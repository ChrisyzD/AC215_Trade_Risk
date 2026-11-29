# Application design (milestone 4)

Trade Risk Weekly reads GDELT news every 15 minutes and tells a small importer or exporter which of it matters to
their business. The user describes
the business in one sentence. The app returns the few developing stories that touch it, each with what happened, why
it matters to them, how likely the next step is, and what an experienced trader would check.

This document covers the interface, the architecture, the data flow, one request step by step, the API and the code
layout. How to run and test the app is in [testing.md](testing.md) and the root [README](../../README.md).

## 1. User interface

Wireframes and the first design are in [docs/app-mockup](../app-mockup/README.md)
([wireframes.html](../app-mockup/wireframes.html)). The screens as built:

| Screen | Route | What the user does there |
|---|---|---|
| Onboarding | `/` without a profile | Describes the business in one box; sees the profile the app read, with the words each item came from, and corrects it |
| Brief | `/` | Reads what touches them now: the news matched to them, refreshed with every GDELT batch, then the measures on their goods |
| Alerts | `/alerts` | Sees what changed in the last weeks |
| Explore | `/explore` | Browses and searches every measure |
| Measure | `/measures/:id` | Reads one measure: timeline, probability over time, sources |
| Track record | `/track-record` | Checks past forecasts against what happened |
| How it works | `/how` | Sees one request taken apart: profile, lanes, matched stories, every model call |
| Profile | `/profile` | Edits the profile |

Screenshots of the mock-ups: [profile](../app-mockup/screenshots/1-profile.png),
[brief](../app-mockup/screenshots/2-brief.png), [alerts](../app-mockup/screenshots/3-alerts.png),
[explorer](../app-mockup/screenshots/4-explorer.png), [event](../app-mockup/screenshots/5-event.png),
[report card](../app-mockup/screenshots/6-report-card.png),
[phone, dark](../app-mockup/screenshots/7-brief-phone-dark.png).

### Primary user flows

The system tests walk these flows in a browser and take the screenshots below (`src/frontend-app/e2e/`).

**Flow 1: a new user gets a brief.** Describe the business → the app reads it into a profile → confirm → brief.

| Step | Screenshot |
|---|---|
| The sentence read into a profile | [flow-1-onboarding.png](screenshots/flow-1-onboarding.png) |
| The brief: the news first, then the measures | [flow-2-brief.png](screenshots/flow-2-brief.png) |

**Flow 2: browse the measures.** Explore → open a measure.
[flow-3-explore.png](screenshots/flow-3-explore.png), [flow-4-measure.png](screenshots/flow-4-measure.png).

**Flow 3: follow the news as it arrives.** The news section says how fresh it is and lists what each 15-minute batch
changed; the list refreshes when a new batch arrives. With a live feed: [news-live.png](screenshots/news-live.png);
without one: [news-seed.png](screenshots/news-seed.png); on a phone: [news-phone.png](screenshots/news-phone.png).
The live screenshots use replayed batches, so the page reads "Behind".

States: every data section has a loading skeleton, an error message and an empty state (for example "No recent story
touches your goods or routes."). The news section is optional: if its request fails the brief is shown without it.

## 2. Solution architecture

```mermaid
flowchart LR
  user([User, browser])

  subgraph app["The app (make app)"]
    web["Web app<br/>React, served by nginx<br/>:3000"]
    api["API<br/>FastAPI<br/>:8000"]
  end

  subgraph pipe["The news pipeline"]
    col["Collector<br/>GDELT GKG, every 15 min"]
    proc["Processor<br/>layer 1 rules<br/>layer 2 our distilled model<br/>layer 3 full text + Gemini"]
  end

  subgraph ml["ML workflow"]
    train["Training<br/>the Jev student"]
    tune["Relevance tuner<br/>fine-tuned judge"]
    flow["Vertex AI pipeline<br/>snapshot, train, evaluate, gate, register"]
  end

  gdelt[(GDELT)] --> col --> store[("Data<br/>local disk or GCS")] --> proc --> stories[("Stories<br/>live folder or export")]
  stories --> api
  user --> web -- "/api" --> api
  api -- "read the profile" --> gemini["Gemini<br/>Vertex AI"]
  api -- "judge relevance" --> judge["Tuned model<br/>Vertex AI endpoint"]
  proc -- "score, extract" --> models["Student API, Gemini"]
  store --> train --> flow
  proc --> tune --> judge
```

Four parts, each replaceable on its own:

- **The app**: a web app and an API. The browser talks only to the web server, which forwards `/api` to the API.
- **The news pipeline**: collects GDELT every 15 minutes and filters it in three layers. Its output is a set of
  stories, each with who acts, on whom, on which goods and at what stage.
- **The ML workflow**: trains and registers the models the pipeline and the API use.
- **Model services**: the Jev student (our distilled layer-2 model, on Cloud Run), Gemini and the tuned relevance
  model, called over the network. Jev itself, the model the student imitates, is one setting away.

What runs where today:

| Part | Local (`make app`, `make live`, `make run`) | Cloud |
|---|---|---|
| Web app | Docker, port 3000 | Not deployed (milestone 5) |
| API | Docker, port 8000 | Cloud Run, an earlier build |
| Collector | Docker, on demand | Cloud Run Job, every 15 minutes |
| Processor | Docker: whole days (`make run`) or after each batch (`make live`) | A manual smoke job only |
| Training and registry | Docker for local runs | Vertex AI custom jobs, pipelines and Model Registry |

Without credentials the app still runs: the profile is read by a rule-based parser, the news is the matched
shortlist without the model's judgment, and the stories are a committed export. CI runs it this way.

## 3. Technical architecture

| Layer | Technology | Notes |
|---|---|---|
| Web app | React 19, TypeScript, React Router 7, Vite 8 | No state library: one context for the profile and the as-of date (`state.tsx`); a small typed client (`api.ts`) |
| Web server | nginx 1.27 | Serves the static build and proxies `/api`, so no API address is baked into the build |
| API | FastAPI, Pydantic 2, Uvicorn, Python 3.12 | Data is held in memory, loaded from files; no database yet |
| Pipeline | Python 3.12, pandas, PyArrow (Parquet), httpx, trafilatura | One-shot containers; each step starts only after the one before it succeeds |
| Models | The Jev student (MiniLM, ONNX Runtime on Cloud Run) for layer 2, with Jev (TypeSafe) as its teacher and alternative; Gemini on Vertex AI (`google-genai`); a tuned Gemini endpoint | Every call is cached by the hash of what was sent |
| ML workflow | Vertex AI custom jobs and Pipelines (KFP v2), Model Registry, Weights & Biases | The champion model is registered only past a gate |
| Storage | Local disk or Google Cloud Storage | Immutable runs with a manifest (inputs, hashes, code version) |
| Packaging | Docker, Docker Compose, uv with committed lockfiles, npm with a lockfile | One image per service |
| CI | GitHub Actions | Build, lint, tests, coverage, browser tests ([testing.md](testing.md)) |

Design patterns used throughout:

- **Immutable runs.** A pipeline step writes a new folder per run and selects it only after checking it
  (`runs/<run_id>/` and `CURRENT.json`). A failed step leaves the last good output in place.
- **Point in time.** Every read takes an as-of date and sees only what was known then. Each story carries the time
  from which it could be used.
- **Cache by content.** Model answers and fetched pages are stored under a hash of the request, so a rerun costs
  nothing and a changed prompt asks again.
- **Fallbacks.** Each model call has a rule-based path, so the app works without it.
- **Thin routes.** Routes validate and delegate; the logic is in plain modules that tests call directly.

## 4. Data flow

```mermaid
flowchart TB
  A["GDELT GKG 2.0<br/>one batch every 15 minutes<br/>about 1,000 articles"] --> B["Collector<br/>raw zip, clean Parquet"]
  B --> C["Layer 1: keyword rules<br/>one copy of each story per week<br/>keeps 10 to 15%"]
  C --> D["Layer 2: our distilled model scores each article<br/>keeps the top 12% by its threshold"]
  D --> E["Layer 3: fetch the page, Gemini reads it<br/>label, who acts on whom, goods, stage, dates"]
  E --> F["Stories<br/>relevant and borderline, one per story<br/>with the card the judge reads"]
  F --> G["API: storylines<br/>reports of one event merged,<br/>stages of one measure linked"]
  U["The user's sentence"] --> P["API: profile<br/>Gemini or rules<br/>home, goods bought and sold, horizon"]
  P --> L["Lanes<br/>one good, one route, the user's side"]
  G --> M["Recall<br/>rules: does a story hit a lane, in which direction"]
  L --> M
  M --> J["Judge<br/>the tuned model: direct, indirect or none,<br/>urgency, why"]
  J --> O["Odds and checks<br/>next stage within the user's horizon,<br/>what a trader would check"]
  O --> W["Web app<br/>cards"]
```

Volumes measured on eight real batches (two hours): 920 to 1,300 articles collected per batch; 69 to 131 pass
layer 1; 2 to 24 pass layer 2; 2 to 21 become stories. One batch takes 7.5 to 10.3 seconds to process.

Two ways the stories reach the API:

- **Live**: after each batch, `processor live` writes `data/live/stories/<day>.jsonl`; the API looks for a new batch
  every 20 seconds and reloads. Built and tested locally and in Docker; not yet running in the cloud.
- **Export**: a committed file of two days of stories (`src/api-service/seed/stories.jsonl.gz`), served when there is
  no live folder. This is what a fresh checkout shows.

The measure pages and the track record read a separate committed export, `seed/measures.json.gz`.

## 5. One request, step by step

A user with a saved profile opens the brief. The news section loads like this:

```mermaid
sequenceDiagram
  actor User
  participant Web as Web app (browser)
  participant Nginx as nginx
  participant API as API
  participant Feed as Live folder or export
  participant Judge as Tuned model (Vertex AI)

  User->>Web: opens the brief
  Web->>Nginx: POST /api/v2/live (profile)
  Nginx->>API: POST /v2/live
  API->>Feed: newer batch than the one loaded?
  Feed-->>API: stories, batch records
  API-->>Web: newest batch, what the last batches changed
  Web->>Nginx: POST /api/v2/stories (profile)
  Nginx->>API: POST /v2/stories
  API->>API: lanes from the profile; recall by rules; one story per storyline (at most 24)
  par one call per shortlisted story
    API->>Judge: user card + story card
    Judge-->>API: direct / indirect / none, urgency, why
  end
  API->>API: odds of the next stage; trader checks
  API-->>Web: cards
  Web-->>User: freshness line, cards
  loop every 60 seconds
    Web->>API: POST /v2/live
    API-->>Web: newest batch
    opt a new batch arrived
      Web->>API: POST /v2/stories
      API-->>Web: cards (the model's earlier answers come from the cache)
    end
  end
```

If the tuned model is not configured or every call fails, the API returns the shortlist marked `method: "rules"` and
the page shows it with a note. If `/v2/live` fails, the page shows the cards without the freshness line.

Onboarding is one more call before this: `POST /v2/profile/parse` turns the sentence into a profile (Gemini, or the
rule-based parser), and `POST /v2/profile/preview` shows what that profile would see.

## 6. API contract

Base URL: `http://localhost:8000` (or `/api` through the web server). Interactive documentation and the OpenAPI
schema: `/docs` and `/openapi.json`. Bodies and responses are JSON. Reads that depend on time take `as_of`
(`YYYY-MM-DD`). Details and example requests: [src/api-service/README.md](../../src/api-service/README.md).

The web app uses the `/v2` routes:

| Method and path | Request | Response |
|---|---|---|
| `GET /health` | – | `{status}` |
| `GET /v2/meta` | – | default as-of date, data range, number of cases, model versions |
| `GET /v2/countries` | – | `{items: [{code, name}], eu_members}` |
| `POST /v2/profile/parse` | `{text, order_text, as_of}` | a draft profile, each item with the words it came from |
| `POST /v2/profile/read` | `{text, order_text}` | the matching profile: home, goods bought (from where, input or resale), goods sold (to where), horizon |
| `POST /v2/profile/preview` | `{profile, as_of, skip}` | what the draft would show, and at most two questions |
| `POST /v2/brief` | `{profile, as_of}` | the measures on the user's goods, the lead item, what to do |
| `POST /v2/alerts?weeks=` | `{profile, as_of}` | `{items}`: changes in the last weeks |
| `GET /v2/measures` | `as_of, q, country, hs, status, limit, offset` | `{total, items}` |
| `POST /v2/measures/search` | `{query, profile, as_of, limit}` | `{interpreted, total, items}` |
| `GET` or `POST /v2/measures/{id}` | `as_of` (and `profile`) | one measure: timeline, forecasts, sources |
| `GET /v2/track-record` | `as_of` | matured forecasts against outcomes |
| `POST /v2/stories` | `{profile, text, limit, show_none}` | `{source, as_of, method, items}`: each item has the story, relevance, urgency, why, the lane it lands on, its storyline, odds, checks |
| `POST /v2/stories/feedback` | `{story_id, verdict, profile, shown}` | 204 |
| `GET` or `POST /v2/live` | `batches` (and `profile`) | `{source, latest, batches}`: per batch, the storylines its reports started or joined |
| `POST /v2/explain` | `{text}` | every step of one request, with each model call's input and answer |

The earlier `/events`, `/profiles` and `/report-card` routes (milestone 3) are still served and documented at
`/docs`.

Errors: `422` for a body that fails validation or a date beyond the data; `404` for an unknown measure or story;
the body is `{detail}`.

## 7. Code organization

One folder per service under `src/`, each with its own `Dockerfile`, dependency lockfile, `README.md`, source and
`tests/`. Services share files and HTTP, never code.

```
src/
  frontend-app/        Frontend. React pages, components, the API client; tests/ (components), e2e/ (browser)
  api-service/         Backend. FastAPI routes; v2/ holds profile, matching, storylines, stories, odds, live
  data-collector/      Data. GDELT GKG ingestion (also a Cloud Run Job)
  data-processor/      Data and models. Layers 1-3, the live path, and the evaluations behind each layer
  model-training/      Data science. Trains the Jev student on Vertex AI
  ml-workflow/         Data science. Vertex AI pipelines: snapshot, train, evaluate, gate, register
  model-deploy/        Backend. The registered student behind an API
  relevance-tuner/     Data science. Data, teacher labels, tuning and evaluation of the relevance judge
  measure-registry/    Data. The registry behind the measure pages
  forecaster/          Data science. The forecasts on the measure pages
  rag-baseline/        Data science. The milestone 2 baseline, kept for comparison
  deployment/          Infrastructure. The pipeline VM
docs/                  Design, plans and evidence per milestone
.github/workflows/     CI
docker-compose.yml     Every service; profiles "app", "live", "dev", "model", "tuning"
Makefile               make app | live | run | test | ...
```

Inside a service the same split holds. In the API, `routes.py` validates and delegates; `matching.py`, `storylines.py`,
`odds.py` and `playbook.py` are pure functions with no I/O; `stories.py` and `live.py` do the I/O and the model calls.
In the web app, `pages/` are routes, `components/` are shared pieces, `api.ts` is the only place that calls the API
and `types.ts` mirrors its responses.

## 8. Known limits

- The live path runs locally and in Docker. In the cloud only collection is scheduled; the deployed API serves the
  committed export.
- Storylines are grouped by rules on layer 3's fields. A clustering model is in development (PR #24); no method has
  yet been shown to be better on labelled data.
- How likely a storyline's next stage is comes from one month of data: shown as a band against the usual with the band's record, not as a percentage, and only for one week ahead.
- A week cannot be started in the middle: layer 1 keeps a story once per week, so a day needs the week's earlier
  days.

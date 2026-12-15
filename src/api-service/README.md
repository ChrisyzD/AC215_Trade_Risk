# API Service

FastAPI backend for Trade Risk Weekly. It serves the five product surfaces: profile setup, the weekly brief, alerts, the event explorer and the report card. The unit it returns is always an **event** (one policy measure built from many stories over time), never a single article.

The web app calls only `/v2`. In production the API runs on GKE ([src/deployment/k8s](../deployment/k8s/README.md),
deployed by `.github/workflows/deploy.yml`) and serves from the serving bucket (`live`, `official`, `forecasts`,
`links`, `grouping`), falling back to the committed seed baked into its image where the bucket has nothing. See
[seed/README.md](seed/README.md) for which parts of the seed are real and which are synthetic. The earlier Cloud Run
service is deployed only by hand (`deploy/gcp.sh`): see [Cloud Run](#cloud-run).

## Run it

```bash
cd src/api-service
uv sync
uv run api            # http://localhost:8000, interactive docs at /docs
uv run api --check    # print what would be served, then exit
uv run pytest -q
# against a running API, as CI does (skipped without API_URL):
API_URL=http://localhost:8000 uv run --frozen pytest -q tests/test_running_api.py
```

With Docker: `docker compose --profile app up api-service` from the repo root.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `API_PORT`, `API_HOST` | `8000`, `0.0.0.0` | Where the server listens |
| `ALLOWED_ORIGINS` | `http://localhost:3000,http://localhost:5173,http://localhost:8000` | CORS origins for the frontend |
| `GOOGLE_GENAI_USE_VERTEXAI` | unset | `true` sends Gemini calls to Vertex AI, billed to the team's GCP credits. Needs `GOOGLE_CLOUD_PROJECT` and Application Default Credentials. |
| `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` | unset, `global` | The Vertex AI project and location. |
| `GEMINI_API_KEY` | unset | Fallback for teammates without GCP access. Used on its own, or after a failed Vertex AI call. With neither set, a keyword parser runs. |
| `API_ASSUME_ADC` | unset | `1` trusts that credentials exist where they come from a metadata server the API cannot see (a plain Compute Engine VM; `vm.sh` sets it). Otherwise Vertex AI is tried only with a key file, gcloud's ADC file, or on Cloud Run or GKE. |
| `API_GEMINI_TIMEOUT_S` | `20` | Seconds one Gemini or relevance-model call may take. |
| `API_DAY_BUDGET_USD` | `3` | What the API's own model calls (reading a description, judging the news) may cost in one UTC day at list price, kept in memory; past it the rule-based paths answer. Kubernetes sets `1.5` per pod (`k8s/base/api.yaml`). |
| `API_LIVE_DIR`, `API_LIVE_DAYS`, `API_LIVE_CHECK_S` | unset, `7`, `20` | The live feed's folder, the days of stories served, and how often it is looked at. See [The live feed](#the-live-feed-v2live). |
| `API_LIVE_SWAP_WAIT_S` | `1` | A new batch is read and grouped off the request path; the request that notices it waits this many seconds, then gets the stories served before. |
| `API_FORECAST_DIR`, `API_BASE_RATES`, `API_FORECAST_CHECK_S` | unset, `seed/base_rates.json`, `60` | Where `forecast freeze`, `settle` and `land` write (the API only reads it, for the track record and each measure's `landed` line), the base rates forecasts are priced with, and how often the track record looks for new files. See [Forecasts](#forecasts-step-3) and [The track record](#the-track-record-of-the-news-forecasts-step-4). |
| `API_NEWS_MODEL` | `seed/news_model.json` | The fitted news model. Only Q1's weights are read, to order the reported-only news of `POST /v2/official`; no probability from it is served. See [Your measures](#your-measures-post-v2official). |
| `API_BACKTEST` | `seed/backtest.json` | The replay of the rates on the measures page that `GET /v2/track-record/backtest` serves (`scripts/backtest.py` writes it). Rebuild it with `seed/base_rates.json` whenever the record is rebuilt. See [The rates, replayed](#the-rates-replayed). |
| `API_OFFICIAL_DIR`, `API_OFFICIAL_CHECK_S` | unset, `60` | The official record's folder (`<pipeline data>/official`, written by `official-live`) and how often its `manifest.json` is looked at. See [The official record](#the-official-record-v2official). |
| `API_LINKS_DIR`, `API_LINKS_CHECK_S` | unset, `60` | The folder of stored links and how often it is looked at. Unset or empty: the rule linker links every report. See [Links stored once](#links-stored-once). |
| `API_LINKS_JOB`, `API_LINKS_DAY_USD`, `API_LINKS_RUN_CALLS` | unset, `3`, `600` | `1` makes `forecast watch` link new reports first, one Gemini call each on Vertex AI; the UTC day's cap at list price and the calls one run may make. Set for `forecast-live` only: the API reads the store and never writes it. |
| `API_LINKS_MODEL`, `API_LINKS_LOCATION`, `API_LINKS_WORKERS`, `API_LINKS_DAYS` | `gemini-3.8-flash`, `GOOGLE_CLOUD_LOCATION`, `4`, `90` | The job's model and endpoint, calls at a time, and for how many days a report is asked again when the record gives it a new candidate. |
| `API_VERIFY_DIR` | `data/verify` | Where the verify agent writes its runs (`runs/<id>.json`), which link or text each checked (`keys/`) and what each cost (`ledger/<day>/<id>.json`). The only folder the API writes to besides the feedback file; compose mounts `<pipeline data>/verify`. Several processes may share it (the pods on Kubernetes mount one bucket there): no file has two writers. See [Check a report](#check-a-report-the-verify-agent-v2verify). |
| `API_VERIFY_DAY_USD`, `API_VERIFY_DAY_RUNS` | `3`, `200` | The verify agent's own cap per UTC day, read from the ledger, so it holds across restarts; past it `POST /v2/verify` answers 429 `day_cap`. |
| `API_VERIFY_MODEL`, `API_VERIFY_LOCATION` | `gemini-3.8-flash`, `us` | The agent's model and its Vertex AI endpoint. `us` is the multi-region endpoint (10% dearer than `global`): on 2026-12-06 `global` took 2 to 68 s a call with gateway timeouts, `us` 1.4 to 3.4 s. |
| `API_VERIFY_TURNS`, `API_VERIFY_RUN_USD`, `API_VERIFY_RUN_SECONDS` | `8`, `0.25`, `150` | What one run may take: model calls, cost, time. |
| `API_VERIFY_WORKERS`, `API_VERIFY_QUEUE`, `API_VERIFY_REUSE_H` | `2`, `8`, `6` | Runs at a time, runs waiting (more answer 429 `busy`), and for how many hours the same link or text gets the stored answer. |
| `API_VERIFY_COMPARE` | `1` | `0` leaves the report's rate, start and stage beside the record's out of the answer. |
| `API_FETCH_TIMEOUT_S`, `API_FETCH_MAX_BYTES` | `10`, `2000000` | The one page a run may fetch: seconds in all (robots.txt and redirects included) and bytes. |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Model for both calls. Vertex AI has no versioned ids, so each call logs the served `model_version` and a change logs `ALERT gemini model version changed`; `/health` shows the versions seen. |
| `API_SEED_PATH` | `seed/events.jsonl` | Events to serve |
| `API_AS_OF` | unset | Default as-of date. Unset means the Monday after the newest real data in the seed. |
| `DATABASE_URL` | set by compose | Accepted but unused. Postgres replaces the in-memory stores later. |

## Gemini: Vertex AI first, API key as fallback

Every Gemini call goes through `nl._client`, which builds `genai.Client(vertexai=True, project=..., location="global")` when `GOOGLE_GENAI_USE_VERTEXAI=true` and `GOOGLE_CLOUD_PROJECT` are set, and `genai.Client(api_key=...)` otherwise. If a Vertex AI call fails and `GEMINI_API_KEY` is set, the same call is retried with the key. If every backend fails, the keyword parser answers (`parse_method = rules_fallback`). `/health` reports `llm_backend` (`vertex`, `api_key` or null).

**No key files.** Authentication is Application Default Credentials:

- **Laptop:** `gcloud auth application-default login`. Your account needs `roles/aiplatform.user` on the project. In Docker, compose mounts `~/.config/gcloud` read-only and blanks `GOOGLE_APPLICATION_CREDENTIALS`.
- **GCP (Cloud Run, GKE):** the service runs as its own service account with `roles/aiplatform.user` and gets tokens from the metadata server.

A `GOOGLE_APPLICATION_CREDENTIALS` that points at no file (the old `.env.example` placeholder) is ignored with a warning instead of breaking ADC.

One-time project setup. **Not done yet**; it needs someone with project IAM rights:

```bash
PROJECT=dulcet-record-511903-t2
gcloud services enable aiplatform.googleapis.com --project=$PROJECT
gcloud iam service-accounts create trade-risk-gemini --project=$PROJECT \
  --display-name="Trade Risk: Gemini on Vertex AI (api-service, pipeline)"
gcloud projects add-iam-policy-binding $PROJECT \
  --member=serviceAccount:trade-risk-gemini@$PROJECT.iam.gserviceaccount.com --role=roles/aiplatform.user
# each teammate who runs it locally:
gcloud projects add-iam-policy-binding $PROJECT --member=user:<email> --role=roles/aiplatform.user
```

Deploy with `--service-account=trade-risk-gemini@$PROJECT.iam.gserviceaccount.com` (Cloud Run) or Workload Identity (GKE). Never create a key for it.

## Endpoints

Every read takes an optional `as_of` date (`YYYY-MM-DD`) and sees only versions, sources and settlements available by the end of that day.

| Method and path | What it does |
|---|---|
| `GET /health` | Status, seed counts, whether Gemini is on |
| `GET /ready` | Readiness: 503 until the live feed is read and grouped (the first call starts that), then 200 |
| `GET /meta/vocab` | Controlled vocabulary and labels for the UI's dropdowns |
| `POST /profiles/parse` | Plain-language description to a draft profile (`{"text": ...}`) |
| `POST /profiles` | Create a confirmed or draft profile (201) |
| `GET /profiles/{id}`, `PATCH /profiles/{id}` | Read or edit a profile |
| `GET /profiles/{id}/brief` | The Monday brief: `new_or_changed` and `still_watching` |
| `GET /profiles/{id}/alerts` | Serious state changes of matched events; `since` filters by date |
| `GET /events` | Explorer list. Filters: `market`, `implementer`, `instrument_group`, `stage`, `severity`, `direction`, `hs`, `sector`, `q`, `synthetic`; `sort`, `limit`, `offset` |
| `POST /events/search` | Natural-language search. Returns the filters it understood in `interpreted` |
| `GET /events/{id}` | Event page: versions, evidence, merged timeline, GTA link, settlement |
| `GET /report-card` | Settled warnings by market and instrument, calibration against a baseline |

Bad enum values return 422. Unknown profiles and events return 404. Request and response schemas for every endpoint are in the interactive docs at `/docs` (OpenAPI at `/openapi.json`).

## Cloud Run

The API runs as the Cloud Run service `trade-risk-api` in the team project `trade-risk` (`dulcet-record-511903-t2`), region `us-east4`, at **https://trade-risk-api-462709302248.us-east4.run.app**.

It is **public**, so the course staff can reach it: anyone may call it without signing in. [Access](#access) shows how to close it again.

### Configuration

| Setting | Value | Why |
|---|---|---|
| Image | `us-east4-docker.pkg.dev/dulcet-record-511903-t2/trade-risk/api-service:<commit>` | Built from the committed tree for `linux/amd64` and tagged with its commit, so every revision maps to code |
| Instances | min 0, max 1 | Profiles live in process memory, so a second instance would not see them. At zero the service costs nothing; the next request starts a fresh process (about 2 s) with no profiles |
| CPU, memory | 1 vCPU, 512 MiB | One uvicorn worker serving the 80 KB seed from memory |
| Port | 8000 | The image's `API_PORT`; Cloud Run sends requests there |
| Concurrency, timeout | 80 requests per instance, 60 s | Every endpoint answers from memory in milliseconds |
| Runtime account | `trade-risk-api@dulcet-record-511903-t2.iam.gserviceaccount.com`, no roles | The API reads only the seed baked into the image |
| Gemini | Off: no key is set, and `/health` reports `"llm": "rules"` | Profile parsing and search use the keyword parser |

### Deploy and redeploy

Needs Docker running and `gcloud auth login` as a team member who may deploy (a project owner). No key file and no `gcloud auth configure-docker`: the push hands registry auth to gcloud for that one command.

```bash
cd src/api-service
deploy/gcp.sh build    # build the committed tree for linux/amd64, push api-service:<commit sha>
deploy/gcp.sh deploy   # new revision with that image; traffic moves to it once it starts
deploy/gcp.sh status   # URL, who may call it, serving revision and image
deploy/gcp.sh smoke    # curl /health, /profiles/parse and /events; prints each command and response
```

To redeploy a change, commit it, then run `build` and `deploy` again. `build` refuses uncommitted changes to the image's files and never overwrites a tag. A deploy never changes who may call the service. `DRY_RUN=1` prints the commands that change GCP instead of running them. To roll back: `TAG=<older sha> deploy/gcp.sh deploy`.

The first deploy creates the runtime account. If it then fails with `Permission 'iam.serviceaccounts.actAs' denied`, IAM has not propagated the new account yet: run `deploy` again a minute later.

### Access

| Command | Effect |
|---|---|
| `deploy/gcp.sh grant <email>` | One Google account may call the service, e.g. our TF |
| `deploy/gcp.sh public` | Anyone may call it (`allUsers` gets `roles/run.invoker`) |
| `deploy/gcp.sh private` | Undoes `public`; accounts granted one by one keep their access |

While the service is private, send an identity token: `curl -H "Authorization: Bearer $(gcloud auth print-identity-token)" <url>/health`. For a browser and `/docs`, `gcloud run services proxy trade-risk-api --region us-east4 --project dulcet-record-511903-t2` serves it on http://localhost:8080 with your credentials.

### Example requests

```bash
URL=https://trade-risk-api-462709302248.us-east4.run.app
```

Health:

```bash
curl $URL/health
```

```json
{"status": "ok", "version": "0.1.0",
 "seed": {"file": "events.jsonl", "events": 30, "baseline_events": 21, "synthetic_events": 9,
          "data_through": "2026-10-18", "default_as_of": "2026-10-19", "loaded_at": "2026-11-12T00:23:10.152278+00:00"},
 "llm": "rules", "database": "unused"}
```

A plain-language description to a draft profile:

```bash
curl -X POST -H 'Content-Type: application/json' \
  -d '{"text": "We import flat-rolled steel from China, HS 7208"}' $URL/profiles/parse
```

```json
{"role": "importer", "home_market": "US", "counterpart_countries": ["CN"],
 "hs_codes": [{"code": "7208", "label": "Flat-rolled steel", "sector": "metals"}], "sectors": ["metals"],
 "raw_text": "We import flat-rolled steel from China, HS 7208", "parse_method": "rules",
 "notes": ["Home market not stated, so we assumed the US."]}
```

Confirm the profile (201, with its `profile_id`), then read its weekly brief:

```bash
curl -X POST -H 'Content-Type: application/json' \
  -d '{"role": "importer", "home_market": "US", "counterpart_countries": ["CN"], "hs_codes": [{"code": "7208"}], "confirmed": true}' \
  $URL/profiles
curl $URL/profiles/pf-6393f244957a/brief
```

```json
{"profile_id": "pf-6393f244957a", "as_of": "2026-10-19", "window_start": "2026-10-12", "window_end": "2026-10-18",
 "new_or_changed": [],
 "still_watching": [{"event": {"event_id": "ev-cadd59270276", "stage": "in_force", "prob_in_force_within_8w": 0.98, "...": "..."},
                     "match": {"relevance": "direct", "reasons": ["United States is your home market", "covers goods from China", "products not identified in the sources"]},
                     "action": {"code": "check_landed_cost", "title": "Check landed cost"},
                     "evidence": ["..."]}],
 "counts": {"matched": 1, "new": 0, "changed": 0, "watching": 1}}
```

Profile ids last until the instance stops; after a cold start, create the profile again. Explorer list, filtered:

```bash
curl "$URL/events?implementer=GB&limit=1"
```

```json
{"items": [{"event_id": "ev-fff3b7530410", "title": "United Kingdom: trade defence duties on electric vehicles from China",
            "stage": "rumor", "severity": "low", "prob_in_force_within_8w": 0.05, "...": "..."}],
 "total": 6, "limit": 1, "offset": 0, "as_of": "2026-10-19"}
```

### Monitoring and logs

Cloud Run sends two kinds of entries to Cloud Logging, kept 30 days:

- **One request log per call**: method, URL, status, latency and size. 2xx are `INFO`, 4xx `WARNING` (e.g. 404 for an unknown profile), 5xx `ERROR`.
- **The container's output**: uvicorn's start-up and access lines, and the API's own warnings, e.g. `Gemini profile parse failed, using rules`.

```bash
deploy/gcp.sh logs                          # newest 30 entries of the past hour
FRESHNESS=1d ERRORS=1 deploy/gcp.sh logs    # errors and 5xx only, past day
```

In the Logs Explorer the same entries are `resource.type="cloud_run_revision" AND resource.labels.service_name="trade-risk-api"`. The service's **Metrics** tab in the Cloud Run console charts request count by status, latency percentiles, instance count, CPU and memory.

### Cost

Billed only while it handles a request, on at most one instance, so idle costs nothing and a burst of traffic is capped. Public means anyone can send requests: the one-instance cap bounds what that can cost, and `deploy/gcp.sh private` closes the service. The images in Artifact Registry cost cents a month. To remove the service: `gcloud run services delete trade-risk-api --region us-east4 --project dulcet-record-511903-t2`.

## Data model

- **Event**: the measure's fixed fields (implementer, affected markets, instrument group, direction, products as HS codes and sectors) plus its versions, evidence, GTA link and settlement.
- **EventVersion**: the event's state on one as-of date: stage, severity, probability of being in force within 8 weeks, effective date, summary. Versions are immutable; a change is a new version.
- **EvidenceItem**: one news source, with the time GDELT made it available.
- **Profile**: role, home market, partner countries, HS codes with labels, derived sectors. Profiles live in process memory, so they reset on restart and the server runs one worker.
- **Alert** here means the profile-facing notification. The baseline's `Alert` is one model judgment, which is an `EventVersion` in this service.

## Product rules

**Matching.** A hard geography gate, then a product check.
- An importer matches import-side measures by its home market that cover its partner countries (direct), and export-side measures by a partner country (indirect).
- An exporter matches import-side measures by a partner country that cover its home market (direct), and export-side measures by its home market (indirect).
- Products match on HS prefix overlap, then on sector. A measure on all goods always matches. Clearly different products exclude the event.
- Score = product × relevance × severity × (0.4 + 0.6 × probability), with probability 1 once in force.

**Brief.** Published on the Monday on or before `as_of`, covering the previous Monday to Sunday. An event is *new* if first seen that week. It is *changed* if, compared with its last version before the week, the stage moved, the probability moved by 0.10 or more, the effective date changed, or the severity changed. Everything else matched is *still watching*. Settled events and events past their 8-week horizon drop out.

**Alerts.** One per (event, version, trigger). Triggers: first seen already passed or in force; stage advanced; stage reverted; effective date within 14 days, newly so; probability crossed 50% upwards. Severity alone, new wording or new sources never trigger. Alert ids are hashes, so a published alert never changes.

**Impact channel and suggested action** come from rule tables in `actions.py`, keyed on instrument, direction, stage and which side of the user's trade is hit. No free LLM text.

**Report card.** A warning is one published version of a settled event. Per the calibration rule, only warnings issued at the rumor or proposal stage count. A warning materialized if the measure was in force by its 8-week horizon. The baseline is a fixed prior by stage. Every settled event in the seed is synthetic, so the response always carries `demo_data: true`.

## v2: the measure-centred app (`/v2`)

The web app uses only these routes. They serve `seed/measures.json.gz` (override with `API_MEASURES_PATH`), the
forecaster's app export: the 142 US AD/CVD cases of the measure registry, every Monday's **out-of-fold** forecast
from two hazard models (each year 2020-2024 forecast by models fitted only on rows that closed before it), the full
P(in force by date) curve for 52 weeks, and every ITC and Commerce notice with the time it became known. Rebuild it
with `make app-data` (in Docker). Code: `src/trade_risk_api/v2/`.

| Method and path | What it does |
|---|---|
| `GET /v2/meta` | Data window (ends 2024-12-30; later dates return 422, 2025 is sealed), models, the worked example (a sentence that draws both trade-policy and disruption news) |
| `POST /v2/profile/parse` | `{text, order_text, as_of}` to a draft profile: origins, products with HS, order date or lead time. Each item has `from`, the words it was read from. Gemini when configured (`method: "gemini"`), rules otherwise |
| `POST /v2/profile/preview` | `{profile, as_of, skip}`: the open measures this draft would show, and at most two questions whose answers would change them (which product under a shared HS heading, which origins, when the order lands), each option with a patch the client applies |
| `POST /v2/brief` | `{profile, as_of}`: `changed` (ranked), `watching`, `settled` (last 4 weeks), track-record note |
| `POST /v2/alerts` | Steps taken, 50% crossed before the order, next step due within 14 days, took effect; last `weeks` Mondays |
| `GET /v2/measures` | Explore: `q`, `country`, `hs`, `status` (`active`, `news_only`, `in_force`, `ended`) |
| `POST /v2/measures/search` | Plain-language search, read by rules; `interpreted` says what was understood |
| `GET`/`POST /v2/measures/{id}` | The measure page, optionally for a profile: steps, curve, why, evidence, history, calibration, settlement |
| `GET /v2/track-record` | The duty cases' backtest: calibration (main, second opinion, stage-duration baseline), log loss and Brier, by type, settled warnings |
| `GET /v2/track-record/news` | The news forecasts' track record, live: per question issued, settled and not yet due, by probability range beside the baselines, and each forecast with its outcome and documents. `question`, `outcome`, `limit` (at most 100), `offset`. See [below](#the-track-record-of-the-news-forecasts-step-4). |
| `GET /v2/track-record/backtest` | The rates on the measures page, replayed over the official record since January 2025: per window, the forecasts given a rate by probability range and how many came true, their Brier score beside three simple answers, how early, and each measure with what would have been said. `came`, `group`, `limit` (at most 100), `offset` page the measures |
| `GET /v2/countries` | Origins in the cases, for the profile editor |
| `POST /v2/profile/read` | `{text, order_text}`: the matching profile from the user's side: `home`, `buys` (goods, HS-4 headings, `from` countries, `use`: input or resale), `sells` (goods, `to` markets, home included when sold at home), `horizon`, `role` (derived), each item with the words it came from |
| `POST /v2/stories` | `{profile, matching, text, limit, show_none}`: one item per event (or per storyline, see [Event cards](#event-cards-and-their-membership); `unit` says which) that touches the user's lanes, judged by the fine-tuned relevance model: `relevance`, `urgency`, `touches`, `why`, `match` (lane, channel, sign, reason), `storyline` (events, stages, `official`: the measures it is linked to, `questions`, `history`), `consider` (a trader's checks), `similar` reports. `matching` (from `/v2/profile/read`) decides the lanes when given. `method: "rules"` when the endpoint is unset or does not answer |
| `POST /v2/explain` | `{text}`: one query taken apart for the how-it-works page: the matching profile, its lanes, the stories that touch them and how, every model call with its input and answer, the result |
| `POST /v2/stories/feedback` | `{story_id, verdict, profile, text, shown}`, verdict `useful`, `not_relevant` or `already_knew`: appended to `API_FEEDBACK_PATH` with the exact input the model saw (204) |
| `GET /v2/events/{event_id}/summary` | What one event of the served stories is and what its closest linked events add, each sentence citing its events and reports; a deterministic timeline when the model is off or fails (`v2/summaries.py`). 404 when the event is not in the stories served now |
| `GET /v2/official` | The official record: US measures from 2025 on, each with its stage, dates and a timeline of linked documents, most recently active first. Filters `instrument`, `country` (also keeps measures on all trading partners), `stage` (`proposal`, `passed`, `in_force`), `status` (`active`, `ended`), `q` (title words); `limit`, `offset`. `facets` count the instruments and stages. Each measure as the record holds it, with its dates (below), `landed` and `read` (what a model read from its documents, shown beside the rules' values). `source: "none"` when no record is built |
| `POST /v2/official/alerts` | The alerts the official record raised for the user's goods over the last `weeks` (12; 1 to 52), the newest first: a first document, a new step, a start date set or changed, a CBP message, each with its documents and the news that followed. Body: a profile, as `/v2/stories` takes it. See [Alerts from the record](#alerts-from-the-record-post-v2officialalerts) |
| `GET /v2/official/{measure_id}` | One measure of the official record, by id or by an alias (an AD/CVD case's USITC number), with `landed` and `read` |
| `GET /v2/verify` | Whether the verify agent can run here (the record is built and Gemini is reachable), today's runs and cost against its daily cap, and the limits on a pasted text. See [Check a report](#check-a-report-the-verify-agent-v2verify) |
| `POST /v2/verify` | Start a check of one report against the official record: `{url}`, `{text, title}` or `{report_id}` (a report of the feed); `force` checks again though a recent answer is stored. 202 `{run, reused}`. A refusal is an HTTP error whose `detail` is `{code, message}`: `not_url`, `private_address`, `too_short`, `too_long` (400), `day_cap`, `busy` (429), `no_record`, `no_model` (503) |
| `GET /v2/verify/{run_id}` | The run as it stands: `queued`, `running` (its `steps` so far), `done` (its `result`) or `failed` (its `error`, `{code, message}`) |

Profiles are not stored: the client sends its profile with each request. Rules: an importer into the US matches a case
if an origin is one of the case's countries and a product shares an HS prefix or all its words with the case's
product; a product with `match: "name"` (named like a case product, or picked from a question) matches on its words
only. `follow` and `mute` (case ids) override the match either way. Gemini's reading is checked: quotes not in the text
are dropped, HS codes must be real headings, dates must fall within two years of `as_of`
(`v2/profile.py`, `v2/onboard.py`). The seven steps, their plain words and the statutory timing used for "next, around mid-October" are in
`v2/process.py`; the suggested actions are a rule table in `v2/views.py` (`action`). Everything is point in time:
records, news, forecasts and outcomes known after the end of `as_of` are never returned, and the track record counts
only forecasts whose 8 weeks had passed by `as_of`.

## News for you: the fine-tuned relevance model (`/v2/stories`)

The stories are the last days of layer 3's GDELT output, exported by the relevance tuner
(`tuner export` writes `seed/stories.jsonl.gz`). Each row carries its card exactly as the model was tuned to read it,
and the first line carries the model's instruction, so only the user is rendered here (`v2/stories.py`,
`User.render`, checked against the tuner's format in `tests/test_stories.py`). One request:

1. finds the stories that touch one of the user's lanes (`v2/matching.py`, [docs/matching/SPEC.md](../../docs/matching/SPEC.md)):
   the goods must match (HS-4, product words, HS-2, sector, all goods) and the direction must hold (who implements,
   whom it hits, on which side of the user's trade; for disruptions, a lane's end or a chokepoint on its sea route);
   no model call. On the tuner's unbiased random pairs this recalls 91% of what the teacher calls relevant (the old
   overlap score: 24.5%; `scripts/recall_eval.py`);
2. keeps one story per event (or per storyline; see [Event cards](#event-cards-and-their-membership)) and the
   `RELEVANCE_SHORTLIST` (60) strongest: direct first, closest goods, newest;
3. asks the tuned `gemini-3.1-flash-lite` on its Vertex AI endpoint (`RELEVANCE_ENDPOINT`, on the multi-region `us`
   endpoint) about each, 8 at a time; answers are cached in memory by their full input;
4. drops `none`, puts direct before indirect and high urgency first, and adds where the storyline stands: the
   official measures it is linked to (`official`, [below](#linking-storylines-to-the-record)), whose stage the card
   takes, else the stage two of its reports confirm (`v2/odds.py`, `confirmed`); what may happen next
   (`questions`, [Forecasts](#forecasts-step-3)); and what a trader would check (`v2/playbook.py`). The one-week
   odds of the next stage that cards showed before step 3 (`seed/odds.json`) were removed in step 7 of
   [PLAN.md](../../docs/official-verification/PLAN.md).

A cold request takes about 5 s; a repeated one is served from the cache. A failed call skips that story; if every
call fails, the matched stories are returned with a `note`. Reading the profile is scored by `scripts/parse_eval.py`
on `tests/eval/profiles_eval.jsonl` (0.993 with Gemini, 0.635 on the rule-based fallback). How the model was trained and how it scores against the teacher
is in [src/relevance-tuner](../relevance-tuner/README.md).

| Setting | Default | |
|---|---|---|
| `RELEVANCE_ENDPOINT` | unset (compose sets the team's endpoint) | `projects/<n>/locations/us/endpoints/<id>` |
| `RELEVANCE_LOCATION`, `RELEVANCE_BASE_URL` | `us`, `https://aiplatform.us.rep.googleapis.com` | where tuned models are served |
| `RELEVANCE_SHORTLIST`, `RELEVANCE_CONCURRENCY` | 60, 8 | stories judged per request, calls in flight |
| `API_STORIES_PATH` | `seed/stories.jsonl.gz` | the tuner's export |
| `API_FEEDBACK_PATH` | `data/story_feedback.jsonl` | users' reactions, the next round's real labels |

### Event cards and their membership

Which story belongs to which event is decided by the event-clustering job (BGE, `bge-pretrained`), not by the API.
`v2/membership.py` reads its `event-membership-v1` export: `API_EVENT_MEMBERSHIP_PATH` names either the file itself or
a grouping root published by the event pipeline ([src/event-pipeline](../event-pipeline/README.md)), whose
`CURRENT.json` names the file and its SHA-256. The pointer is looked at every `API_EVENT_MEMBERSHIP_CHECK_S` (20)
seconds; a new version is served without a restart. A later version that cannot be read, fails its hash or matches
none of the served stories is refused and the last good one stays (`status` "stale"). With no path, or before a
readable version exists, there is no membership and every story is its own event; rules never stand in for it.

`v2/storylines.py` builds the events from that membership (a story without a mention is a single-story event) and
links related events into storylines with the milestone-4 relation rules, which never change membership. With
`API_NEWS_UNIT` (`event`, the default) `/v2/stories` returns one card per event in `items` and the stories no event
holds in `others` ("other relevant news"); while no membership is served it falls back to one card per storyline.
`unit` in the answer says which was used; `API_NEWS_UNIT=storyline` keeps storyline cards.

| Setting | Default | |
|---|---|---|
| `API_EVENT_MEMBERSHIP_PATH`, `API_EVENT_MEMBERSHIP_CHECK_S` | unset, `20` | the membership file or grouping root, and how often its pointer is looked at |
| `API_NEWS_UNIT` | `event` | what a card is: `event` or `storyline` |
| `API_STORYLINE_SUMMARY_LLM`, `API_SUMMARY_CACHE_DIR` | unset, `<tmp>/trade-risk-summaries` | `1` lets Gemini write `/v2/events/{id}/summary` (otherwise a timeline); where written summaries are cached |

## The live feed (`/v2/live`)

With `API_LIVE_DIR` set to the folder the processor's live path writes (`<processor data>/live`, see
[data-processor](../data-processor/README.md#live-after-each-15-minute-batch)), `/v2/stories` serves the last
`API_LIVE_DAYS` (7) days of live stories instead of the committed export. The API looks at `LATEST.json` every
`API_LIVE_CHECK_S` (20) seconds and reads the stories again when it has changed, so a new batch is served without a
restart. Unset, or before the first batch, the export is served and responses say `"source": "seed"`.

`GET /v2/live?batches=8`, or `POST /v2/live` with a profile, returns where the feed stands and what its last batches
changed:

- `latest`: the newest batch, its age, and `delay_seconds`, the time from the batch's own timestamp to its stories
  being readable (GDELT's publishing delay, the collector and the three layers).
- `batches`: per batch, what it held at each layer and the storylines its new reports started or joined, each with
  its stage before and after the batch and, with a profile, the lane it lands on (rules; no model call).

The web app shows this above the news: how fresh it is, what the last batches changed, and it asks for the stories
again when a new batch arrives. Tests: `tests/test_live.py`.

## The official record (`/v2/official`)

With `API_OFFICIAL_DIR` set to the folder `registry official-build` writes (`<pipeline data>/official`, see
[measure-registry](../measure-registry/README.md#official-record-2025-on)), `/v2/official` serves its `measures.json`:
every US trade measure from 2025 on that the Federal Register, the White House, CBP and the USITC show, built by rules
from those documents alone (no news; a model's readings are set beside the rules' values, below). The API looks at
`manifest.json`, which each build writes last, every
`API_OFFICIAL_CHECK_S` (60) seconds and reads the measures again when it has changed, so the hourly rebuild is served
without a restart. Unset, or before the first build, the endpoints answer `"source": "none"` with no items.

The web app shows it on Explore, as the default list ("Official record, 2025 on"); the 2018-2024 duty cases are the
other list (`/explore?list=duty`). Tests: `tests/test_official.py`.

**A measure's dates** (step 3 of [PLAN_V2.md](../../docs/official-verification/PLAN_V2.md); the registry's rules:
[The next official date](../measure-registry/README.md#the-next-official-date)). Every measure the API shows as it
stands (the list, one measure, the first page's rows and cases, a card's links, a Check a report answer) carries
them, read for the moment it is shown at (`View.public`, from the registry's `dates` with `known_at`, `closed_at` and
`due_until`); `GET /v2/official` gives them as the record holds them at its build:

| Field | Meaning | Example |
|---|---|---|
| `next_date`, `next_date_kind`, `next_date_label` | the next official date still ahead: a determination due, a vote, a hearing, a comment deadline, the scheduled start or end | `2027-01-13T23:59:00+00:00`, `commerce_preliminary`, "Commerce's preliminary determination due" |
| `due_date`, `due_date_kind`, `due_date_label`, `due_date_note`, `due_until` | a determination's day is over and no notice is printed yet, inside the grace in which it may still be printed (8 days for Commerce, 9 for the USITC) | `2026-12-04T12:00:00+00:00`, `itc_determination`, "USITC determination due", "no notice printed yet", `2026-12-13T12:00:00+00:00` |
| `passed_date`, `passed_date_kind`, `passed_date_label` | the latest official date whose day is over with no document since (and past any grace), for a measure not in force: shown as passed, not dropped | "comments closed" |

All are null where the record has none, and for a measure in force or ended no date is due or passed. `landed` is
the line of [Announced against decided](#announced-against-decided).

**What a model read from the documents: `read`** (step 5 of
[PLAN_READING.md](../../docs/official-verification/PLAN_READING.md); the registry's side:
[The model's readings in the record](../measure-registry/README.md#the-models-readings-in-the-record-step-5-built-2026-12-09-in-dataofficial-since-2026-12-10)).
The registry sets a model's rates, countries and dates beside the rules' on each measure (`read`), where the rules
read none in a document. `official.read_shown` shapes them for the pages. It is display only: matching, alerts,
`next_date`, the linker, forecasts and settlement read the rules' fields alone, and a test runs them on the same
record with and without the readings (`tests/test_official_read.py`).

`read` is null without a reading, else it has:

- `read_by: "model"`, the model, the prompt and its fingerprint;
- `rates` (`rate`, `status`, `applies_to`, `applies_to_kind`) and `countries` (`country`, ISO). Each value, and each
  date below, also has `quote`, `doc_id`, `date_of_document`, `measure_id`, `source_label`, `url` and `read_by`;
- `dates` (`kind`, `date`, `time`, `what`), what a reader plans by: `ahead` (every kind from the view's day on,
  soonest first; none once the measure has ended), `starts` (effective, in-transit cutoff) and `ends` before it,
  newest first, and `more`, how many other dates are left out;
- `review`: the fields where the model read other values than the rules in a document; the rules' stand.

It is read for the moment shown, from the documents public then. It appears:

- on every measure of `GET /v2/official`, list and one. This is the shaped block: the record's own, with `held` and
  `elsewhere`, stays in `measures.json`;
- on every row of `POST /v2/official`. A row of AD/CVD cases has one block for all its cases, each value naming
  its case;
- on every alert, as of its moment;
- on each of a card's `official.links`;
- on the measures of a Check a report answer, but not in the agent's tools, which are unchanged.

The page's hand-over: [HANDOVER_READING.md](../../docs/official-verification/HANDOVER_READING.md).

### Your measures (`POST /v2/official`)

Step 2 of [docs/official-verification/PLAN_V2.md](../../docs/official-verification/PLAN_V2.md): the first page starts
from the official measures on the user's goods, not from the news. The body is a profile, as `/v2/stories` takes it
(`matching`, `profile` or `text`). The answer (`v2/user_measures.py`, rules only):

- `in_process`: measures proposed or decided and not yet in force, the nearest next official date first.
- `in_force`: measures in force, the most recently changed first. Ended measures are not listed.
- Each measure is listed whether or not any news is about it. It carries what `/v2/official` gives, as it stood at the
  page's time, plus `match` (the lane it meets and how: `hs4` a heading on its own list, `hs4_shared` on a document it
  shares with other measures, `words` its product names the good, `unstated` the record reads no goods for it, so it
  is matched on country and legal basis), `cbp` (CBP's message that the duties are collected, when the record holds
  one), `storylines` (the news about it, next point) and `landed` (what was announced against what was decided, or
  null: [below](#announced-against-decided)).
- **The news under a measure** (`storylines`, 2026-12-13). A row is one of the news page's cards: an event of the
  event pipeline (`v2/storylines.py`, its primary members), or a storyline while no event grouping is served
  (`user_measures.unit`). It is listed when one of its reports links to the measure (`official.link`, each report on
  its own evidence), and it is told by those reports alone: `reports` and `sources_n` count the reports that link,
  `latest` lists the newest three of them, `group_reports` says how many reports the card holds in all. The rows
  with the most linked reports come first; `storyline` is the card's id, so the page hangs the card under the
  measure. A card's other reports are not listed: on 2026-12-13 the event grouping's largest storyline (1,475
  reports, 320 events) held a report on each of 26 measures and stood as the first row under all of them. Blind
  labels on that day's feed: of the reports listed under a measure, 48 of 272 were about it with storyline rows
  and 86 of 177 with these; the rest of the error was the rule linker's, on reports the linking job had not
  answered yet (once it had, that evening: 98 listed, 80 of the 85 a labeller read right) (`scripts/events_reading.py`,
  [tests/eval/links/README.md](tests/eval/links/README.md#the-news-under-a-measure-by-event-a-blind-reading-2026-12-13-scriptsevents_readingpy)).
- Words are matched only against the product of a Section 232 action, a safeguard or an antidumping or countervailing
  case, never against a title (decided 2026-12-05: the Section 338 actions "... With Respect to Motor Vehicles"
  matched "auto parts", and their duty list has no heading of auto parts). So a measure of another legal basis whose
  headings the record does not read is listed for nobody; the six Section 338 actions on Canada are in that state.
- Antidumping and countervailing cases on the same product are one row: the case with the nearest next date leads
  it, `cases` says where each stands (its stage, its own dates as above, its `landed` and its `questions`), and the
  row carries every case's countries, lanes, documents and news. `total` counts rows, `measures` the measures they
  hold.
- `questions`: what happens next, for a measure in process (and each case of a row); `[]` for one in force. Q2 at 8
  and 12 weeks, priced as a card's Q2 is, from the base rates (step 6's model for antidumping and countervailing cases
  failed its sealed test), and shown as a card shows it (`forecast.shown`, [Forecasts](#forecasts-step-3)): `step`
  (where the measure stands, in the words of the base rate's cell: "Section 232 measure proposed, no start set"),
  `said` (a fact about past measures: "13 measures have stood at this step since 2025; in 33 of their 559 weeks there,
  the measure was in force within 8 weeks.") and `enough`. The base rate counts measure-weeks: `m` is how many
  measures, `n` the weeks they stood at that step, `k` the weeks from which the measure was in force within the
  window. Where fewer than 10 past measures stood there (`forecast.Q2_ENOUGH`), no rate is shown: `p`, `word` and
  `priced_by` are null and `said` is "9 measures have stood at this step since 2025: too few to give a rate (at least
  10 are needed)." A measure with no news says "In force by", not "Duties collected by".
- `unconfirmed`: the user's cards about a US measure (the same shortlist the news page reads, so events while an
  event grouping is served) that link to no official measure. One whose reports state a duty rate or have reached a
  formal proposal comes first, then the higher score of the news model's Q1 (`API_NEWS_MODEL`). The score orders
  the list and is not returned. `storyline` is the card's id here too.
- A measure meets a lane on the side of the border its legal basis works on (export controls: lanes out of the US;
  every other basis: lanes into the US), the country, and the goods. A measure that names its goods, none of them the
  user's, is not matched: that includes a title that ends "With Respect to Dairy".
- The measures are read as of the feed's newest report, as the cards are; when a live feed is behind the record, as
  of the record's own time. Without a record: `"source": "none"` and empty lists.

Tests: `tests/test_user_measures.py`.

### Alerts from the record (`POST /v2/official/alerts`)

Step 5 of [docs/official-verification/PLAN_V2.md](../../docs/official-verification/PLAN_V2.md): an alert is raised
by the official record, not by a storyline changing state. The body is a profile, as `POST /v2/official` takes it,
with `weeks` (12) and `limit` (100). The answer (`v2/record_alerts.py`, rules only) lists the alerts of the weeks
before the page's time, the newest first.

- **One alert per measure and moment**: the time one of its documents was published, or the time its documents say
  it starts or ends. It is raised when the moment brought one of `kinds`:
  - `first_document`: the measure's first official document;
  - `step`: it moved on, and `step` says where to: `passed` (decided), `in_force`, `ended`, and for an antidumping
    or countervailing case `preliminary` (Commerce's preliminary determination) and `itc_final` (the ITC's final
    vote), the steps the forecast of "duties collected" reads. A start or an end reached on the date the documents
    state has no document of its own: `by_date` is true and `documents` holds the one that states the date;
  - `start_date`: its documents state a start, still ahead then, that they did not state before (`start`, and
    `start_before` when it moved);
  - `cbp`: a CBP message to the trade (CSMS) about it. A message that names countries, none of them a partner on
    the user's lanes, is not theirs (a quota bulletin for another country);
  - `goods`: its documents now cover the user's goods and did not before, so the measure became theirs with it.
- Any other document raises no alert: a postponement, a hearing notice, a correction, a step published a second
  time. `quiet` counts them.
- **For whom.** The measure, as it stood at that moment, meets one of the user's lanes
  ([as on the first page](#your-measures-post-v2official), read at the alert's own time). So an alert is raised
  with what was public then, and a later document neither adds nor removes one. `row` is the measure's row on the
  first page when it is listed there now (null once it has ended or its documents name other goods).
- **One alert, several measures.** Measures that share the moment and a document raise one alert (one CBP message
  about three of the user's measures), and so do antidumping and countervailing cases on the same product.
  `measures` says what the moment brought to each. The alert's own fields are those of the measure that moved
  furthest; `title` is the measure's, the product's for cases on one product, or null for different measures.
- **The news after it.** `news`: the reports `official.link` ties to the measure, each on its own evidence, that
  came after the alert, each under the latest alert before it, the newest three listed (`storylines` counts the
  cards they belong to). A report that only shares a storyline with such a report is not listed (2026-12-13, as on
  the first page). With a live feed they are added as they arrive. The alerts are the same with no news at all.
- Each alert also says how the measure meets the user's trade (`match`, `also`, as on the first page). Without a
  record: `"source": "none"` and no items.

Nothing is stored: the list is computed from the record on each request, which is a pure function of the record,
the profile and the time, so the same alert comes back as long as the record keeps the document. Nothing is sent
either (no email, no push). Tests: `tests/test_record_alerts.py`.

### Linking storylines to the record

Step 2 of [docs/official-verification/PLAN.md](../../docs/official-verification/PLAN.md). `official.link(reports,
record, as_of)` gives the official measures a storyline is about, best first, or none (the storyline is news-only).
It is rules, no model, and a pure function of the reports, the record and the time: it reads only the reports seen
by `as_of` and the documents public by then (`official.view`, from each timeline entry's own date, countries, HS
headings and duty rates; the goods follow the registry's running list: a shared document's `hs4_own` joins the
measure's own headings and `hs4_removed` leaves them), so the card, forecasting (step 3) and a replay of past days
(step 6) call the same function.
The storyline grouping is taken as given.

One rule stands over the others (the team's decision of 2026-12-02): **a link rests on evidence in the report itself,
never on timing or context.** Each policy report with the US among its implementers is scored against every measure
visible then, on: the law it names, when a measure carries that law out ("the Russia sanctions bill"; a report on a
bill links to nothing else); the legal basis it names, or layer 3's instrument (dumping is the AD case, subsidies the
CVD case); its affected countries; its goods (an HS heading, worth more the fewer the measure lists, and product
words); the rarer words it shares with the measure's own title; a duty rate it states that the measure's documents
set; and a date it states that is the measure's. Another basis named, other countries, or a measure ended long before
rule a measure out; so does having nothing but countries to go on. A report links to the measures scoring at least
`THRESHOLD` and within `MARGIN` of its best; of one legal basis only those whose own name it uses best (steel does not
link aluminum); a rate or a date alone only when it singles out one measure. A report that layer 3 reads as about a
trade agreement (its talks, its review, a deal) and that names no law and no legal basis links to a measure on
countries only by an HS heading, the day of one of its steps or a rate no other measure sets (step 6 of PLAN_V2.md:
reports on the USMCA review were tied to the Section 338 duties on Canada by a country and goods). A storyline links
to every measure one of its reports links to, with how many support it.

- **The card** (`stories._line`): a thread about a US measure carries `official` (its linked measures, at most three,
  each with its stage, dates and newest documents, and how many more), and its `stage` is the best link's official
  stage (`stage_source: "official"`; the reports' own is `reported_stage`). With no link, `official.links` is empty
  and the page says no official document is linked yet. The old one-week bands are dropped where the record has
  already reached the stage they would forecast. Threads about other governments' measures, and disruptions, carry
  `official: null`.
- **`/v2/live`**: each batch also lists what the official record gained in its window (`official`): a document, or
  the start of duties, on a US measure that a storyline in the feed is about or that moves the measure's stage, with
  the stage before and after and those storylines.
- **Evaluation**: `uv run python scripts/links_eval.py [--set tune,dev,test,dev2|test2] [--sweep] [--errors]
  [--strata]` scores it against blind reference labels in `tests/eval/links/` (README there: the sets, the labelling
  rounds, every change tried). On the first test set (60 storylines never used in development, scored once on
  2026-12-02): precision 0.69, recall 0.69 over (storyline, measure) pairs, 0.82 and 0.73 over single report links;
  the linked-or-not verdict is right for 83% of storylines. On the second (`test2`, 60 storylines of the backfill's
  fitting weeks, drawn by what the linker did with them, scored once on 2026-12-05 for step 6's rule): 0.67 and 0.77
  over pairs, weighted to all storylines 0.60 and 0.69; 0.82 and 0.76 over report links; verdict right 87%. The rule
  changed none of its links. `scripts/links_explore.py` measures one rule at a time on the development sets. Tests:
  `tests/test_links.py`, `tests/test_links_eval.py` (the development scores held as a floor).
- **A change of the record, not of the linker** (2026-12-12, the duty rates the registry's rules read):
  `scripts/links_diff.py --before DIR --after DIR --stories FILE --out DIR` links every report against two builds
  of the record and lists the links that go and come; `scripts/links_eval.py change [--errors]` scores them on the
  third label round (`test3`, every report with a changed link). 227 links go and 44 come over the 16 backfilled
  weeks; on the 267 labelled reports precision goes from 0.51 to 0.91 and recall from 0.66 to 0.72 (249 links
  better, 21 worse; scored once). Those figures hold on the reports the change touches, not on the linker as a
  whole.

### Links stored once

Built 2026-12-12, **off by default** (`API_LINKS_JOB` unset) and on on the pipeline VM since 2026-12-13: steps 1 to
5 of [`PLAN_LINKS.md`](../../docs/official-verification/PLAN_LINKS.md). It serves the LLM linker that
`tests/eval/links` scored once on its two test sets (storyline pairs: precision 0.87 to 0.91, recall 0.80 to 0.86,
against the rules' 0.67 to 0.71 and 0.69 to 0.77).

- **The job** (`v2/links.py`; `python -m trade_risk_api.v2.links run | status | sample | tally`). The first step
  of `forecast watch` where `API_LINKS_JOB=1`. For each US-policy report of the feed with no answer yet: the rules'
  shortlist (`verify.shortlist`, at most 12 measures) and one Gemini call on Vertex AI, the same instructions and
  text as the experiment. The answer is one appended line in `<links>/lines/<day>.jsonl`; a report with no candidate
  gets a line and no call. The job remembers each report for 90 days (`<links>/reports/`) and asks again only when
  the record gives it a candidate it was never shown, as the record stood when that measure got its first document.
- **The budget.** `API_LINKS_DAY_USD` (USD 3) per UTC day from `<links>/ledger.jsonl`, and `API_LINKS_RUN_CALLS`
  a run; the newest reports first, the rest wait. Expected: about USD 1 to 1.5 a day (145 calls a day on arrival
  at USD 0.006 to 0.007, re-asks about half again); prices double on 2027-01-01.
- **Reading** (`v2/link_store.py`, `official.link`). Per report, the answer asked last among those that rest on
  nothing later than `as_of` (a line's `as_of` is the report's time or its candidates' newest document, whichever
  is later); an answer that names no measure stands; a report with no such line is linked by the rules. Each link
  carries `by`: `model` (its `reasons` is then the answer's one sentence of evidence) or `rules`. Every caller of
  `official.link` reads it: the cards, the live batches, "Your measures", the alerts' news, the forecasts' freeze
  and settlement. `landed` and the evaluation scripts stay on the rules.
- **Checked without a paid call.** The text sent has the experiment's cache key for each of its 787 calls on
  arrival. The job replayed over test and test2 from that cache, then read through `official.link`: 0.90 / 0.84
  and 0.87 / 0.77, the experiment's "then" row. The re-links (162 reports of the two sets) were not in the cache:
  they were paid for on 2026-12-13 (231 calls, USD 1.69) and the rule holds with them (`tests/eval/links/README.md`).
- **Running on the VM since 2026-12-13 05:20 UTC** (`forecast-live`, USD 3 a day at most, USD 10 since 19:10 UTC
  that day so the reports waiting after the record's rule change are answered; the plan's "Built" section has the
  first run). The API on Kubernetes reads them from the serving bucket (`API_LINKS_DIR=/serving/links`,
  `k8s/base/api.yaml`) since this code was merged into `milestone5` (PR #49, 2026-12-13).
- **Not done.** The backfill is not linked, so Q1's base rates and the news model's order still rest on rule links
  (step 6 of the plan, USD 100 to 155). On today's record the linker has one measurement, a model's: the job's first day of answers read again blind
  (`scripts/links_live_reading.py`, 2026-12-13: 37 of 40 stored links right; `tests/eval/links/README.md`). The check by a
  person is still to come: `links sample` draws 30 stored links a week, and `links tally` holds them to 8 in 10 right. Tests: `tests/test_link_store.py`.

### Announced against decided

Step 6 of [docs/official-verification/PLAN_V2.md](../../docs/official-verification/PLAN_V2.md): for a measure that has
been decided, what the reports before the decision said would come, beside what the decision set. The page does not
show it yet. The data is `landed`, null when there is no line, wherever a measure is shown: every measure of
`GET /v2/official` and `GET /v2/official/{id}`, every row and case of `POST /v2/official`, each entry of a card's
`official.links`, and the measures of a Check a report answer (`measures`, `looked_at`). A line is given only to a
measure read at or after the time it was written (`computed_at`): a saved sample, or a report checked as of its own
day, does not see a line written later (`v2/landed.py`). Alerts and the live strip show a moment, not the measure
now, and carry none.

```json
{"text": "Announced 12.5% from 24 July 2026; decided 10% and 12.5% from 24 July 2026.",
 "announced": {"rates": [12.5], "date": "2026-07-24", "reports": 342, "first_seen": "...", "last_seen": "...",
               "sources": [{"title": "...", "source": "...", "url": "...", "crawl_time": "..."}]},
 "decided": {"rates": [10.0, 12.5], "date": "2026-07-24",
             "document": {"date": "...", "title": "...", "url": "...", "source": "federal_register"}},
 "decided_at": "...", "computed_at": "..."}
```

- **Which reports** (`official.landings`): reports of something still ahead (stage rumor or proposal) that state a
  duty rate or a full date, seen before the measure's first decision, and tied to that measure alone by its name, the
  law it carries out or its legal basis. A report that links to two measures, or by goods and a rate only, is not
  counted. `announced.rates` and `announced.date` are what most of them state (a value fewer than half as many
  reports give is left out); `sources` are up to three of them.
- **Decided**: the rates every document of the first decision agrees on (the action, its notice and the agency's
  release within seven days), and the record's start date. Only the first decision gets a line: a later change of
  rate is a new step, not the landing of the first announcement. AD/CVD cases get none (the record holds no margins).
- **Written once.** The live feed forgets a report after `API_LIVE_DAYS`, so `forecast freeze` also keeps each day's
  announcing reports (`issued/<YYYYMMDD>.announced.jsonl`), and `forecast land` appends one line per measure to
  `landed.jsonl`, three days after its decision (for the reports of the decision's own day to arrive) and for
  decisions at most 30 days old. `v2/landed.py` reads the file as the track record reads its own. A measure decided
  before `forecast-live` kept reports has no line, and neither has one no report announced.
- **No count of "decided lower".** The hand check of step 6 failed: of 120 report links with a decided rate below
  the announced one, at most two of the 23 read were real (`tests/eval/links/README.md`). The line is built to avoid
  the causes found there; a share over many measures is not served.
- Tests: `tests/test_links.py` (the line and its conditions), `tests/test_forecast.py` (`freeze` and `land`).

## Forecasts (step 3)

Step 3 of [docs/official-verification/PLAN.md](../../docs/official-verification/PLAN.md): three questions about every
storyline about a US measure, each a probability that the official record settles.

| Question | For | Asks | Windows |
|---|---|---|---|
| `q1` | a storyline linked to no official measure | does a first linked official document appear? | 30, 60, 90 days |
| `q2` | each linked measure not in force | are its duties (an export-control rule: the rule) in force by D? | 8, 12 weeks |
| `q3_date`, `q3_rate` | reports announcing a date or a duty rate the record does not yet hold | does it take effect later? is the rate lower? | 30 days after the date |

- **`v2/forecast.py`**: `questions(reports, record, as_of, rates)` gives the questions that apply to a storyline, each
  with its full event definition, its probability, what priced it (`priced_by`: `base_rate`, or null when nothing
  did; step 6's model prices nothing, as its test decided), and the baselines it has to beat. `q2(view, as_of)` is
  Q2 for one measure, which the cards and `measure_questions` (the measures page) share, and `shown(question, rates)`
  is a question as both pages show it. `freeze` writes, once a UTC day,
  one line per forecast (with `model`, the base rates' version, and `priced_by`) to
  `<API_FORECAST_DIR>/issued/<YYYYMMDD>.jsonl`, and the reports a news-only forecast rests on
  to `<YYYYMMDD>.storylines.jsonl`; `settle` appends every forecast that has come due to `settled.jsonl`. `freeze`
  also keeps the day's announcing reports and `land` writes `landed.jsonl`
  ([Announced against decided](#announced-against-decided)). Append-only:
  an issued day is never rewritten and a settled forecast never reopened. A storyline's id changes as reports join it,
  so a forecast is keyed by its storyline's earliest report (`anchor`). `freeze` groups the feed by the archived
  rule grouping (`replay.grouped`, `baselines/rules_v2.py`), whatever grouping the cards are served with
  (2026-12-13): Q1's and Q3's base rates count one case per storyline of that grouping, so a forecast is issued on
  the unit its rate was counted on. Issuing on events needs event memberships for the backfilled weeks first.
- **`v2/settle.py`**: `settle(forecast, record, as_of, reports)`, a pure function: `not_due`, `happened`,
  `did_not_happen`, or `void` when the record cannot answer (the measure gone, a quota CBP runs with no start the record
  reads, no AD/CVD margins). Step 6 takes its training labels from it.
- **Base rates**: `seed/base_rates.json` (seed/README.md), rebuilt on 2026-12-09 on the official record of that day
  (Q2: 357 measures, 11,790 measure-weeks) and the 16 backfilled weeks, 2026-05-18 to 2026-09-06 (Q1 and Q3: 1,225
  storylines, 3,265 questions settled). `BaseRates.estimate` shrinks a cell toward its parent and keeps
  probabilities within 1% and 99%; a probability resting on fewer than 10 cases is marked `few`.
- **The card**: `storyline.questions` (each with `p`, `word`, `k` of `n` similar past cases, what "similar" means). The
  page shows "What may happen next" instead of the old one-week bands, and the row the question an importer times
  orders by. `playbook.actions()` reads them. Since 2026-12-09 a card shows Q2 as the measures page does
  (`forecast.shown`): with `step`, `said` and `enough`, and no rate (`p`, `word`, `priced_by` null) where fewer than
  10 past measures stood at its step; the playbook then times nothing by it. Display only: what `freeze` issues,
  freezes and settles is priced as before, thin cells included.
- **Running it**: `python -m trade_risk_api.v2.forecast freeze|settle|land|watch [--out DIR] [--as-of TIME]
  [--stories FILE]`. On the VM the compose service `forecast-live` (profile `live`) runs `watch` (all three) hourly,
  with `API_LIVE_DIR`, `API_OFFICIAL_DIR` and `API_FORECAST_DIR=/forecasts` (`<pipeline data>/forecasts`). It calls
  no model. Tests: `tests/test_forecast.py`.

## The track record of the news forecasts (step 4)

Step 4 of [docs/official-verification/PLAN.md](../../docs/official-verification/PLAN.md): `GET /v2/track-record/news`
publishes every forecast `forecast-live` has issued and how it was settled, read from `API_FORECAST_DIR` (mounted
read-only in the API container) by `v2/track.py`. Live, not as of a date; `source` is `none` without a folder.

- **Counted once per event.** Threads about one measure get the same forecast on the same day (same question, window,
  event and probability, another storyline as anchor). It is counted once; `threads` says how often it was shown.
- **By question** (all four, even one never asked yet): issued, settled (`happened`, `did_not_happen`, `void`), `due`
  (waiting for the next settlement run) and `not_due`, with the next due date; how many measures and storylines they
  are about. Then, per probability range of the cards' word scale (`forecast.SCALE`), how many forecasts were given,
  are pending, were scored and came true, for the forecasts and for each baseline they carry, with each one's Brier
  score. A void forecast is settled but never scored.
- **The list**: settled forecasts first (most recently due first), then pending ones (soonest due first); filters
  `question` and `outcome` (`settled`, `happened`, `did_not_happen`, `void`, `pending`). Each forecast has its outcome in
  words (`result`, from the settlement's evidence) and up to three official documents: the first one that appeared
  (Q1), else its measure's documents as the record stood at the due time, those setting a start or a rate first.
- **Files.** An issued day is read once; `settled.jsonl` again when it grows. The folder is looked at no more often
  than `API_FORECAST_CHECK_S`.
- The web app does not show it yet: nothing settles before January 2027. Its `/track-record` shows the replay
  below and the duty cases' backtest. Tests: `tests/test_track.py`.

## The rates, replayed

`GET /v2/track-record/backtest` (`v2/backtest.py`) serves `seed/backtest.json`, which `scripts/backtest.py` writes:
a walk-forward replay of Q2, the one probability the pages show. Every Monday since 2025-01-06, each measure then
proposed or decided is asked, priced, shown and settled by the app's own code, with base rates counted only from
measure-weeks whose answer was already known that Monday. The method, the results and what the replay is not are
in [docs/evaluation/README.md](../../docs/evaluation/README.md), section 1.

- **Per window** (8 and 12 weeks): the forecasts the record can settle; those given a rate (`shown`: counts, the
  cards' probability ranges with how many came true, Brier score, log loss and AUC, the three simple answers beside
  them, and the difference from each with an interval that resamples measures); those given none (`not_shown`); and
  every priced forecast (`priced`).
- **`early`**: of the measures that came into force, how many had been called likely before, and how long before.
  **`notice`**: days from a measure's first official document to its start, by legal basis.
- **`measures`**: each measure with its first and last Monday in the replay, when it came into force, and what
  would have been said the first Monday its start was inside the window. Newest start first; `came` and `group`
  filter, `limit` and `offset` page.
- The file also holds a what-if the app does not apply (`what_if_wider`); the route leaves it out.
- With no file, `source` is `none` and the lists are empty.

```
uv run python scripts/backtest.py --record <repo>/data/official        # writes seed/backtest.json, about 3 s
```

Tests: `tests/test_backtest.py` (a forecast rests on nothing later than its own day; the committed file was built
on the same record as `seed/base_rates.json`).

## The news model (step 6)

Step 6 of `docs/official-verification/PLAN.md`: a logistic regression per question, fitted on the 2026 backfill and
the official record and compared with the base rates. No probability from it is served; Q1's weights order the
reported-only news of [Your measures](#your-measures-post-v2official) (`seed/news_model.json`: the fit the test
scored, `20260802-5c511f29`).

**The sealed test, opened once on 2026-12-09.** Q1's model passed the rule (Brier 0.025 against the base rate's
0.029 on 337 new units, better in all resamples); it stays an order, never a probability. Q2's failed (14 new units,
20 needed, and worse than its base rate: 0.135 against 0.127 on all units), so Q2 keeps its base rates everywhere.
Q3 has no model. The plan's step 6 has the table; the test period is used, so a change to the signals, the model or
the rule needs new weeks.

```
scripts/forecast_step6.sh                # the backfill's whole weeks -> fit, validation, report (no model call)
scripts/forecast_step6.sh --open-test    # done once (2026-12-09): also scores the sealed test period
```

- **`v2/replay.py`**: `run(rows, record)` replays each past day as the live path would have seen it: the feed of the
  last `API_LIVE_DAYS` days, `replay.grouped` (the archived rule grouping, which `forecast.freeze` issues on too),
  `forecast.questions`, `settle.settle`. Rows are cut by `crawl_time`.
  A day's result is cached under a key of its feed, the record's build and the code. `follow` follows storylines from
  day to day (a storyline continues the thread most of its reports were in). `unit` names what counts once: the
  thread for a forecast on news alone, the measure for a linked one.
- **`v2/news_model.py`**: `features` (every signal), `reads` (the signals each question's model uses), `case_steps`
  (the legal steps an antidumping or countervailing case has taken) and `Model` (the fitted weights, read from JSON;
  `ONLY` names the forecasts a question's model prices, and it gives `None` for the others).
  - Q1 reads the stage the news gives, whether it states a duty rate, whether the measure loosens trade, and the
    window.
  - Q2's model prices only antidumping and countervailing cases, by the case's steps. Other measures keep the base
    rate.
  - Q3 has no model: too few past decisions went against the announcement.
- **`scripts/forecast_train.py`**: forecasts issued from 2026-08-03 to 2026-09-06 are the sealed test period; the base
  rates (`scripts/base_rates.py --until`) and the model are fitted on what came before it. Q1 is fitted on the
  replayed news; Q2 on the record's own history (`base_rates.q2_history`: every measure-week since 2025 whose outcome
  was known before the cut). A run validates in three views inside the fitting weeks (in time, rolling 2-week blocks,
  and decision events held out) and writes `report.md`, `report.json`, `news_model.json` and `base_rates_fit.json` to
  `$COLLECTOR_DATA_DIR/forecast-history/step6/`. The test period is not replayed without `--open-test`, which is
  refused until the record is built after the period's last forecast comes due and is logged in `TEST_OPENED.jsonl`.
  The module's docstring gives the units, the decision events, why these signals, and the rule by which a model
  replaces a base rate.
- Validation on the 11 fitting weeks (2026-05-18 to 2026-08-02), run again on 2026-12-09 on the record rebuilt that
  day and the current linker (the first run, of 2026-12-03, is kept in `step6/2026-12-03/`). Brier score of model
  against base rate: Q1 has no model in the view in time (4 decision events came true before its cut, 5 are needed),
  0.044 against 0.045 rolling and 0.046 against 0.046 with decisions held out; Q2 0.090 against 0.108 in time, 0.099
  against 0.117 rolling, 0.094 against 0.111 held out. The plan's step 6 status has both runs side by side, why they
  differ, and what was tried and not kept.
- Tests: `tests/test_replay.py`, `tests/test_forecast_train.py` (the fit itself needs scikit-learn and is skipped
  without it: `uv run --with scikit-learn pytest`).

## Check a report: the verify agent (`/v2/verify`)

[docs/official-verification/PLAN_VERIFY.md](../../docs/official-verification/PLAN_VERIFY.md): the user gives one news
report, as a link or as pasted text, and gets a checked answer. It says which official US measures the report is
about and where each stands, and whether the rate, the start date and the stage the report gives agree with the
record; or that nothing official stands behind the report. A model decides which measures the report is about. Code
checks what the model says and builds the answer from the record. No probability is given.

| Verdict | When |
|---|---|
| `official` | The report is about one or more measures of the record (`measures`) |
| `reported_only` | It names a specific US measure of a kind the record holds, and no document exists yet (`history`, `first_document`) |
| `outside_record` | A US measure of a kind the record does not hold; `outside` says which kinds it holds |
| `not_us` | Another government's measure |
| `no_specific_measure` | Tariffs in general, commentary, forecasts |
| `unclear` | The run ended without an accepted answer and the rule linker found no measure either |

**The harness, `trade_risk_api/agent/`.** It knows nothing about trade; the verify task is its first user.

- `loop.py`: sends the model a message, runs the tools it calls and sends their answers back, until the task's final
  tool accepts an answer or a limit is reached (model calls, USD, seconds). Every call is a step of the trace. The
  model sits behind a small interface (`Chat`), so the tests run the loop with scripted turns and no network.
- `gemini.py`: Gemini on Vertex AI with Application Default Credentials. There is no API-key fallback here: a run
  costs about ten of the API's other calls. Every turn is a tool call (function calling in mode ANY), temperature 0,
  thinking low. A failed call is tried again (2 and 6 seconds; after a 429: 5, 15 and 30). Each turn is priced at the
  list price, 10% more on a regional endpoint.
- `ledger.py`: what each run cost. The verify runs keep it as one file per run, `<API_VERIFY_DIR>/ledger/<day>/<id>.json`
  (`RunLedger`), written once by the process that ran it, so pods sharing the folder never write over each other.
  The daily cap lists the day's folder. `Ledger`, one appended file, is for a single process (`scripts/verify_eval.py`).
- `fetch.py`: the one guarded fetch of a link a user gives, and the page's text (below).

**The task, `v2/verify.py`** (instructions in `v2/verify_prompt.py`, the documents' text from `v2/official_docs.py`).

1. **The report.** A report of the feed is used as stored, with layer 3's reading and no fetch (by its id, or when the
   link is one the feed holds). Another link is fetched once. Pasted text is used as given. A feed report that layer 3
   read as not about a US measure is answered from that reading with no model call (`verdict_by: "reading"`).
2. **The loop**, at most `API_VERIFY_TURNS` model calls. The tools only read the record as it stood at the time asked:

   | Tool | What it returns |
   |---|---|
   | `find_candidates` | The model hands in its reading of the report (who acts, on whom, legal basis, goods, rate, date, stage). `official.score` returns up to 12 candidate measures, with the five rules that drop a measure for want of evidence switched off for this call only (the LLM linker's shortlist). The served linker is not touched |
   | `search_measures` | Measures by words, legal basis, country or HS heading: at most 8, and twice in a run |
   | `get_measure` | One measure: stage, dates, rates, headings, and its documents |
   | `read_document` | Passages of one official document around the words asked for, from the registry's raw files |
   | `finish` | The answer, in a fixed form |

3. **Checks** (`Session._check`). Every measure id is in the record and was shown to the model. Every quote is in the
   text it claims to come from (the report, or the document). A failed check goes back to the model once; what still
   fails is dropped and listed in `dropped`.
4. **The answer** (`Session.result`). A measure's facts come from the record (`official.View.public`). The model
   supplies only which measures, the report's words that tie it to each (`evidence`), and the rate, start and stage
   the report gives, each with its quote. `checks` sets those beside the record's own fields: `agrees`, `differs`,
   `record_silent`, `report_ahead` or `record_ahead` (`API_VERIFY_COMPARE=0` leaves them out). `differs` is kept for
   a report that gives the measure the stage the record holds, or a later one: a report of a plan on a measure
   already further along is about a new step, and its rate or date is `record_silent`. A report older than the
   step the record holds is told so, by its date. A reported-only answer carries the base rates' count of past
   reports that got a document (`history`), not a chance for this report, and the measures the run opened
   (`looked_at`, each as the record holds it): a report of a new step on a measure that exists is answered
   reported only while the measure itself is official, and the run has often opened that measure. The list is built
   from the run's steps by code (`verify.looked_at`), with no model call; with other verdicts it is empty.
   `trail` is every step in the page's words (a step that opened a measure carries its `measure_id`), `reason` the
   model's own sentence, shown only under "How this was checked". When the run ends without an accepted answer the
   rule linker's links are given and `verdict_by` is `rules`.

**The instructions hold the labellers' guideline.** `verify_prompt.GUIDELINE` is a copy of the labellers' part of
`tests/eval/links/GUIDELINE.md` (evidence in the report itself, never timing or context), and a test fails when the
two differ. `verify_prompt.fingerprint()` names the instructions and tool descriptions; a stored run carries it.

**Runs are jobs** (`v2/verify_runs.py`, routes in `v2/verify_routes.py`). `POST /v2/verify` starts a run and returns
its id; the page polls `GET /v2/verify/{id}` and shows the steps as they happen. A run is one JSON file,
`<API_VERIFY_DIR>/runs/<id>.json`, so an answer can be opened again by its link and survives a restart. It stores
the link, or for a pasted text its title and length, the steps and the answer, and nothing about who asked. The
folder may be shared by several API processes, as by the pods on Kubernetes, which mount one Cloud Storage bucket
there: the page's next request may reach another pod, which reads the same run. A run's file is written only by
the process running it; which link or text it checked is an empty file of its own (`keys/<key>/<time>-<id>`) and
its cost another (`ledger/`), so nothing is appended and the daily cap and the reuse of an answer hold across the
pods. A run no process finished long after its time is up (its pod was replaced) is failed as `interrupted` by
whichever reads it. A pasted
text is never written: the runner holds it in memory until the run has read it, and keeps only its hash, so the same
text asked again still gets the stored answer. A restart before then fails the run with `text_gone` ("Paste it
again").

| Risk | What is done |
|---|---|
| Cost: the page is open to anyone | A cap per UTC day in USD and in runs, read from the ledger in the folder, across all processes that share it. `API_VERIFY_WORKERS` runs at a time and `API_VERIFY_QUEUE` waiting, in each process; more are refused. The same link or text within `API_VERIFY_REUSE_H` hours gets the stored run unless `force` is set. Each run has its own limits |
| A link that points inside our network | `fetch.py`: http and https on ports 80 and 443, no user name in the address; an address written out must be public, and a name is resolved first and every address it resolves to must be public; the connection is made to the address that was checked; each redirect is checked again; `API_FETCH_TIMEOUT_S` is one deadline for robots.txt, the redirects and the page together, and the page is read up to `API_FETCH_MAX_BYTES` |
| A site that refuses robots | robots.txt is honoured under the processor's user agent. When the page cannot be read, the run fails with a sentence that asks the user to paste the text |
| Instructions hidden in a page's text | The text is passed as data, the tools only read our own record, and the wording of the answer is built by code |
| An invented measure, document or quote | The checks of step 3 |

**From the command line**, as the page runs it (same store, same ledger, same daily cap):

```bash
uv run python scripts/verify.py https://example.com/a-report
uv run python scripts/verify.py --text report.txt --title "The headline"   # "-" reads the text from stdin
uv run python scripts/verify.py --again --json https://example.com/a-report
```

It needs `API_OFFICIAL_DIR`, `GOOGLE_CLOUD_PROJECT` and gcloud's application-default credentials. Exit code 0 is an
answer, 1 a failed run, 2 a refusal.

**Measured** on 2026-12-06 with `scripts/verify_eval.py`, on the linker's labelled storylines, each report checked
against the record of its own time. The account, with the errors, the hand checks and the cautions, is
[tests/eval/verify/README.md](tests/eval/verify/README.md).

| | Development (521 reports) | test (220) | test2 (216) |
|---|---|---|---|
| Report links, precision / recall | 0.93 / 0.83 | 0.96 / 0.78 | 0.92 / 0.74 |
| ... the LLM linker's | 0.89 / 0.86 | 0.96 / 0.87 | 0.86 / 0.77 |
| ... the rule linker's | 0.85 / 0.60 | 0.81 / 0.71 | 0.80 / 0.73 |
| Storyline pairs, precision / recall | 1.00 / 0.81 | 0.97 / 0.88 | 0.93 / 0.81 |
| Official or not, per report | 97% | 91% | 86% |

- It is precise and it names fewer measures than the labels do, above all for a report of a plan to change a
  measure that exists: it answers "reported only" where the labels link the measure.
- A run takes 2.2 model calls, USD 0.021 and 7 seconds from a stored reading; about USD 0.036 and 15 seconds from a
  fetched page.
- The same report asked twice named the same measures for 102 of 102 stored readings and for 13 of 15 fetched pages.
- The comparison of rate, start and stage was checked by hand and corrected twice; no "differs" is left on the
  labelled sets, so a "differs" is the least tested line of the answer.
- "Measures the check looked at" (`looked_at`), measured from the cache with no call
  (`scripts/verify_eval.py looked`): on the test sets 23 of 51 reported-only answers list one or two measures; 18
  of the 28 listed are the labelled measure (13 of 15 on test, 5 of 13 on test2), and they hold 18 of the 23 links
  those answers missed. With the other verdicts none of the 38 measures runs opened was labelled, so the list is
  shown on reported-only answers alone.

**In containers** (checked 2026-12-07 with compose, the `app` profile): the API writes its runs and ledger to the
`/verify` volume (`<pipeline data>/verify`; the image runs as root, so the files it writes there are root's), reads
the ADC file from the read-only `~/.config/gcloud` mount, and a check ran end to end through the web app's nginx: a
feed report from a card's "Check this report", and a fetched link. After a restart the day's runs and cost are read
back from the ledger, a stored run is served again and the same report asked again gets the stored answer. The
compose file names its containers (`mlops-api-service`, `trade-risk-frontend-app`) and the local `.env` sets the
project name, so a second copy beside a running stack needs a project, names and ports of its own; with
`API_RELOAD=false`, an edit to the mounted code does not restart the API in the middle of a run:

```yaml
# side.yml
services:
  api-service: {container_name: side-api-service, image: side/api-service:local, environment: [API_RELOAD=false]}
  frontend-app: {container_name: side-frontend-app, image: side/frontend-app:local}
```

```bash
API_PORT=18090 WEB_PORT=13090 docker compose -p side -f docker-compose.yml -f side.yml --profile app \
  up -d --build api-service frontend-app        # http://localhost:13090/verify; `down` with the same flags
```

**Tests**, all without network (a scripted model, a stand-in fetcher and resolver): `tests/test_agent_loop.py`,
`tests/test_agent_gemini.py`, `tests/test_agent_fetch.py`, `tests/test_verify.py`, `tests/test_verify_runs.py`.

## Rebuild the seed

```bash
uv run python scripts/build_seed.py   # reads ../rag-baseline/data/baseline (local, gitignored)
```

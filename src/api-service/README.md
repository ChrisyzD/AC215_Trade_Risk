# API Service

FastAPI backend for Trade Risk Weekly. It serves the five product surfaces: profile setup, the weekly brief, alerts, the event explorer and the report card. The unit it returns is always an **event** (one policy measure built from many stories over time), never a single article.

This is the app skeleton for milestone 3. It serves a committed demo seed from memory. See [seed/README.md](seed/README.md) for which parts of the seed are real and which are synthetic.

Deployed on Cloud Run at **https://trade-risk-api-462709302248.us-east4.run.app** (public): see [Cloud Run](#cloud-run).

## Run it

```bash
cd src/api-service
uv sync
uv run api            # http://localhost:8000, interactive docs at /docs
uv run api --check    # print what would be served, then exit
uv run pytest -q
```

With Docker: `docker compose --profile app up api-service` from the repo root.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `API_PORT`, `API_HOST` | `8000`, `0.0.0.0` | Where the server listens |
| `ALLOWED_ORIGINS` | `http://localhost:3000,http://localhost:5173,http://localhost:8000` | CORS origins for the frontend |
| `GEMINI_API_KEY` | unset | Turns on Gemini for profile parsing and natural-language search. Unset means a keyword parser. |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Model for both calls |
| `API_SEED_PATH` | `seed/events.jsonl` | Events to serve |
| `API_AS_OF` | unset | Default as-of date. Unset means the Monday after the newest real data in the seed. |
| `DATABASE_URL` | set by compose | Accepted but unused. Postgres replaces the in-memory stores later. |

## Endpoints

Every read takes an optional `as_of` date (`YYYY-MM-DD`) and sees only versions, sources and settlements available by the end of that day.

| Method and path | What it does |
|---|---|
| `GET /health` | Status, seed counts, whether Gemini is on |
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

## Rebuild the seed

```bash
uv run python scripts/build_seed.py   # reads ../rag-baseline/data/baseline (local, gitignored)
```

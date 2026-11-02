# API Service

FastAPI backend for Trade Risk Weekly. It serves the five product surfaces: profile setup, the weekly brief, alerts, the event explorer and the report card. The unit it returns is always an **event** (one policy measure built from many stories over time), never a single article.

This is the app skeleton for milestone 3. It serves a committed demo seed from memory. See [seed/README.md](seed/README.md) for which parts of the seed are real and which are synthetic.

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
| `GOOGLE_GENAI_USE_VERTEXAI` | unset | `true` sends Gemini calls to Vertex AI, billed to the team's GCP credits. Needs `GOOGLE_CLOUD_PROJECT` and Application Default Credentials. |
| `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` | unset, `global` | The Vertex AI project and location. |
| `GEMINI_API_KEY` | unset | Fallback for teammates without GCP access. Used on its own, or after a failed Vertex AI call. With neither set, a keyword parser runs. |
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

Bad enum values return 422. Unknown profiles and events return 404.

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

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

## v2: the measure-centred app (`/v2`)

The web app uses only these routes. They serve `seed/measures.json.gz` (override with `API_MEASURES_PATH`), the
forecaster's app export: the 142 US AD/CVD cases of the measure registry, every Monday's **out-of-fold** forecast
from two hazard models (each year 2020-2024 forecast by models fitted only on rows that closed before it), the full
P(in force by date) curve for 52 weeks, and every ITC and Commerce notice with the time it became known. Rebuild it
with `make app-data` (in Docker). Code: `src/trade_risk_api/v2/`.

| Method and path | What it does |
|---|---|
| `GET /v2/meta` | Data window (ends 2024-12-30; later dates return 422, 2025 is sealed), models, the worked example |
| `POST /v2/profile/parse` | `{text, order_text, as_of}` to a draft profile: origins, products with HS, order date or lead time. Each item has `from`, the words it was read from. Gemini when configured (`method: "gemini"`), rules otherwise |
| `POST /v2/profile/preview` | `{profile, as_of, skip}`: the open measures this draft would show, and at most two questions whose answers would change them (which product under a shared HS heading, which origins, when the order lands), each option with a patch the client applies |
| `POST /v2/brief` | `{profile, as_of}`: `changed` (ranked), `watching`, `settled` (last 4 weeks), track-record note |
| `POST /v2/alerts` | Steps taken, 50% crossed before the order, next step due within 14 days, took effect; last `weeks` Mondays |
| `GET /v2/measures` | Explore: `q`, `country`, `hs`, `status` (`active`, `news_only`, `in_force`, `ended`) |
| `POST /v2/measures/search` | Plain-language search, read by rules; `interpreted` says what was understood |
| `GET`/`POST /v2/measures/{id}` | The measure page, optionally for a profile: steps, curve, why, evidence, history, calibration, settlement |
| `GET /v2/track-record` | Calibration (main, second opinion, stage-duration baseline), log loss and Brier, by type, settled warnings |
| `GET /v2/countries` | Origins in the cases, for the profile editor |
| `POST /v2/profile/read` | `{text, order_text}`: the matching profile from the user's side: `home`, `buys` (goods, HS-4 headings, `from` countries, `use`: input or resale), `sells` (goods, `to` markets, home included when sold at home), `horizon`, `role` (derived), each item with the words it came from |
| `POST /v2/stories` | `{profile, matching, text, limit, show_none}`: one item per storyline that touches the user's lanes, judged by the fine-tuned relevance model: `relevance`, `urgency`, `touches`, `why`, `match` (lane, channel, sign, reason), `storyline` (events, stages, `odds`), `consider` (a trader's checks), `similar` reports. `matching` (from `/v2/profile/read`) decides the lanes when given. `method: "rules"` when the endpoint is unset or does not answer |
| `POST /v2/explain` | `{text}`: one query taken apart for the how-it-works page: the matching profile, its lanes, the stories that touch them and how, every model call with its input and answer, the result |
| `POST /v2/stories/feedback` | `{story_id, verdict, profile, text, shown}`, verdict `useful`, `not_relevant` or `already_knew`: appended to `API_FEEDBACK_PATH` with the exact input the model saw (204) |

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
2. keeps one story per storyline (`v2/storylines.py`, interim rules in the event-clustering task's contract) and
   the `RELEVANCE_SHORTLIST` (24) strongest: direct first, closest goods, newest;
3. asks the tuned `gemini-3.1-flash-lite` on its Vertex AI endpoint (`RELEVANCE_ENDPOINT`, on the multi-region `us`
   endpoint) about each, 8 at a time; answers are cached in memory by their full input;
4. drops `none`, puts direct before indirect and high urgency first, and adds the storyline's odds of its next stage
   within the user's horizon (`v2/odds.py`, fitted by `scripts/odds_train.py` into `seed/odds.json`) and what a trader
   would check (`v2/playbook.py`).

A cold request takes about 5 s; a repeated one is served from the cache. A failed call skips that story; if every
call fails, the matched stories are returned with a `note`. Reading the profile is scored by `scripts/parse_eval.py`
on `tests/eval/profiles_eval.jsonl` (0.993 with Gemini, 0.635 on the rule-based fallback). How the model was trained and how it scores against the teacher
is in [src/relevance-tuner](../relevance-tuner/README.md).

| Setting | Default | |
|---|---|---|
| `RELEVANCE_ENDPOINT` | unset (compose sets the team's endpoint) | `projects/<n>/locations/us/endpoints/<id>` |
| `RELEVANCE_LOCATION`, `RELEVANCE_BASE_URL` | `us`, `https://aiplatform.us.rep.googleapis.com` | where tuned models are served |
| `RELEVANCE_SHORTLIST`, `RELEVANCE_CONCURRENCY` | 24, 8 | stories judged per request, calls in flight |
| `API_STORIES_PATH` | `seed/stories.jsonl.gz` | the tuner's export |
| `API_FEEDBACK_PATH` | `data/story_feedback.jsonl` | users' reactions, the next round's real labels |

## Rebuild the seed

```bash
uv run python scripts/build_seed.py   # reads ../rag-baseline/data/baseline (local, gitignored)
```

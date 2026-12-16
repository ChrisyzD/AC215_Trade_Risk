# Milestone 4 plan: the 15-minute news feed on the page

2026-11-28. This plan covers two things: getting each new 15-minute GDELT batch into the app within minutes, and
deploying the whole system to Kubernetes. The trade-offs behind the plan are in the status table at the top of
[docs/archive/ambition/PLAN.md](../archive/ambition/PLAN.md).

## Status (2026-11-30)

The course's Milestone 4 requirements (<https://harvard-iacs.github.io/2026-AC215/milestone4/>), where each one is
met, and its state. Due 10 pm US Eastern on 12/1; the submission is a commit hash on the `milestone4` branch.
Kubernetes and cloud deployment belong to Milestone 5. The rest of this page is the team's working plan for the live
path.

| Requirement | Where | State |
|---|---|---|
| Design document: wireframes and user flows, solution and technical architecture, data flow, sequence diagram, API contract, code organization | [design.md](design.md) | Done |
| One command starts the app, no manual configuration, local addresses documented | Root [README](../../README.md): `make app`; web app on :3000, API on :8000 | Done; also checked on a machine without credentials |
| Frontend containerized; loading, error and empty states; end-to-end screenshots | `src/frontend-app`, [screenshots/](screenshots/) | Done |
| CI: build, lint and test on every push and pull request | [ci.yml](../../.github/workflows/ci.yml) | Done; green on every merge into `milestone4` |
| Unit, integration and system tests; coverage of at least 50%, reported in CI | [testing.md](testing.md) | Done; lowest Python service 65% (model-training), API 93% |
| Test documentation: tools and how to run the tests locally | [testing.md](testing.md) | Done |
| TF presentation (15 minutes, slides) | The team's Google Slides deck (not kept in the repository) | Done |

Still to do: the whole team goes through the slides and the repository (the TF asks everyone about every part).
PR #27 is merged.

## Progress (2026-11-28)

| Stage | State | Evidence |
|---|---|---|
| 0. Baseline | **Done** | In Docker, `docker compose --profile app up --build` starts the API and the web app; screenshot [brief-seed.png](screenshots/brief-seed.png) |
| 1. Local live processing | **Done** | `processor live`; 8 real batches through the real Jev and Gemini, 7.5–10.3 seconds a batch, $0.72 in all at online list prices |
| 2. The API reads live data | **Done** | In the same API process, within 3 seconds of the 8th batch landing, `/v2/stories` went from 79 stories to 81; new `/v2/live` |
| 3. The page | **Done** | In the three containers of `make live`: `processor-live` finds new batches by itself and processes them, and the page gets the updates through nginx. The Playwright end-to-end check (`npm run e2e`) passes; screenshots [news-live.png](screenshots/news-live.png), [brief-live.png](screenshots/brief-live.png), [news-phone.png](screenshots/news-phone.png) |
| 4–6 | Not started | |

About the screenshots: `*-live.png` use replayed data, the 8 real batches of the first two hours of 2026-09-01, with
their timestamps moved to a Monday (31 August) so that the run starts at the beginning of a week. So the page reads
"Behind … 89 days ago", which is true. `*-seed.png` and the phone screenshot show the state with no live data ("Not
live"). Screenshots of the day's real batches wait until live processing starts for real.

Fixed (2026-11-30): when the API container was rebuilt but the web container was not, nginx still pointed at the old
address and `/api` returned 502. nginx now looks up the API's address through the containers' DNS on every request
(`src/frontend-app/nginx.conf.template`), so it finds a new API address within ten seconds, with no restart of the
web container.

Where the measurements differ from the first estimates:

- **It costs more than estimated.** 8 batches measured (the first two hours of a week) cost $0.72 at online list
  prices, about $8.7 a day or $60 a week; the first estimate was $27 a week. At the start of a week every story is new
  to the week, so the share that passes layer 1 is at its highest and falls over the following days: $60 is a high
  estimate. (The $0.40 and $33 a week first reported on 11/28 used the price in layer 3's configuration, which is
  gemini-3.8-flash's batch price. Checked against the Cloud Billing Catalog, an online call costs twice that: $1.50 /
  $7.50 per million tokens. The configuration is corrected.)
- **A daily limit.** `LIVE_DAY_BUDGET_USD` (default $12): before each paid step, what the day has spent plus what the
  step is expected to cost must stay within the limit; otherwise the run stops before the call and the page shows it
  is behind. `LAYER3_PROFILE=economy` (flash-lite) costs about a quarter as much per call.
- **No cold start in the middle of a week.** Layer 1 keeps a story once per week, so processing a Wednesday needs
  Monday's and Tuesday's batches and results first. To start mid-week, the week's earlier days must be collected and
  processed first, about $7 a day. Starting on a Monday avoids this.

## Before the work started

```
Automatic, every 15 minutes              Manual, whole days                   Static file
GDELT ──> collector ──> GCS clean/gkg    Layer 1 ──> Layer 2 ──> Layer 3      seed/stories.jsonl.gz ──> API ──> page
          (Cloud Run Job + Scheduler)    (run only locally, in Docker)        (Sept 26-27, exported 11/15)
                        │                    ▲                      │                     ▲
                        └── not connected ───┘                      └── manual export ────┘
```

- **Collection is live**: `trade-risk-collector` writes a batch to `gs://trade-risk-data/clean/gkg/` every 15
  minutes.
- **Processing is not**: all three layers accept only whole UTC days (`processor layer1 START END` needs whole days).
  The cloud has only a manual smoke job, which runs layer 1 and layer 2's `--plan`. Layer 2's Jev calls and layer 3
  have never run in the cloud.
- **The page reads a static file**: the web app calls `/v2/stories`, and the API reads 974 stories committed to the
  repository. The web app and the API are connected, but the data is two days from two months ago.

So the product's "every 15 minutes" cannot be seen in it today. There are two breaks: nothing starts processing after
collection, and the processed results have no path to the API.

## Goal

```
Every 15 minutes
GDELT ─> collector ─> GCS clean/gkg ─> live processor ───────────────> GCS live/stories ─> API ─> page
                                       Layer 1 → Layer 2 → Layer 3     (new stories appended)
                                       only this batch's new articles                      (looks for a new batch every minute)
```

What users see:

1. One line at the top of the page: **"Latest batch 14:45 UTC, 3 minutes ago. This batch read 1,912 articles and
   kept 9, 2 of them about you."**
2. A **"what just changed"** list, newest batch first: which storyline gained reports, whose stage changed, whose
   likelihood rose or fell; each one opens the report that set it off.
3. The cards update with each batch, and an updated card is marked.

**Done when**: a batch is on the page within 10 minutes of GDELT publishing it; it runs for 24 hours with no one
tending it; the delay, the counts and the cost of each batch are on record.

## Why it can be done

The three layers already cache their results per article: layer 2 caches Jev's score, layer 3 the fetched text and
Gemini's answer. So "process only the new articles" needs no change to how the three layers judge, only a new entry
point that may process **today, before it has ended**:

- Layer 1 deduplicates by "first seen this week so far", which holds for half a day's data as well.
- The immutable whole-day runs (`runs/<run_id>/` and `CURRENT.json`) stay as they are. The live path writes a run for
  "today so far" in the same tree, its manifest marked `partial` with the last batch it covers; after the day's last
  batch, that run is the day's run. The output for the API is written separately under `live/`. (The plan was a fully
  separate folder for the live path; the build changed that: a separate folder means separate caches, and each
  article would be paid for twice.)

Per batch (projected from the numbers measured with the current configuration): about 86 Jev calls and about 10
articles into layer 3 (a fetch and one Gemini call). Confirmed in stage 1: not one line of the three layers'
judgments changed, and tests show that a day processed batch by batch gives the same articles, scores, judgments and
stories as the whole day processed at once, with the same number of calls.

## Stages

Each stage ends with something to demonstrate. A stage starts only after the one before it meets its bar.

| Stage | What | Done when |
|---|---|---|
| **0. Baseline** | Start Docker and check that `make app` comes up in a clean environment; record how the page looks now | One command starts the API and the web app; screenshots kept |
| **1. Local live processing** | A `live` entry point in the processor: given a batch timestamp, run layers 1→2→3, calling only for new articles, and append the results to `live/stories/<day>.jsonl`, each line in the format of today's `stories.jsonl.gz` | For one past day, the stories from running its 96 batches one by one equal those from running the whole day (test); running a batch twice makes no new calls (test) |
| **2. The API reads live data** | `Stories` reads the last N days from `live/` and reloads when a new batch appears; new `/v2/live`: the latest batch's time and counts, and "what just changed" | Put a new batch's results in the folder, without restarting the API: `/v2/stories` returns the new stories within a minute |
| **3. The page** | The freshness line at the top; the "what just changed" list; marks on updated cards; the page refreshes on a timer | Locally, end to end: put in a new batch, and the page changes without a manual reload; Playwright screenshots |
| **4. To the cloud** | The live processor as a Cloud Run Job, triggered when the collector succeeds; it reads and writes GCS; the API's Cloud Run service reads `gs://.../live/` | 24 hours in a row in the cloud; the median and maximum delay per batch written into this document |
| **5. Kubernetes** | The API and the web app on GKE (Deployment, Service, Ingress), with a manual scaling demo; a merge into the default branch deploys automatically | A public URL opens; screenshots before and after `kubectl scale`; one merge triggers one deployment |
| **6. MS4 documents** | Design document (architecture, data flow, sequence diagram, API contract), testing document, CI over every service, root README | The course's checklist matched item by item |

The stage 6 documents are written alongside stages 1–5, not left to the end.

## Cost

At online list prices, measured and projected (updated 2026-11-28 after checking prices; the first estimate, $27 a
week, used batch prices):

| Item | Amount | Basis |
|---|---|---|
| Layer 2 (Jev) | About $0.8 a day | About 8,300 calls a day × 2,622 tokens × the unit price on the team's usage page |
| Layer 3 (Gemini, quality profile) | About $6–8 a day | $0.65 for the Gemini part of 8 real batches; scaled from the busiest two hours of a week, so high |
| Total | **About $60 a week**, capped at $12 a day | Above the $20 a week approved on 11/01; $33 a week was approved on 11/28, when the price was reported too low |
| GKE | To be estimated | Depends on the node size; a number before starting |

Live processing costs money for as long as it runs. The budget must be confirmed before going to the cloud (stage
4); local development replays only past batches, and cache hits cost nothing.

## Risks

- **Fetching the full text is slow or fails.** A fetch times out after 15 seconds, and about a quarter of articles
  yield no text; layer 3 then reads only the title card. A new story first appears as "title only" and is updated when
  a later batch's retry succeeds.
- **Jev or Gemini is unavailable.** The batch's articles stay in the queue and are processed with the next batch; the
  freshness line on the page shows truthfully how far behind it is.
- **Storyline grouping is a provisional rule** (`storylines.py`) and sometimes strings different measures between the
  same two countries into one storyline. When the clustering model of PR #24 is ready it replaces the rule, with the
  same interface.
- **Time.** In the course schedule (copied into PLAN §9.3 on 11/01) Kubernetes belongs to MS5; MS4 asks for a
  one-command local start, a design document, CI and a testing document. If MS4 is due 11/30, stages 0–3 plus stage 6
  are its minimum, and stages 4–5 come later.

## How a card shows "how likely"

**Decided and built (2026-11-28).** The cards no longer show a bare percentage, but three things that can be traced:

- **A band**: how likely the storyline is to reach its next stage, against the usual for that stage: "much higher /
  higher / about usual / lower".
- **What this band has done before**: for example "this rating was given 543 times; 66 times the storyline reached its
  next stage within a week (about one in eight, 8 times the usual)". The model had not seen that storyline when it
  rated it. The multiple comes from this record of outcomes, not from the model.
- **Why**: the factors that pushed it up or down, each with its fact (how many reports in the last 24 hours and the day
  before; whether an effective date was given; whether a report already says it reached the next stage, quoting the
  headline; how many days it has stayed at its current stage).

Why no percentage: in a month of data, only about 1 in 68 storylines reached the next stage within a week, and the
"68% within 8 weeks" shown before had no data to check it against. Only one week ahead, because a month of data can
check only one week. Incidents (a strait, for example) have no stages, so they get no likelihood, only whether there
are more or fewer reports than the day before. Details and numbers: [docs/matching/README.md](../matching/README.md).

## To decide

1. ~~The cost of live processing~~ **Decided (2026-11-28)**: always on, quality profile, about $60 a week, capped at
   $12 a day; no "run only when someone is using it" compromise.
2. The MS4 deadline, and whether Kubernetes really belongs to MS4 (this changes the order of stages 4–5).
3. ~~How to show "how likely"~~ **Decided (2026-11-28)**: a band, its record of outcomes and the factors; see above.

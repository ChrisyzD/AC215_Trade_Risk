# event-pipeline

A small, readiness-driven tick that keeps the **event grouping** current after the live processor: when layer 3 has
published a newer state than the last grouping consumed, it runs Event Extraction, rolling 7-day BGE clustering and
publication, once, in that order. It adds no service and no framework: it is a standard-library Python script that starts
the existing `event-extractor` and `event-clustering` containers with `docker compose --profile events run`, from a
systemd timer (or cron) on the VM that already runs `processor-live`.

The triggers, completion markers and late-data handling are described below (code: `tick.py`, `markers.py`); the
measured step times are under "Local Docker validation" below.

## What a tick does

```
live/LATEST.json  ──readiness──▶  extract (changed days) ──▶ cluster (per scope) ──▶ publish ──▶ grouping/CURRENT.json
 (layer 3 commit                    event-extractor day D       event-clustering job     event-clustering publish
  marker, read only)                cached answers; paid only   --as-of D, rolling 7     validates, then moves the
                                    for new articles            days, per-mention vectors  pointer last
```

**Readiness** (all must hold, else the tick records `skipped` with the reason and does nothing):

| Check | Skip reason |
|---|---|
| `live/LATEST.json` exists and parses | `no_feed`, `bad_marker` |
| its `finished_at` is not older than `EVENTS_STALE_HOURS` (2 h) | `stale_feed` (alert) |
| `LATEST.runs.layer3` equals `processed/layer3/<day>/CURRENT.json` | `l3_in_flight` |
| `LATEST.day_so_far.unjudged <= EVENTS_MAX_UNJUDGED` (0) | `unjudged` |
| the grouping has not consumed this layer-3 state: a changed run id for today, yesterday, or an earlier day of the window that a previous publication consumed (a **late batch** changes that day's run) | `no_change` |
| the last grouping is at least `EVENTS_CADENCE_MIN` old, unless the last tick failed (then a retry pause of 5, 10, 20, 40, 60 min) | `cadence`, `retry_pause` |
| no `pipeline/events/PAUSE`; no other tick holds `pipeline/events/tick.lock` | `paused`, `locked` |

The **watermark** is the published pointer itself: `grouping/CURRENT.json` records `l3_runs` (day to layer-3 run id)
the publication consumed. There is no other state besides `pipeline/events/ticks.jsonl` (one line per tick) and
`pipeline/events/START` (the first UTC day of operation).

**Failure handling.** Every step reads immutable runs and a content-keyed answer cache, so a failed tick is simply run
again: finished work is kept and answered articles cost nothing. A step is retried `EVENTS_RETRIES` times with backoff,
except a refusal (a publication gate said no) and a missing answer cache with `EVENTS_LIVE` off, which cannot change.
Extraction failing ends the tick. If one clustering scope fails and a previous revision has that scope, the tick is
`partial`: the other scopes publish, the failed one is copied from the previous revision, and the watermark does not
move, so the next tick tries again. Anything else is `failed` and exits 1; the previous grouping keeps serving.
Three failed ticks in a row add an alert to the record (a code constant).

**Spend.** With `EVENTS_LIVE=1` each extraction run has `--max-cost` and the day's runs share a ledger
(`events/ledgers/<utc-day>.jsonl`) capped at `EVENTS_DAY_CAP_USD`; a spent day skips the tick (`budget_exhausted`,
alert). Without it extraction uses cached answers only and never calls a model. The tick extracts today and yesterday
(and an earlier day only when its layer-3 run changed after being consumed). The first 5 older days of a window are a
deliberate one-off: `event-pipeline backfill --first D --last D --live --cap USD`. All its runs share one ledger
(`events/ledgers/backfill.jsonl`) capped at `--cap`, apart from the day ledgers. It skips days whose extraction is
complete and resumes a partial one (articles left `api_error` or `budget_stopped`, e.g. by a run's `--max-cost`):
articles already answered come from the extractor's cache, so a second backfill pays only for the rest.

## Commands

```
event-pipeline plan                         what a tick would run now; nothing runs or is written (not even the lock)
event-pipeline tick [--cadence-min 15] [--live] [--force]
event-pipeline status                       watermark, last ticks, lock, pause
event-pipeline pause | resume
event-pipeline backfill --first D --last D [--live --cap USD]
event-pipeline rollback [--revision REV]    point grouping/CURRENT.json at an earlier verified revision
```

Run it as `PYTHONPATH=src python3 -m trade_risk_event_pipeline <command>` from `src/event-pipeline`, or through
`src/deployment/vm/events-tick.sh`.

| Variable | Default | |
|---|---|---|
| `PIPELINE_DATA_DIR` | `data` | host data folder the live processor writes |
| `EVENTS_CADENCE_MIN` | `60` | grouping refresh interval; a multiple of 15 (`15` = every batch) |
| `EVENTS_EXTRACT_SCOPES` | `policy` | `policy`, `disruption` or both |
| `EVENTS_CLUSTER_SCOPES` | `policy` | the VM's settings (`src/deployment/vm/events-tick.defaults`) group both scopes; BGE's Disruption validation is in [ms5_production_validation](../event-clustering-model/experiments/ms5_production_validation/REPORT.md) |
| `EVENTS_METHOD` | `bge-pretrained` | clustering method (the production one) |
| `EVENTS_STALE_HOURS` | `2` | a live feed whose last run ended longer ago than this is not extracted |
| `EVENTS_REPO_DIR` | `.` | the checkout the tick runs compose from |
| `EVENTS_LIVE` | `0` | paid extraction requests |
| `EVENTS_MAX_COST_USD`, `EVENTS_DAY_CAP_USD` | `1.0`, `6.0` | per run, per UTC day |
| `EVENTS_MAX_UNJUDGED` | `0` | layer-3 articles without an answer tolerated |
| `EVENTS_PIPELINE_START` | first tick's day | days before it may be missing from a window |
| `EVENTS_RETRIES`, `EVENTS_KEEP_REVISIONS` | `2`, `8` | step retries; revisions kept besides the current and its predecessor |
| `EVENTS_ACCEPT_MODELS` | empty | models whose cached answers count besides the extractor's primary one (`deepseek` for Disruption fallbacks) |
| `EVENTS_EVENT_STORE` | `1` | `0` turns the persistent event step off |
| `EVENTS_GCS_URI` | unset | `gs://bucket/prefix`: copy each published revision there after publication (see below) |
| `EVENTS_STORIES_FILE` | unset | story export, relative to the data folder (e.g. `live/stories-export.jsonl.gz`), the membership exporter joins; unset = no exporter step, no export |
| `EVENTS_STORIES_FROM_LIVE` | `0` | `1`: each tick builds the story export from the window's `live/stories/<day>.jsonl` (see Exporter step); the live deployment's setting. Not with `EVENTS_STORIES_FILE` |

## Cache-only mode (`EVENTS_LIVE=0`, the default)

Extraction runs with `--allow-uncached`: an article without a cached answer becomes `api_error` for that run (so the day is
reported as partial) and no model is called. With `EVENTS_ACCEPT_MODELS=deepseek`, Disruption answers cached from the
fallback model count as answered. This is how the pipeline is exercised on already extracted data without spend.

## Exporter step

After clustering, the tick runs the event-clustering membership exporter
(`python -m trade_risk_event_clustering.membership`) once per revision, over the selected clustering run of **every**
scope, fresh or carried, joined to the story export. Exit code 2 means the exporter refused: the revision is published
without an export (an export is never carried over from an older revision, so mentions and stories cannot be mixed from
different inputs). The publisher records the export's sha256 and row count in the pointer and manifest.

With `EVENTS_STORIES_FROM_LIVE=1` the story export is built by the tick, after clustering: every day of the 7-day window
that has a `live/stories/<day>.jsonl` (the files the live processor writes and the API serves), one row per story id,
written atomically to `pipeline/events/stories-window.jsonl.gz` and recorded in the tick's `stories` field. The exporter
and the event store both join to it, so the membership names the stories the API loads. A window with no live story
publishes without an export and records an alert.

## Persistent events (`event-store-v1`)

Between clustering and publication the tick runs `python -m trade_risk_event_clustering.eventstore` (see its docstring for
the rules). It gives each cluster of the rolling window a persistent event id (shared mentions first, then a conservative
BGE similarity to stored events), keeps the mentions of an event after they leave the window (with story id, title, URL,
source and date), derives `quiet` from the newest mention and `resolved` from Disruption's `disruption_status` only, and
drops a resolved event 30 days after its `resolved_at`. Nothing expires otherwise; Policy stays `unknown`. A Disruption event whose latest
status says resolved but whose last five known statuses went resolved -> ongoing/threatened again (a chained cluster)
is `unknown` (`lifecycle_basis` `conflicting_status`), not resolved.

The state lives inside each grouping revision, as two exports hashed like every other file: `event-store-v1` (what the API
reads: event rows and member rows) and `event-store-vectors-v1` (representative vectors, internal). The next run reads the
newest published revision that has both. If the step is refused or fails, the revision is published without them and an alert is
recorded; ids do not restart because the next run reads the last good store. A carried scope carries its store block too
(`meta.scopes.<scope>.source` is `carried_forward`). Rollback is a pointer move, so it restores the store of that revision
with its mentions.

## GCS copy

With `EVENTS_GCS_URI` set, after a revision is published the tick copies its folder to `<uri>/revisions/<revision>` and then
`CURRENT.json` to `<uri>/CURRENT.json` (`gcloud storage`, on the host; credentials from the VM). A failed copy is an alert, not a
failed tick, and the pointer is never copied before the files. Old revisions on GCS are not pruned: use a bucket lifecycle
rule. Not enabled by default and not exercised against a real bucket.

## Freshness of carried scopes

When a scope fails and is copied from the previous revision, its manifest block has `carried_forward: true`,
`carried_from` (the revision it was copied from), `carried_since` (the revision that first carried it),
`stale_batches` (how many 15-minute batches behind the revision's `covers_through_batch` it is) and its own `source`
(`as_of_day`, `covers_through_batch`, `l3_runs`, `built_revision`, `built_at`). The pointer repeats the short form and the
flag `carried_forward`. A consumer must treat a scope with `source.l3_runs` different from the revision's `l3_runs` as
stale input. The exporter joins each scope's own selected clustering run (a carried scope's `clustering_run`).

## Publication

`event-clustering publish` (src/event-clustering, `grouping.py`) validates each scope's selected clustering run and only
then moves `<data>/grouping/CURRENT.json`: window ends on the tick's day; assignment coverage 1.0; no days without an
extraction run from the pipeline's start on; partial days only for today and yesterday (a closed day whose only
unanswered articles are a few `invalid_output` ones, at most 2% of its eligible articles, also publishes: the model's
answer will not change on a retry; it is flagged `invalid_output_tolerated`, and `api_error` / `budget_stopped` days stay
refused); not older than the published revision; at least one mention. A revision is an immutable folder (`revisions/<rev>/manifest.json`,
`mentions.<scope>.jsonl`, optional exports); a rollback is a pointer move; old revisions are pruned except the current and
its predecessor. The clustering job itself also refuses to replace its own `CURRENT.json` with a sparser or older window
(`--allow-regression` overrides). The API reads the pointer; the field names are in `grouping.py`.

## VM setup

`src/deployment/vm/vm.sh events` sets the pipeline up on the VM after `vm.sh deploy` (the live path must run there,
`vm.sh live`):

```
src/deployment/vm/vm.sh events      # build the events images, install events-tick, its units and settings; events-tick plan
src/deployment/vm/vm.sh events on   # start events-tick.timer (every 15 minutes; a grouping at most every EVENTS_CADENCE_MIN)
src/deployment/vm/vm.sh events off  # stop it
```

- `/usr/local/bin/events-tick` links to `src/deployment/vm/events-tick.sh`, which runs the tick from the repository it
  is in, with `PIPELINE_DATA_DIR=<repo>/data` (the live path's data folder).
- Settings: `/etc/default/events-tick`, installed from `src/deployment/vm/events-tick.defaults` the first time and never
  overwritten. The template groups policy and disruption, joins the live stories (`EVENTS_STORIES_FROM_LIVE=1`) and
  keeps `EVENTS_LIVE=0`: until it is set to 1 there, ticks use cached answers only. Set `EVENTS_PIPELINE_START` to
  the go-live day.
- The BGE model cache is read from `<repo>/data/models/hf_cache` (`CLUSTERING_MODEL_CACHE`; `vm.sh deploy` keeps
  `data/`). The clustering container has no network, so the cache is copied there before the first tick.
- The extractor calls Vertex AI as the VM's service account (`vm.sh grant`), with `GOOGLE_CLOUD_PROJECT` from the
  settings.
- `vm.sh publish` copies `data/grouping` to the serving bucket, where the API on Kubernetes reads it
  (`API_EVENT_MEMBERSHIP_PATH=/serving/grouping`).

## Tests

`PYTHONPATH=src python3 -m pytest tests`, or `uv run --frozen pytest -q` as CI runs it. Unit tests use a fake runner and a fake data folder (readiness, cadence, late
data, empty and partial results, retries, overlap, repeated runs, budgets, backfill, CLI). `test_end_to_end.py` runs the
tick against the real clustering job and publisher in process on synthetic mentions (only the extractor is faked) and
needs the clustering package's environment.

## Not covered

The pipeline runs on the VM: on 2026-12-14 the deployed API's `GET /api/v2/live` reported a `bge-pretrained`
grouping of both scopes published that day over a 7-day window (917 Policy and 245 Disruption events). The committed
template still keeps `EVENTS_LIVE=0`; the VM's own `/etc/default/events-tick` decides. This README records no measured
run times or costs of the live ticks: the results below are from local Docker runs in cache-only mode. Extraction is
still sequential per article (one run takes about 15 to 45 minutes in a busy hour). Cadence 15 has not been measured
with live extraction.

## Local Docker validation (2026-10-12 Policy and Disruption data, `EVENTS_LIVE=0`)

Real `event-extractor` and `event-clustering` images through `docker compose --profile events`, with the exporter:

| Scenario | Result |
|---|---|
| first tick | `ok`, 0 USD; 731 Policy + 495 Disruption mentions, 190 / 120 clusters, 1226 export rows |
| clustering vs the reference snapshots of the same day | identical mention-to-cluster assignment, same config hash |
| repeated tick | `skipped`, `no_change`, no container started |
| a step hangs (model call, container) | the extractor's genai client times out each request after 120 s (`request_timeout_s`, not in the cache key) and retries 5 times with backoff; a step over its timeout has its own container removed (`docker rm -f`, containers are named `events-<data dir hash>-...`); a tick killed from outside leaves containers that the next tick removes and reports in `alerts` |
| late batch (new layer-3 run id for the same day) | `ok`, new revision; clustering embedded 0 and reused 731 / 495 vectors |
| one clustering scope fails | `partial`, other scope published, failed scope carried with `carried_from`, `carried_since`, `stale_batches`; watermark not moved; next tick published both |
| rollback | pointer moved to the previous revision, hashes verified |

Clustering time, cold vs warm vector store: Policy 29.3 s vs 2.1 s, Disruption 16.7 s vs 1.8 s (2 CPU container).

## CI

`event-pipeline` is a service of the CI matrix (`.github/workflows/ci.yml`): ruff `E9,F`, then
`uv run --frozen pytest` with line coverage held to 70%, like every other Python service. `tests/test_end_to_end.py`
skips itself there, since `trade_risk_event_clustering` is not installed in this environment; it runs where the
clustering package is importable. CI has no path filters, so changes to `docker-compose.yml` and
`src/deployment/vm/events-tick.*` are covered by every run.

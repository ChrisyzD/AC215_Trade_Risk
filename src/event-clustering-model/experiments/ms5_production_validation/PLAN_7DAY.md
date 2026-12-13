# Seven-day production data: B6 (one-hour extraction test) and B7 (seven-day backfill)

Status: **proposal, not started.** No paid call has been made. Each paid step below needs explicit approval of its budget
and configuration.

## 1. Window

**2026-11-30 (Mon) to 2026-12-06 (Sun), UTC.**

- It is the most recent complete calendar week. Layer 1 deduplicates by calendar week, so a Monday-to-Sunday window
  is the native unit (`backfill2026.sh` works the same way). A window that crosses a Monday mixes two dedupe weeks.
- It overlaps the web app's live data. The VM live feed served 2026-11-30 to 12-02 (1,627 stories) before it was
  stopped. Stories, story ids (GKGRECORDID) and Layer 3 fields are produced by the same processor code, so the API can
  read the result as a seed (`processor stories`).
- No local day qualifies. Local L3 exists only for 20261012, 20261026, 20261109 and 20261116.
- The 2026 backfill (`data/backfill2026`, on the operator's machine) is not usable for this. It runs Layer 3 with
  `LAYER3_INPUT=us_policy`, which drops every Disruption article and non-US Policy.
- The live VM feed is not usable either. It has gaps (stopped on 12-02 and 12-08), and 18% of articles were unjudged
  in the 12-02 18:00Z batches.

Alternative if the user prefers the newest data: 2026-12-07 to 12-13 cannot be complete before 12-14, which is too late
for integration testing.

## 2. Inputs and their integrity checks

| Layer | Source | Cost | Check before going on |
|---|---|---|---|
| Collect | GDELT GKG 15-minute files, `collect --backfill 20261130000000 20261206234500` | $0 | ≥ 638 of 672 batches (`backfill2026.sh` rule); list the missing slots. GCS `clean/gkg` (the collector's copy) is the cross-check |
| Layer 1 | `processor layer1 … --allow-missing` | $0 | Rows kept per day in 8–10k (Oct–Nov range: 8,423–9,765) |
| Layer 2 | Student model (`LAYER2_SCORER=student`), local copy of the registered model, the same run id as production | $0 | Kept per day in 9.6–14.4% |
| Layer 3 | `gemini-3.8-flash`, profile `quality` (prompt v5, fingerprint `bab11a8108d2`), `LAYER3_INPUT=all` (the live path's setting) | Paid | `processor layer3 … --plan` gives calls and USD with no call. After the run: unanswered = 0 per day, or retried |
| Event input | `event-extractor day DAY` builds event_input, dataset and fulltext from Layer 3 (no LLM; 2.5 s per day measured, B4) | $0 | Tiers A/B/D/E counts per day |
| Extraction | Policy `extract-v2` (frozen: prompt `c96251d8`, schema `0b524535`, `gemini-3.8-flash`, seed 215, thinking LOW). Disruption `extract-disruption-v1` (prompt `771546fc`, schema `dc21ba40`), **Gemini only** | Paid | Per scope: status counts; invalid_output and api_error listed by article id |
| BGE | `bge-pretrained` unchanged (`online_best`, 0.75, k 10, `same_article=false`), per day and `--as-of 20261206` (7-day window) for each scope | $0 | `complete_window=true`; coverage against `processor stories` |

## 3. Expected volume, cost and time

Estimated from 20261012, 20261026, 20261109 and 20261116 (local, measured) and the VM feed of 2026-12-02 and 12-07.

| Step | Per day | Week | Unit price (measured) | Week USD |
|---|---|---|---|---|
| Layer 3 calls | 807–1,410 (VM 12-07 catch-up: 1,050) | 5,600–9,900 | $0.0064 per call | **$36–63** |
| Policy extraction | 290–460 eligible articles, ~1.03 requests each | 2,100–3,300 | $0.0061 per article | **$13–20** |
| Disruption extraction | 230–360 eligible articles, ~1.03 requests each | 1,600–2,500 | $0.0070 per article (Gemini) | **$11–18** |
| BGE | 700–1,200 mentions per scope per day | about 5–8k mentions per scope | $0 | $0 |
| **Total** | | about 9,300–15,700 calls | | **$60–101** |

Proposed caps: Layer 3 ledger **$80**; extraction ledger **$50** (shared across days and both scopes, `--ledger
--ledger-cap`). Total hard cap **$130**, about 43% of the ~$300 credit. A step stops at its cap and resumes from the
cache at no cost.

Time, if Gemini capacity holds:

- Layer 3: about 25–35 min per day at concurrency 16 (20261012: 1,411 calls in 34 min), about 3–4 h for the week.
- Extraction: about 15 answers per minute with 8 shard processes (measured), so about 4,300 requests take about 5 h.
- Free stages and BGE: under 1 h in total. Window BGE: about 70 s per scope at 5.1k mentions in 2 CPU / 2 GB (B1).
- **About 9–11 h of wall time**, best case. With 429s it can stretch into 1–2 days: on 12-02 the extractor's 429 rate was
  28% with 8 shards. Days run in order, so day snapshots and Session A's integration can start after day 1.

## 4. Capacity and credit risks

1. **Shared Gemini capacity.** Vertex refused `gemini-3.8-flash` for this project after about 6,700 calls per Pacific
   day (12-01, 12-02) and for hours at a time (12-02, 05:17–08:04Z). The week needs about 2,100–2,800 calls a day. That
   fits only if the 2026 backfill does not run at the same time. **Confirm with the backfill operator before starting.**
   Spread over 3–4 days if needed: about 1 day of Layer 3 plus 1 day of extraction per calendar day.
2. **Credit coverage (to verify before B6).** Gemini on Vertex AI is a Google first-party SKU (service
   `C7E2-9256-1C43`). Whether the credit applies to it, and to the DeepSeek Model Garden partner model (MaaS), must be
   read from the billing account's credit scope (Console > Billing > Credits). This could not be checked: gcloud needs
   re-authentication. Until the DeepSeek scope is confirmed, the plan uses **no fallback model**. The `us` endpoint
   (same model, budget price 1.65/8.25) is the only fallback.
3. **Budget guards.** The extractor refuses runs over 40 articles or $1 unless overridden. B7 passes
   `--allow-large --max-cost <day cap>` with the campaign ledger. Layer 3 runs under `layer3_guard` with its own ledger.

## 5. B6: one-hour extraction test (gate for B7)

Purpose: measure the 429 rate, wall time and real cost of one hour of extraction under contention, and validate the
budget/ledger path before the week. With `processor-live` stopped, B6 runs on the first busy hour of 2026-11-30 after
its Layer 3 is done (B6 therefore follows B7's Layer 3 of day 1).

| Setting | Value |
|---|---|
| Selection | Articles of one UTC hour (`extract --select ids --ids-file`), both scopes: about 25–60 articles (10-12 peak hour: Policy 33, Disruption 29) |
| Parallelism | 4–8 shard processes over the id list, one shared ledger |
| Caps | `--max-cost 1` per scope, ledger cap **$1.50** |
| Model | `gemini-3.8-flash`, global endpoint; no fallback |
| Pass | Finishes in under 15 min; 429 rate recorded; spend ≤ $0.50; every article ok / no_events, or listed |

## 6. Execution order (after approval)

1. Re-authenticate gcloud (user): `! gcloud auth login` and `! gcloud auth application-default login`. Then run the
   read-only checks: billing credit scope; GCS `clean/gkg` for the 7 days; B5 (Vertex 429/latency metrics,
   2026-11-25 to 12-08).
2. Free stages for the week (collect, L1, L2 student) into a new data folder, then `processor layer3 … --plan`
   (no call), which gives the exact calls and USD. **Report and wait for go.**
3. Layer 3 for day 1 → B6 → report → extraction and BGE for day 1 → hand day 1 to Session A.
4. Days 2–7 the same way, then BGE `--as-of 20261206` for each scope (the 7-day window), with B1-style timing and peak
   memory for the window.
5. Report: coverage, failures, 429 rate, spend by step, runtime, and the cluster-size and over-merge diagnostics of the
   7-day window (`ml_quality.py` style).

Outputs go to a new data folder in the worktree (`data/ms5-week-20261130/`), never into the primary checkout's
`data/dev`. Nothing is uploaded or deployed.

# Seven-day production data: B6 and B7 results (2026-11-30 .. 2026-12-06)

Executed 2026-12-10 according to [PLAN_7DAY.md](PLAN_7DAY.md). Constraints: Gemini 3.8 Flash only (Vertex AI, global
endpoint), no third-party fallback; hard caps of $130 in total, $80 for Layer 3, $50 for extraction and $1.50 for B6.
The data is local only (`data/ms5-week-20261130/`, gitignored); `HANDOFF.md` there lists every run id. Nothing was
uploaded or deployed, and no live service was changed.

## 1. Spend and calls

| Step | Calls | Errors | Cap | Spent |
|---|---|---|---|---|
| Layer 3 (7 days) | 5,736 (plan 5,733) | 3 call failures; 99 HTTP 429 refused and retried | $80 | $47.12 charged by the guard; about $37.9 by tokens |
| B6 (20261130, hour 15) | 36 articles | 0 | $1.50 | $0.20 |
| Extraction (7 days, including B6) | 3,359 answered | 44 (39 × 429, 5 × 503), 1.3% | $50 | $22.55 |
| **Total** | | | **$130** | **$69.67** (guard accounting) |

Layer 3 used 20.8M prompt tokens and 0.91M output tokens. The guard charges a timed-out request at its worst case, and
some requests timed out while the laptop slept (§4). That is why the guard total ($47.12) is above the token-based
cost, which matches the plan ($38.48). No cap was reached and no stop condition fired.

## 2. Daily completeness

| Day | L1 kept | L3 calls | Policy eligible: ok / no_events / invalid | Policy mentions | Disruption eligible: ok / no_events / invalid | Disruption mentions | Stories | Extraction $ | 429 rate |
|---|---|---|---|---|---|---|---|---|---|
| 20261130 | 9,054 | 944 | 349: 270 / 79 / 0 | 434 | 203: 157 / 45 / 1 | 254 | 703 | 3.17 | 1.1% |
| 20261201 | 9,773 | 945 | 365: 306 / 59 / 0 | 512 | 172: 131 / 41 / 0 | 216 | 700 | 3.55 | 5.2% |
| 20261202 | 9,130 | 931 | 375: 308 / 66 / 1 | 542 | 177: 154 / 23 / 0 | 255 | 698 | 3.51 | 0.7% |
| 20261203 | 9,410 | 953 | 392: 326 / 65 / 1 | 579 | 153: 119 / 34 / 0 | 183 | 672 | 3.43 | 0.0% |
| 20261204 | 8,417 | 851 | 339: 263 / 75 / 1 | 420 | 165: 132 / 32 / 1 | 220 | 645 | 3.15 | 0.2% |
| 20261205 | 4,836 | 650 | 137: 108 / 28 / 1 | 170 | 158: 132 / 26 / 0 | 208 | 384 | 1.93 | 0.0% |
| 20261206 | 4,025 | 459 | 142: 118 / 24 / 0 | 210 | 127: 116 / 11 / 0 | 164 | 314 | 1.68 | 0.4% |
| **Week** | | **5,733** | **2,099: 1,699 / 396 / 4** | **2,867** | **1,155: 941 / 212 / 2** | **1,500** | **4,116** | | |

Every day has 96/96 raw and clean GDELT batches in GCS. Volume drops on the weekend (12-05 and 12-06). There was no
`api_error` and no data gap. The 6 `invalid_output` articles are marked partial in the clustering manifests
(`--accept-partial`). Every daily extraction answered from its response cache in the final pass (`cached_requests`
equals `requests`), so the published runs did not make any live calls themselves.

## 3. Runtime and clustering

| Stage | Per day |
|---|---|
| Layer 3 (concurrency 16, chunks of 100) | 21–42 min without sleep; 12-03 and 12-04 took 4.1 h and 3.2 h because the laptop slept |
| Extraction (6 + 6 shards, then the cache-only daily pass) | 6–34 min without sleep (372–2,031 s end to end) |
| Daily BGE job, per scope | 10–18 s |
| Story export | < 1 s |

Seven-day window (`--as-of 20261206`, production defaults, 2 CPU / 2 GB, no network):

| Scope | Mentions | Clusters | Singletons | ≥ 10 mentions | Largest | Job time (embed / cluster) | cgroup peak |
|---|---|---|---|---|---|---|---|
| Policy | 2,867 | 804 | 511 | 52 | 170 | 41.2 s (38.2 / 1.2) | 780 MiB |
| Disruption | 1,500 | 245 | 148 | 22 | 482 | 22.6 s (21.2 / 0.3) | 747 MiB |

These are consistent with B1: about 75 mentions/s for embedding with an empty vector cache, and memory well under the
2 GB limit.

Largest clusters, from manual inspection of their descriptions:

- **Disruption, 482 mentions** (341 articles, every day of the week): Strait of Hormuz mine strikes, tanker fires and
  IRGC actions. The topic is coherent, but single-link chaining joins several distinct incidents across the week. This
  confirms §3.2 and §4a of [REPORT.md](REPORT.md): a seven-day window makes the effect larger than a single day does.
  The next Disruption clusters are 140 (Houthi attacks on Saudi ports and energy sites) and 64 (Hormuz shipping attack
  summaries).
- **Policy, 170 mentions**: mostly the USTR Section 301 tariff proposal on India, plus chained neighbours such as a
  presidential semiconductor tariff threat. The next clusters are 141 (US–India trade negotiations, with some
  India–Canada) and 123 (Nvidia CEO testimony on export controls and chip smuggling).

Production defaults were not changed: threshold 0.75 for both scopes and no size cap, as decided. The Disruption
threshold question stays open until it is checked on the Test reference.

## 4. Operational findings

1. **No request timeout in the extractor's Gemini client.** The laptop slept, and 12 in-flight extraction requests
   then hung for about 8 hours with no error. They were killed and the day was resumed, and the response cache made
   the rerun free. Layer 3 was not affected because its guard has a 180 s per-call timeout. Any unattended runner
   should set an HTTP timeout on the genai client or wrap calls in a watchdog.
2. **Sleep inflates Layer 3 time and guard accounting.** Requests that time out are charged at their reservation.
   `caffeinate -dims` was used for the rest of the run; it does not prevent sleep when the lid is closed.
3. **429s were not a constraint at this volume.** The extraction 429 rate was 0–5% per day, and Layer 3 refused 99
   requests out of 5,736 calls; all of them succeeded on retry.

## 5. API integration check (reported by the API integration session)

The window was consumed read-only. `SHA256SUMS.window` verified. The `event-membership-v1` export pinned Policy
`b862d5` and Disruption `fba2c3`: 4,367 rows, 0 unmatched mentions and 0 category mismatches. The API probe on four
profiles found 0 problems, and the browser checks showed 0 console errors. The chaining is visible in the product. The
482-mention Hormuz cluster is a single card with 341 reports on a crude-oil profile. On a diesel profile, the #3 card
is a chained 34-report Policy cluster (presidential determinations and Syria), matched through one Russian diesel
article.

## 6. Pipeline replay (reported by the pipeline session)

The pipeline session replayed the window cache-only. Its clustering reproduced both snapshots exactly, with a
one-to-one cluster mapping and coverage 1.0. Cold runtime was 49 s (Policy) and 27 s (Disruption). With a warm vector
store it was 4 s and 2 s.

Two changes there were approved on 2026-12-11:

- A closed day can now be published when its only unanswered articles are `invalid_output` and they are at most 2% of
  the day. Such a day is flagged `invalid_output_tolerated`. Days with `api_error` or `budget_stopped` are still
  refused.
- The threshold for matching an event to an earlier one across days was raised from 0.82 to 0.90.

Lifecycle: the 482-mention Hormuz cluster (`evt-03610ca2b02b`) was ongoing throughout and was not changed. The event
wrongly labelled `resolved` was the 140-mention Houthi / Red Sea chain (`evt-4f795914f024`), whose statuses flipped
between resolved and ongoing; it is now `unknown` with `lifecycle_basis` `conflicting_status`. After the pipeline
session's lifecycle fix, five events changed from `resolved` to `unknown`.
The clustering threshold stays at 0.75. No new threshold experiment was run and the Test labels were not read.

## 7. Open items

- Credit coverage could not be verified, because the billing account and the Budget API are not readable by this
  account. Spend above is from local ledgers, not from billing.
- Before scheduling any paid backfill, check that no other paid backfill runs at the same time; that was not
  confirmed with a backfill owner.

# Ambition log

Decisions, evidence, what was tried and dropped. Newest first.

## 2026-11-28: the plan cut to what two weeks allow

- **Where we are.** C1 and C2 are done. C3 (11/24) was not delivered: layer 3 fetches text and extracts with Gemini, but nothing links a story to a candidate, and the clustering model (PR #24) is a draft. No commit landed between 11/19 and 11/28. Milestone 4 is due 11/30 and milestone 5 on 12/12; the repo has no Kubernetes configuration yet.
- **Order of work from here.** Milestone 4 on the news line, then milestone 5, then the news line: each 15-minute GDELT batch reaching the page (today the app serves a fixed export of 26–27 September 2026), and Gemini's judgment of a storyline's next stage. The side track gets no further work.
- **Cut** (the table at the top of PLAN.md has each item): H4, the PO dollar evaluation, Section 232, non-US candidates, the news linker and news features in path (a), layer 1 as SQL, the 2024 replay, human adjudication and the leakage spot-check, the forecaster's weekly retrain and the live three-path forecasts.
- **Reduced.** Gemini report writing: templates and the matching cards in the app, the checked Gemini report for one worked example.
- **Path (b) moved to the news line.** Gemini judges whether a storyline reaches its next stage within the user's window, and shows the evidence it relied on. The output format (a number, or a few named levels) and the test are to be agreed before it is built.
- **The main line is the GDELT news stream**: layers 1–3, storylines, matching to the user's lanes, next-stage odds, the card. The official-records forecaster (path (a) on Federal Register and ITC notices; in practice AD/CVD with 446 event rows, Section 301 with 13) is a side track. It keeps its measure pages and report card and gets no further work. The news stream no longer feeds it.
- **Sealed 2025 is not opened.** It is side-track work. 2025 stays sealed and the report card says so.

## 2026-11-12: path (a) A/B search; per-stage duration bins beat every baseline

- **Protocol** as written in `experiments.py`. Each test year from 2020 to 2024 is forecast by a model fitted only on rows settled before that year. The out-of-fold rows are pooled. A challenger is promoted only if the 95% bootstrap upper bound of its paired log-loss difference against the champion is below 0 (resampling candidates) and its Brier is no worse. 2025 is not read. All 103 runs are in `src/forecaster/data/experiments/<track>/runs.jsonl`, losers included. AD/CVD registry: 142 cases (99 effective, 16 terminated, 27 open), after the "Determinations" ⊃ "termination" and "materially retarded" parser fixes.
- **First pass (24 runs).** On AD/CVD and on the pooled track, nothing beat the `stage_duration` baseline. The reason was that `stage_duration` is a lookup by stage × weeks-in-stage bin. It can draw the jump in the hazard at a statutory deadline, and `log weeks in stage` cannot draw that shape. This also explains why "time features hurt": a monotone log term misfits a hazard that rises and falls.
- **Protocol changes after the first pass.** These were made after seeing results; they are listed here so the forking path is on record.
  1. A new feature group `dur_bins`: weeks in stage, binned (0-3, 3-6, 6-9, 9-13, 13-20, 20-30, 30-45, 45+), one set per stage. This is the standard piecewise-constant baseline hazard of a discrete-time model. The bins were chosen before the second pass and have not been tuned.
  2. When round 1 promotes nothing, the search keeps going from the lowest-log-loss variant instead of stopping. It stops after two consecutive rounds with no promotion.
- **Result** (out-of-fold, 2020–2024; d = champion − best baseline, 95% CI):

| track | events (rows) | best baseline log loss | champion | log loss | Brier | d log loss | recall top 10% |
|---|---|---|---|---|---|---|---|
| AD/CVD | 446 | 0.198 (`stage_duration`) | stage + dur_bins, C=2 | 0.173 | 0.0588 | −0.025 [−0.048, −0.007] | 0.57 |
| pooled | 459 | 0.135 (`stage_duration`) | stage + dur_bins + announced, C=0.5 | 0.093 | 0.0305 | −0.042 [−0.073, −0.022] | 0.85 |
| 301 | 13 | 0.073 (`stage_duration`) | v0 (stage + time + docs + announced) | 0.014 | 0.0019 | −0.059 [−0.127, −0.023] | 0.92 |

- **Near misses (not promoted).** Adding `deadline` (windows on weeks since Commerce's initiation, preliminary and final) to the champion: on AD/CVD, log loss 0.153, Brier 0.0446, recall 0.66, d = −0.020 [−0.043, +0.007]; on the pooled track, log loss 0.081, Brier 0.0237, recall 0.94, d = −0.012 [−0.024, +0.0002]. Both are large point gains whose intervals just touch 0.
- **What did not help.** `extra` (log weeks-since plus f_* flags) hurts on its own. `balanced` class weights wreck calibration (log loss +0.10 to +0.24), as expected. `pool` and `instrument` are within noise. The C grid is flat between 0.5 and 10.
- **Caveats.**
  - Event counts are rows, not cases. Each case contributes up to 8 overlapping rows, which is why the bootstrap resamples cases.
  - 301 rests on 13 events, and its "announced" signal partly restates the scheduled effective date, the circularity flagged on 2026-11-11.
  - 103 looks under a 95% rule: one or two spurious promotions would not be surprising. The size and the consistency across tracks of the dur_bins gain (removing it costs +0.05 to +0.08 in every track) make it unlikely to be one of them.
- **Proposal for the sealed 2025 test (to be agreed before 2025 is opened).** Score exactly two variants per track, the champion and champion + deadline, once each. No refitting after looking.

## 2026-11-11: path (a) v0 trained; registry and forecaster containerized

- **Model** (`src/forecaster/src/trade_risk_forecaster/hazard.py`, `path_a.py`): discrete-time hazard, one row per action candidate per week, three outcomes (nothing / effective / terminated, so withdrawal competes rather than censors), multinomial logistic regression with L2 (`C = 0.5`). Official features only: stage, log weeks in stage, log weeks since the first document, log documents known, and where the announced effective date known at `t` falls. P(effective by a date) is the cumulative incidence over the weeks to that date, so the same model answers a user's PO date; scored here at the 8-week horizon to pair with the baselines.
- **Periods** as in PLAN §7. Hazard training rows close their week before 2023-07-01. Baselines are fitted on development rows whose 8-week horizon closes before 2023-07-01. Validation rows are issued 2023-07-01 onwards and must settle by 2024-12-31, so nothing issued after 2024-11-05 is scored. `run` refuses a registry that holds documents from 2025.
- **Result** (registry `stage_events` sha256 `ca464417…`, settlement provisional):

| | rows | events | hazard Brier / log loss | best baseline Brier / log loss | verdict |
|---|---|---|---|---|---|
| Development (in-sample) | 2,583 | 47 | 0.0113 / 0.058 | announced: 0.0115 / 0.061 | description only |
| Validation | 1,456 | **1** | 0.00001 / 0.003 | announced: 0.00036 / 0.017 | **inconclusive** (< 10 events) |

- **What this does and does not show.** The pipeline works end to end: registry → weekly panel → train → score → W&B, reproducible from the registry hash and commit. It shows nothing about skill. Validation has one settled event because most Section 301 actions took effect before mid-2023, and the panel stops at a candidate's first effective date. The announced-date features are close to circular while settlement uses scheduled dates (baselines.py caveat), so the hazard model's edge in development is mostly "the notice said so". Both problems need the same fixes: HTS-verified settlement, the adjudication queue resolved, and more instruments (232, AD/CVD) or every effective date of a candidate rather than only its first.
- `score` now reports `inconclusive` whenever a period has fewer than 10 events (`MIN_EVENTS`), so an underpowered result cannot be read as a pass.
- **Containers.** `src/forecaster/Dockerfile` (new) and `src/measure-registry/Dockerfile` both have `dev` and `prod` targets. Compose adds `measure-registry` and `forecaster-train` (profile `model`) and `dev-registry` and `dev-forecaster` (profile `dev`). `make test-docker` runs the collector, processor, registry and forecaster suites in their containers (94 + 16 skipped, 84, 65, 34 passed). `make registry` and `make train` (`WANDB=online` to log to W&B) also run in Docker. W&B offline checked inside the container; online needs `WANDB_API_KEY` in `.env`, passed at run time only.

**Next**: settle against HTS releases and count every effective date (not only the first) so validation has events; then the API serves registry candidates with path (a) probabilities.

## 2026-11-02: adjudication queue prefilled; 10 rows set aside for blind review

- All 69 rows of `src/measure-registry/data/registry/adjudication_queue.csv` are prefilled in `src/measure-registry/adjudication/queue_prefilled.csv`: a suggested resolution, the verbatim source passage and its offset, confidence (58 high, 11 medium) and a note. `resolution`, `resolved_by` and `resolved_at` stay blank for the human reviewer. Suggestions are marked `claude prefill (unverified)`. `check_passages.py` confirms every quote is in the cached FR text (97 pieces, 0 errors). Only the 44 cached 2018–2024 texts were read.
- **Blind second review:** 10 rows chosen by `select_blind.py` (seed 215, stratified by reason) **before** any suggestion was written. `blind_review_10.csv` holds them without suggestions; the second reviewer fills it without opening the prefilled file. Agreement is reported as raw agreement and Cohen's kappa.
- **Systemic findings for the registry:** candidates should be split by tranche, not by API docket (the List 1 final sits under the List 2 docket); the 28 `no_docket` rows mostly link to the docket of the tranche they modify; one DST termination links to five dockets, so links must be one-to-many; 2 of 3 `date_without_year` rows are citations, not schedules; the 7 DST actions were suspended at adoption and settle as never effective. Six rows need outside material (graphic annexes, an HTS check, two inferred dockets, two scope calls), listed in the file's `note` column.

## 2026-11-02: H1 pre-registered, then run

- **Pre-registered before the first H1 query:** 10 development-period episodes and their match terms, fixed in `src/forecaster/src/trade_risk_forecaster/h1.py` (`EPISODES`): List 1, 2 and 3 proposals; EU large civil aircraft; List 3 to 25%; List 4 proposal; France DST; the August 2019 rate increase; the 2020 multi-country DST investigations; Vietnam. T0 = the first public-inspection time of the episode's registry candidate. Window [T0 − 120 d, T0 + 7 d]. A mention is a GKG record whose URL words or page title match all of the episode's terms (no full text, so paywalled outlets count). Markers: first mention, and coverage onset (first day from T0 − 60 d with ≥ max(5, 3 × the baseline daily median)). Reported for all matches and for title matches only.
- **Dry run:** 225 GiB, estimated $1.37 against a $5 cap.
- **Run:** billed $1.37 (225 GiB, one query per episode, each capped at its dry-run bytes + 20%).

| Episode | T0 (first FR public inspection) | Matches | Coverage onset | Lead of onset | What the onset is |
|---|---|---|---|---|---|
| List 1 proposed ($50B) | 2018-04-05 | 1,062 | 2018-03-22 | 14 d | Presidential memorandum, 2018-03-22 |
| List 2 proposed ($16B) | 2018-06-19 | 22 | 2018-06-15 | 4 d | USTR announcement of the lists, 2018-06-15; the matches that day are mostly China's same-day $34B retaliation |
| List 3 proposed ($200B) | 2018-07-16 | 1,063 | 2018-06-19 | 27 d | Presidential threat of $200B, 2018-06-18 |
| EU aircraft proposed | 2019-04-11 | 312 | 2019-04-09 | 2 d | USTR press release, 2019-04-08 |
| List 3 to 25% | 2019-05-08 | 130 | 2019-05-05 | 3 d | Presidential tweet, 2019-05-05 |
| List 4 proposed ($300B) | 2019-05-16 | 308 | 2019-05-10 | 6 d | USTR statement starting the process, 2019-05-10 |
| France DST | 2019-07-15 | 120 | 2019-07-10 | 5 d | USTR announcement, 2019-07-10 |
| Rate increase Aug 2019 | 2019-08-27 | 1 | none | – | Terms too narrow (needed both a rate and "raise"); a miss of the method, not evidence |
| DST, 10 jurisdictions | 2020-06-04 | 159 | 2020-06-02 | 2 d | USTR announcement, 2020-06-02 |
| Vietnam | 2020-10-07 | 44 | none | – | Too few matches to reach the onset threshold |

- **Reading.** Coverage onset precedes the first Federal Register document in 8 of 10 episodes, by 2–27 days (median 4.5). But in every one of the 8 the onset is news *reporting an official announcement* (a presidential memorandum, statement or tweet, or a USTR press release) that came before the FR notice; checked on the onset-day URLs of each episode. Real pre-announcement rumor ("report: tariffs to be announced tomorrow", 2018-03-21) is thin and a day or so ahead. Only 2 of 10 give a lead of two weeks or more, so news alone would not meet the 4-week lead target here.
- **"First mention" is not usable as a marker.** It fires on unrelated stories that share the terms (e.g. a May 2018 story on a "$200 billion" trade-surplus demand); leads of 56–119 days are false. Coverage onset is the marker to keep.
- **Title-only matches don't exist before 2020.** GKG `Extras` has no `<PAGE_TITLE>` in 2018–2019 records in these windows, so only URL words count there; from 2020 titles are present (DST: 148 of 159 matches by title).
- **Which H1 row (PLAN §3.3):** for Section 301 on development years, closest to **"Depends on the instrument"** with a twist: the earliest signal is official but *not* the Federal Register: White House and USTR announcements lead the FR by days to weeks. Consequence: add USTR press releases and presidential documents/statements as a dated official stream (cheap, point-in-time), and keep news for the threat stage (List 3: 27 days), non-US measures and evidence. Preliminary: 10 Section 301 episodes only; 232 and AD/CVD not yet run. Not re-run with changed terms; any term change will be reported as a declared post-hoc sensitivity.

## 2026-11-02: 2025 opened once for both paths; rare-event metrics; Vertex AI set up

- **2025 opening (team decision):** 2025, and path (b)'s whole post-cutoff window, is opened once, for paths (a) and (b) together, after both are frozen and the freezes are committed. Nothing about 2025 outcomes is looked at before then. PLAN §3.4 and §7 updated; this replaces "Sealed B after Sealed A is reported" and "path (b)'s 2026 part once its prompt is frozen".
- **Evaluation (team decision):** at a ~1.7% weekly event rate, Brier alone favours "never happens". PLAN §7 now adds log loss (paired, bootstrapped), event-conditional recall at 1/2/4/8-week leads and median lead, and "never happens" and base-rate reference rows. A path that beats the baselines on Brier but not on log loss or event recall is reported as not passing.
- **Vertex AI:** the user created `trade-risk-gemini` with `roles/aiplatform.user`; calls work on `gemini-3.8-flash`, and `gemini-3.5-flash-lite` is in the model list. Removed from the open items.

## 2026-11-02: cutoff probe check on 3.8 Flash

- `gemini-3.8-flash`, same 247 questions, one model version, thinking level LOW (its minimum). 2021–2023: 75–100%. 2025-01 to 2025-06: 13/16, 12/16, 10/16 (lower bounds 0.57, 0.51, 0.39). 2025-07: 8/16. From 2025-09: chance. **Measured cutoff August 2025**, against the published March 2026.
- **The method works.** It separates the models where it matters: January–June 2025 gives 35/48 for 3.8 against 16/48 for Flash-Lite. This supports taking Flash-Lite's cutoff as January 2025.
- **Cost signal for the pilot:** 3.8 used 131,788 thought tokens over 247 short questions (~530 per call) at LOW, billed as output. Flash-Lite used 0. On extraction this may roughly double 3.8's per-article cost over the earlier estimate; the pilot measures it.
- If path (b) ever moves to 3.8, its window starts 2025-10-01.

## 2026-11-02: cutoff probe on Flash-Lite; path (b) window moved to March 2025

- **Probe, `gemini-3.5-flash-lite`:** 247 questions, 2021-01 to 2026-09, one model version, 0 thought tokens, ~43k tokens (well under $0.05). 2021–2023: 60–100% per block (chance 25%). 2024: 1/5, 1/6. 2025-01: 7/16 (lower bound 0.23). From 2025-03: 13–44%. **The rule gives December 2023**; 2024 is underpowered (11 questions).
- **Decision:** cutoff taken as January 2025 (3.5 Flash's published cutoff; 2025-01 mildly above chance), window from 2025-03-01. This is the safe direction: an early window leaks, a late one only loses sample. Recorded as a departure from the mechanical rule.
- **Consequence:** path (b)'s window now overlaps Sealed A/B. Its 2025 part opens only with them, after path (a) is frozen. The expected sample rises to ~180–270 candidates and ~90–140 episodes (Federal Register counts of opening documents only).
- **Cost:** Flash-Lite batch is $0.15 / $1.25 per million tokens, with no 2027 increase listed. The longer window is kept inside the approved $175 by restricting news processing to stories around candidates plus a random sample of weeks, and by biweekly path (b) backfill forecasts with one sample. New total estimate ~$130 plus the pilot.

## 2026-11-01: Flash-Lite as default; selection rule and cutoff probe written before running

- Team decision: `gemini-3.5-flash-lite` on Vertex AI `locations/global` is the default for every Gemini call (extraction, report writing, path b). The api-service default changed; every call logs `model_version` and token counts (thought tokens included), and a version change logs `ALERT gemini model version changed`. `-001` was dropped from the tests (Vertex AI has no versioned ids).
- **For the PR (Haolin):** `GEMINI_MODEL` default in `src/api-service` is now `gemini-3.5-flash-lite` (was `gemini-3.8-flash`); Gemini goes through Vertex AI with the key as fallback; `/health` adds `llm_backend`, `llm_model`, `llm_model_versions`.
- PLAN §6 now holds the pilot's model-comparison rule (keep Flash-Lite unless 3.8 is clearly better: +5 pts averaged over four fields, or +10 on one, paired interval above 0), written before the pilot.
- PLAN §3.4 now holds the cutoff probe protocol, written before the probe runs.
- **Declared quarantine exception (before running):** the cutoff probe reads US executive order titles from 2024-01 to 2026-09 from the Federal Register. Orders whose titles contain trade terms are dropped by the script before any title is printed; only per-month accuracy is reported; raw files stay in `/tmp`, outside the registry and the repo.
- **Protocol amendments before any result was seen:** (1) 2024 has too few non-trade executive orders per two-month block for four same-block options (most 2024 blocks have 1–6), so the probe starts in 2021-01, giving known pre-cutoff years as a positive control. (2) `gemini-3.8-flash` rejects the MINIMAL thinking level; it runs at LOW, the lowest it accepts, recorded per call.

## 2026-11-01: Gemini moved to Vertex AI

**What changed** (team request)
- api-service: Gemini calls go to Vertex AI (`genai.Client(vertexai=True, project, location="global")`), configured by `GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`. The API key is the fallback. A Vertex AI failure is retried with the key, and the rule parser answers if both fail. `/health` shows `llm_backend`. Files: `config.py`, `nl.py`, `api.py`, `cli.py`. Seven tests added (backend choice, fallback order, a missing key-file path is ignored). The suite has 232 tests, coverage 94%.
- Authentication is ADC only, with no key files. A `GOOGLE_APPLICATION_CREDENTIALS` pointing at no file (the `.env.example` placeholder, also in the local `.env`) would have broken ADC. It is now ignored with a warning; compose blanks it and mounts `~/.config/gcloud` read-only. `.env.example` turns on Vertex AI by default and comments the key-file line out.
- PLAN: Vertex AI access and batch prediction for the backfill (§3.4, §6).

**Evidence**
- Vertex AI (Agent Platform pricing) on the global endpoint has the same rates as the Gemini API: $0.75 / $3.75 standard, $0.375 / $1.875 batch through 2026-12-31, then double. Regional endpoints are about 10% more. Batch supports the global endpoint for base models. Cost estimates are unchanged.
- `aiplatform.googleapis.com` is **not enabled** in `dulcet-record-511903-t2` (read-only check), which explains the earlier PERMISSION_DENIED. No service account for Gemini yet. Setup commands are in the api-service README; not run, because it changes the shared project.
- Not changed: `rag-baseline` still calls Gemini with the key. It is archived and superseded by path (b).

## 2026-11-01: team decisions; plan draft 5; first commit

**Decisions (the team)**
- Weekly cap $20: approved.
- One-time backfill: a pilot capped at $20 first, to measure tokens per article and the billed price. If it lands within ±20% of the estimate, the rest is approved, up to $175 in total. Batch mode, finished before 2026-12-31.
- Path (a) takes stage and dates from Federal Register documents first; news-derived features are flagged (`official`, `news_gkg`, `news_llm`) and reported as layers.
- H1 counts a news mention from its GKG title and timestamp when the full text can't be fetched, so paywalled early reporters stay in the test.
- Post-cutoff window starts May 2026; April is reported separately.
- A cut list and a minimum demoable version were added (PLAN §9.4).

**Evidence**
- Gemini 3.8 Flash price verified on Google's pricing page (last updated 2026-10-30): $0.75 / $3.75 per million input / output tokens through 2026-12-31, then $1.50 / $7.50. Batch is half. Output includes thinking tokens. This matches the third-party figures used in draft 4.
- Model id **not confirmed**: no Gemini key in the local `.env`, and the Vertex AI publisher-model lookup returned PERMISSION_DENIED for this account. No GCP settings were changed to get around it. Needs someone with the team's key.
- Expected path (b) sample, from Federal Register counts of opening documents only (no outcomes), May 1 to Sep 5, 2026: Section 301 initiations or proposals 7, tariff proclamations 18, tariff executive orders 5, AD/CVD initiations 28, Section 232 3. That gives about 45–70 candidates and 25–40 independent episodes, so path (b)'s calibration will be inconclusive on this window.

**Committed** on `feat/ambition-plan` (no PR): PLAN, LOG, SUMMARY, CI workflow, `src/measure-registry/`.

## 2026-11-01: C1, Section 301 registry built

**What changed**
- New service `src/measure-registry/` (CLI `registry fetch-fr`, `registry build`), from the Federal Register API, 2018-01-01 to 2024-12-31. Added to the CI matrix. No other service touched.
- Quarantine: a guard raises on any document published on or after 2025-01-01: at the CLI window, on each API page before it is written, before any body fetch, and on every raw file the build reads. Tested, including a real record re-dated to 2025. Scheduled dates in 2025 from 2024 notices are allowed, because they were knowable in 2024.

**Evidence (run 2026-11-02 UTC)**
- 430 USTR documents; 198 in scope for Section 301 (15 Special 301, 6 paperwork, 3 procurement waivers under the 1979 Act excluded).
- The API's `docket_ids` is empty for 236 of 430 documents, so dockets are recovered from document bodies. 53 dockets; 74 candidates (49 actions, 24 exclusion processes, 1 review).
- Scheduled effective dates found for 24 of 36 final or modified notices. `available_at` from the public-inspection filing time, up to 3 days before publication.
- 69 rows queued for human adjudication (28 without a docket, 12 final without a date, 8 tranche splits, 7 with several dates...). The rules do not settle these; people do (PLAN §4.1).
- Non-China actions are a large share: EU large civil aircraft, digital services taxes in 10 countries plus the EU (all suspended, then terminated in 2021), Vietnam currency and timber, Nicaragua, China shipbuilding and legacy chips.
- Checks: 65 tests offline, coverage 84%, lint clean, security scan clean. A quality scan flagged `build()` (146 lines, complexity 57). Refactored into named steps and three pure modules; `build()` is now 20 lines. Rebuilt from the same raw data: every manifest field but `created_at` is equal, including the SHA-256 of each output, so outputs are byte-identical. Tests 65 pass, coverage 87%.

**Open**
- Proclamations are not fetched yet (agency filter); they matter for 232, not 301.
- The module scan wants a DESIGN.md; no team service has one, so the README carries the design notes. Not added, to keep the team's convention.

## 2026-11-01: plan draft 4, Gemini as a core stage

**Plan changes (requested before any PR)**
- Gemini is layer 3: layer 2 → full-text fetch → Gemini reads the article. It extracts the measure, stage, HS codes, countries, dates and the story's candidate, and writes the user-facing report. Both run on historical data with a human leakage spot-check (PLAN §3.4).
- Gemini's outcome prediction is kept as path (b) and evaluated only after the pinned model's cutoff, plus live. Path (a), Gemini-extracted features into a hazard model, is backtested on 2018–2024 and the sealed 2025 periods. Both are paired against the official-only baseline (§3.6); the acceptance rule for the post-cutoff window is written before it is opened (§7).
- Full-text fetch step specified: which articles, Wayback first for history, fallback to the card, cost, failure handling (§3.5).
- Weekly cap raised from $15 to $20, because Gemini now reads ~3k articles a week. One-time runs total ~$175, over the $100 line, so they wait for approval.

**Evidence**
- Gemini 3.8 Flash cutoff, from Google's model card: "March 2026", with some domains limited to January 2025. We use 2026-03-31, and a cutoff probe runs before the window opens. Google routed `gemini-3.7-flash` to 3.8 on 2026-10-08, so the model is pinned by its versioned id with grounding off.
- Gemini 3.8 Flash price: $0.75 / $3.75 per million input / output tokens until 2026-12-31, then double; batch is half. Third-party listings agree with each other; to confirm on Google's page.
- Full-text fetch probe, 100 random trade-related articles per sample, success = 500+ characters extracted. GKG 2026-09-01: 89% live, 98% with Wayback. GKG 2019-05-10: 47% live, 57% with Wayback (404 18, paywall 12, 429 11). Wayback extraction is not tuned yet (text from 10 of 33 snapshots), so 57% is a floor. One BigQuery query for the 2019 URL sample: 612 MB scanned, ~$0.004.
- Fetch failure is not random: paywalled financial outlets are often first. The backtest is reported for all candidates and for the full-text subset.

## 2026-11-01: plan draft 3; C1 started

**Plan changes (requested before any PR)**
- §3.3: the GDELT → layer 1 → layer 2 pipeline's role. It has six jobs whatever H1 finds (rumor stage, non-US, evidence, non-LLM features, coverage cross-check, live detection), and a defined path for each of four H1 outcomes. Its evaluation moves from article recall against AI labels to candidate-level warning recall against the official record. New risk found while writing it: layer 1's vocabulary was mined on 2026 weeks, so it gets a look-ahead check before it runs on history.
- §3.4: LLM uses split into prediction features (excluded from the historical backtest) and extraction features (allowed, each with a three-part spot-check: outcome-blind accuracy, masking, after-cutoff comparison).
- §9: the 12/15 demo (query → report with an official-only side panel, event page, report card), checkpoints worked back from it, a cut list, and a requirement-by-requirement map to MS3–MS5.

**C1: CI**
- Added `.github/workflows/ci.yml`: per Python service (collector, processor, api, rag-baseline) a locked `uv sync`, a blocking lint for syntax errors and undefined names only, a report-only lint for unused code, and tests with coverage; frontend typecheck, tests and build. No teammate's code or lockfile changed: `pytest-cov` is added at run time with `uv run --with`.
- Why the lint is split: the full pyflakes set flags 18 existing issues (16 unused imports) in teammates' code. Failing CI on them would force edits to their components; they are reported for each owner to clean in their own PR.
- Checked locally: all suites pass (collector 94 + 16 skipped, processor 67, api 226, rag-baseline 148, frontend 6); `actionlint` clean. Coverage: collector 96%, processor 74%, api 94%, rag-baseline 71%. Not yet run on GitHub (needs a push).

**C1: Section 301 registry**: in progress in a new service, `src/measure-registry/`.

## 2026-11-01: plan draft 2, after an independent review

Draft 1 was reviewed by GPT-6 Astra (codex CLI, xhigh effort, read-only), asked to attack it. Its objections, ranked by severity, and what changed:

| # | Objection | Accepted? | Change in draft 2 |
|---|---|---|---|
| 1 | Sealed 2025 periods would be looked at during exploration (H1, C1 pulled 2018–2025); `available_at` alone misses hindsight in links, revisions, HS mappings | Yes | Exploration limited to 2018–2024, 2025 quarantined; links, revisions and mappings versioned by when knowable; purging (PLAN §3.1, §5, §7) |
| 2 | Survivorship: testing recovery of measures that happened; a 100-rumor quota doesn't recover prevalence | Yes | Every candidate registered at first sighting, official id never required; all matured forecasts scored; rumor review is exhaustive over two quarters, not a quota |
| 3 | HTS release date ≠ effective date; documents, dockets and lines aren't one identity; phased actions | Yes | Three dates (published, scheduled, verified); tranche-level outcomes; written settlement rules (§4.2); start with one adjudicated instrument family |
| 4 | Acceptance rules flattering: bin rule tautological, lead time only over flagged, horizon + 4 weeks | Yes | Calibration: ±10 pts with n ≥ 30 per bin, otherwise inconclusive; warning recall over all effective actions, misses at lead 0; false alarms at the stated horizon; first flag only |
| 5 | Schedule not credible for 4 people in 44 days; forward outcomes can't mature | Yes | MS3 = one-instrument slice; CI first; EU/ePing/China deferred; forward calibration stated as unfinished at 12/15 |
| 6 | Forecast metrics replace the PO outcome; official-only alerts may give most of the value; disruption judged by the wrong outcome | Mostly | Official-only baseline and dollar-scored PO scenarios added; disruption tested on measurable delay or price outcomes. Not accepted: dropping "lead over first official document" entirely; it stays as a reported number, not a target |
| 7 | Common stage ladder pools unlike processes; withdrawal is competing risk; episodes not independent; stage-only baseline too weak | Yes | Instrument-specific models, competing outcomes, partial pooling; episode bootstrap; three baselines |
| 8 | A subagent "broker" is not validation; balanced pairs can't estimate recall; sample sizes not derived | Yes | Named human reviewers with adjudication; sizes derived from error bounds; samples from outside the linker's output |

## 2026-11-01: checkpoint 0, plan written

**What changed**
- Branch `feat/ambition-plan` from `milestone2` at `936dba3`.
- Read the repo docs: README, data-processor, the cascade doc, layer-2 final report, human audit report, API and app mock-up, RAG baseline, collector.
- Probed external data sources (results in PLAN §2) and read the AC215 milestone pages (MS3 11/12, MS4 12/1, MS5 12/15).
- Wrote [PLAN.md](PLAN.md).

**Evidence that shaped the plan**
- Layer-1's "96% recall" is against AI labels. The human audit (`src/data-collector/dev/gold/human_audit/human_audit_report.md` §5) bounds layer-1 recall only to 0.12–1.0, because the dropped-and-AI-none cell has 25 audited articles standing for ~569k.
- AI labels over-call disruption: of 27 AI-disruption articles, the human called 13 none.
- No settlement exists yet: the report card's 9 settled events are synthetic (`src/api-service/seed/README.md`).
- No CI in the repo (no `.github/`), while MS4 requires it.
- Federal Register `effective_on` is empty for USTR 301 notices and proclamations; HTS releases (185 since 2015) give a clean, dated settlement source for US tariffs.
- GTA API needs a key and is CC BY-NC 4.0; regulations.gov DEMO_KEY is limited to 10 requests/hour.
- GKG history in BigQuery is cheap if the partitioned table is used (~$1 per year of daily features; dry runs only, nothing scanned).

**Decisions**
- Unit = measure with an official identity; news is evidence. Why: every target is measure-level.
- US track first, because it is the only one with a free, dated, complete outside judge (FR + HTS).
- Sealed periods and the acceptance rule fixed in PLAN §7 before any data is pulled.
- No Jev on full history (would exceed the $100 cap); Jev only on articles linked to registry measures.
- Ignore rule for the brief file put in `.git/info/exclude`, not `.gitignore`, so no tracked file changes.

**Against targets**: nothing measured yet.

**Outside judge**: not yet run.

**Next**: C1, the US measure registry from FR + HTS, then H1 (does news lead the docket?) and H5 (time to entry into force by instrument).

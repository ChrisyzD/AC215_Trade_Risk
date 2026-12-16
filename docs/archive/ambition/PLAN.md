# Trade Risk Weekly: the plan

Status: **draft 5**, 2026-11-01. Written before any code, as the brief asks. A one-page version for the team is [SUMMARY.md](SUMMARY.md). Draft 5 records the team's decisions on budget and the pilot (§6), takes path (a)'s stage and dates from the Federal Register first (§3.6), adds a title-and-timestamp fallback to H1 (§5), starts the post-cutoff window in May 2026 with an expected sample size (§7), and adds a cut list and a minimum demoable version (§9.4). Draft 4 made Gemini a core stage (layer 2 → full-text fetch → Gemini), runs two probability paths side by side, and evaluates Gemini's own judgment only after its training cutoff (§0, §3.3–§3.6, §7). Draft 3 added the news pipeline's role, the split of LLM uses and the demo-backwards schedule (§9). Draft 1 was attacked by an independent reviewer from a different model family (GPT-6 Astra); its eight objections and what changed are in [LOG.md](LOG.md). Decisions and evidence go there too.

## Status on 2026-11-28: what is cut, what is reduced, what stays

The plan below is kept as written on 2026-11-01. This section overrides it where they differ. C3 (11/24) was not
delivered, and two weeks are left, so the work is now ordered as: milestone 4 (11/30) on the news line, then
milestone 5 (Kubernetes, deploy on merge), then the news line: each 15-minute GDELT batch reaching the page, and
Gemini's judgment of a storyline's next stage. The side track gets no further work. Reasons are in [LOG.md](LOG.md).

**The main line is the GDELT news stream.** GDELT → layer 1 → layer 2 (Jev) → layer 3 (fetch, Gemini) → storylines →
a user's lanes → the odds of a storyline's next stage → the card (`docs/matching`). This is what the demo leads with
and what remaining effort goes to first. The official-records forecaster (path (a), fitted on Federal Register and ITC
notices for AD/CVD and Section 301) is a side track: it stays in the app as the measure pages and the report card,
and gets no further work.

| Item | Plan | Now |
|---|---|---|
| Disruption test (H4), PO-scenario dollar evaluation, Section 232, non-US news-only candidates | §5, §3.2, cuts 1–4 | **Cut.** Their decision dates passed with no work started |
| News linked to candidates; news features in path (a) (`news_gkg`, `news_llm`) | C3, cut 8 | **Cut as a link into the official registry.** The news stream no longer feeds path (a), which is official-only. News reaches the user through storylines and matching instead. The clustering model (PR #24) replaces the interim `storylines.py` when it is ready; the contract is the same |
| Layer 1 as SQL on GKG history; end-to-end replay of a 2024 week | C3 | **Cut** |
| Human adjudication of the 69 queued Section 301 cases; leakage spot-check | §4.1, §3.4 | **Cut.** No reviewer was named. The Section 301 registry is labelled "not adjudicated". The spot-check guarded extracted news fields, which no longer enter a model |
| Weekly retrain of the forecaster with a gate; live weekly forecasts from three paths since 11/09 | C5 | **Cut.** The course's "deploy only past a metric threshold" is met by the Jev student pipeline's gate (`src/ml-workflow`) |
| Gemini report writing with the editor check | C4, cut 6 | **Reduced.** The app shows template text and the matching cards (`docs/matching`). The Gemini report with the numbers check exists for one worked example (`src/forecaster/scripts/e2e`) |
| Path (b), Gemini's own probability | §3.6, C4, cut 7 | **Moved to the news line.** Gemini reads a storyline's reports as of now and judges whether it reaches its next stage within the user's window, with the evidence it relied on. It is no longer a forecast on official cases, and it is not scored on the post-cutoff window. Its output format and its test are designed before it is built (LOG) |
| Sealed 2025 (Sealed A and B) | §7, C5 | **Not opened.** It is side-track work. 2025 stays sealed and the report card says so |
| News on the page within minutes of GDELT's 15-minute batch | not in the plan | **Added, and second only to milestone 4.** Today the app serves a fixed export of two days (26–27 September 2026); the collector's 15-minute batches never reach it |
| Minimum demoable version | §9.4 | **Changed.** Public URL on Kubernetes with deploy on merge. First screen: the user's sentence → matched GDELT storylines, each with next-stage odds, trader checks and sources. The measure pages and the report card (path (a) against the official-only baseline) are the second and third screens |

Not changed: 2025 stays sealed, the official-only baseline stays on the report card, underpowered results say
"inconclusive", and CI runs on every push.

## 0. The brief, deeper

The product, as a verb: *give a busy small importer enough warning, and enough confidence, to change a purchase order before a cost lands.*

What changes from the original brief, and why:

1. **The unit is a candidate measure, registered when first observed.** A candidate enters the registry the first time either stream sees it: a news story cluster ("US weighs tariffs on Vietnamese furniture") or an official document. It keeps its id whether it later becomes official, gets withdrawn, or fades. An official identity (FR document, docket, proclamation, CELEX, ePing symbol) is attached when one appears, but is **never required for inclusion**. This is what makes non-events, and therefore honest probabilities, possible.
2. **Outcomes are defined at the action and tranche level, with three distinct dates.** A Section 301 action with lists 1–4 is four outcomes. For each: *published* (final action appears), *scheduled effective* (the date the action says), *verified effective* (independent confirmation: the HTS release carries the duty, or a later FR notice confirms it). Postponements, exclusions and reversals have written settlement rules (§4.2).
3. **Official records are both a judge and a signal.** Dockets, comment periods and public-inspection filings are dated and public. Whether news leads them is tested (H1), not assumed.
4. **The forecast is instrument-specific, with competing outcomes.** `P(verified effective by date d | instrument, stage, time in stage, evidence)`, with *withdrawn* as a competing outcome, not censoring. Baselines to beat: base rate by stage; base rate by stage and duration; and "trust the announced date".
5. **The value claim is tested against an official-only alert service.** A filtered Federal Register feed matched to the user's HS codes may deliver most of the value. That is our product baseline: if we do not beat it on purchase-order scenarios, the forecasting layer is not earning its keep.
6. **Gemini is a core stage, and its uses are split by what can leak (§3.4).** The pipeline is layer 1 → layer 2 (Jev) → full-text fetch → **Gemini reads the article**. Gemini does **extraction** (the measure, stage, HS codes, countries, dates, which candidate a story belongs to) and **writes the user-facing report**. Both run on historical data, with a human spot-check for leakage. **Gemini predicting an outcome** is the only use that can leak the answer, because the model has read what happened. It is kept, and evaluated only on data after the model's **measured** training cutoff plus one month (§3.4) and on the live run from November. The model for every Gemini call is `gemini-3.5-flash-lite` on Vertex AI.
7. **The news pipeline stays central.** GDELT → layer 1 → layer 2 → fetch → Gemini is the only source for the rumor stage, for non-US measures and for the evidence a user reads. What it triggers depends on the H1 result, and every outcome of H1 has a defined role for it (§3.3).
8. **Two probability paths, compared head to head (§3.6).** (a) Gemini-extracted features → a statistical hazard model, backtested on 2018–2024 and the sealed 2025 periods. (b) Gemini's direct judgment of P(effective by date), evaluated after its measured cutoff. Both are scored against the **official-announcements-only baseline** and against each other, on the same candidates and windows.

Targets, sharpened (originals in the brief, §2):

| Target | Sharpened |
|---|---|
| Warning recall and lead | Over **all** eligible actions that became verified effective in the period, not only the ones we flagged: share warned at p ≥ 0.5 at least 4 weeks before scheduled effective, and the median lead with missed actions counted as lead 0. Starting target: warning recall ≥ 60%, median lead ≥ 4 weeks. |
| False alarms | Graded at the exact horizon the forecast states. One flag per candidate: the first time it crosses 0.5. Target: ≤ 40% of first flags not effective by their horizon. |
| Honesty | For each probability path, Brier skill > 0 against the official-only baseline and the other two baselines, with intervals from a bootstrap over **policy episodes** (a package of related actions counts once). Calibration: 5 bins, each with n ≥ 30 independent episodes; a bin's observed rate within ±10 pts of its mean forecast. A bin with n < 30 is reported as **inconclusive**, not passed. ±5 pts needs ~385 per bin and we will not have that. |
| Usefulness | On predefined purchase-order scenarios (§3.2): decisions guided by our brief vs the official-only baseline vs doing nothing, scored in dollars of duty avoided or paid. Plus human review (§4.1). |
| Autonomy and cost | GCP, no human in the weekly loop, **$20/week** cap with an alert at $16 (§6). Drift monitored on three things: volume, cost, and ingestion coverage (new official documents on watched instruments without a registry candidate). Ingestion coverage is *not* warning recall, and is not reported as such. |

## 1. What a top analyst or forecasting team would do that we haven't asked for

- **Start from the docket.** For US measures the stage is mostly readable from the document type and dates; no LLM needed.
- **Use reference classes per instrument.** Section 301, 232 and AD/CVD move through different processes on different clocks. They are not pooled; sparse classes borrow strength with partial pooling.
- **Model time and competing outcomes.** Hazard models give a probability for any date (the user's PO date, not a fixed 8 weeks) and treat withdrawal as an outcome.
- **Freeze and score every forecast.** The report card is computed from frozen forecasts after their horizons mature, all of them, not from a selection of settled events.
- **Translate actions into duty owed** on an HTS line, with a product and origin match specific enough to say so. Where it isn't, say "may affect", not a duty number.

## 2. The rawest material, and what we can actually reach

Probed on 2026-11-01. V = we called it and saw a response; I = inferred.

| Source | Access | Use |
|---|---|---|
| Federal Register API | open, no key (V) | US stage stream: notices, proposed and final rules, proclamations, docket ids, comment close dates; the public-inspection feed shows documents a day early. `effective_on` is empty for USTR 301 notices and proclamations (V), so the date must be extracted from the `dates` text. Max 2,000 results per query: split by date. |
| regulations.gov v4 | DEMO_KEY, 10 requests/hour (V) | Comment periods and counts. Bulk use needs a free api.data.gov key (**a person registers**). |
| USITC HTS REST | open (V), 185 releases since 2015-09 | **Verification**, not the outcome date: a chapter-99 (`9903.*`) diff between releases confirms a duty is in the schedule. `releaseStartDate` lags or leads actual effectiveness; the gap is measured on the adjudicated case set before it is trusted. |
| USITC EDIS | open for reads (V) | Investigation phases (AD/CVD, 201, 337). |
| EU Cellar SPARQL | open (V) | EU entry-into-force dates (some acts have several). Later phase. |
| WTO ePing | official API needs a key; the site's internal API is open but undocumented (V) | TBT/SPS notifications. Proposed dates are *not* outcomes. Later phase. |
| Global Trade Alert | key required; demo key on request; CC BY-NC 4.0 (V) | Cross-check of implementation dates. |
| CBP CROSS | by id only (V) | HS reference. Not a stage source. |
| China MOFCOM | HTML only (V) | Later, news-only until a judge exists. |
| GDELT GKG in BigQuery | open (V), `gdelt-bq.gdeltv2.gkg_partitioned` | News history back to 2015. One day of 5 columns ≈ 527 MB; a year of daily features ≈ $1 (dry runs, V). Never the unpartitioned table (2 TB per query). |

**Scope consequence.** The first backtested track is **one US instrument family**, then widened. Starting candidate: **Section 301** (USTR dockets with comment periods, HTS chapter 99 lines, a clear stage ladder, many actions 2018–2024). Section 232 and AD/CVD come next, each with its own transition model. Other jurisdictions are news-only and labelled "not backtested".

## 3. Methods and instruments

```
Official stream (FR, regulations.gov,      News stream: GKG → layer 1 (rule) → layer 2 (Jev)
EDIS, HTS)                                   → full-text fetch → Gemini extraction
       │                                       (measure, stage, HS, countries, dates, link)
       │                                                   │
       └────────────►  Candidate registry  ◄───────────────┘
              (every candidate from first sighting; official ids attached later;
               every row versioned by when it became knowable)
                                │
              ┌─────────────────┼──────────────────────────┐
              ▼                 ▼                          ▼
   Path (a): extracted    Path (b): Gemini's direct   Official-only baseline:
   features → hazard      P(effective by date),       stage from official documents,
   model (competing       post-cutoff only            base rate by instrument × stage
   outcomes)                                          × time in stage
              └─────────────────┼──────────────────────────┘
                                ▼
         Frozen forecasts (all three) ──► settlement after horizon (§4.2) ──► report card
                                │
                                ▼
         Report written by Gemini from registry facts and cited sources; brief and alerts
         matched on HS + origin; official-only feed beside it
```

### 3.1 Point-in-time, properly

`available_at <= as_of` on documents is not enough. Story links, document revisions and HS mappings are also knowledge, and each is versioned by **when it became knowable**:

- documents: publication or public-inspection time; revisions are new rows;
- links between a story and a measure: the time the linker ran on data available then; replay reruns the linker, it does not read today's links;
- HS mappings: from the action's annex as published, not from today's HTS;
- training rows: a forecast whose outcome window reaches into an evaluation period is dropped from training (purging).

### 3.2 Purchase-order scenarios

Ten fixed scenarios, written before the backtest. Example: "importer of HS 9403 furniture from China, places a 40 ft PO every 6 weeks, each worth $80k, 10 weeks lead time; can pull forward one PO or shift origin to Vietnam at +6% cost". Each week the policy reads (a) our brief, (b) the official-only feed, (c) nothing, and decides with a fixed rule. The score is duty plus switching cost on the historical record.

### 3.3 The news pipeline's role: GDELT → layer 1 → layer 2 (Jev) → fetch → Gemini

The team's collector, layer 1 (`mine_vocab_x`) and layer 2 (Jev `v2_mean`) are the news stream of the registry, and layer 3 is built as the team designed it: fetch the article (§3.5), then Gemini reads it (§3.4). None of it is replaced. What changes is what they are judged on: from article recall against AI labels, to **candidate-level warning recall against the official record**, which is the number the product needs.

**Jobs it does whatever H1 finds:**

| Job | Why only the news stream can do it |
|---|---|
| Rumor stage | Before any docket exists ("administration weighs tariffs on…"), news is the only record. Every candidate's `signal` stage comes from it. |
| Non-US and retaliation | China's counter-tariffs, EU safeguards, export bans: for most jurisdictions we have no free official stream, so the candidate exists only through news. |
| Evidence the user reads | The event page's timeline of sources, and the editor's citation check, are built from the stories layer 2 keeps. |
| Non-LLM features | Story counts, source diversity, days since first story, GKG tone: GDELT-native, no LLM, allowed in the historical backtest. |
| Coverage cross-check | Official documents with no news, and news candidates with no official document, are both monitored. Each tells us which stream is blind where. |
| Live detection | In production, layers 1 and 2 run daily on new GKG batches as they do now; new kept stories either join an existing candidate or open a new one. |

**A path for each H1 outcome** (H1 is run on Section 301, 232 and AD/CVD in 2018–2024):

| H1 outcome | What the news pipeline triggers | What changes in layers 1 and 2 |
|---|---|---|
| **News leads** the first official document for most actions | It is the primary trigger: candidates are opened from story clusters, and official documents attach to them. Lead time comes from news. | Layer 2's threshold is re-chosen on candidate-level warning recall: a lower kept share may lose no candidates, or a higher one may be needed. Layer 1 misses become critical and get the human sample (§4.1). |
| **Official leads** for most actions | Official documents open US candidates; news supplies the rumor stage for the remaining news-first actions, all non-US candidates, evidence, and attention features after a document appears. | Layers stay as they are; their evaluation moves to candidate level. Cost can drop: layer 2 is only needed on stories near open candidates and on new-candidate detection. |
| **Depends on the instrument** (likely: proclamations are announced first, 301 actions are docketed first) | Trigger routing per instrument: news-first instruments open from news, docket-first instruments from the official stream. | Layer 2 gets per-instrument reporting of candidate recall; the instrument tag Jev already produces is audited for this. |
| **Neither leads usefully** (both appear within days of effectiveness) | Lead time is not achievable for that instrument, and we say so. News still supplies evidence and the duty-owed context. | No re-tuning; the value claim for that instrument moves from early warning to "which of your lines are hit, and by how much". |

**Point-in-time for the cascade.** Layer 1's rule is a keyword rule (no LLM), but its vocabulary was mined on 2026 weeks. Mined words that only came into use after an action (e.g. a program name) would leak. Check: re-mine on a development week and compare, and list any vocabulary term that first appears in GKG after the action it matches. Layer 2 (Jev) and layer 3 (Gemini) are extraction uses (§3.4), with the human spot-check.

**How it runs on history.** Layer 1 is ported to BigQuery SQL over `gkg_partitioned` and checked to keep exactly the same articles as the Python rule on the frozen weeks (two weeks, article for article, as the processor's own check did). Jev, the fetch and Gemini run on stories in windows around registry candidates, plus a random sample of other weeks to find news-only candidates; cost is estimated before every run (`--plan` for Jev, a token count for Gemini).

### 3.4 What Gemini (and Jev) do, and where leakage applies

**Access: Vertex AI, billed to the team's GCP credits.** Every Gemini call (the API's profile and search parsing, extraction, report writing, path b) builds `genai.Client(vertexai=True, project=..., location="global")`, configured by the SDK's own variables `GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_CLOUD_PROJECT` and `GOOGLE_CLOUD_LOCATION`. The Gemini API key stays as a fallback for teammates without GCP access, and is also used to retry a call that failed on Vertex AI. Authentication is Application Default Credentials only, with no key files: gcloud ADC on a laptop, and on GCP a dedicated service account (`trade-risk-gemini`) with `roles/aiplatform.user`. The api-service already does this (see its README). The new pipeline steps reuse the same client rule.

**Set up (2026-11-02):** `aiplatform.googleapis.com` is enabled, and the `trade-risk-gemini` service account exists with `roles/aiplatform.user`. Vertex AI calls work on `gemini-3.8-flash`, and the model list includes `gemini-3.5-flash-lite`. The commands are in `src/api-service/README.md`.

**Model: `gemini-3.5-flash-lite` on Vertex AI, `locations/global`, for every Gemini call**: extraction, report writing and path (b). It is the team default (2026-11-01). `gemini-3.8-flash` is the challenger in the pilot (§6), with a selection rule written below before the pilot runs.

**No versioned ids.** Vertex AI lists only unversioned ids (`gemini-3.5-flash-lite`, `gemini-3.8-flash`, …; no `-001`), checked by the team 2026-11-01. Google can therefore change the model behind an id, as it routed `gemini-3.7-flash` traffic to 3.8 on 2026-10-08. So every call records the response's `modelVersion` (and its token counts, thought tokens included), and a change of version for the same id logs `ALERT gemini model version changed`. The api-service does this now. For path (b), a version change also invalidates the measured cutoff: the cutoff probe is re-run, and forecasts from the new version are scored as a separate model. Search grounding and all tools are **off** for every call, so a historical call can't look up what happened.

**Training cutoff: measured, not assumed.** Flash-Lite's cutoff isn't published; 3.5 Flash's is January 2025. Path (b)'s window is set from the **measured** cutoff of the model it uses (protocol below), not from a model card.

**Cutoff probe** (written before it runs):

- **Questions.** Multiple choice on US executive orders, month by month from 2024-01 to 2026-09: "Executive Order <number>, signed <date>, is titled: A, B, C or D", with the true title and three other titles **from the same month**, so the date doesn't give the answer away. Up to 8 per month; chance is 25%. Ground truth is the Federal Register.
- **Quarantine exception, declared in advance.** This reads presidential documents from 2025–2026. To keep trade outcomes out of anyone's sight: orders whose title mentions trade terms (tariff, duty, import, export, trade, sanction, customs, Section 232/301, reciprocal, de minimis) are filtered out **by the script before any title is printed**. Only per-month accuracy is reported. The raw file stays outside the registry and the repo.
- **Calls.** Temperature 0, no tools, no grounding, the minimum thinking budget, the same prompt for both models. `gemini-3.8-flash` runs too, as a check of the probe against its published cutoff.
- **Measured cutoff.** Months are pooled in pairs for stability. The cutoff is the last two-month block whose accuracy has a Wilson 95% lower bound above 25%, provided no later block also clears it. A later block that clears it means the model knows some later months, and the later block is used.
- **Window.** Path (b)'s post-cutoff window starts on the first day of the month after **cutoff + 1 month** (e.g. cutoff January 2025 → window from 2025-03-01).

**Result for `gemini-3.5-flash-lite` (run 2026-11-02, 247 questions, one `modelVersion` throughout, no thought tokens):** accuracy is 60–100% in every two-month block of 2021–2023, near chance in 2024 (1 of 5 and 1 of 6), 44% in January–February 2025 (Wilson lower bound 0.23, not significant), and 13–44% from March 2025 on. **By the written rule the measured cutoff is December 2023.** But 2024 has only 11 usable questions (few non-trade executive orders that year), so the probe can't tell "doesn't know 2024" from "too few questions"; and its sibling 3.5 Flash has a published cutoff of January 2025.

**Decision: use January 2025 as Flash-Lite's cutoff, so path (b)'s window starts on 2025-03-01.** This departs from the mechanical rule, in the safe direction. Starting too early would score path (b) on outcomes it may have read, which is leakage. Starting too late only costs sample. The rule's own result, December 2023, is recorded beside it. **Check of the method, `gemini-3.8-flash`:** 2025-01 to 2025-06 at 63–81% (lower bounds 0.39–0.57), then a drop to chance from September 2025. Measured cutoff: **August 2025**, earlier than its published March 2026, which the model card itself qualifies ("some domains"). The probe clearly separates the two models in exactly the months that matter: in January–June 2025, 3.8 scores 35 of 48 and Flash-Lite 16 of 48. That supports Flash-Lite's cutoff being no later than early 2025. If the pilot ever switches path (b) to 3.8, its window starts on **2025-10-01**. 3.8 also spent ~530 thought tokens per question at its lowest thinking level, against 0 for Flash-Lite, which matters for the cost comparison in §6.

**If the measured cutoff falls before 2026, path (b)'s window overlaps path (a)'s sealed 2025 periods.** Path (a) keeps 2025 as its sealed period, so the overlap is handled by timing, not by moving periods:

1. **2025 is opened once, for both paths together, after path (a) and path (b) are both frozen.** Path (a) is frozen when its model, features and thresholds are fixed on development and validation data; path (b) is frozen when its prompt, model id and sampling are fixed. Both freezes are committed (commit hash and prompt hash in LOG.md) before the opening. Nothing about 2025 outcomes (no settlement, no score, no plot, no spot check of a 2025 forecast) is looked at before then, by anyone, for either path.
2. Path (b)'s 2026 portion (January–September 2026) is opened at the same time as 2025, not earlier, so no look at path (b)'s results can feed back into path (a) before 2025 is opened.
3. Path (b) is never tuned on any part of its window; its prompt is frozen on development-period examples, which are inside its training data, so they test only the format, not skill.

| Use | What | Historical data (2018–2025) | Check |
|---|---|---|---|
| **Extraction** (Gemini, on the fetched text) | The measure (implementer, target countries, instrument), its stage as the article reports it, HS codes and products, dates mentioned (announced, scheduled, comment deadline), and which registry candidate the story belongs to, or "new candidate" | **Allowed** | Human leakage spot-check (below) |
| **Extraction** (Jev, on title and metadata) | Layer 2's relevance score and its tags (category, instrument, stage, sector) | **Allowed** | Same spot-check, smaller sample |
| **Report writing** (Gemini) | The user-facing report: plain-language summary of each matched measure, written from registry facts, the model's probabilities and the cited sources | **Allowed** (replayed reports) | Editor check: every number comes from the registry or a probability path, never from Gemini's text; every sentence cites a source; a test fails if a number in the report doesn't match its source field |
| **Outcome prediction** (Gemini) | Gemini's own P(effective by date) for a candidate, path (b) | **Not evaluated on data before the measured cutoff + 1 month**: the model may have read the outcome | Evaluated only on the post-cutoff window and live (§3.6, §7) |

Jev's training cutoff is not published. Its uses here are extraction only, so the spot-check covers it; it is never asked for an outcome.

**Human leakage spot-check for extraction** (60 items per extraction field that feeds path (a), stratified: half from candidates that later took effect, half from ones that did not; reviewers blind to the outcome):

1. **Outcome-blind accuracy.** A reviewer checks each extraction against the article text. The error rate must not differ by later outcome (two-proportion test). The direction to watch: stage read as more advanced, or a scheduled date "found" that the text doesn't contain, for actions that later took effect.
2. **Masking.** The same items re-run with the implementer, target and product names masked. A large change only on famous actions flags memorised knowledge.
3. **Before vs after cutoff.** Accuracy on a post-cutoff sample must be about the same as on history.

A field that fails is dropped from path (a)'s historical features (it can still be used live). Results go to LOG.md.

### 3.5 Full-text fetch, after layer 2

**What gets fetched.** Layer 2 keeps about 12% of layer 1, roughly **7,000 articles a week** (the processor's numbers: ~58,000 layer-1 articles a week). Not all are fetched:

1. Layer-2-kept articles are grouped into story clusters (same dedupe key, then title similarity within 3 days).
2. Per cluster per day, fetch up to **3 articles**: the earliest, the one from the most authoritative source (wire services and official outlets first), and one more for a second opinion.
3. Always fetch articles a candidate links to that already have an official document, because they carry the scheduled dates.

Expected volume: **about 2,500–3,500 fetches a week** (to be measured at C3; the number of clusters is the unknown).

**How.** Reuse `rag-baseline`'s `fulltext.py` (httpx + trafilatura, on-disk cache, failures cached so they aren't retried every run), moved into the processor as a library, with:

- **Point-in-time for history:** for articles before 2026, fetch the **Wayback Machine snapshot closest to the crawl time** (within 7 days) first, and the live page second. A live page today may have been edited since; the snapshot is what existed then. Each row records `text_source` (`wayback`, `live`, or `card`) and `fetched_at`.
- **Fallback:** if neither gives at least 500 characters of body text, Gemini reads the **card** (title, source, URL words, GKG locations, organizations, quotations) instead, with `text_source=card`.
- Polite fetching: per-domain concurrency of 2, retries with backoff on 429, an honest user agent, no paywall circumvention.

**Failure rate, measured** (2026-11-01, 100 random trade-related articles each, success = at least 500 characters extracted):

| Sample | Live page | Rescued by Wayback | Total | Main failures |
|---|---|---|---|---|
| GKG 2026-09-01 (two months old) | 89% | +9 | **98%** | 404 (6), 429 (4) |
| GKG 2019-05-10 (seven years old) | 47% | +10 | **57%** | 404 (18), paywall 401 (12), 429 (11), timeouts and connection errors (6) |

For 2019, 33 of the 53 articles that failed live had a Wayback snapshot within 7 days, but text came out of only 10 of them. Extraction from Wayback pages and retries on 429 aren't tuned yet, so 57% is a floor. Probe script and results: kept out of the repo for now (`/tmp/ftprobe/`); a cleaned version is committed with the fetch step.

**What failure does to the backtest.** Fetch failure is **not random**: paywalled outlets (major financial papers) are often the earliest to report. So:

- path (a) features record `text_source`, and the backtest is reported for all candidates and for those with full text;
- the share of `card`-only candidates per year is monitored; a feature that only exists with full text is checked for bias between years with 57% and 98% fetch success;
- monitoring alerts if the weekly live fetch success drops below 85%.

**Cost.** Fetching costs almost nothing (a Cloud Run job; egress is small). Gemini reading the article costs (§6).

### 3.6 Two probability paths

| | Path (a): extracted features → statistical model | Path (b): Gemini's direct judgment | Official-only baseline |
|---|---|---|---|
| Input | Official features first, news features flagged (below) | The candidate's fetched articles and official documents up to `as_of`, the question "probability this is effective by date d", nothing else | Official documents only: stage, time in stage, instrument, announced date. No news. |
| Model | Instrument-specific discrete-time hazard, competing outcomes (effective / withdrawn), partial pooling | Pinned Gemini, fixed prompt, temperature 0, three samples averaged; prompt frozen before the window is opened | Base rate by instrument × stage × time in stage, from 2018–2024 |
| Backtest 2018–2024, Sealed 2025 | **Yes** | **No** (inside training data) | Yes |
| Post-cutoff window (forecasts issued 2026-05 to 2026-09; April reported separately) | Yes | **Yes** | Yes |
| Live (2026-11-09 on) | Yes | Yes | Yes |

**Path (a)'s features: official first, news flagged.**

- **Stage and dates come from Federal Register documents first.** Whenever a candidate has an official document, its stage, scheduled effective date, comment deadline and time in stage are taken from the registry (document type, the `dates` text, public-inspection time), not from news. Gemini's reading of stage and dates from news is used **only** while a candidate has no official document yet (the rumor stage) or for jurisdictions without an official stream.
- **News-derived features are flagged.** Every feature carries a `source` of `official`, `news_gkg` (GDELT-native counts, no LLM) or `news_llm` (Jev or Gemini extraction). The model is fitted and reported three ways: official features only, plus `news_gkg`, plus `news_llm`. Each layer is shown separately on the report card, so the value news adds, and the risk it carries, can be seen.
- When a news reading disagrees with the official record on a candidate that has both (e.g. news says "in force", the FR says "proposed"), the official record wins, and the disagreement is logged as a measure of extraction error.

**The comparison.** On the post-cutoff window and live, all three issue a forecast for the same candidates on the same weeks, so the scores pair up. Reported: Brier and log loss per path, with the "never happens" and base-rate rows (§7); paired Brier differences, (a) − official, (b) − official and (a) − (b), with episode-bootstrap intervals; warning recall and lead for each; calibration for each. Path (b) is judged only from its measured cutoff + 1 month, and the report card says how many matured forecasts each number rests on.

**News-only candidates.** The official-only baseline issues no forecast before a candidate has an official document. In the paired comparison it counts as P = base rate of "news-only candidates that became official and effective", measured on 2018–2024. That makes it a fair baseline for the rumor stage rather than an automatic loser.

**Which one the product shows.** At the demo, the report shows path (a) as the headline probability and path (b) beside it, each with its own track record. The headline switches to whichever wins on the post-cutoff window, by the acceptance rule in §7, written now.

## 4. What, other than us, verifies each result

| Result | Outside judge | Not the judge |
|---|---|---|
| An action took effect, and when | Adjudicated case set first (§4.1), then FR scheduled dates verified by HTS release diffs or later FR notices; GTA as a cross-check | Any LLM; the model that assigned a stage |
| Stage history | Official document type and date | Gemini's or Jev's stage reading (used for news-only candidates, audited by the spot-check) |
| Gemini's direct probabilities (path b) | Settlement of post-cutoff and live forecasts by the same outside sources | Any evaluation on data before the measured cutoff + 1 month |
| Report text | Editor check against registry fields and sources; a test on numbers | Gemini reviewing its own report |
| Story ↔ candidate links | Human labels, including a sample of stories **outside** the linker's output | The linker |
| HS mapping and duty owed | Annex HTS lines; a human reviewer | Keyword HS mapping (today's seed); a subagent playing a broker |
| Disruption | Measurable outcomes only: port dwell time, freight rates, carrier advisories (to test, H4) | AI labels, which over-call it (human audit: 13 of 27 AI-disruption articles were none) |
| Leakage | By design: Gemini's outcome predictions judged only after its cutoff, with a cutoff probe; a human spot-check on every extraction field used historically (§3.4); red-team review | A leakage probe passing on its own |

### 4.1 Human work, by named reviewers

Subagents can play roles to find problems faster. They are **not validation**. Validation needs people from the team, named per task, with a second person adjudicating disagreements.

| Labels | Size, and how it was derived |
|---|---|
| Adjudicated Section 301 case set: every action and tranche 2018–2024, its three dates | All of them (expected 30–60 actions). Small enough to do completely, which beats sampling. |
| Story ↔ candidate links | Sized so the miss rate has a 95% upper bound ≤ 10%: 30 sampled misses-candidates with 0 errors gives ≤ 10%; we draw 60, half from outside the linker's output. |
| Rumors that never became official | Not a fixed quota: every news-only candidate in two development quarters is reviewed, so the non-event rate is measured, not imposed. |
| Brief review on scenarios | 10 profiles × 4 replayed weeks, by two people, blind to which feed produced which brief. Reported per independent action, not per profile-week. |
| Layer-1 misses | Sized from the target bound, not a round number, once the event-level question (H2) says whether article-level layer-1 recall still matters. |

### 4.2 Settlement rules (fixed now)

- **Effective** at the date duties actually applied to entries, as verified. Scheduled date used only if verification agrees within 7 days; otherwise the case goes to adjudication.
- **Postponed**: the forecast is settled against the horizon it stated; a later effect after the horizon counts as not effective by the horizon.
- **Partial** (some lists or products): settled per tranche; a forecast at action level settles as effective if any tranche covering the profile's products took effect.
- **Exclusions** granted later do not undo an effective outcome.
- **Withdrawn** or replaced: not effective; a replacement is a new candidate linked to the old one.

## 5. Beliefs that are probably wrong, and how we try to break them

All exploration uses **development and validation years only (2018–2024)**. 2025 is quarantined: no pull, query or plot touches it until it is opened under §7.

| # | Belief | Test (on 2018–2024) | Kill condition |
|---|---|---|---|
| H1 | News is the earliest signal | Per Section 301 action: first GKG mention vs first FR or public-inspection document vs scheduled effective. A mention counts from its GKG record alone (title from `Extras`, URL words, themes, organizations, `crawl_time`), so **full text is not required**: when the fetch fails, the title and timestamp still count. Paywalled outlets, often the earliest reporters, stay in the test. Results are reported for all mentions and for those with full text, so we can see whether title-only matches move the answer. | If official documents lead news for most actions, the official stream is the primary trigger; news handles the rumor stage and non-US. **First run (2026-11-02, 10 Section 301 episodes, LOG.md):** news coverage precedes the first FR document in 8 of 10, median 4.5 days (2–27), but it reports White House or USTR announcements made before the FR notice; so USTR press releases and presidential statements are added as a dated official stream. 232 and AD/CVD still to run. |
| H2 | The rule → Jev → fetch → Gemini cascade is the right shape | Warning recall at the candidate level for news-first candidates, including ones that never became official. Layer 1 runs as SQL on GKG history; Jev, fetch and Gemini on stories around candidates, as extraction uses with the spot-check (§3.4). Also: does full text change Gemini's extraction enough to matter, against the card alone? | If a cheaper, registry-driven search finds the same candidates, the cascade keeps its other jobs (§3.3) but stops being the detection front door for that instrument. |
| H3 | The article is the right unit | Where article-level and candidate-level recall disagree. | Article metrics become layer diagnostics only. |
| H4 | Disruption belongs in the product | Not by "entering into force", which is the wrong outcome for it. Test whether disruption events predict a measurable delay or price outcome (port dwell, freight index) that matters to a scenario. | If they do, disruption stays with a measurable target; if not, it stays as context without a probability. **A scope change goes to the team first.** |
| H5 | Weekly cadence and an 8-week horizon | Time from first official document to effective, per instrument, with withdrawals. | If clocks differ by instrument, forecast P(effective by the user's date) and alert daily from the official stream. |
| H6 | Gemini's extraction on historical news is neutral | The three-part human spot-check (§3.4). | A field that fails leaves path (a)'s historical features. |
| H7 (new) | A statistical model on extracted features beats asking Gemini directly | Path (a) vs path (b), paired, on the post-cutoff window and live (§3.6). | If (b) wins by the rule in §7, it becomes the headline probability. |

## 6. Cost and budget

**Default model price, `gemini-3.5-flash-lite`** (Google's pricing page, checked 2026-11-02): $0.30 / $2.50 per million input / output tokens; batch **$0.15 / $1.25**; thinking tokens billed as output; **no date-limited rate**, so the 2027 increase below doesn't apply to it. Extraction at ~2.5k input and ~0.4k output tokens costs about **$0.88 per 1,000 articles in batch**, against ~$1.69 for 3.8 Flash. The weekly estimates in the table were made at 3.8 prices, so they are now upper bounds.

Gemini 3.8 Flash prices (the pilot's challenger), **verified on Google's pricing page** (ai.google.dev/gemini-api/docs/pricing, last updated 2026-10-30), per million tokens:

| | Through 2026-12-31 | From 2027-01-01 |
|---|---|---|
| Input / output, standard | $0.75 / $3.75 | $1.50 / $7.50 |
| Input / output, batch | $0.375 / $1.875 | $0.75 / $3.75 |
| Cached input | $0.075 | $0.15 |

**Vertex AI on the `global` endpoint charges the same rates** (Agent Platform pricing page). Regional endpoints cost about 10% more, so every call uses `location="global"`. Output includes thinking tokens, so extraction calls run with the lowest thinking budget that passes the spot-check.

**Backfill runs on Vertex AI batch prediction.** Requests go in as a JSONL file in `gs://trade-risk-data/batch/<run>/input.jsonl` and are submitted with `client.batches.create` on the Vertex AI client. Results land under `gs://trade-risk-data/batch/<run>/output/`. Each request carries its article id, so the output joins back. Batch works on the global endpoint for base Gemini models. A run's manifest records the job id, input and output URIs, model version and the billed cost from the Cloud Billing export. Batch fits: the weekly brief tolerates a turnaround of up to a day, and same-day alerts come from the official stream, which needs no Gemini.

| Item (weekly, live) | Assumption | Weekly |
|---|---|---|
| Jev layer 2 | measured: ~58k calls, $5.4 | $5.4 |
| Full-text fetch | Cloud Run job, ~3k pages | < $0.5 |
| Gemini extraction | ~3k articles × (2.5k input + 0.4k output tokens), batch | $5.1 |
| Gemini path (b) | ~150 open candidates × 3 samples × (8k input + 0.6k output), batch | $2.0 |
| Gemini reports | ~100 reports × (6k input + 1k output), standard | $0.8 |
| BigQuery | daily GKG features, registry queries | $1 |
| Cloud Run, Scheduler, API, storage | | $3 |
| Margin | | $2.2 |
| **Cap** | | **$20**, alert at $16 — **approved by the team, 2026-11-01** |

The cap rose from draft 3's $15 because Gemini now reads every fetched article. From 2027-01-01 the Gemini lines double, to about $25/week; that's after the course, and the cap is revisited then.

**One-time runs** (official APIs and the fetch are free):

| Run | Estimate |
|---|---|
| GKG history in BigQuery for layer 1 as SQL, 2018–2024 | ~$7 |
| Jev on layer-1 articles in windows around Section 301 candidates, 2018–2024 | ~$15 |
| Gemini extraction on ~20k fetched articles or cards, 2018–2024, batch | ~$35 |
| Post-cutoff window (2025-03 to 2026-09, ~78 weeks), restricted as for history to stories around official candidates plus a random sample of weeks: Jev ~$0.4/week, extraction ~$0.5/week (Flash-Lite batch) | ~$70 |
| Path (b) on the window: ~200 open candidates, forecasts every two weeks for the backfill (weekly live), one sample, Flash-Lite batch | ~$20 |
| **Total** | **~$130** |

**Approved by the team (2026-11-01), with a pilot gate:**

1. **Pilot first, capped at $20.** About 2,000 articles across the years (2019, 2021, 2023 and May 2026), through fetch → Gemini extraction in batch mode, plus path (b) on 30 post-cutoff candidates. It measures what the estimate assumed: input and output tokens per article (thinking included), the share of card-only fallbacks, batch turnaround, and the billed price per article from the Cloud billing export.
2. **Model comparison in the same pilot** (rule fixed now, before the pilot runs). The same articles go through extraction with `gemini-3.5-flash-lite` (default) and `gemini-3.8-flash`:
   - **Hand-checked sample:** 120 articles, stratified by year and by `text_source` (full text vs card). Two people label four fields from the text, blind to which model said what: the measure (implementer, target, instrument), stage, HS codes, and dates (announced, scheduled effective, comment deadline). A field counts as correct when it matches the label exactly; for HS codes, when the set matches at HS-4.
   - **Cost per article** for each model from the response token counts, **thought tokens included**, at the Vertex AI batch price, checked against the billing export.
   - **Reports side by side:** 6 replayed reports written by each model from the same registry facts. The numbers test (every number in the report equals a registry or probability field) runs on all 12, and two people read them for unsupported claims.
   - **The rule. Keep Flash-Lite** unless 3.8 is clearly better on extraction accuracy. "Clearly better" means either: (i) 3.8's accuracy averaged over the four fields is at least **5 points** higher, with the lower bound of a paired 95% bootstrap interval (resampling articles) above 0; or (ii) on any single field 3.8 is at least **10 points** higher, with the lower bound above 0. Cost does not override the rule; it is reported. If either model's report fails the numbers test, that is fixed in the report-writing step (prompt or template) whichever model is kept; it is not a reason to switch by itself.
   - Path (b) and report writing use whichever model wins extraction; the team default is Flash-Lite for all three.
3. **Gate.** If the measured cost per article and per path-(b) call are within **±20%** of the estimate above, the rest is approved, up to **$175 in total** including the pilot. If not, the estimate is redone with the measured numbers and goes back to the team before anything else runs.
4. **Batch mode** for every backfill call.
5. **Finish before 2026-12-31**, while the lower price applies. Runs still pending on 2026-12-24 are re-estimated at the 2027 price and need a new yes.
6. Every run is split into chunks under $25, each estimated with a dry token count first, and logged with its billed cost in LOG.md. **No Jev or Gemini on full history**, only on windows around candidates and a random sample of other weeks.

## 7. Periods and acceptance rules (written before any period is opened)

| Period | Range | Use |
|---|---|---|
| Development | 2018-01-01 – 2023-06-30 | Exploration (H1–H5), base rates, features, model. |
| Validation | 2023-07-01 – 2024-12-31 | Model choice and thresholds; each look logged. |
| Sealed A | 2025-01-01 – 2025-06-30 | Opened once, together with Sealed B and path (b)'s whole window, after paths (a) and (b) are both frozen (§3.4). Reported as its own half. |
| Sealed B | 2025-07-01 – 2025-12-31 | Opened in the same single opening as Sealed A; reported separately. |
| **Post-cutoff (path b)** | forecasts issued 2025-03-01 – 2026-09-05, settled by 2026-10-31 | Where Gemini's direct judgment (path b, `gemini-3.5-flash-lite`) is scored, from its cutoff (January 2025, §3.4) plus one month. All three paths are scored on it, paired. **It overlaps Sealed A and B**, so the whole window (2025 and 2026) is opened in the single opening of 2025, after paths (a) and (b) are both frozen (§3.4). All US instruments with an official settlement source, not only Section 301. Results reported separately for 2025 and 2026, and with and without AD/CVD. If the extraction pilot switches the default to `gemini-3.8-flash`, path (b)'s window is re-derived from that model's measured cutoff. |
| Live | 2026-11-09 onward | Frozen weekly forecasts from all three paths. 8-week outcomes from the first weeks mature only by early January, after the course ends: **live calibration will not be finished by 12/15**, and we will say so. |

2025 is an unusual US tariff year; results are reported per regime, not pooled away. Training rows whose outcome windows reach into a later period are purged.

Known contamination, recorded rather than hidden: layers 1 and 2 were tuned on relevance labels from weeks in September and October 2026, inside the post-cutoff window. Those labels say whether an article is about trade, not whether a measure took effect, so no outcome information entered. Path (a) and path (b) are not tuned on that window at all.

**Rare events: Brier alone is not enough.** The weekly event rate on the development panel is about 1.7% (`forecaster` baselines, 2026-11-02). At that rate a forecaster that always says ~0 gets a Brier score near 0.017, which looks excellent and warns of nothing. So every score below is reported with three companions, and none of them alone decides a verdict:

- **Log loss** (mean negative log-likelihood, probabilities clipped to [0.001, 0.999]), with the same paired differences and episode-bootstrap intervals as Brier. Log loss punishes a confident 0 on an event that happened, which Brier barely does at this base rate.
- **Event-conditional recall and lead.** Over the actions that did take effect: the share warned (p ≥ 0.5) at each lead of 1, 2, 4 and 8 weeks before the effective date, and the median lead with missed actions at lead 0. Reported per path and for the baselines, so "never happens" shows up as recall 0.
- **The "never happens" reference** (P = 0, clipped) and the constant base rate are added to every table as rows, so a reader can see how much of a Brier score is just the base rate.

Brier skill stays the primary honesty number, because it is proper and decomposes into calibration and resolution, but a path whose Brier beats the baselines while its log loss or event recall does not is reported as **not passing**, with the reason.

**Acceptance rule for Sealed A and B (path (a), Section 301 track; extraction fields only if they passed §3.4):**

1. Brier skill > 0 against each of the three baselines, lower bound of the 95% episode-bootstrap interval > 0, **and** log-loss skill > 0 against the same baselines (point estimate; interval reported).
2. Calibration as in §0: bins with n ≥ 30 episodes within ±10 pts; smaller bins **inconclusive**. If fewer than two bins qualify, honesty is reported as inconclusive overall, not as passed.
3. Warning recall ≥ 60% and median lead ≥ 4 weeks over all verified-effective actions, missed ones at lead 0; false alarms ≤ 40% at the stated horizon.
4. Each final run goes into LOG.md with the commit, data snapshot and numbers, pass or fail. A failed period is reported, not re-run under a new model.

If Section 301 alone yields too few episodes for item 2 (likely), that is the honest result; widening to 232 and AD/CVD happens on development data and is re-sealed on a later window, not tested on the already opened one.

**Acceptance rule for the post-cutoff window (paths a and b against the official-only baseline):**

1. For each path, the paired Brier difference and the paired log-loss difference against the official-only baseline, each with a 95% episode-bootstrap interval; the verdict below is taken on Brier and must not be contradicted by log loss (if they disagree, the verdict is **no evidence either way**). Upper bound < 0: **beats the baseline**. Interval contains 0: **no evidence either way**. Lower bound > 0: **worse than the baseline**. All three verdicts are reported as they come out.
2. Headline choice: path (b) replaces path (a) as the headline probability only if the paired difference (b) − (a) has an upper bound < 0. Otherwise path (a) stays: it is simpler and backtested over more years.
3. Calibration, warning recall, lead and false alarms for each path, with the same n ≥ 30 rule; underpowered results are **inconclusive**. With about 90–140 episodes, expect calibration to qualify in only 2–3 bins; the rest are inconclusive, and we say so.
4. Live: the same rule, recomputed monthly after the course. The headline doesn't switch before 30 matured episodes.
5. The run goes into LOG.md with the commit, the prompt hash, the pinned model version and the numbers, pass or fail.

**Expected sample size for path (b) in the post-cutoff window (2025-03-01 to 2026-09-05).** Counted on 2026-11-02 from the Federal Register API, using only documents that **open** a candidate (initiations, proposals, proclamations, executive orders), never outcomes. Counting these doesn't reveal the window's results.

| Opening documents | Mar–Dec 2025 | Jan–Sep 2026 | Likely candidates |
|---|---:|---:|---|
| USTR Section 301 initiation or proposed action | 11 | 9 | 12–16 |
| Proclamations mentioning tariffs or duties | 24 | 31 | 25–35 (many take effect on signing) |
| Executive orders mentioning tariffs or duties | 49 | 14 | 25–35 (many modify one package) |
| ITA AD/CVD investigation initiations | 58 | 48 | 45–60 cases |
| BIS Section 232 | 22 | 4 | 10–14 investigations |
| News-only candidates | not counted | | 60–100 (estimate) |
| **Total** | | | **about 180–270 candidates, about 90–140 independent episodes** |

2025's tariff actions cluster into a few large packages (for example, one reciprocal-tariff package with many country modifications), so episodes are far fewer than candidates. What this allows:

- **Paired Brier differences:** detectable down to roughly 0.02–0.03.
- **Calibration** with the n ≥ 30 episodes per bin rule: probably 2–3 of 5 bins qualify. Expect a partial result, not "inconclusive" throughout.
- **Regime:** 10 of the 18 months are 2025, an unusual tariff year, so results are reported separately for 2025 and 2026.
- **AD/CVD** is a large, highly predictable share (most initiations reach an affirmative preliminary determination), so results are also reported without it.

(The previous estimate, for a May–September 2026 window, was 45–70 candidates and 25–40 episodes.)

## 8. The crew

Subagents run in parallel and produce artefacts. Human team members own validation.

| Role | Produces | First task |
|---|---|---|
| Trade-policy analyst | Candidate registry and stage history from real dockets | Section 301, 2018–2024, from FR + regulations.gov |
| Customs broker | Action → HTS lines → duty, per tranche | Chapter-99 diffs per release for each 301 action |
| Forecaster | Baselines, hazard model, scoring | Three baselines on development data |
| Short seller / red team | Leakage, survivorship and flattery checks | Review §3.1 and §7 before any data is pulled; audit every acceptance run |
| MLOps engineer | CI, pipelines, versioning, monitoring, cost | GitHub Actions CI **now**; registry pipeline as a Cloud Run job; W&B tracking |
| Small importer | Scenario runs | Write the 10 PO scenarios before the backtest |
| Editor | Every claim in a brief traces to a source | Citation check for briefs |

## 9. The 12/15 demo, and the checkpoints worked back from it

### 9.1 What the user sees at the demo

A public URL on GCP (QR code at the booth). Three screens, all on real data, all replayable with the `as_of` date in the top bar. The demo runs one live week and one replayed week from the validation period (2023-07 to 2024-12) whose outcome has settled, so the audience can see the forecast and then what happened.

1. **Query → report.** The user types a sentence: *"I import wooden furniture and LED lamps from China and Vietnam, my next PO is in late January."* The app parses it into a profile (role, origins, HS-4 codes, PO date) and the user confirms the codes. The report is **written by Gemini** from registry facts: for each matching measure, the stage, **P(effective by your PO date)** from path (a) with path (b) beside it, the duty change on the user's HS lines if it takes effect, one rule-based suggested action, and two or three cited sources. A side panel shows what the **official-only feed** would have shown that week, the baseline the product has to beat.
2. **Event page.** One action: the stage timeline from official documents; the news timeline from layer 2 → fetch → Gemini, with the rumor stage before the first document and the extracted fields per story; **three probability lines** over time from the frozen weekly forecasts (path a, path b where it applies, the official-only baseline); the tranches and HTS lines; and the settlement (scheduled vs verified effective, and its source).
3. **Report card.** Every matured frozen forecast, in three columns (path a, path b, official-only): reliability diagram, Brier and the paired differences with intervals, warning recall and median lead, false alarms. Path (a) on validation and Sealed A and B; all three on the post-cutoff window. Each number shows how many matured forecasts it rests on; underpowered ones say *inconclusive*. The live period shows *not yet matured*.

**Cut, because the demo doesn't need it:** EU, ePing and China tracks; probabilities for disruption (H4 runs offline); the alerts screen beyond what exists; email delivery and accounts; explorer search improvements; the MCP service; any model more complex than the hazard model; the dollar PO-scenario engine in the UI (it stays an offline evaluation that feeds the report card's text); 232 and AD/CVD in the backtest (in the registry if time allows, labelled "not backtested").

### 9.2 Checkpoints, worked backwards

Each line needs an owner; names come from the team. A checkpoint is done when its "done when" can be shown, not when code exists.

| | By | Demo piece it unlocks | Delivers | Done when |
|---|---|---|---|---|
| **C5** | 12/12 | All three screens live at a public URL | 2025 opened once, for paths (a) and (b) together after both are frozen, and reported (Sealed A, Sealed B, post-cutoff window); app on GKE with manual scaling shown; deploy on merge to `main`; weekly retrain with a gate (deploy only if Brier skill on the latest settled window ≥ the current model's); live forecasts from all three paths since 11/09 | A stranger scans the QR code and gets a Gemini-written report; the report card shows sealed and post-cutoff results, pass or fail |
| **C4** | 11/30 | All three screens on real data, locally, one command; path (b) on the card | Post-cutoff window opened once and scored, all three paths (after the cutoff probe); Gemini report writing with the editor check and the numbers test; report and event page from the registry and the paths (seed retired for real events); official-only side panel; Playwright screenshots; design doc | `make app` on a clean machine shows the three screens on real data; post-cutoff results in LOG.md |
| **C3** | 11/24 | The event page's news timeline and extracted fields; the report's citations | Layer 1 as SQL on GKG history (verified equal on the frozen weeks); Jev on stories around candidates; **full-text fetch** (Wayback first for history) with measured success; **Gemini extraction** (measure, stage, HS, countries, dates, link to candidate); human leakage spot-check (§3.4); path (a) retrained with the extracted fields that passed; replay of a past week end to end; path (b) prompt frozen | A replayed 2024 week gives the same candidates and probabilities twice; fetch success and spot-check results in LOG.md |
| **C2** | 11/11 | P(effective by date) and the frozen-forecast history | Path (a) v0 on official stage features and non-LLM GKG features; the official-only baseline; both scored on validation, tracked in W&B; the pipeline (registry → features → train → evaluate) as Vertex AI Pipelines or a documented Cloud Run equivalent; API on Cloud Run serving registry candidates with forecasts; monitoring | A tracked run reproduces from its commit and data snapshot; `curl` against the Cloud Run URL returns a candidate with a probability |
| **C1** | 11/06 | Everything else depends on the registry | CI (tests, lint, coverage) on every push and PR; Section 301 registry 2018–2024 from the Federal Register; adjudication queue started; H1 and H5 on development years; the baselines | CI green on the PR; registry outputs with a manifest; H1 and H5 tables in LOG.md |

### 9.3 Each checkpoint against the AC215 deliverables

From the course pages (read 2026-11-01). ✔ = already in the repo.

| Requirement | Milestone | Covered by |
|---|---|---|
| Experiment tracking (W&B or equivalent), a logged reproducible run | MS3 | C2: forecaster training and evaluation runs in W&B |
| Serverless training on Vertex AI, or a documented equivalent | MS3 | C2: hazard-model training as a Vertex AI custom job, or a Cloud Run job argued as equivalent |
| Serverless deployment (Cloud Run / Functions), reachable, redeploy documented | MS3 | C2: API on Cloud Run. ✔ the collector already runs as a Cloud Run job |
| At least one automated pipeline (preprocess, train and/or evaluate) | MS3 | C2: registry → features → train → evaluate |
| Monitoring (Cloud Logging at minimum), documented | MS3 | C2: pipeline and API logs, the weekly cost, volume and coverage record. ✔ layer 2 weekly record and alerts |
| Working API with docs and tests | MS3 | C2: API serves registry candidates and forecasts. ✔ 226 API tests |
| README changes since MS2, screenshots of a W&B run and a `curl` | MS3 | C2 |
| One-command start, frontend ↔ backend locally, no manual config | MS4 | C4 |
| Design doc: mock-ups, architecture, data-flow diagram, sequence diagram, API contract | MS4 | C4. ✔ wireframes and API contract in `docs/milestone3/app-mockup/` |
| Frontend containerised, responsive, loading/error/empty states, end-to-end screenshots | MS4 | C4. ✔ frontend Dockerfile |
| CI on every push or merge: build, lint, unit/integration/system tests | MS4 | C1: `.github/workflows/ci.yml` |
| Coverage ≥ 50% on API and backend, reported in CI | MS4 | C1: reported per service. Measured 2026-11-01: collector 96%, processor 74%, api 94%, rag-baseline 71% |
| Test docs (tools, how to run locally) | MS4 | C4 |
| Kubernetes deploy, manual scaling shown | MS5 | C5 |
| CI/CD: unit tests in every container, integration tests against the API on PRs, deploy on merge to `main` | MS5 | C1 (unit) + C3 (API integration tests) + C5 (deploy) |
| Coverage ≥ 70% on API and backend; list of modules without tests | MS5 | Already met on the measured services; new services held to it in CI. The list goes in the README at C5 |
| ML workflow: preprocess, train, evaluate; retrain and deploy on new data or code; deploy only past metric thresholds | MS5 | C2 pipeline + C5 retrain gate |
| `main` README, 6-min video, blog, public URL at the showcase | MS5 | C5 (video and blog by the team) |

Deferred past the course unless time allows: EU, ePing, China, 232 and AD/CVD backtests, advanced linkage, finished live calibration.

### 9.4 If we fall behind: cut list and minimum demoable version

**Minimum demoable version (MDV).** What must be true on 12/15, whatever else is cut:

1. A public URL on GCP, deployed on Kubernetes, with deploy on merge (MS5 requires these).
2. **Query → report** for one profile type (US importer), matching on HS codes and origin, with P(effective by the PO date) from **path (a) using official features only**, the official-only baseline beside it, and cited sources. The report text may be template-based if Gemini report writing isn't ready.
3. **Event page** for Section 301 candidates: the official stage timeline, the probability line from frozen forecasts, settlement status.
4. **Report card** for path (a) against the official-only baseline on validation and Sealed A and B, with "inconclusive" where underpowered.
5. CI with coverage ≥ 70%, the pipeline (registry → features → train → evaluate), W&B runs, monitoring: the course deliverables.

The MDV uses no news and no Gemini prediction, so nothing past C2 blocks it. Everything else adds to it.

**Cut order** (first cut first; each line says what the demo loses):

| # | Cut | The demo loses | Decide by |
|---|---|---|---|
| 1 | Disruption work (H4) | Nothing on screen; an open research question | 11/15 |
| 2 | PO-scenario dollar evaluation | The dollar figure in the report card's text; usefulness falls back to human brief review | 11/20 |
| 3 | 232 and AD/CVD in the registry beyond what path (b) needs | Breadth: the report shows Section 301 only | 11/20 |
| 4 | Non-US news-only candidates | China and EU measures in the report | 11/22 |
| 5 | Sealed B (keep Sealed A) | Half the sealed evidence; reported as not yet opened | 11/28 |
| 6 | Gemini report writing | Prose: the report uses templates filled from registry fields | 11/28 |
| 7 | Path (b) and the post-cutoff window | The (a) vs (b) comparison; path (b) shown live only, unscored | 12/02 |
| 8 | News features in path (a) (`news_gkg`, `news_llm`) | The news timeline on the event page and the rumor stage; path (a) is official-only | 12/05 |
| 9 | Explorer and alert screens polish | Nothing the three demo screens need | any time |

**Never cut:** the quarantine and write-before-open rules, the official-only baseline, the report card's "inconclusive" labels, and CI. Cutting them would make the remaining numbers untrustworthy.

Cuts 1–4 cost little. Cuts 5–8 each go into LOG.md with the reason, and are reported in the final README as not done.

## 10. What we keep, change or retire

- **Keep**: collector, Cloud Run job, GCS layout; layers 1 and 2 as the front of the news stream; Gemini as layer 3 (extraction and report writing) and as path (b); `rag-baseline`'s full-text fetcher and its point-in-time and citation-checking habits, moved into the pipeline; the API's Gemini profile parsing; the evaluation discipline (frozen weeks, hash manifests, write-before-open); the API's event model, `as_of` replay and matching; the frontend.
- **Change**: the seed (real registry candidates); the report card (all matured frozen forecasts, three paths); HS mapping (annex lines and Gemini extraction, not keywords); the fixed 8-week horizon (P by the user's date).
- **Retire, after the team agrees**: synthetic settled events. The RAG baseline's 8-week alert generation is superseded by path (b), which keeps its idea (Gemini judges from as-of evidence) with a frozen prompt and a fair evaluation window.
- Teammates' merged work is not deleted or rewritten without a PR explaining why.

## 11. Open questions for the team

Decided on 2026-11-01: weekly cap $20; one-time runs up to $175 after a pilot of at most $20 lands within ±20% of the estimate, in batch mode, finished before 12/31 (§6); post-cutoff window from May 2026 with April separate (§7).

Still open:

1. **Disruption (H4)**: OK to test it against measurable delay or price outcomes before deciding, and to keep it without a probability until then?
2. **Keys**: a free api.data.gov key (regulations.gov), and a GTA demo key. A person registers each.
3. **Section 301 first**, other jurisdictions labelled "not backtested": agreed?
4. **Owners**: one name per C1–C5 line, and two people for the human validation in §4.1 and the leakage spot-check in §3.4.
5. **Vertex AI access for teammates**: the API and the `trade-risk-gemini` service account are set up (2026-11-02). Each teammate who runs Gemini locally still needs `roles/aiplatform.user` on their own account, or uses the API-key fallback.

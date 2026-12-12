# News forecasts settled by official records: implementation plan

**Followed by [PLAN_V2.md](PLAN_V2.md) (2026-12-03),** which replaces steps 6 and 7 below and changes what the cards
of steps 3 and 4 show, after step 6's validation and the lead-time measurement. This file stays as the record of what
was built.

2026-12-01. Status: draft, not yet confirmed by the team. Steps 1, 2, 3 and 5 are committed on
`feat/official-verification` and run on the VM since 2026-12-02, step 4 (`27a19b3`) since 2026-12-04. Step 6's code is
committed (`ba5bc4b`) and on the VM, nothing served from it; it was validated on the finished backfill's 11 fitting
weeks on 2026-12-03 and again on 2026-12-09, with its test period still sealed; the user confirmed its rule and
design on 2026-12-09. Step 7's clean-up is done (2026-12-09).

The starting point is `947d2d1` on `milestone4`, the live version running on the VM. This plan replaces, step by
step, the card's "next stage within 7 days" bands with three forecasts that US official records settle.

News stays the main line. The pipeline GDELT → layers 1–3 → storylines does not change: the unit of forecast is still
the storyline, and its inputs are still the news. One thing changes: **whether something happened is decided by
official documents, no longer by Gemini reading the news.**

Each step ends in a new version that runs and can be demonstrated, and the next step builds on it.

## Today and the target

| | Today (V0) | Target |
|---|---|---|
| Unit of forecast | storyline | unchanged |
| Inputs | news signals: report counts, sources, dates stated in reports | unchanged, plus the stage and dates the official documents give |
| What is forecast | whether reports confirm the next stage within 7 days | the three questions below |
| Who decides the outcome | Gemini's reading of each article's stage (two reports suffice) | Federal Register, White House Presidential Actions, CBP CSMS, USITC |
| Display | four bands, no percentage | a numeric probability with a word label, next to how many similar past forecasts came true |
| Record | none | every forecast frozen when issued and settled automatically when due; the track record shows all of them |
| Scope | policy storylines of every country | forecasts only for measures the US implements |

## What is forecast, and what settles it

**Scope.** Forecasts are issued only for measures the US implements: policy storylines whose layer-3 `implementers`
include US. Storylines about other countries, and disruptions, are shown as before, without forecasts.

**The three questions.**

| | For which storylines | Question | Window | Settled by | Baseline to beat |
|---|---|---|---|---|---|
| Q1 news → official | not yet linked to any official document | Does a first linked official document appear within the window? | 30, 60 and 90 days after issue | Federal Register (including public inspection) and White House Presidential Actions | the historical rate for the same instrument |
| Q2 official → collected | linked to official documents, not yet in force | Are the duties being collected on entries by date D? | 8 and 12 weeks after issue | the effective clause of the signed text or USTR notice; CSMS confirms it where the archive has the message | trusting the official date as written; the historical rate for the same instrument and stage |
| Q3 landing as announced | the reports state an effective date or a rate | Does the measure take effect later than the announced date? Is the rate lower than announced? | settled 30 days after the announced date | the signed text, Federal Register and CSMS, against the date and rate layer 3 extracted at the time | trusting the announced date and rate |

**Rules for all three.**

- Every forecast carries its full event definition when it is written: legal basis, countries of origin, HS scope,
  date, rate threshold. One forecast covers one measure under one legal basis.
- A forecast is frozen when issued: append only, never edited. It is settled automatically when due; one that did not
  happen settles as 0.
- Settlement uses the effective clause of the signed text or USTR notice. A CSMS message confirms it where the archive
  has one (`in_force_evidence` is `cbp`, otherwise `text`); the CSMS archive starts 2026-09-15. HTS releases only
  confirm afterwards, because they often lag the effective date by 1–4 days.
- Retroactive corrections after settlement do not reopen a settled forecast.
- No forecast of "will the 232 or 301 investigation find in the affirmative": this administration's record is 9 of 9
  and 60 of 60, so the question carries no information.

**Which document marks each stage.** The four stage names stay (rumor, proposal, passed, in_force), but each rung
above rumor is marked by a dated official document. rumor is the only stage that rests on news alone.

| Instrument | proposal | passed | in_force |
|---|---|---|---|
| Section 301 | USTR initiation notice, proposed action notice | USTR Notice of Action | the effective time in the signed text has passed (CSMS confirms it where archived) |
| Section 232 | BIS initiation notice | presidential Proclamation | same |
| Direct presidential action (Section 122, 338, ...) | no such rung | the signed Proclamation or Executive Order, as the White House publishes it | same |
| AD/CVD | USITC institution and preliminary determination; Commerce preliminary determination | Commerce and USITC final determinations | Commerce's order published in the Federal Register |
| Measures by rulemaking (export controls, ...) | Proposed Rule | Final Rule or Interim Final Rule | the effective date the rule states has passed |

## Steps at a glance

| Step | Version when done | Depends on | Effort (rough) |
|---|---|---|---|
| 1. Official record | V1: an hourly-updated table of US official measures, served by the API and listed on the Explore page | none | 3–4 days |
| 2. Link storylines to official measures | V2: the stage on a card is decided by official documents, which the card links to | 1 | 2–3 days |
| 3. The three questions, settlement, base rates | V3: cards show the three questions' numbers (base rates first); forecasts start being logged | 2 | 3–4 days |
| 4. Track record | V4: the Track Record page shows every forecast of the news line and its outcome | 3 | 1–2 days |
| 5. Layer 3 extracts the announced rate | V5: Q3's rate part goes live | none; **do it first**: the backfill waits for it | 1–2 days |
| Backfill (not a version) | a history of US policy news through layers 1–3, for step 6's training and replay | 5 | 1–2 days of code plus a few days of running; **Gemini spend capped at $280** |
| 6. News model | V6: probabilities from a model fitted on news features, replacing a base rate only where it beats the baseline | 2, 3, backfill | 3–4 days |
| 7. Clean-up | V7: the old bands' code and docs removed | 6 | 1–2 days |

Two lines run in parallel:

- **Main line**: steps 1 → 2 → 3 → 4, each producing a new version.
- **Backfill line**: starts as soon as step 5 is done, alongside the main line. It takes the most time and money, but
  it depends only on the existing layers 1–3, so it need not wait for the main line. Linking, settlement and training
  run later, offline, on what the backfill stored, at no further cost.

New code in every step comes with unit tests in its service's `tests/`; CI's coverage requirement stays as it is.

**Working locally.** The repository's `data/` folder was created by Docker and belonged to root, so a process run as
the user could not create `data/official/`. Fixed on 2026-12-01 with `sudo chown -R $USER data` (containers run as
root and can still write there).

## Step 1: the official record

Status: built (`src/measure-registry/src/trade_risk_registry/official/`, `GET /v2/official`, the Explore list);
committed on `feat/official-verification` and on the VM since 2026-12-02.

**What.** Collect the official documents of US trade measures into tables, updated every hour.

**Where.** Extend `src/measure-registry`. It already fetches from the Federal Register (`fetch.py`, `adcvd_fetch.py`)
and assigns stages by title rules (`stages.py`), but only for Section 301 and AD/CVD up to 2024. Add two commands,
`registry official-pull` and `registry official-build`, writing to `<data>/official/`.

| Source | What to take | Watch out for |
|---|---|---|
| Federal Register API | Notices, Proposed Rules and Rules of USTR, BIS, ITA, ITC and CBP, and presidential documents; from 2025-01-01 to now, then incrementally | `effective_on` is empty: effective times, rates and HTS annexes must be extracted from the text |
| Federal Register public inspection | documents filed for public inspection, about one business day before publication | |
| White House Presidential Actions (RSS) | Proclamations and Executive Orders on the day they are signed | Federal Register publication comes 3–11 days after signing, sometimes after the effective date |
| CBP CSMS (RSS plus each message's page) | Chapter 99 headings, rates, effective times, in-transit cut-offs, the Federal Register citations | the RSS keeps only the last ~100 messages (~11 weeks), so **archive from day one**. Older messages would have to be downloaded by hand from CBP's archive; not needed for now |
| USITC HTS release list | the release in which a Chapter 99 heading first appears | confirmation after the fact only |
| USITC investigations.json | the date of every step of AD/CVD and Section 201 investigations | no key needed |

Two tables:

- `documents`: one row per document. Source, number, publication time, signing time, instrument, stage, countries,
  HS codes, rates, effective time, the documents it cites, link.
- `measures`: documents chained into measures by citation. CSMS messages cite Federal Register citations and
  proclamation numbers, Federal Register documents carry docket numbers, USITC records carry investigation numbers,
  so this step is deterministic and needs no model.

**Deployment.** Add an `official-live` service (profile `live`) to `docker-compose.yml`. It runs on the VM like
`processor-live`, once an hour.

**Version V1.** The API gains `GET /v2/official`. Besides the existing "US duty cases" (which stop in 2024), the
Explore page gets a list of official measures from 2025 on, each a dated timeline with links.

**Check.** Verify by hand the stage and effective time of 10 known measures, for example the forced-labor Section 301
effective 2026-07-24, Section 338 on Canada effective 2026-08-22, and Section 232 on polysilicon effective 2026-12-04.

## Step 2: link storylines to official measures

Status (2026-12-02): built, committed and on the VM since 2026-12-02. `official.view` and `official.link`
in `v2/official.py` (rules; each registry timeline entry now carries its document's countries, HS headings and duty
rates, so a measure can be seen as it stood at any time); the card's stage, `official` block and "No official document
yet"; the live page's new kind; `scripts/links_eval.py`, `scripts/links_explore.py` and `tests/eval/links/`.

Decided by the user on 2026-12-02, for labellers and linker alike: **a link rests only on evidence in the report
itself** (it names the measure, the law it carries out, its legal basis, or goods, a rate or a date that match),
never on timing or context. A report on a bill links to the action that later carries it out only when both name the
same law. "US tariffs on Canada" with nothing more stays unlinked. The storyline grouping is not changed in this
step.

Measured under that rule on a fresh test set (60 storylines from the backfill's 2026-09-02 to 06, scored once):
precision 0.69 and recall 0.69 over (storyline, measure) pairs as of 90 days after the last report (0.70 and 0.72 as
of the last report); the linked-or-not verdict is right for 83-85% of storylines. Over single report links:
precision 0.82, recall 0.73. The linker as first tuned gets 0.22 and 0.57 on the same set. On the 87 development
storylines: 0.88 and 0.71. What was tried, and what each rule adds: `src/api-service/tests/eval/links/README.md`.
Open: the test set is read now, so the next rule change needs more backfilled weeks labelled; the errors left are
mostly bans against duties on the same goods (Section 338 on Canada) and goods named with nothing else.

**What.** For every storyline about a US measure, find the official measure it is about. Mark the ones without one as
news-only.

**Where.** `src/api-service/src/trade_risk_api/v2/official.py`, which step 1 created to serve the record (it already
reads the tables in `<data>/official/` and reloads when they change). Add `link(storyline, as_of)`, a pure function
of the storyline's reports, the measures and a time. It scores candidate measures by the rules below and returns
every measure above the threshold, best first; with none, the storyline is news-only.

- The implementers include US.
- Layer 3's `instrument` matches the official document's legal basis.
- The affected countries overlap, or one side covers every trading partner.
- The goods do not contradict: an HS chapter or heading in common, or product words, `measure_name` and the document
  title in common. On the official side, `hs` holds goods that belong to this measure alone. `hs_shared` comes from
  documents that cover several measures at once (one suspension covering three Section 338 proclamations) and cannot
  be attributed, so it gets less weight.
- The dates fit: the measure's documents fall near the storyline's reports, before them or up to 90 days after (Q1's
  longest window: a threat first, the proclamation weeks later).

Three requirements the later steps depend on:

- **Point in time.** `link` sees only official documents whose `available_at` is at or before `as_of`, and only the
  storyline's reports up to `as_of`. The card calls it with now. Step 3 calls it at the time a forecast is issued (to
  know whether the storyline is news-only, so Q1 applies) and again when settling (to see whether an official
  document has appeared since). Step 6's replay calls it for every past day.
- **Several measures.** One storyline can link to several measures: the three Section 338 proclamations on Canada, or
  the country orders of one IEEPA package. Return them all; step 3 issues one forecast per linked measure, because a
  forecast covers one measure under one legal basis.
- **One function for live and offline.** The API and the step 3 and step 6 scripts import the same `link`; no second
  copy.

**Data for development.** The committed seed, `src/api-service/seed/stories.jsonl.gz` (2026-09-26 and 27: 974
stories, of which 219 are relevant policy stories with US among the implementers), and the official record built
locally with `registry official-pull --build` (about 30 minutes the first time, free). Step 2 does not wait for the
backfill; once backfilled weeks exist, the evaluation can grow with them.

Other changes:

- `stories._line()` reads the stage from the reports today, with `odds.confirmed()`. Change it: with a link, use the
  official stage and show the document links and official dates on the card; without one, say "reports say
  proposal; no official document yet".
- `/v2/live`'s "what this batch changed" gains a kind: an official document appeared.

**Version V2.** The stage on a card is decided by official documents and links to them. The old bands stay for now.

**Check.** Measure the linker's precision and recall on a frozen labelled set in `tests/eval/links/`, with
`scripts/links_eval.py` reporting them as `storylines_eval.py` does.

- **Sample storylines, not linker output.** Draw 100 storylines about US measures from the seed at random, whatever
  the linker says about them. Sampling only the links the linker made would measure precision but never the links it
  missed. (Done with 147: the seed holds only 30, so the 2026-09-21 layer 3 day and the 2026-09-01 window of
  `tests/eval/storylines` were added, all 87 as development data, and 60 drawn at random from the backfill's
  2026-09-02 to 06 as the test set.)
- **Reference labels.** For each storyline, the labeller picks the official measures it is about from the record as
  of the storyline's last report plus 90 days, or says none. Label blind (without the linker's output), with Claude
  Code subagents as the reference labellers, as `layer3_eval` does, following a short written guideline; the user
  checks 20 of the labels by hand. (The user waived the hand check on 2026-12-02.)
- Write the guideline and freeze the labels before tuning the linker's threshold on them.

## Step 3: the three questions, settlement, base rates

Status (2026-12-02): built, committed and on the VM since 2026-12-02, where `forecast-live` runs.

- **Code.** `v2/forecast.py` (the questions, freeze, settle on disk, the command line), `v2/settle.py` (settlement, a
  pure function), `scripts/base_rates.py` (writes `seed/base_rates.json`), `processor stories START END --out FILE`
  (the news history the base rates replay), and the compose service `forecast-live` (profile `live`; also in
  `make live` and `vm.sh live`), which freezes once a UTC day and settles what is due, hourly checks.
- **Point in time.** The registry now writes each measure's `schedule` (its start as known over time) and each
  document's `starts`, so a forecast issued in the past sees the start as it was then.
- **Base rates.** Q2 from the official record: 12,058 measure-weeks from 2025 on, asked whether each measure was in
  force 8 and 12 weeks later. Q1 and Q3 from news replayed through the same code: the backfill's 12 days (24 Aug to
  6 Sep), 21 Sep and the seed, 315 storylines about US measures. The backfilled news replaced the hand-made list of
  threats the plan first proposed. Each cell is shrunk toward its parent, and probabilities stay within 1% and 99%.
- **The card.** The one-week bands are gone from it. A thread about a US measure shows "What may happen next": each
  question as a percentage with its word and "k of n similar past cases came true"; the row shows the one an importer
  times orders by. `playbook.actions()` reads the questions. `odds.py` stays (step 6 reuses `state()`); the live
  strip still computes the old bands internally, for step 7 to remove.
- **Check.** Freeze replayed on four past days (26 Aug, 6 Sep, 21 Sep, 27 Sep: 700 forecasts) and settled as of 2 Dec
  (513 due). Five measures checked by hand against their documents, all agreeing: the Graham Act's implementing action
  (Q1, 32 forecasts, happened: signed 17 Oct); the Section 338 bans on Canada (Q2, happened: start 29 Sep, CBP's
  message of 28 Sep); Section 232 on drones (Q2, happened: start 3 Sep); hardwood plywood from China (AD; Q2 did not
  happen: no order); the beef tariff-rate quota (Q2, void: CBP opens its tranches, but no start is stated anywhere the
  record reads). The check found and fixed three gaps: CBP messages that cite an action only by title now join it; Q2 is
  not asked of a measure CBP already runs with no start the record reads (it could only settle void); and the record
  cannot settle an AD/CVD rate (it holds no margins), so Q3 asks none of a case.
- **Limits.** Q2 for a measure with a start set within the window is about 100% by construction: the record calls a
  measure in force once its stated start passes (CBP's own confirmation exists only from 15 Sep 2026); the information
  is in the measures with no start set. Q3 rests on 2 dated and 16 rated cases, and the card says so ("few past
  cases"). The Q1 and Q3 rates rest on the linker and carry its errors. In the replay the Brier scores are in-sample
  (the rates were counted on the same days), so they are no test; the live log is the test, from the day
  `forecast-live` runs on the VM.

**What.** Put the three questions into code and start issuing and logging forecasts for every storyline.
Probabilities come from base rates in this step; the news model replaces them in step 6.

**Where.**

- `v2/forecast.py` (new): the three questions' definitions, and which questions apply to a storyline now.
- `v2/settle.py` (new): settlement, as a pure function. A frozen forecast plus the official record as of a day gives
  happened, did not happen, or not yet due. Step 6's training labels use it too.
- `scripts/base_rates.py` (new): base rates from the official record, written to `seed/base_rates.json`. Per
  instrument and stage: the share (and count) that reached the next step or took effect within the window, the
  distribution of days taken, and the share of scheduled dates that held.
  - Q1's base rate needs a history of threats, which does not exist before the backfill. Start with a rough value from
    a hand-made list of threats (the Reed Smith tracker plus CRS timelines, about 50 items), with its source stated.
    Replace it with the backfill's after step 6.
- Freezing and settling: a daily command (`python -m trade_risk_api.v2.forecast freeze` and `settle`), run on the VM
  as a compose service.
  - `freeze` writes one line per applicable question for every active US-measure storyline to
    `<data>/forecasts/issued/<date>.jsonl`: time issued, question, window, probability, model version, event
    definition, and the linked official measure (if any).
  - A storyline's id changes as members join, so it cannot be the key. Each forecast records the id of the
    storyline's earliest report as its anchor; settlement matches the official record through the event definition
    and the linked measure.
  - `settle` writes due forecasts, settled, to `<data>/forecasts/settled.jsonl`.
- The card: replace the old bands. Show the applicable questions, a numeric probability with a word label, "k of n
  similar forecasts came true", and the next official date (a comment deadline, a scheduled start).
- `playbook.actions()` chooses its advice by the old bands today; change it to use the new questions' probabilities.
- Keep `odds.py`, though the card no longer shows it: step 6 reuses its feature function `state()`.

**Version V3.** Every number on a card can be checked against the official record, and forecasts are logged from that
day on. The track record needs time to build, so this step should go live as early as possible.

**Check.** Take 5 measures whose outcome is known and walk them through freeze and settle by hand; the results agree
with the official documents.

## Step 4: track record

Status (2026-12-02): built; committed (`27a19b3`) and on the VM since 2026-12-04. `v2/track.py` reads the forecast
folder and serves `GET /v2/track-record/news`; the API container mounts `<data>/forecasts` read-only
(`API_FORECAST_DIR`). The Track Record page shows it above the duty cases' backtest, which is unchanged
(`/track-record#duty-cases`).

- **Counted once per event.** The same forecast on several threads about one measure on one day (same question,
  window, event and probability, another anchor) counts once, and the page says on how many threads it was shown. In
  the replay, 694 thread forecasts are 650 forecasts.
- **Ranges.** The cards' five words (under 10%, 10–33%, 33–66%, 66–90%, 90% or more; the cut points of
  `forecast.word`). Each column, ours and each baseline, puts a settled forecast in the range of its own probability;
  a Brier score per column. A void forecast is counted, never scored.
- **Baselines side by side**, as each forecast carries them: Q1 the instrument's historical rate; Q2 that rate by stage
  and trusting the official date (0 or 100%); Q3 trusting the announcement (0%). While the forecasts are base rates,
  ours and the historical rate nearly agree, and the page says so.
- **The list.** Settled forecasts first (most recently due first), then pending ones (soonest due first), filtered by
  question and outcome, 30 a page. Each says when we said what, the outcome in words from the settlement's evidence,
  and up to three official documents: the first that appeared (Q1), else the measure's as the record stood at the due
  time, those setting a start or a rate first.
- **Check.** Run on the replay folder of step 3 (4 days, 650 forecasts, 481 settled), the page shows, for instance,
  Q2's official-date baseline wrong on 6 of the 53 settled forecasts it put at 0% (Brier 0.103 against 0.051 for the
  base rates; in-sample, as step 3 says). A forecast issued on 2 Dec comes due from 1 Jan 2027 (Q1's 30 days), Q2's
  from 3 Feb 2027 (8 weeks and the grace week); until then the page says nothing has come due.

**What.** Publish the logged forecasts.

**Where.** Add the news line to `/v2/track-record`, and change the frontend's `TrackRecordPage` to show:

- for each question, how many forecasts were issued, settled and not yet due;
- counts by probability range: how many were given in that range, and how many came true;
- the same numbers for the baseline, side by side;
- the list of forecasts, each with its outcome and links to the official documents.

**Version V4.** For the first months most forecasts are "not yet due", and the page says so. The existing side-line
track record (AD/CVD and Section 301) stays at the bottom of the same page.

## Step 5: layer 3 extracts the announced rate

Status: done in the working tree. Prompt v5 is v1 plus `announced_rate`, and the quality profile uses it; the
dev-week check is in `src/data-processor/experiments/layer3/PROMPTS.md`.

**What.** Layer 3 extracts the effective date but not the rate; Q3's rate part needs it.

**Where.**

- A new version in `layer3_prompts/`: v1 plus one field, `announced_rate`, the rate the report states (null when it
  states none).
- Add the column to `POLICY` in `layer3.py`; `stories.py` carries it into the story rows.
- Do not add it to the card text of `stories.render()`. That text must stay what the relevance model was trained on.
- The profile's fingerprint changes; update the values pinned in the tests.
- The official side's rates are already extracted in step 1, from the CSMS and Federal Register texts.

**Version V5.** New reports carry the announced rate, and Q3's rate part starts issuing forecasts.

**Check.** Re-run `layer3_eval` on the dev week 20260921 and confirm that the new field does not noticeably move the
labels' precision and recall.

This step depends on no other step, so do it first. The backfill waits for it: otherwise the backfilled history has
no rate field, and adding it later means running layer 3 again and paying twice.

## Backfill: after step 5, in parallel with the main line

**What.** Run a stretch of past GDELT through layers 1–3, keep only US policy news, and store it for step 6's
training and replay. This is the only expensive part of the plan.

**Before starting.** Confirm that the quality profile uses v5 (step 5). The backfill uses it; switching prompts
afterwards means paying for layer 3 again.

**Flow.** Whole weeks, Monday to Sunday, because layer 1 deduplicates by calendar week: `collect --backfill` → layer
1 → layer 2 (student) → US-policy prefilter → layer 3.

- Write to a separate data folder, `$COLLECTOR_DATA_DIR/backfill2026/` (on the development machine
  `/home/haolin/projects/data/trade-risk/backfill2026/`, beside the frozen evaluation data), not mixed with the live
  path's data.
  `api-service/scripts/hist2024.sh` is the script of the 2024 backfill and can be adapted; it points at the processor
  on milestone3, which now lives in this repository.
- Download every day from GDELT with `collect --backfill`, at no cost. Do not use the copy on GCS: it starts in
  September and has gaps.
- A day of raw batches is about 0.55 GB, 20 weeks about 80 GB, and the machine has room. Once a week's layer 1 has
  run, that week's raw batches can be deleted.

**US-policy prefilter (new code).**

- Send to layer 3 only the articles that meet all three conditions:
  - layer 2 kept it;
  - layer 2's category is policy;
  - the title, a GKG location (country code US) or an organization mentions the US.
- Implement it as a switch where layer 3 reads its input, for example the environment variable
  `LAYER3_INPUT=us_policy`, and record it in the run's record. Then `processor layer3 --plan` and `layer3_guard` both
  follow it; the live path does not set the variable and is not affected.
- Before running, measure it on 2026-09-21, a day already processed locally (no cost). Two numbers: of the policy
  articles layer 3 judged relevant with US among the implementers, how many pass the prefilter; and how many articles
  the prefilter keeps in all.
  - A draft rule: 145 of 157 pass (92%). Of the 12 lost, 9 were lost because layer 2's category was not policy and 3
    because the US was not mentioned. It keeps 343 articles, about a quarter of the 1,278 that layer 2 kept.
  - The target: recall of about 90% or more, with as few articles kept as possible.

**Period.** Back from 2026-09-06 (a Sunday), whole weeks at a time, until the budget is spent.

- **Why stop at 6 September.** The longest window of the three questions is 12 weeks. Every forecast issued before 6
  September can be settled by 1 December, so the backfill can be evaluated as soon as it is done. News from October on
  cannot all be settled until February; the live log covers it, and it can be backfilled later if budget remains.
- **How far back.** With the prefilter above, about $2–2.5 a day, so $280 covers about 16 to 20 weeks, starting
  around late April to mid-May. That stretch includes the end of Section 122, the forced-labor and Brazil Section 301
  actions, Section 338 on Canada and Section 232 on polysilicon, among others.
- **How to split.** Step 6 splits by time: the latest third or so for testing, the rest for fitting.
- It all lies in 2026; no 2025 data is used.

**Budget: Gemini spend capped at $280.** Only layer 3's Gemini calls cost money; everything else is free. Control it
in this order:

1. **Run every free stage first**: collection, layer 1, layer 2 (student) and the prefilter, over the whole candidate
   period, for example 2026-03-02 to 09-06.
2. **Run `processor layer3 START END --plan`** with the prefilter switch, to get each day's calls and estimated cost.
   `--plan` calls no model and costs nothing.
3. **Add whole weeks, back from the week ending 6 September, until the total reaches $280.** Weeks that do not fit
   are not run, and the README says how far back the coverage goes.
4. **Set a hard cap while running.** Run every day through `layer3_guard`, all days sharing one ledger file, with the
   cap at 280:

   ```
   LAYER3_INPUT=us_policy python -m trade_risk_processor.layer3_guard DAY --cap-usd 280 --max-calls N \
       --ledger $COLLECTOR_DATA_DIR/backfill2026/guards/l3_backfill.jsonl
   ```

   Before each chunk of 20 calls, the guard reserves the chunk's worst-case cost; if spent plus reservation would pass
   the cap, it stops before sending the calls. The ledger holds the running total, so all days and all re-runs share
   one cap. Stopping midway wastes nothing: the answers received are cached and reused for free next time.
5. **If the period covered is too short.** Switch to the economy profile (flash-lite, about a quarter of the price),
   at the cost of layer 3's precision falling from about 88% to about 80%.
   - The economy prompt (v2) has no `announced_rate`. First make a v2-based version with the rate field and check it
     on the dev week (a few dollars).
   - The guard only knows gemini-3.8-flash's price; add flash-lite's online price to `layer3_guard.LIST_PRICES`
     first.
   - Do not mix the two profiles in one backfill, or the training labels will not be of one quality.

**Note for step 6.** In backfilled rows, `available_at` is when the full text was fetched, which is December, not
when the news appeared; in the live path the two are minutes apart. So when step 6 cuts by point in time, backfilled
rows must use `crawl_time`, not `available_at`. Otherwise every backfilled row counts as available only in December.

**A separate budget from the live path.** The live path has its own caps (`LIVE_DAY_BUDGET_USD`, $12 a day;
`LIVE_TOTAL_BUDGET_USD`, $150 in all), separate from the backfill's $280. If both bill to the same account, watch the
total.

**Done when.** The data folder holds layers 1–3 for every day covered, and the guard's ledger shows a total of at most
$280. `$COLLECTOR_DATA_DIR/backfill2026/README.md` says which weeks are covered and which were not run, the prefilter's recall, and
the actual spend.

## Step 6: the news model

Status (2026-12-03, validated again and tested 2026-12-09): fitted and validated on the finished backfill, then
scored once on the sealed test period ("The test"). Q1's model passed the rule and Q2's did not; Q3 has no model.
The code is committed (`ba5bc4b`, the rule as confirmed in `41c7859`). The numbers below are the first run's; the
second run, on the record rebuilt on 2026-12-09, follows them ("Validated again"), then the test. The
backfill gives 16 weeks, 18 May to 6 September: 11
fitting weeks (to 2 August) and 5 test weeks. `src/api-service/scripts/forecast_step6.sh` re-runs all of it in about
a minute. It reads the backfill and the record and calls no model.

- **Code.** `v2/replay.py` (each past day through the live feed's window, `forecast.questions` and `settle.settle`;
  cached per day), `v2/news_model.py` (the signals, which of them each question reads, and the fitted model's
  arithmetic), `scripts/forecast_train.py` (the split, the fit, the three validation views, the rule),
  `scripts/forecast_step6.sh` (exports the backfill's whole weeks and runs it), and `scripts/base_rates.py --until
  TIME` (the base rates counted only on cases issued before a time).
- **The split is by the day a forecast is issued, with fixed dates.** The test period is 3 August to 6 September, 5
  of the 16 weeks. The base rates and the model are both fitted on forecasts issued before 3 August. (The served
  `seed/base_rates.json` was counted on 24 August to 6 September and later days, so it cannot be the test's baseline.)
- **The test period is sealed.** Without `--open-test`, no day from 3 August on is replayed, so none of its outcomes
  is computed. `--open-test` scores it with the same fit and records the opening (`TEST_OPENED.jsonl`). It is refused
  until the record is rebuilt after the period's last forecast comes due (6 December, 23:59 UTC).
- **The models**, one logistic regression per question, chosen on the fitting weeks only:
  - **Q1 (news to an official document).** Four kinds of signal from the news: the stage the reports give, whether
    they state a duty rate, whether the measure loosens trade, and the window. Fitted on the replayed news, each
    storyline once, with a strong fixed penalty (C = 0.03). A stated rate and a proposal raise the probability; news
    that says "in force" and loosening measures lower it.
  - **Q2 (official to in force).** A model only for antidumping and countervailing cases, read by the legal steps
    the case has taken. It is fitted on the official record's own history since 2025 (about 17,000 measure-weeks
    whose outcome was known before the cut), not on news. Every other measure keeps its base rate. What the model
    says, for in force within 8 and 12 weeks: under investigation with no preliminary determination, 1% and 1%;
    preliminary determination made, 5% and 17%; Commerce's final determination, 60% and 70%; that and the ITC's
    final vote for an order, 83% and 98%.
  - **Q3 (landing as announced).** No model. Only 2 past decisions (date) and 3 (rate) went the other way, and a fit
    needs 5.
- **Validation, three views**, all inside the fitting weeks. "Model" is the forecast with the model in place: the
  model's where it prices the forecast, else the base rate. Brier scores, lower is better; the difference is model
  minus base rate, with a 90% interval and the share of resamples in which the model is better.

  | View | Q1: model / base rate | Q1: difference | Q2: model / base rate / official date | Q2: difference |
  |---|---|---|---|---|
  | In time: fitted before 6 July, scored on 6 July to 2 August | 0.027 / 0.030 (355 units) | −0.0034 (−0.0065 to −0.0007), 100% | 0.073 / 0.077 / 0.099 (62 units) | −0.0048 (−0.0112 to +0.0008), 92% |
  | the same, units not forecast before 6 July | 0.025 / 0.028 (318) | −0.0028 (−0.0056 to −0.0006), 99% | 0.055 / 0.066 / 0.054 (28) | −0.0115 (−0.0234 to −0.0031), 99% |
  | Rolling: four 2-week blocks from 8 June, each fitted on what came before | 0.042 / 0.044 (596) | −0.0025 (−0.0053 to −0.0004), 100% | 0.077 / 0.085 / 0.103 (68) | −0.0077 (−0.0152 to −0.0013), 98% |
  | the same, units new in their block | 0.032 / 0.035 (525) | −0.0026 (−0.0056 to −0.0004), 100% | 0.044 / 0.050 / 0.085 (41) | −0.0056 (−0.0132 to +0.0013), 90% |
  | Decisions held out: every fitting week, each forecast scored by a fit without its own decision | 0.042 / 0.043 (726) | −0.0015 (−0.0031 to −0.0001), 96% | 0.084 / 0.097 / 0.131 (82) | −0.0129 (−0.0229 to −0.0041), 99% |

  Both models beat their base rates in every view, by a little: 3% to 11% of the Brier score for Q1, 6% to 17% for
  Q2. Log loss agrees (Q1 in time 0.124 against 0.147; Q2 0.237 against 0.266). Q2's model prices 37 of the 62
  units in the first view.
- **Q3's base rate is weak.** In time its Brier score is 0.191 (date) and 0.205 (rate), about what one fixed number
  for every forecast would get; with decisions held out it is 0.347 and 0.332, worse than saying 50% each time.
  "As announced" is far worse (0.73 to 0.83). There are too few decisions to do better now.
- **Validated again on 2026-12-09**, test still sealed: same script, same weeks, same signals and rule, on the record
  rebuilt that day (5,591 documents, 357 measures) and that day's code (since 2026-12-03: PLAN_V2's steps 3, 4 and
  6 in the record and the linker). The first run's outputs are kept in
  `$COLLECTOR_DATA_DIR/forecast-history/step6/2026-12-03/`. Brier scores, first run → second run (units in the
  second run):

  | View | Q1: model / base rate | Q2: model / base rate / official date | The rule's verdict |
  |---|---|---|---|
  | In time, all units | 0.027 / 0.030 → no model / 0.035 (341) | 0.073 / 0.077 / 0.099 → 0.090 / 0.108 / 0.104 (59) | Q1: met → no model fitted; Q2: met → met |
  | the same, new units | 0.025 / 0.028 → no model / 0.033 (306) | 0.055 / 0.066 / 0.054 → 0.059 / 0.074 / 0.058 (26) | |
  | Rolling, all units | 0.042 / 0.044 → 0.044 / 0.045 (579) | 0.077 / 0.085 / 0.103 → 0.099 / 0.117 / 0.117 (65) | Q1: met → met; Q2: not met → not met (new units better in 90% → 82% of resamples) |
  | the same, new units | 0.032 / 0.035 → 0.034 / 0.035 (508) | 0.044 / 0.050 / 0.085 → 0.062 / 0.068 / 0.106 (39) | |
  | Decisions held out, all units | 0.042 / 0.043 → 0.046 / 0.046 (706) | 0.084 / 0.097 / 0.131 → 0.094 / 0.111 / 0.144 (79) | both met → both met |
  | the same, new units | 0.044 / 0.045 → 0.049 / 0.050 (652) | 0.083 / 0.097 / 0.068 → 0.097 / 0.112 / 0.097 (56) | |

  - **Q1 is weaker, and no result is reversed.** About as many storylines came true in the fitting weeks (53; 56
    before), but they go back to 5 decisions, not 8, and only 4 of them came before 6 July, so the view in time fits
    no model (5 are needed). Where a model is fitted it still beats the base rate in 100% of the resamples, by less:
    −0.0013 rolling and −0.0005 with decisions held out (0.6% to 3% of the Brier score; 3% to 11% before). The fit
    for the test has 706 units and 5 decisions that came true (726 and 8); its weights keep their signs (on
    standardised signals: stated rate +0.42, proposal +0.25, news says in force −0.15; before +0.46, +0.34, −0.25).
    The first run's 8 decisions, one by one:
    - Three are gone because their measure now starts at its first official step (PLAN_V2 step 4), which came before
      the news: Section 301 on Vietnam (USTR's announcement of 29 May; the news from 1 June) and on Germany's drug
      prices (18 June; the news from 19 June), and the quartz safeguard (now from the ITC's investigation, November
      2025).
    - Two are gone because the linker now links their storylines on their first day to a measure already in the
      record: copper and pharmaceuticals (Section 232).
    - Two are new: investigations that are now measures, which the news came before: the lamb safeguard (the ITC's
      investigation of 13 July; the news from 4 June) and Section 232 on anthracite coal (2 July; the news from 8
      June).
    - Five storylines now link to the drones proclamation (Section 232, 13 August), and through them drones joins the
      chain of decisions that was already one event: the DPAS order, the Graham Act, Section 301 on Brazil and on
      forced labour. That event now holds 44 of the 53 storylines (36 before).
    - The agreement rule took 5 of the 11 storylines on the Section 338 duties on Canada; the event stays (checked
      by a run with the rule off).

    Most of what Q1 lost were storylines counted as news ahead of the record when an official step had in fact come
    first: the measurement is corrected, not the news worse.
  - **Q2's model gains on the base rate.** In time −0.0177 (better in 100% of the resamples; −0.0048 and 92% before);
    the other views agree. The units barely changed (in time 59, 62 before: four antidumping and countervailing cases
    on Chinese goods and a Section 301 case left the window, the lamb safeguard and the anthracite coal investigation
    joined). Both scores rose, the base rate's more. Its largest errors are measures it gave little chance that took
    effect (the drones proclamation at 8%, the forced-labour Section 301 case at 19%), where the model is the base rate,
    and cases left without an order that it gave 66% to 75% and the model 57% to 64% (mushrooms, plywood). Against the
    official date the model ties on new units in time (0.059 against 0.058) and with decisions held out (0.097 against
    0.097), and is better rolling (0.062 against 0.106) and on all units in every view. The fit for the test has 216
    units and 30 decisions that took effect (220 and 30); its table moved by a point at most (decided: 59% and 69%;
    with the ITC's final vote: 85% and 98%).
  - **Q3** still has no model, now with 1 decision of the rarer outcome for each part (2 and 3 before). Its base
    rate: date 0.189 in time, 0.281 rolling, 0.443 held out (0.191, 0.202, 0.347 before); rate 0.212, 0.239, 0.352
    (0.205, 0.230, 0.332).
  - **Not separated: how much of Q2's change is the record and how much the code.** The record of 2026-12-02 rebuilt
    from today's raw files with that day's registry code, run through the code of 2026-12-03, reproduces Q1's scores
    within 0.001 and Q2's units and outcomes, but not Q2's base rate (0.097 in time, where the first run had 0.078).
    The first run's replay cache cannot be compared: a run keeps one cache key per day, and the second run replaced
    it.
- **The test, opened once on 2026-12-09** (`forecast_step6.sh --open-test`, on the record rebuilt that day; logged
  in `step6/TEST_OPENED.jsonl`; outputs kept in `step6/2026-12-09-test/`). The fit is the one validated above, made
  on what came before 3 August (model `20260802-5c511f29`, base rates `20260802-db7d414a`), and the rule is the one
  the user confirmed before the run. Brier scores (log loss for new units in brackets), forecasts issued 3 August to
  6 September:

  | Question | Units: all / new | All units: model / base rate / fixed baseline | New units: model / base rate | Model − base rate on new units (90% interval), better in | The rule's verdict |
  |---|---|---|---|---|---|
  | Q1 | 402 / 337 | 0.025 / 0.029 | 0.025 / 0.029 (0.104 / 0.137) | −0.0042 (−0.0091 to −0.0009), 100% | **passes**: the model |
  | Q2 | 54 / 14 | 0.135 / 0.127 / official date 0.144 | 0.242 / 0.220 (0.732 / 0.637) | +0.0221 (−0.0430 to +0.1000), 30% | **fails**: the base rate (only 14 new units, 20 needed; it also scores worse than the base rate on all units and on log loss) |
  | Q3, date | 9 / 5 | no model / 0.386 / as announced 1.000 | no model / 0.218 | | no model: the base rate |
  | Q3, rate | 46 / 34 | no model / 0.269 / as announced 0.659 | no model / 0.249 | | no model: the base rate |

  - **Q1 passes**, by more than in any view of the validation: 13% to 15% of the base rate's Brier score (0.6% to
    11% there), better in all of the resamples. Q1's model is never shown as a probability: it orders the
    reported-only list (PLAN_V2, step 2), and the test backs that order.
  - **Q2 fails**, and would have on every condition against the base rate; it does beat trusting the official
    date (0.135 against 0.144 on all units). Most of its loss is one decision: the six antidumping and
    countervailing cases on hardwood and decorative plywood (China, Indonesia, Vietnam), decided by Commerce on 20
    and 21 July, most with the ITC's final vote in. The model gave them 85% to 98% at 8 and 12 weeks (the base
    rate 69% to 79%); the orders took effect on 17 November, 17 weeks after the decision, so most of those
    forecasts did not come true. At 12 weeks alone the model is a little better (0.161 against 0.166); at 8 weeks
    worse (0.109 against 0.087). Q2 keeps its base rates; its model is not served.
  - **Q3**: the base rates stay. Every announced date in the test period was late (23 forecasts, all came true).
  - **Not scored**: 242 Q2 forecasts are void, all on one measure (the White House's action on beef of February 2026,
    decided with no start the record reads); one Q3 rate forecast.
- **Tried and not kept**, each because it scored worse or no better in the views above. For Q1: the kind of measure,
  the volume and age of the news, how close the story is to an existing measure, the model as a correction to the
  base rate, gradient boosting, and a penalty chosen by cross-validation (it jumped between 0.01 and 1.0 from fold to
  fold). For Q2: one model for every legal basis (it beat the base rate on the record's history but not on the
  measures in the news), news signals on top of the case's steps, timing signals, and gradient boosting.
- **Scores.** Brier score and log loss, for the model, the base rate and each question's fixed baseline. Each unit
  counts once: the storyline (followed from day to day) for a forecast on news alone, the measure for a forecast on a
  linked measure. Intervals resample decision events: measures that share a document, with the storylines they
  settle.
- **The rule, confirmed by the user on 2026-12-09, before the test was opened.** A question's model replaces its
  base rate when, on the test period's new units (at least 20), its Brier score is lower in 95% of the resamples and
  its log loss is not higher, and on all units its Brier score is not higher. Q2's model must also, on all units,
  have a Brier score not higher than trusting the official date (added by the user on 2026-12-09; it holds in all
  three views of the second validation: 0.090 against 0.104 in time, 0.099 against 0.117 rolling, 0.094 against
  0.144 held out). A question with fewer than 30 units, or fewer than 5 decision events of either outcome, gets no
  model. On the first validation view both Q1 and Q2 met it on 2026-12-03; on 2026-12-09 Q2 meets it and Q1 has no
  model there. The user also confirmed the test period's dates, those thresholds, each unit counting once, and the
  models (Q1's signals, not re-tuned; Q2 for antidumping and countervailing cases only; none for Q3).
- **Limits.**
  - Few independent decisions. Q1 has 706 storylines (726 on 2026-12-03), but every one that came true goes back to
    5 decisions, and one of them, a chain of five measures joined through two storylines, holds 44 of the 53. Q2 has
    79 measures in the news, from 43 decisions.
  - The signals and penalties were chosen on the same weeks the validation reads, so the validation flatters the
    models. Only the test period is an untouched check, and it can be used once.
  - The fitting weeks mix two layer-3 models (gemini-3.8-flash and gemini-3.7-flash); the test period is all 3.8.
  - A forecast issued before the cut settles up to 13 weeks later, so the fitting outcomes include events of the
    test period. That is the same for the model and the base rates, so their comparison is fair, but both know more
    than they would live. Q2's model is stricter: it uses only outcomes known before the cut.
  - The base rates' news replay uses the live feed's 7 days (it used every earlier day of a stretch, which does not
    scale to months): on step 3's own inputs Q1's 30-day count moves from 9 of 203 to 9 of 212, and Q2 and Q3 not at
    all. The served file is not rebuilt.
- **Since the test** (2026-12-09): `seed/news_model.json` is the tested fit, `seed/base_rates.json` is rebuilt on
  all 16 backfilled weeks, Q2 is priced from the base rates everywhere, and each forecast in the log says what priced
  it (PLAN_V2, step 7). The test period is used: a change to the signals, the model or the rule needs new weeks.

**What.** On the backfilled history, fit models for the three questions on news features, and compare them with the
baselines.

**Training.** A new `scripts/forecast_train.py`, following `odds_train.py`:

- one row per storyline per day;
- features: `odds.state()`'s report counts, growth, source counts and dates stated in reports, plus the official
  stage, the days to the scheduled start, and whether there is an in-transit clause;
- labels from step 3's settlement function;
- one logistic regression per question.

As built, Q2's model departs from this: it is fitted on the official record's history, one row per measure per week,
because the news covers too few measures (see the status above).

**Comparison.** On the later test period, Brier score and log loss against the baselines. One presidential decision
moves dozens of storylines at once, so results are grouped by decision event, not counted per storyline.

**Version V6.** Where a question's model beats the baseline, its probability replaces the base rate. Elsewhere the
base rate stays, and the track record says so.

## Step 7: clean-up

Status (2026-12-09): the first two items are done. `seed/odds.json`,
`scripts/odds_train.py` and the one-week model in `odds.py` are gone, and so is the `odds` field of `/v2/live`'s
storylines. What other modules read stays in `odds.py`: the stage ladder (`LADDER`), the stage two reports confirm
(`confirmed`), and the two time readers. `scripts/hist2024.sh` stays as the record of how the 2024 month was built.
Step 6's validation and fit give the same numbers before and after the clean-up. The third item waits for PR #24.

- Remove what is no longer used in `odds.py`, `seed/odds.json` and their tests.
- Update the product's description in `docs/matching/SPEC.md`, the READMEs and `CLAUDE.md`.
- Replace `storylines.py` with the event-clustering model of PR #24 when it is ready. Both produce the same output
  format, so linking and forecasting do not change.

## Alongside the code: user interviews

No survey has asked importers whether they want probabilities, or in what form. Find a dozen or so people (customs
brokers, small importers, compliance and procurement staff) and show them the same real measure in three forms: facts
only; a band with its numeric range and past counts; a percentage. Ask whether they would act on it, which field they
would act on, and how late each kind of decision can still be made. The answers settle the final form of step 3's
card.

## To decide first

1. **The official record must take documents from 2025 on.** `measure-registry`'s `quarantine.py` refuses any
   document from 2025 on, because 2025 is the side-line forecaster's sealed period. The new commands do not go through
   that check, and the forecaster's training and evaluation stay protected by it. Without this, the product cannot
   show the official status of any current measure.
2. **Which period to backfill.** Decided: a $280 budget, back from 2026-09-06 in whole weeks, all within 2026 (see
   "Backfill"), so 2025 is not involved for now. Using news from 2025 later is for the team to agree.
3. **Storylines about other countries.** This plan's default: shown as before, without forecasts.
4. **Windows.** Whether 30, 60 and 90 days for Q1, and 8 and 12 weeks for Q2, are right.

## Cost

- Official data: free; all public interfaces.
- Live path: unchanged, about $8–12 a day.
- Backfill: **capped at $280**, enforced by `layer3_guard`. For reference: everything unfiltered, with the quality
  profile at the online price, is about $8 a day; with the prefilter, a trial on 2026-09-21 gives about $2–2.5 a
  day, so $280 covers about 16 to 20 weeks. `--plan` gives the exact figure.
- Step 5's dev-week check: $4.01 (done).

## Known problems

- **Few cases.** Independent decision events number a few dozen a year. The track record will be thin in its first
  year and can only use coarse ranges, and the page says so.
- **Linking news to official documents is the most error-prone part.** Step 2's 100 hand-labelled pairs measure it.
- **Official records change afterwards.** CBP corrected its guidance retroactively at least six times in 2025–2026,
  hence the rule that a settled forecast is not reopened.

## Not in this plan

- Milestone 5's Kubernetes deployment.
- The disruption line: shown as before, not forecast.
- The side-line forecaster (the AD/CVD and Section 301 hazard models): unchanged.

## Basis

Desk research on 2026-12-01, in short:

- From final terms to taking effect is usually hours to a week: 6 of the 8 CSMS messages sampled went out 3–9 hours
  before the effective time. Ocean freight takes 2–6 weeks, so alerts that only confirm come too late to change an
  order.
- Public threats came 4 to 189 days before the signed document, and Section 122 and Section 338 had no official
  precursor at all. That is why Q1 can rest only on news.
- Of four tariffs announced on 2025-09-25 "from October 1", none started that day, and Fed staff estimate that the
  tariff increase actually applied fell 44% short of the announced one. That is where Q3 comes from.
- Among existing products, tools that know a user's goods stay silent until a measure is official; trackers that list
  threats and proposals do not know the user and give no likelihood; and none publishes the outcome of all its
  forecasts.

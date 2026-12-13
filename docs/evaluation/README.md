# Evaluation: what we can show, how each thing was checked, and what the checks found

Status: 2026-12-13. Every number here is on the official record built 2026-12-13 01:48 UTC (357 measures) unless
a row says otherwise. Each section ends with the command that reproduces it.

The product makes four kinds of claim. Each has its own check:

| Claim | Check | Result | Its weak point |
|---|---|---|---|
| **The official record is right** about what the US has done | 39 tariff actions listed by two public trackers we did not write, compared with the record ([section 2](#2-the-official-record-against-two-public-trackers)) | The record holds all 39. Start day agrees for 20 of 22, the rate for 22 of 23, 3 of 3 decisions, 11 of 11 investigations | 3 actions are wrong in the record, all for one cause: a later notice replaced the first start |
| **A rate on a measure means what it says** ("in force within 8 weeks") | Every Monday since January 2025 replayed, each rate counted only from what was known that day ([section 1](#1-the-rates-on-the-measures-page-replayed)) | 8,651 forecasts on 250 measures. Brier score 0.058 against 0.091 for one overall rate and 0.102 for "never"; lower in all 2,000 resamples | "Likely" came true 56% of the time, below its range. Only duty cases and Section 232 proposals get a rate |
| **The record gives notice** | Days from a measure's first official document to its start ([section 3](#3-how-much-notice-the-record-gives)) | Duty cases: median 326 days. Section 232: 209. Section 301: 212 | Presidential actions: median 20 days. Export controls: 2 |
| **News is filtered, read and linked with little loss** | Sealed test weeks and blind labels, measured as each step was built ([section 4](#4-each-step-of-the-pipeline)) | Filter recall 96% then 96%; reading precision and recall 88%; a report's link to its measure: precision 0.87 to 0.91 | Disruption news is read less well (recall 75%); all labels are a model's, not a person's |

What cannot be shown yet: the forecasts frozen when issued. The live system has issued 1,143 since 2026-12-02
and none is due before 2027-01-01 ([section 5](#5-the-live-forecasts)). The replay in section 1 is what stands in
for them until then, and it says so wherever it is shown.

## 1. The rates on the measures page, replayed

**What is tested.** The one probability the pages show: for a measure proposed or decided and not yet in force,
"in force within 8 weeks" (and within 12). The page says it as a count of past measures at the same legal step
(`forecast.q2`, priced from `seed/base_rates.json`), and gives no rate where fewer than 10 past measures stood at
that step.

**Method** (`src/api-service/scripts/backtest.py`). For each of the 92 Mondays from 2025-01-06 to 2026-10-05, and
each measure then proposed or decided:

1. The measure is read as the record showed it that Monday (`official.view`: only documents published by then).
2. The question is asked by the app's own code and priced by the app's own code, from counts made the way
   `scripts/base_rates.py` makes them, but **only of measure-weeks whose own answer was already known that
   Monday**. No forecast rests on anything later than its day; a test holds this (`tests/test_backtest.py`).
3. It is shown as the app shows it: with a rate only where at least 10 past measures stood at the step.
4. It is settled by the code the live path settles with (`settle.q2_outcome`): in force by the date, as the record
   stood a week later.

Beside the rates, three answers anyone could give without them: one rate for every measure (the share of all past
measure-weeks that came into force in time, counted the same walk-forward way), trusting the official date (yes
when a start date inside the window is on record), and never. Weekly forecasts of one measure overlap, so every
interval resamples whole measures (2,000 resamples), and each score is also given with each measure counting once.

### Result

| | 8 weeks | 12 weeks |
|---|---|---|
| Forecasts the record can settle | 10,713 on 297 measures | 10,225 on 284 |
| **Given a rate** | **8,651 on 250 measures; 881 came true** | **7,714 on 221; 1,240 came true** |
| Given no rate (too few past measures at the step) | 2,062 on 152 measures | 2,511 on 169 |

Of the forecasts given a rate, by what the page would have said:

| The page said | 8 weeks: forecasts | came true | 12 weeks: forecasts | came true |
|---|---|---|---|---|
| Very unlikely (under 10%) | 7,550 | 197 (3%) | 6,507 | 536 (8%) |
| Unlikely (10 to 33%) | none | | 252 | 15 (6%) |
| About even (33 to 66%) | 189 | 174 (92%) | none | |
| Likely (66 to 90%) | 912 | 510 (56%) | 730 | 566 (78%) |
| Very likely (90% or more) | none | | 225 | 123 (55%) |

Scores, forecasts given a rate (lower Brier and log loss are better; AUC 0.5 is no better than chance):

| | Brier, 8 weeks | Log loss | AUC | Brier, each measure once | Brier, 12 weeks | each measure once |
|---|---|---|---|---|---|---|
| **The replayed rates** | **0.058** | **0.210** | **0.85** | **0.050** | **0.094** | **0.138** |
| One rate for every measure | 0.091 | 0.323 | 0.50 | 0.090 | 0.135 | 0.181 |
| Trust the official date | 0.102 | 0.478 | 0.50 | 0.101 | 0.161 | 0.214 |
| Never | 0.102 | 0.478 | 0.50 | 0.101 | 0.161 | 0.214 |

- Against one rate for every measure the Brier score is lower by 0.033 at 8 weeks (90% interval 0.021 to 0.043)
  and by 0.041 at 12 weeks (0.028 to 0.052); against never, by 0.044 (0.032 to 0.056) and 0.067 (0.050 to 0.082).
  The replayed rates score lower in every one of the 2,000 resamples, over forecasts and with each measure once.
- "Trust the official date" equals "never" here: no forecast given a rate had a start date on record inside its
  window (those steps never reach 10 past measures, see "no rate" below).
- By half-year, 8 weeks, replayed rates against one rate: 0.011 / 0.038 (first half of 2025), 0.082 / 0.097,
  0.065 / 0.128, 0.055 / 0.075 (second half of 2026). Lower in each.
- By legal basis, 8 weeks: antidumping and countervailing cases 0.059 against 0.093 (8,320 forecasts, 240
  measures); Section 232 proposals 0.039 against 0.045 (331 forecasts, 10 measures).

### Where it is weak

1. **"Likely" is too high at 8 weeks: 56% came true, the range starts at 66%.** All 912 are duty cases after
   Commerce's final determination with no order yet. Of the 402 that did not come true:
   - 102 are three cases the record has wrong ([section 6](#6-what-the-checks-found-wrong)): one case the ITC
     ended that the record still shows as decided (60 forecasts), and two cases it shows as decided six months
     early (42). Without them the band is 510 of 810 (63%).
   - 191 of the other 300 are forecasts made in September to November 2025: 22 cases decided between mid-August
     and early October 2025 got their orders on 19 December 2025 or in late January 2026, 16 to 23 weeks after
     Commerce's final determination instead of the usual 7 to 8.
   A case in its first 8 weeks at this step came into force within 8 weeks about 70% of the time; the step-based
   rate does not know how long a case has stood there.
2. **"Very likely" at 12 weeks: 55% came true** (225 forecasts, August to November 2025): mostly the same delayed
   orders.
3. **"About even" at 8 weeks was too low: 92% came true** (189 forecasts, December 2025 to February 2026). The
   delayed cases had just pulled the step's count down when the next cases came through on time.
4. **The first Monday inside the window.** For the 184 measures that came into force, on the first Monday their
   start was within 8 weeks the page would have said likely for 57, about even for 16, very unlikely for 46, and
   given no rate for 65. The 46: a duty case is still "proposed" until Commerce's final determination is
   published, about 7 weeks before the order, and the rate changes only then.
5. **No rate for most measures that are not duty cases.** Of the 52 such measures in the replay, 10 (Section 232
   proposals) ever got a rate. Presidential actions, Section 301 and 201 measures and export-control rules never
   had 10 past measures at one step, so the page says so instead of giving a number.

### How early

- Of the 184 measures that came into force, the replay had called 98 "likely" before their start, a median of 51
  days ahead (middle half: 42 to 109 days). All 98 are duty cases.
- Of the 105 measures it ever called likely, 98 came into force (63 within 8 weeks of the first such Monday, 35
  later) and 7 had not by the record's date: the glass wine bottles case and the two mushroom cases above, and
  four cases the ITC ended after the forecast (active anode material and unwrought palladium, two each).

### A rate where the page gives none: measured, not adopted

Would a wider count serve where the measure's own step has too few past measures? Measured in the same replay
(`what_if_wider` in the file, not served): it adds 1,270 forecasts at 8 weeks with a Brier score of 0.19, worse
than giving none. One part of it is good and one is bad:

- A decided measure **with a start date set inside the window**: 59 of 59 came into force in time (the pooled
  rate said 99%).
- A decided measure **with no start date set**: the pooled rate said 64%, and 24 of 319 came true. The pool is
  mostly duty cases, and a decided Section 232 measure with no date is not one.

So the page is right to give no rate there. Showing the pooled rate only where an official start date is set is
a change we could propose; it is not made.

### What this is not

- Not a log of forecasts frozen when issued. It is the record as built today, read as of each past Monday by each
  document's publication time. Which documents make up one measure was decided with everything in hand.
- The steps, the shrinkage and the threshold of 10 measures were chosen in December 2026 by people who had seen
  this history. Only the counts are walk-forward.
- It is nearly all one kind of measure: 240 of the 250 measures given a rate are duty cases.
- A week's forecasts are not independent (one case, many Mondays; many cases, one delay), which is why intervals
  resample measures and the per-measure scores are given.

Reproduce (about 3 seconds, no model call):

```
cd src/api-service
uv run python scripts/backtest.py --record <repo>/data/official --out /tmp/backtest.json --rows /tmp/rows.jsonl
uv run pytest tests/test_backtest.py
```

Shown on the Track Record page ("How the rates on your measures turned out", above the duty cases of 2020 to
2024) from `GET /v2/track-record/backtest`, which serves the committed `seed/backtest.json`.

## 2. The official record against two public trackers

**Why.** The record is built by rules from primary sources, and every other check of it reads those same
documents. This one compares it with lists that people outside the project keep by hand.

**Method** (`src/measure-registry/scripts/outside_check.py`, key in `tests/eval/outside/`). Two pages, read on
2026-12-13:

- Reed Smith, "Trump 2.0 tariff tracker" (published 2026-11-03, modified 2026-11-10).
- Tax Foundation, "Trump Tariffs Tracker", Table 1 (2026-11-23).

The key has one row for each US action the pages list as in effect, decided or under investigation since January
2025: 39 rows, each with a short quote from the page. Threats with no official document, other countries'
countermeasures and country-specific rates inside an action are not rows. Each row was matched by hand to a
measure of the record; a wrong match would show as a disagreement. Days are compared in US Eastern time. The key
is fixed: a row changes only from the pages, never to fit a build.

**Result.**

| | Agree | Of |
|---|---|---|
| The record holds the action | 39 | 39 |
| Start day (actions in effect) | 20 | 22 |
| End day (where a tracker gives one) | 7 | 8 |
| The rate, as the rules read it | 22 | 23 |
| The rate, counting a model's reading shown beside the rules' | 23 | 23 |
| Suspended action shown as not in force | 0 | 1 |
| Decisions with no start yet: day and status | 3 | 3 |
| Investigations: first document on or before the tracker's day | 11 | 11 |

Two more rows are parts of something the record holds as one measure with one start (auto parts, 3 May 2025,
inside the automobiles measure; the country-specific reciprocal rates, 7 August 2025, inside the reciprocal
tariff). They count as held, never as a date that agrees.

**The three actions the record has wrong**, one cause: the effective time of a later notice that modifies, ends
or suspends an action became the action's start.

| Action | Trackers | Record |
|---|---|---|
| IEEPA duties on Brazil (40%) | from 2025-08-06 | from 2025-11-13, the day of a later order that changed the list of goods |
| IEEPA secondary tariff on India | 2025-08-27 to 2026-02-07 | starts 2026-02-07 (the day it was ended), ends 2026-02-20 |
| Section 301, China maritime and cargo handling equipment | suspended since 2025-11-10 | in force since 2025-11-10 |

For Brazil and India the first order states its start relative to its own date ("7 days after the date of this
order", "21 days after"), which the rules do not read.

**Limits.** The trackers cover tariff actions by proclamation, executive order and USTR; they do not list
antidumping and countervailing cases (274 of the record's 357 measures) or export-control rules, so those are not
checked here. The key was compiled and matched in one pass and has not been checked by a second reader; the quotes
are there so that anyone can. The full tables are printed by the command below.

```
cd src/measure-registry
uv run python scripts/outside_check.py --record <repo>/data/official --markdown
uv run pytest tests/test_outside_check.py
```

## 3. How much notice the record gives

Days from a measure's first official document in the record to the start of its duties or rule, for every measure
that started since 2025-01-06 (in the backtest file, `notice`):

| Legal basis | Started | No notice (first document on or after the start) | Median days | Middle half | 30 days or more |
|---|---|---|---|---|---|
| Antidumping or countervailing case | 164 | 2 | 326 | 256 to 405 | 154 |
| Section 232 measure | 10 | 0 | 209 | 29 to 430 | 7 |
| Section 301 measure | 4 | 0 | 212 | 87 to 351 | 4 |
| Section 201 safeguard | 1 | 0 | 271 | | 1 |
| Other presidential action (IEEPA, Section 338, Section 122) | 18 | 0 | 20 | 3 to 32 | 8 |
| Export-control rule | 29 | 13 | 2 | 1 to 18 | 3 |

A case opened before 2025 is counted from its first document of 2025, so its real notice was longer. The table
says where a tracker of official documents can warn early (investigations with a legal calendar) and where it
cannot (actions signed and effective within days).

## 4. Each step of the pipeline

Measured when each step was built, each on data the step was not tuned on. The accounts are in the files named.

| Step | What was measured | Result | Where |
|---|---|---|---|
| Layer 1, the rule filter on GDELT | Recall of relevant articles on a sealed test week (blind labels) | 96.0% (93.3 to 98.0), keeping 14.7% of the week's articles | `src/data-processor/experiments/layer1/FINAL.md` |
| Layer 2, the typed-probability model | Recall of the relevant articles layer 1 passes, three labelled weeks | 96.2% (policy 98.0%, disruption 93.5%), keeping 12% | `experiments/layer2/QUESTION_SETS.md` |
| Layer 3, Gemini on the full text | Relevant or not, sealed test week, against Opus reference labels | Precision 88.4%, recall 88.4%; policy recall 85.7%, disruption recall 75.0% | `experiments/layer3/PROMPTS.md` |
| The record's duty rates (rules) | Every rate shown for a measure, by hand verdict | Wrong values 98 of 161 before the fix of 2026-12-12, 3 of 61 after | `docs/official-verification/KNOWN_ISSUES.md` |
| A model's reading of official documents | 80 test documents, labelled twice | Rates: precision 1.00, recall 0.97. Countries: 0.96 / 1.00. Dates missed their bar (0.897 against 0.90) | `src/measure-registry/README.md` |
| Report to measure links, rules | Two test sets of 60 storylines, blind labels | Precision 0.67 to 0.71, recall 0.69 to 0.77 | `src/api-service/tests/eval/links/README.md` |
| Report to measure links, stored from the model linker | The same sets, the built job replayed | Precision 0.87 to 0.91, recall 0.79 to 0.83 | the same file |
| Check a report | The measures it names, two test sets | Precision 0.96 and 0.92, recall 0.78 and 0.74 | `src/api-service/tests/eval/verify/README.md` |
| The news model for "will this report get an official document" | Sealed test period, opened once | Orders the list better than the base rate (Brier 0.025 against 0.029). The model for Q2 failed its test, so every probability served is a count of past measures | `docs/official-verification/PLAN.md`, step 6 |

All of these labels were made by a model reading blind, under a written guideline, not by a person. Every test
set named here has been read once and is used up: a change to any step needs new labelled data.

## 5. The live forecasts

`forecast-live` has frozen every forecast once a UTC day since 2026-12-02 (`<data>/forecasts/issued/`,
append-only) and settles them against the record. On 2026-12-13: 1,143 issued (900 on unconfirmed news, 158 on
measures, 85 on whether a measure lands as announced), none settled, the first due on 2027-01-01. The API serves
them at `GET /v2/track-record/news`; the page will show them as they settle. Until then the replay of section 1
is the only evidence on the rates, and it is a weaker kind (see "What this is not").

## 6. What the checks found wrong

In the record (rules of `src/measure-registry`), found by sections 1 and 2:

1. **A later notice replaces a measure's start** (Brazil and India under IEEPA; the suspended Section 301 action
   on Chinese maritime equipment). Section 2.
2. **A duty case the ITC ended is still shown as decided**: glass wine bottles from China (`adcvd-a-570-162`).
   The ITC's record of the final phase is complete with negative determinations but carries no vote date, and
   the rule needs one. Of its 92 weekly forecasts in the replay, 71 had a rate: likely in 60, about even in 11.
3. **Two duty cases shown as decided six months early**: fresh mushrooms from Canada (`adcvd-a-122-873`,
   `adcvd-c-122-874`), decided on 2026-12-07 and shown as decided since 2026-05-18. The rule dates the step by
   the day the ITC's record was first seen, not by the step's own date.
4. **Two measures that are not trade measures** are in the record under IEEPA (a cybersecurity order and the end
   of the Syria sanctions).

In the rates (section 1): the step-based rate ignores how long a case has stood at its step and when its next
legal date falls; the dates are in the record.

## 7. Not evaluated

- Whether a measure is matched to the right users (a user's goods and lanes against a measure's goods).
- The alerts raised from the record, and the order of the "Unconfirmed news" list on today's news.
- The grouping of reports into storylines.
- The disruption line.
- Settlement against Global Trade Alert: its labels are not collected; settlement is against the official record.
- Antidumping and countervailing cases against an outside list (section 2's trackers do not carry them).

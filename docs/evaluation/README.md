# Evaluation: what we can show, how each thing was checked, and what the checks found

Status: 2026-12-13. Sections 1 to 6 are on the official record as it was served that morning, built 2026-12-13
01:48 UTC (357 measures). The record errors they found were then fixed in the registry's rules, and
[section 7](#7-the-rules-fixed-after-the-checks-and-the-same-checks-again) repeats the checks on the same documents
built again with the fixed rules (356 measures). Each section ends with the command that reproduces it.

**What is served.** `seed/base_rates.json` and `seed/backtest.json` in this repository are counted on the record
with the fixed rules (`20261213-232fd837`, `20261213-3bd5ac5b`), so once this branch is merged the rates on the
measures page and the replay on the Track Record page are section 7's, not section 1's. The record itself is
built every hour on the pipeline VM. Since 2026-12-13 16:44 UTC it is built there with the fixed rules (the
registry image of commit `9875c48`), and the forecast job there prices with the new rates since 16:59 UTC. So
until the merge, the pages show the fixed record beside rates counted before the fixes. `data/official` on the
development machine holds the fixed build of 01:48 UTC since the same day.

The product makes four kinds of claim. Each has its own check:

| Claim | Check | Result | Its weak point |
|---|---|---|---|
| **The official record is right** about what the US has done | 39 tariff actions listed by two public trackers we did not write, compared with the record ([section 2](#2-the-official-record-against-two-public-trackers)) | The record holds all 39. Start day agrees for 20 of 22, the rate for 22 of 23, 3 of 3 decisions, 11 of 11 investigations | 3 actions are wrong in the record, all for one cause: a later notice replaced the first start |
| **A rate on a measure means what it says** ("in force within 8 weeks") | Every Monday since January 2025 replayed, each rate counted only from what was known that day ([section 1](#1-the-rates-on-the-measures-page-replayed)) | 8,651 forecasts on 250 measures. Brier score 0.058 against 0.091 for one overall rate and 0.102 for "never"; lower in all 2,000 resamples | "Likely" came true 56% of the time, below its range. Only duty cases and Section 232 proposals get a rate |
| **The record gives notice** | Days from a measure's first official document to its start ([section 3](#3-how-much-notice-the-record-gives)) | Duty cases: median 326 days. Section 232: 209. Section 301: 212 | Presidential actions: median 20 days. Export controls: 2 |
| **News is filtered, read and linked with little loss** | Sealed test weeks and blind labels, measured as each step was built ([section 4](#4-each-step-of-the-pipeline)) | Filter recall 96% then 96%; reading precision and recall 88%; a report's link to its measure: precision 0.87 to 0.91 | Disruption news is read less well (recall 75%); all labels are a model's, not a person's |

With the fixed rules (section 7): the start day agrees for 22 of 22, the suspended action is no longer shown in
force, the replay's Brier score at 8 weeks is 0.039 against 0.091, and "Likely" came true 66% of the time. Measures
that no user could be shown, because they named no country, go from 33 to 14.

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
| The stored links on the live feed, on the job's first day | What the job answered on 2026-12-13, read again blind: 40 of its links, 40 reports it linked to nothing, 20 it was never asked about | 37 of 40 links right (the plan's bar is 8 in 10); right to link nothing in 37 of 40 and 20 of 20 | the same file, "The stored links on the live feed" |
| The news listed under a measure | Every report the measures page lists under a measure on 2026-12-13's feed, read blind (266 reports): by storyline as the event grouping gave it, and by event with only the reports that link | 48 of 272 listed reports are about the measure by storyline, 86 of 177 by event; a storyline's other reports almost never are (8 of 333). The rest of the error is the rule linker's: 53 of 56 right where the stored link answers, 33 of 121 where the rules still do. Once the linking job had answered every report that evening (counted again on the same labels, after the score): 98 listed, all on stored answers, 80 of the 85 a labeller read right; 11 of the 86 right ones are no longer listed | the same file, "The news under a measure, by event" |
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

In the record as it was served when the checks ran (rules of `src/measure-registry`), found by sections 1 and 2.
All four are fixed in the rules since 2026-12-13
([section 7](#7-the-rules-fixed-after-the-checks-and-the-same-checks-again)), and the record served is built with
those rules since 16:44 UTC that day.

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

Looking into 2 and 3 showed a larger error of the same family, which neither check had named: **a duty case read
the ITC's record of its whole investigation as its own**. One record covers every country's case, so a case took
the first order issued on any country and the outcome of all of them together (section 7, fix 1).

In the rates (section 1): the step-based rate ignores how long a case has stood at its step and when its next
legal date falls; the dates are in the record.

## 7. The rules fixed after the checks, and the same checks again

**What was done.** Eight rule changes in `src/measure-registry` (2026-12-13), each for a reading error that a
document shows, each with a test that fails on the old rule. No pricing code, no linker code and no threshold
changed. The record was then built again from the same raw files as of the same time
(`data/official_staging/record-fixes/`), and every check of sections 1 and 2 was run on it. What of it is
served is in the status at the top of this document.

| | The error | The rule now | In the record |
|---|---|---|---|
| 1 | A duty case took the first order of its investigation, whichever country it was for, and the outcome of all countries together | A case reads only its own order and its own outcome from the ITC's record | 27 cases get their own start day (hexamine from Germany: 2026-01-07, not 2025-09-11); 9 cases shown in force that never got an order are ended |
| 2 | A step of the ITC's record was dated by the day the record was first seen | Each step counts from its own date | The two mushroom cases are decided from 2026-12-07 |
| 3 | A finished ITC record with no vote date ended nothing | A finished record ends its cases on the determination's date | Glass wine bottles from China ends on 2025-02-18 |
| 4 | Most ITC determination notices were read as procedural: the text has no line breaks, and two printed headers differ | The determination is found by its opening words; both headers and "Closure of Investigation" are read | 35 notices now count as determinations; two cases the record lacked are in it (glass wine bottles from Chile and, countervailing, from China) |
| 5 | Commerce's "Final Affirmative Determination ... and Final Negative Determination of Critical Circumstances" was read as a negative final | The finding on critical circumstances is set aside before the determination is read | 11 affirmative finals count as decisions, not as endings |
| 6 | "7 days after the date of this order" was not read as a start | A start counted from the signing day is read | Brazil starts 2025-08-06, India 2025-08-27 |
| 7 | The day a suspension begins was read as the measure's start | A start stated for a suspension is not the measure's | The Section 301 action on Chinese maritime equipment is decided with no start, not in force |
| 8 | An order under IEEPA that is not about imports came in on the word "duties" ("separation of duties") | "Duties" counts only in a customs phrase | The cybersecurity order and the end of the Syria sanctions are out |

With fix 1 a case also ends at its first ending that no decision follows (Commerce's negative final, not the
ITC's notice two weeks later). The registry README has each rule in full.

**The record before and after** (same documents, same time): 357 measures in both. Two are new and two are gone
(fixes 4 and 8); 153 differ, of which 39 in their start, 20 in their end, 16 in the day they were decided and 11
in their stage. Every changed measure was read against its documents before anything was measured on the build.

Two checks inside the record, on duty cases, which the outside trackers do not cover
(`src/measure-registry/scripts/orders_check.py`):

| | Served | Fixed rules |
|---|---|---|
| Duty cases shown in force | 173 | 164 |
| Of those that hold their own order notice from the Federal Register: start on the day it was published | 135 of 162 | 162 of 162 |
| Start is a date a model read as effective in one of the case's documents | 135 of 173 | 162 of 164 |

The two that remain are the ferrosilicon cases on Russia, whose orders of November 2024 are before the record's
first document. The model's readings are the check here and never an input: no rule reads one.

**The record against the two trackers** (section 2's key, unchanged):

| | Served | Fixed rules |
|---|---|---|
| The record holds the action | 39 of 39 | 39 of 39 |
| Start day | 20 of 22 | 22 of 22 |
| End day | 7 of 8 | 7 of 8 |
| The rate, as the rules read it | 22 of 23 | 22 of 23 |
| Suspended action shown as not in force | 0 of 1 | 1 of 1 |
| Decisions with no start yet | 3 of 3 | 3 of 3 |
| Investigations opened | 11 of 11 | 11 of 11 |

**The replay** (section 1's method and code, unchanged; the rates are counted from the fixed record):

| | Served, 8 weeks | Fixed rules, 8 weeks | Served, 12 weeks | Fixed rules, 12 weeks |
|---|---|---|---|---|
| Forecasts given a rate | 8,651 on 250 measures | 8,960 on 258 | 7,714 on 221 | 8,010 on 220 |
| **Brier score** | 0.058 | **0.039** | 0.094 | **0.067** |
| One rate for every measure | 0.091 | 0.091 | 0.135 | 0.130 |
| Never | 0.102 | 0.101 | 0.161 | 0.153 |
| Log loss | 0.210 | 0.133 | 0.337 | 0.258 |
| AUC | 0.85 | 0.94 | 0.71 | 0.80 |
| Brier, each measure once | 0.050 | 0.035 | 0.138 | 0.096 |
| Very unlikely came true | 197 of 7,550 (3%) | 56 of 7,752 (1%) | 536 of 6,507 (8%) | 358 of 6,701 (5%) |
| Unlikely | none | none | 15 of 252 (6%) | 15 of 252 (6%) |
| About even | 174 of 189 (92%) | 142 of 145 (98%) | none | none |
| **Likely (66 to 90%)** | 510 of 912 (56%) | **703 of 1,060 (66%)** | 566 of 730 (78%) | 751 of 953 (79%) |
| **Very likely (90% or more)** | none | 3 of 3 | 123 of 225 (55%) | **100 of 104 (96%)** |

- Against one rate for every measure the Brier score is lower by 0.051 at 8 weeks (90% interval 0.044 to 0.059)
  and by 0.063 at 12 weeks (0.055 to 0.070), in every one of the 2,000 resamples.
- By half-year, 8 weeks, replayed rates against one rate: 0.009 / 0.058, 0.064 / 0.089, 0.028 / 0.103,
  0.047 / 0.110. Lower in each.
- How early: of the 183 measures that came into force, the replay had called 144 "likely" before their start (98
  of 184 on the record of section 1), a median of 49 days ahead (middle half 23 to 69). Of the 150 it ever called
  likely, 144 came into force and 6 were ended by the ITC after Commerce's affirmative final.

**What is still weak in the replay.** "Likely" at 8 weeks is at the bottom of its range (66%; the rates said
76% on average), and "about even" came true 98% of the time. The 357 "likely" forecasts that did not come true:

- 225 on 26 cases with a Commerce final between mid-August and early October 2025: their orders came on
  2025-12-19 or in January 2026, 15 to 23 weeks later instead of the usual 8;
- 54 on the six hardwood plywood cases (final 2026-07-20, orders 2026-11-17);
- 18 on two sol gel alumina cases (final 2025-05-29, orders 2025-09-29);
- 31 on two countervailing cases whose ITC determination came months after Commerce's final (silicon metal from
  Thailand, which the ITC then found negligible; rebar from Algeria);
- 21 on five cases the ITC ended after Commerce's affirmative final;
- 8 on orders that came 9 to 11 weeks after the final.

None of these is a record error we know of. The step-based rate still does not know how long a case has stood
at its step.

**Base rates** (`scripts/base_rates.py` on the fixed record, not adopted): 28 of the 75 cells move. 22 are Q2
cells. A duty case after Commerce's final with no order yet: in force within 8 weeks in 1,067 of 1,474
measure-weeks (162 measures), against 921 of 1,376 (140) on the record of section 1. A duty case still proposed: 48 of
8,131, against 189 of 7,929. The other 6 are Q1 cells that count one more storyline with the same number that
got a document (57 of 1,040 within 90 days, 57 of 1,039 before): the storyline had been linked to the Syria
order. No Q3 cell moves.

**Report links** (`scripts/links_diff.py`, the rule linker untouched, 30,700 backfilled reports): 7,111 links
before, 7,107 after; 5 go and 1 comes. None is labelled; by their titles:

- 3 go with the two orders that are no longer measures (fix 8).
- 2 go from the Section 338 duties on Canadian alcoholic beverages, and look right. They rested on "Canada" and
  the word "alcohol" alone, at 4.52 against a threshold of 4.5. The record now holds two more glass wine bottle
  cases whose goods say "alcohol", so the word is less rare and the reports score 4.40.
- 1 comes and looks wrong: a report on a possible ban of Chinese AI models, to the Section 301 action on China's
  technology transfer, on "China" and the word "innovation", which is rarer now that the cybersecurity order is
  out.

The linker also sees three duty cases it could not see before, because their only document was the ITC's
record.

**How to read the gain.**

- Each fix corrects a reading that a document contradicts, and none was chosen by its score. But fixes 2 and 3
  were found through the replay's own misses, and looking into them led to fix 1, so the replay is not a blind
  test of the fixes. The checks that are independent of it are the two trackers (their key was fixed before)
  and the cases' own order notices.
- The replay scores rates that are counted from the same record they are settled on. A cleaner record moves
  both.
- The two trackers do not list duty cases, where most of the changes are. The check on those is inside the
  record: a case's start against its own order notice.

**Still wrong or open after the fixes.**

- The IEEPA duty on India ends on 2026-02-20 in the record and on 2026-02-07 in the trackers: the order that
  ended it is titled "Modifying Duties ...", and the record ends the measure only with "Ending Certain Tariff
  Actions" two weeks later.
- The record has no "suspended" status. The Section 301 action on Chinese maritime equipment now reads "decided,
  no start date", which is not in force but does not say suspended.
- The safeguard on quartz surface products has no rate by the rules (a model's reading shows it).
- Two report links that look right are lost and one that looks wrong is gained (above).

Reproduce (about 3 minutes, no model call, nothing served is touched):

```
cd src/measure-registry
uv run pytest
mkdir -p <staging> && ln -s <repo>/data/official/raw <staging>/raw && ln -s <repo>/data/official/readings <staging>/readings
uv run registry official-build --out <staging> --as-of 2026-12-13T01:48:35+00:00    # writes <staging>/as-of-20261213T0148/
uv run python scripts/outside_check.py --record <staging>/as-of-20261213T0148 --markdown
cd ../api-service
uv run python scripts/backtest.py --record <staging>/as-of-20261213T0148 --out /tmp/backtest.json --rows /tmp/rows.jsonl
uv run python scripts/base_rates.py --record <staging>/as-of-20261213T0148 --stories <stories.jsonl> --out /tmp/base_rates.json
uv run python scripts/links_diff.py --before <repo>/data/official --after <staging>/as-of-20261213T0148 --stories <stories.jsonl> --out /tmp/links
```

### The countries a measure names (found the same day)

A blind reading of the stored links (section 4, `src/api-service/tests/eval/links/README.md`) found a report the
linker could not have linked: the record did not name the countries of the investigation it was about. A count
then showed how far that goes (`src/measure-registry/scripts/countries_check.py`): a measure meets a user's lane
only if it names the lane's country or applies to every partner, and 33 measures did neither, 29 of them in force.
Among them the Section 301 forced-labor action, 10% and 12.5% on all products of 60 economies since 2026-07-24.
Four more rules (`docs/official-verification/KNOWN_ISSUES.md`, issue 3; the registry README has each):

| | Served | Section 7's eight rules | With the country rules |
|---|---|---|---|
| Measures | 357 | 357 | 356 (14 determinations join their investigation) |
| Measures no lane can meet | 33 | 32 | **14** |
| Countries the rules and a model's reading both give | 28 | 28 | **143** |
| ... only the model gives | 172 | 172 | 56 |
| The rules' subject countries on 120 labelled documents, recall | 0.28 | 0.28 | 0.35 (precision 0.97 to 0.98) |
| Each duty case against its own order | 135 of 162 | 162 of 162 | 162 of 162 |
| The two trackers, start day | 20 of 22 | 22 of 22 | 22 of 22 |
| The replay, Brier at 8 weeks | 0.058 | 0.039 | 0.039 |

Example users, record only: laptops from Japan, Korea and Taiwan are shown 3 measures instead of 1; garments from
Bangladesh, Vietnam and India 3 instead of 1; chips sold to China and the UAE 15 instead of 4; melamine from Qatar
and Trinidad and Tobago 5 instead of 1.

**Its cost: the rule linker reads the same countries.** Over the 16 backfilled weeks 304 report links go and 1,064
come. A stratified sample of 158 of the 1,134 reports was labelled blind and scored once by a rule written
before: weighted, 747 changes are for the better and 625 for the worse; on those reports precision goes from 0.15
to 0.33 and recall from 0.19 to 0.72. The rule holds, narrowly. About half of the new links are wrong (a report
on any ban on Chinese goods links to the forced-labor action on "China" plus the words of its title), and a
report on the forced-labor duties as a whole, naming no country, no longer links (17 of 20 drawn). On the live
feed the stored links of the model linker come first; these rule links are what the backfilled weeks and a report
waiting for its answer rest on.

**Base rates on the final record** (`seed/base_rates.json`, `20261213-232fd837`). No Q2 cell moves with the
country rules; against the seed before all the fixes 22 Q2 cells move, as above. Q1 and Q3 rest on rule links and
move with them: a report with no official document got one within 90 days in 63 of 961 storylines (57 of 1,040
before), since storylines the linker now ties to the forced-labor action are no longer "reported only"; an
announced rate was not imposed in 67 of 138 cases (93 of 145), since the action's decision of July is now found
for the storylines that announced it.

**Served or not.** Done: the two seeds in the repository are counted on the final record
(`data/official_staging/final/`, code `f165ae7`), and a test holds both to one record. Done the same day, on the
project owner's word: the registry image on the pipeline VM (it builds the record the site reads), the forecast
job's image there (the new seeds), and `data/official` on the development machine. Left: the merge into
`milestone5`, which gives the pages the new rates and the replay.

The VM's first build with the fixed rules was tried beside the running job before the switch, on the VM's own
documents of 16:38 UTC: 359 measures (360 before: the two non-trade IEEPA orders go, one Section 301 docket becomes
an alias, two ended glass-wine-bottle investigations come); each duty case against its own order notice 162 of
162; the two trackers' start days 22 of 22, end days 7 of 8, rates 22 of 23; 15 measures no lane can meet (11 in
force). The record's fields are the same, so the API in service reads it unchanged. One cost follows: the linking
job asks again every report whose shortlist gained a measure (473 on the first run after the switch, beside 371
new reports), inside its USD 3 a day; the cap was raised to USD 10 a day at 19:10 UTC so they are answered that
evening, not over two days. They were: 854 calls for USD 4.90 by 20:12 UTC, none failed, none waiting (USD 7.90
that day). What that did to the news under a measure is in section 4's row.

**One measure shown to users it does not concern** (`KNOWN_ISSUES.md`, issue 4; found on a preview of the pages
the same evening). The rule on Syria's export-control country group was marked as reaching every partner, because
it quotes the regulations' "for all countries except: Cuba, Iran, and North Korea", and so stood under "Your
measures" for every US exporter. One more rule (`documents.reach`): an export-control rule that names its
destination does not reach every partner. One document and one measure change; nothing dated before December 2026
does, so the links on the backfilled weeks, the base rates and the replay stand, and the three record checks are
unchanged. On a copy of the served record with that one mark off, a chips exporter to China and the UAE is shown
15 measures instead of 16 and one wrong report link goes. Served since 20:39 UTC the same day, after a dry run on
the VM's own documents showed that one change and no other; the site's public API then gave the chips exporter 15
measures without the rule and an exporter to Syria the rule. No check counts how many matches shown to users are
right (section 8), so this one was found by eye.

## 8. Not evaluated

- Whether a measure is matched to the right users (a user's goods and lanes against a measure's goods). Section 7 counts
  the measures no lane can meet; whether each match shown is right has no labels.
- The alerts raised from the record, and the order of the "Unconfirmed news" list on today's news.
- The grouping of reports into events and storylines, by us: it is the event pipeline's, with its own account
  (`src/event-clustering-model/experiments/ms5_production_validation/REPORT.md`). Section 4 measures only what it
  does to the news under a measure.
- The disruption line.
- Settlement against Global Trade Alert: its labels are not collected; settlement is against the official record.
- Antidumping and countervailing cases against an outside list (section 2's trackers do not carry them).

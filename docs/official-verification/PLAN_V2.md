# Verify and track: the plan after the news-forecast results

2026-12-03. Status: draft, not yet confirmed by the team. It follows [PLAN.md](PLAN.md), whose steps 1 to 5 are
built and whose step 6 was fitted and validated. It replaces PLAN.md's steps 6 and 7 and changes what the cards of
steps 3 and 4 show. PLAN.md stays as the record of what was built and why. Steps 1 to 6 are built on
`feat/official-verification` (2026-12-05), not deployed. Step 7 is under way (2026-12-09): the record is rebuilt,
step 6 is validated again, PLAN.md's step 7 is done, the user confirmed the rule, and the test was opened once:
Q1's model passed, Q2's failed. Step 7 is built (2026-12-09), not deployed.

The starting point is `ba5bc4b` on `feat/official-verification`. The VM runs `1f2b18d` since 2026-12-04 (PLAN.md's
steps 1 to 5, and step 6's code unserved); nothing of this plan is deployed.

**In one sentence.** The product stops presenting a probability for every piece of news. It tells the user what
official documents confirm, what is still only reported, and what the next official date is; it forecasts only where
a forecast has shown skill.

## Why the plan changes: what was measured

All on the backfill's fitting weeks, 2026-05-18 to 08-02, settled against the official record. The sealed test period
(forecasts issued 08-03 to 09-06) has not been opened.

| Finding | Numbers | Where |
|---|---|---|
| News-only storylines rarely become official | About 3% get a first official document within 90 days. Every case that came true goes back to 8 decisions | `forecast-history/step6/report.md` |
| The news model barely beats the base rate (Q1) | Brier score 0.027 against 0.030; always saying 3% would score 0.029 | same |
| The news does not lead the official record | 26 measures (11 decisions) got their first document in these weeks. Real news came before the document for 3 decisions, and all three were earlier official steps the record does not hold: two USTR announcements 3.5 and 4.5 days before the Federal Register notice, and a USTR safeguard hearing 47 days before the proclamation. For the rest, news followed the document by 30 minutes to a few days | `forecast-history/lead-time/` |
| Most storylines match no official measure | Of about 1,670 storylines about US measures, 81% are linked to no measure. The linked 19% hold half of all reports | step 6's replay cache |
| A case's legal steps do predict (Q2) | Antidumping and countervailing cases, in force within 8 / 12 weeks: under investigation 1% / 1%; preliminary determination 5% / 17%; Commerce's final determination 60% / 70%; with the ITC's final vote 83% / 98%. Brier score 0.073 against 0.077 for the base rate | `forecast-history/step6/report.md` |
| "Landing as announced" cannot be modelled yet (Q3) | 2 or 3 decisions went the other way. The count "79% of announced rates were decided lower" is not trusted: the linker tied stories about the USMCA review to the Section 338 duties on Canada by goods, country and a percentage alone | same; `forecast-history/lead-time/` |

The folders are under `$COLLECTOR_DATA_DIR`. The older bands ("next stage within 7 days") were no better: a rare
event, about 1% a week, and their record was news checked against news.

**How far this goes.** Eleven weeks, 11 decisions, and no new Section 232 or IEEPA measure among them. The finding is
"news did not lead in these weeks", not "news never leads". It is enough to stop promising early warning.

## The product after this plan

Official measures are the backbone. News hangs under the measure it is about. News that matches no measure goes to a
separate list.

| State of a measure | What the user sees | From |
|---|---|---|
| **In official process** (proposed or decided, not in force) | The step it has reached, its documents, the next official date, and for antidumping and countervailing cases how often cases at that step were in force within 8 and 12 weeks | the official record |
| **In force** | The HTS headings, the rate and the start, with the CBP message when there is one | the official record |
| **Reported only** (no official document) | What the reports claim, quoted as claims, under the label "No official document yet", and one sentence of history: how many such reports in a hundred got an official document within 90 days | the news |

What the news is for:

- **Verify.** The user has seen a headline; the product says whether anything official stands behind it.
- **Explain.** Official documents are hard to read, and reports follow them within hours. The reports linked to a
  measure sit beside its documents.
- **Reduce noise.** Most threats and statements lead to nothing official, and the product says so with a count.

What is no longer shown:

- A percentage for "an official document within 30, 60 or 90 days" (Q1). The news model is used only to order the
  reported-only list.
- "Later than announced" and "lower than announced" (Q3), and any "announced X, decided Y" line, until step 6 below.
- A track record. Dropped for now: see "Not in this plan".

## Steps at a glance

| Step | Version when done | Depends on | Effort (rough) |
|---|---|---|---|
| 1. Re-present what exists | V1: a card leads with its official status; only Q2 is a forecast | none | 1–2 days |
| 2. Measures first | V2: the first page lists the official measures on the user's goods, news under each; unconfirmed news in its own list | 1 | 3–4 days |
| 3. Next official date, and Q2 by step | V3: every measure in process shows its next date; Q2's model is served if it passes the test | none | 3–4 days |
| 4. Earlier official steps in the record | V4: the record starts a measure at its first official step, days to weeks earlier | none | 2–3 days |
| 5. Alerts from the record | V5: a new document on the user's goods raises an alert, with the reports that follow it | 2 | 2–3 days |
| 6. The linker's weak rule, then announced against decided | V6: "announced X, decided Y" on links that rest on strong evidence | none | 3–4 days |
| 7. Close the news-model line | the test opened once, the result written down, unused code removed | 3; on or after 2026-12-07 | 1–2 days |

Steps 1 and 2 are mostly in `src/frontend-app`; steps 3 and 4 are in `src/measure-registry` and `src/api-service`. So
two people or agents can work at once: one on 1 → 2 → 5, the other on 3, 4 and 6. None of the steps calls a model or
costs money.

New code comes with unit tests in its service's `tests/`, as before.

## Step 1: re-present what exists

**What.** The same data, shown by what it verifies. No new logic.

- **The card leads with its official status.** "Official: <step>" with the measure's documents, or "No official
  document yet". Both are on the card today (`stage_source`, the document list); they move to the top.
- **"What may happen next" keeps Q2 only.** Q1 and Q3 lines come off the card (`QuestionsBlock` in
  `components/News.tsx`).
- **A reported-only card gets one sentence of history** in their place: "k of n reports like this got an official
  document within 90 days", from the counts already in `seed/base_rates.json`.
- **`playbook.actions()`** reads Q2 and, failing that, Q1 to say how soon to act. It keeps Q2; without Q2 it gives
  the advice for a reported-only measure and no timing.
- **The news section comes off the Track Record page.** `v2/track.py` and `/v2/track-record/news` stay in the code,
  unused. The duty cases' backtest below it is not touched.

`forecast-live` keeps freezing and settling every question each day. It costs nothing, the log is append-only, and
it keeps Q2's record growing.

**Version V1.** Deploying needs the API container recreated with the forecasts mount (PLAN.md, step 4).

**Status: built 2026-12-05, not deployed.** The history sentence always uses the count over every kind of measure
("10 of 117"), and a start date still ahead reads "starts <date>", never "in force from <date>".

## Step 2: measures first

**What.** The first page starts from the official measures that concern the user's goods, not from storylines.

**Where.**

- API: match the official measures to a profile. A measure carries its HTS headings (`hs`, `ch99`, and the shared
  ones), its countries and `all_partners`; `v2/matching.py` already matches a profile's goods and origins against
  storylines. A new `POST /v2/official` (today's `GET` takes no profile) returns the user's measures in two groups,
  each measure with the storylines `official.link` ties to it and their latest reports:
  - in process, the nearest next date first;
  - in force, the most recently changed first.
- The same call returns the user's reported-only storylines, ordered by the news model's score
  (`v2/news_model.py`; the score is not shown). A report that states a rate or a formal proposal comes first.
- Frontend: the Brief page shows "Your measures" and, below it and collapsed by default, "Unconfirmed news".

**Notes.**

- A measure with no news is still listed. That is the point of the change: most official steps arrive without news
  before them.
- A measure whose goods cannot be read from its documents (`needs_review`, no `hs`) is matched on country and legal
  basis and says its goods are not stated.

**Version V2.**

**Status: built 2026-12-05, not deployed.** `v2/user_measures.py`, `POST /v2/official`, and the first page
(`components/Measures.tsx`, `NewsForYou`). The rules are in the API README ("Your measures"). Choices made while
building, to confirm:

- A measure meets a lane on the side of the border its legal basis works on (export controls: lanes out of the US;
  every other basis: lanes into the US), the country, and the goods: an HS heading on its own list or on a shared
  document's list. HS chapters are not used.
- Decided in review (2026-12-05): words are matched only against the product of a Section 232 action, a safeguard or
  an antidumping or countervailing case, never against a title. The Section 338 actions on Canadian motor vehicles had
  matched "auto parts" through their title, and their duty list has no heading of auto parts.
- Decided in review (2026-12-05): antidumping and countervailing cases on the same product are one row.
- "Goods not stated" (country and legal basis only) is for a measure the record reads no goods for at all. A measure
  that names goods, none of them the user's, is not listed; that includes a title ending "With Respect to Dairy".
- Resolved (2026-12-05, follow-up to the review of steps 3, 4 and 6): the registry reads the six Section 338 actions'
  goods.
  - **Duties.** Their annexes and CBP's lists give each duty the lines under its own chapter 99 heading, kept as a
    running list (additions, "Products No Longer Covered"). Just before CBP's message 70314289, the three lists equal
    CBP's consolidated list line for line (alcohol 101, dairy 52, motor vehicles 591).
  - **Bans.** Each ban has the headings of its own annex (dairy 0404, 1702, 1703, 2202; motor vehicles 8711; alcohol
    2203-2208).
  - **Matching.** A cheese importer from Canada gets the alcohol duty and the motor-vehicle duty, not the dairy duty.
    CBP's list puts 23 cheese lines under the alcohol duty's 9903.03.12 (added by the September modification) and
    0406.90.99 under 9903.03.14. The dairy duty's 52 lines include whey (0404) but no cheese. A shared document
    lends a measure only the codes that none of the other measures holding it already has (2026-12-05, after
    7ce5fff). Whey, whisky and motorcycles each matched all six measures through CBP's one message on the three
    bans. Now each matches only the measures whose own lists hold it: whisky the alcohol duty, the alcohol ban and
    the motor-vehicle duty.
  - **Cleanup.** The same reading drops exemption lists that had been read as goods: the Section 301 Brazil action
    (384 headings to 5) and the Brazil IEEPA duty (132 to none, that is all goods). It also drops "5 CFR 1320.13",
    which "Adjusting Imports of Automobiles" had as its only heading. That measure's list (Proclamation 10908,
    Annex I) is printed only in the Federal Register, as images, so it is still matched on country and legal basis.
- Ended measures are not listed.
- The page reads the record at the feed's newest report, as the cards do; when a live feed is behind the record, at
  the record's time.
- The news model's fitted file is copied to `seed/news_model.json`. Only Q1's weights are read, to order the
  reported-only list; the sealed test is not touched.
- On the page, a story card linked to one of the user's measures sits under that measure. A card linked to a measure
  that is not on the user's goods stays in "Other updates". "Unconfirmed news" holds the cards the relevance step
  kept, in the API's order.

## Step 3: the next official date, and Q2 by step

**What.** Every measure in process says what happens next and when; where the record's history supports it, how
likely the measure is to be in force by then.

**Today.** The record builds `next_date` for 27 of its 128 measures that are not in force: 25 ITC votes, one comment
deadline and one scheduled start.

**Where.** `official/measures.py` (`next_date`, `next_date_kind`), then the card and the measure's page.

- Antidumping and countervailing cases follow a calendar set by law. Take the dates of the next step from the notices
  themselves (Commerce's preliminary and final determinations, postponements) and from the schedule fields of the
  USITC investigations file.
- Comment deadlines and hearing dates: `comments_close_on` and the `dates` text of Federal Register notices, already
  pulled.
- Scheduled starts: already in `schedule`.
- A date that has passed with no document is shown as passed, not dropped.

**Q2.** Step 6 of PLAN.md fitted a model for antidumping and countervailing cases on the record's own history. It is
served only if it passes the sealed test (step 7 below); until then the base rates stay. Either way the card says it
as a fact about past cases: "Commerce's final determination is made: 70 of 100 such cases were in force within 12
weeks." Measures under other laws show their dates, and a base rate only where it rests on enough past cases.

**Status: the record side is built (2026-12-05), not deployed.** Rules, limits and results are in the registry's
README ([The next official date](../../src/measure-registry/README.md#the-next-official-date)). Q2's model and the
card are not part of it.

- Each measure lists every date its documents set (`dates`), with when it was known and what settled it. Of the 121
  measures not in force, 75 now have a `next_date` (27 of 128 before).
- Commerce's deadlines come from its own notices: stated days, or days counted from the initiation or the
  preliminary determination. Hearings and comment deadlines come from the DATES section of the notice's text; the
  conference, hearing, vote and determination days from USITC's file.
- A date whose day is over with no document since is `passed_date`, for a measure not yet in force. A
  determination's date first has a grace period, chosen from the record's own history (added 2026-12-06, after the
  review): 8 days for Commerce, 9 for the USITC. Commerce signs on the day and the Federal Register prints days
  later, so inside the grace the date is `due_date`, "no notice printed yet", not passed. Fresh Mushrooms (Commerce,
  due 30 November) and Railway Tank Cars (USITC, due 4 December) were shown as passed; they are due now. Every build
  writes the delays the grace is chosen from to its manifest (`print_delays`).
- The API passes it on: `next_date_label`, `passed_date`, `passed_date_kind`, `passed_date_label`, `due_date`,
  `due_date_kind`, `due_date_label`, `due_date_note`, `due_until` on every measure a card or `/v2/official` shows,
  right for the moment asked (`View.awaited`). Since 2026-12-09 also on each antidumping or countervailing row of
  `POST /v2/official` (`cases`); Check a report's measures carry them as well. The frontend shows `next_date`; it does
  not read the passed and due dates yet.
- Check: from March 2026 on, all 107 deadlines later closed by a determination were met within 12 days. Of the 157
  before, 62 came weeks late, 60 of them due between October 2025 and February 2026: Commerce tolled every deadline
  for the shutdown, without a notice per case.

**Version V3.**

## Step 4: earlier official steps in the record

**What.** The three cases where news came first were all official steps the record does not hold. Put them in.

**Where.** `src/measure-registry/src/trade_risk_registry/official/` (`sources.py`, `pull.py`, `classify.py`,
`measures.py`). Rules only, point in time, as in PLAN.md's step 1.

- **USTR announcements.** USTR announced two Section 301 investigations 3.5 and 4.5 days before their Federal
  Register notices. Add USTR's press releases as a source and tie a release to the notice that follows it.
- **Safeguard cases (Section 201).** The news covered a USTR hearing 47 days before the proclamation, and the
  record's measure starts at the proclamation. Find why the USITC investigation and the hearing notice are not on its
  timeline, and put the earlier steps there.
- Look for the same gap under the other laws: a measure whose first document is a decision, when the law requires an
  investigation before it.

**Check.** The three measures of the lead-time analysis now start at the earlier step. Run the analysis again
(`forecast-history/lead-time/lead.py`) and report how many measures the news still precedes.

**Status: built 2026-12-05, not deployed.** Rules and results are in the registry's README
([Earlier steps](../../src/measure-registry/README.md#earlier-steps-run-on-2026-12-05)).

- USTR's press releases are a seventh source (`ustr_press`). A release is tied to the notice that follows it and
  sits on that notice's measure; the announcement of a new investigation starts the measure until the notice is out.
- The safeguard case was missing its earlier steps for three reasons: the ITC's notices are titled by the product
  alone and were out of scope, USTR's hearing notice was read as "not Section 301", and the USITC record's votes
  were not kept. A safeguard is now one measure from the ITC's institution on.
- Same gap elsewhere: one Section 232 proclamation (trucks) stood apart from its investigation, because it names its
  goods in other words. The other measures that start at a decision rest on investigations from before 2025, where
  the record begins (steel, aluminum and automobiles under Section 232, the semiconductor Section 301 case, AD/CVD
  cases opened in 2024).
- The three measures: quartz now starts 2025-11-17 (was 2026-07-31), Vietnam 2026-05-29 (was 06-02), Germany
  2026-06-18 (was 06-23). Measures that had an id keep it as an id or an alias.
- The analysis again: of 27 measures first documented in the fitting weeks, no report leads any by a real margin.
  The linker still puts reports before 6: Vietnam and Germany by under 4 hours (the news of the release itself; a
  release's hour is not known, so it counts from the end of its day), and four on links that name neither the
  measure nor its legal basis (step 6).
- Left open: the determinations of 2026-12-03 in the structural-excess-capacity investigations form their own
  measure, apart from the investigation. Step 7 must clear the replay cache of PLAN.md's step 6: the record's
  history has changed.

**Version V4.**

## Step 5: alerts from the record

**What.** An alert is raised by the official record, not by a storyline changing state: most measures have no
storyline before their first document.

**Where.** `/v2/live` batches already list what the record gained (`official`). The Alerts page serves the
2018–2024 duty cases today.

- An alert when the record gains, for a measure on the user's goods: a first document, a new step, a start date set
  or changed, or CBP's message that duties are collected.
- Each alert links the document. Reports linked to the measure after it are added as they arrive, as the
  explanation.
- The Alerts page shows these first; the duty cases' alerts stay below or behind a link.

**Version V5.**

**Status: built 2026-12-05, not deployed.** `v2/record_alerts.py`, `POST /v2/official/alerts`, and the Alerts page
(`components/RecordAlerts.tsx`; the duty cases' alerts are at `/alerts?list=duty`). The rules are in the API README
("Alerts from the record"). Choices made while building, to confirm:

- An alert is raised for a measure that met the user's lanes at that moment, read from the documents public then.
  It is not re-read with later documents, so a measure whose later documents name other goods keeps the alerts it
  raised and leaves the first page.
- "A new step" is decided, in force, ended, and for an antidumping or countervailing case Commerce's preliminary
  determination and the ITC's final vote. An end is not in the list above; it is included because the measure
  leaves the first page with it. The ITC's preliminary vote and Commerce's initiation are not steps here.
- A start or an end reached on its date is an alert with no document of its own; it links the document that states
  the date.
- A start date raises an alert only while it is still ahead of the document. A start the record corrects afterwards
  raises none.
- Two additions to the list above. A document that first puts the user's goods on a measure raises an alert
  (`goods`): without it the measure would appear on the first page with no alert. A CBP message that names only
  other countries raises none: the record attaches a quota bulletin for the United Kingdom to the whole steel,
  aluminum and automobile actions.
- Measures that share a document at the same moment are one alert, as cases on one product are.
- A postponement (the next official date moved) raises no alert. It is counted with the other quiet documents.

Open:

- Nothing is sent and nothing is stored. The page computes the list from the record; the instant alerts of the
  product description (email or push) are not built.
- The CBP feed holds 100 messages, so the record's CBP messages start on 2026-09-21. Earlier ones raised no alert
  here.
- On the example trade (auto parts from Mexico and Canada, motor oil from Saudi Arabia; the saved news of 26 and 27
  September 2026): 2 alerts in 12 weeks, 8 in 52. None of its measures has a linked report, so "News since" is
  empty there; a meat importer's alerts show it.

## Step 6: the linker's weak rule, then announced against decided

**What.** Fix the one rule known to link wrongly, then show how a measure landed against what was announced.

- **The rule.** A link that rests only on goods, a country and a percentage tied USMCA-review stories to the
  Section 338 duties on Canada. Require more for such a link, or drop it. The decision of 2026-12-02 stands: a link
  rests on evidence in the report itself.
- **New labels first.** Both labelled sets (`tests/eval/links/`) have been read, so the change needs new labelled
  storylines, made the same way (blind subagent labels), about 60.
- **Hand check.** Read 20 cases where the decided rate is lower than the announced one. If most are real, the count
  can be shown; if not, find what else is wrong before going on.
- **Then the line on the card**, for a measure that is decided or in force: "Announced 50% from 1 August; decided
  25% from 15 August." Only on links that name the measure or its legal basis.

**Status: built 2026-12-05, not deployed; the page does not show the line yet.** Sets, labels, every form tried and
the results are in [tests/eval/links/README.md](../../src/api-service/tests/eval/links/README.md).

- **The rule.** A report that layer 3 reads as about a trade agreement (its talks, its review, a deal) and that names
  no law and no legal basis links to a measure on countries only by an HS heading, the day of one of its steps or a
  duty rate no other measure sets. Of the 17 reports written before the Section 338 duties that linked to them, 12
  are such reports and no longer link. The other 5 remain: four reports on the 25% car tariffs already in force,
  which are tied to the Section 338 duties on cars by Canada, autos and 25%, and one that states the rate and the
  day.
- **Why not more.** A stricter form (asked of every report that names no law and no legal basis) left 3 of the 17,
  and also dropped 120 right links in the two weeks after the duties were signed: "Trump imposes 50% tariffs on
  Canadian dairy" states the country, the goods and the rate and nothing else. Only the time tells such a report
  from an early one, and a link may not rest on timing.
- **Labels.** 80 new storylines from the fitting weeks, blind subagent labels (about 760,000 tokens): 20 to choose the
  rule (`dev2`) and 60 as the test (`test2`), drawn by what the linker did with them before the change, because a
  random 60 would have held about one storyline the rule could touch.
- **Result.** On the development sets the rule drops 5 report links, 4 of them wrong. On `test2` it changes nothing:
  storyline pairs precision 0.67, recall 0.77 (weighted to all storylines 0.60 and 0.69), report links 0.82 and 0.76.
  The test confirms the rule does no harm and cannot confirm that it helps: the links it drops are 17 of the 1,233
  in the storylines the sets were drawn from.
- **The weaker links are the named ones.** On `test2`, where every link of a storyline names a law or a legal basis,
  46% of the linked measures are right; where a link rests on a country, goods and a rate, 83%. A report on
  Nvidia's sales rules is tied to eight Entity List rules, CBP evasion findings to AD/CVD cases on the same goods.
  That is the next rule to fix, and it needs new labels again.
- **Hand check: failed, so no count is shown.** Of 120 report links where the decided rate was below the announced
  one, 23 were read and at most two are real. Most set the last step of a schedule (200% on generic drugs from 2029)
  against a later document, or were reports on another measure. Two causes in the linker were fixed (goods a report
  lists as left out; "various" and "propose").
- **The line.** `official.landings` writes it for a measure's first decision only, from reports tied to that measure
  alone by its name, its law or its legal basis and seen before the decision; the announced rate and day are what
  most of them state, the decided ones what every decision document agrees on. Of the 11 measures decided in the
  fitting weeks two get a line, both right against the documents: "Announced 25%; decided 25%." (Brazil, Section
  301) and "Announced 12.5% from 24 July 2026; decided 10% and 12.5% from 24 July 2026." (forced labour).
- **In the API.** `landed` on every measure of `POST /v2/official` and on each of a card's `official.links`; since
  2026-12-09 also on `GET /v2/official` (the list and one measure), on each row of `POST /v2/official`'s `cases`, and
  on Check a report's measures (named and looked at). A line counts from when it was written (`computed_at`), so a
  measure seen as of an earlier time has none. The feed forgets a report after a week, so `forecast-live` now keeps
  the announcing reports each day and writes a measure's line three days after its decision: a measure decided
  before that is deployed has no line.
- **For step 7.** The linker changed, so the replay's cached days and the base rates are to be rebuilt before the
  news model is fitted again and its test opened. Done for the fitting weeks on 2026-12-09 (the replay and the
  validation on the rebuilt record); `seed/base_rates.json` is rebuilt once the test is decided.
- **An LLM linker, tried once (2026-12-05), not served.** Rules shortlist candidates, and one Gemini call per report
  decides under the labellers' guideline. Scored once on `test` and `test2`: storyline pairs precision 0.91 and
  0.87, recall 0.86 and 0.80, against the rules' 0.71 / 0.69 and 0.67 / 0.77; about $0.006 a report. Using it means
  storing links once in the pipeline; what that takes, and the numbers, are in the same README. The work on the
  linker stops here; whether to build that step is open.

**Version V6.**

## Step 7: close the news-model line

**Status (2026-12-09): built, not deployed; the test is opened and used.** The record was rebuilt on 2026-12-09
(5,591 documents, 357 measures) and step 6 validated again on it, inside the fitting weeks ([PLAN.md](PLAN.md), step
6, "Validated again"). Q1 is weaker: the storylines that came true go back to 5 decisions, not 8, mostly because the
record now starts measures at their first official step, and the view in time fits no model. No result was
reversed. PLAN.md's step 7 is done. The user confirmed the rule and the design on 2026-12-09, and added one condition:
Q2's model must also, on all units, score no worse than trusting the official date. It went into git (`41c7859`)
before the test was run.

- **The test, opened once on 2026-12-09** (forecasts issued 3 August to 6 September; PLAN.md's step 6 has the table):
  - **Q1 passes.** Its model's Brier score is 0.025 against the base rate's 0.029 on the 337 new units, better in
    all of the resamples, and its log loss lower (0.104 against 0.137). It stays an order of the reported-only list,
    never a percentage.
  - **Q2 fails.** Only 14 new units (the rule needs 20), and on every condition against the base rate too: 0.135
    against the base rate's 0.127 on all 54 units, better in 41% of the resamples. It does beat trusting the
    official date (0.144). Most of the loss is one decision, the plywood orders, which took effect 17 weeks after
    Commerce's final determination. Q2 keeps its base rates.
  - **Q3** has no model; its base rates stay.
- **Served since** (built 2026-12-09, not deployed):
  - `seed/news_model.json` is the fit the test scored (`20260802-5c511f29`); only Q1's weights are read, to order the
    reported-only list.
  - `seed/base_rates.json` is rebuilt on all 16 backfilled weeks and the rebuilt record (`20261209-c622ba56`).
  - Q2 is priced from the base rates everywhere. Every measure in process of `POST /v2/official`, and every case of
    a row, carries it (`questions`, in the cards' shape): 8 and 12 weeks, the step in words (`step`: "Commerce's
    final determination is made, no start set"), the counts and a sentence about past measures (`said`: "131
    measures have stood at this step since 2025; in 999 of their 1,298 weeks there, the measure was in force within
    12 weeks."). Where fewer than 10 past measures stood at the step, no rate is shown (`enough` false; the user
    confirmed the threshold 2026-12-09, and that `said` counts measures and their weeks, never "cases").
  - A card shows its Q2 the same way, with no rate on too few past measures (the user's call, 2026-12-09). Display
    only: forecast-live issues, freezes and settles every Q2 priced as before.
  - Each forecast says what priced it (`priced_by`, in the cards and in the forecast log; today always
    `base_rate`).
  - The web app does not read these fields yet.

- Confirm the rule by which a model replaces a base rate (`scripts/forecast_train.py`'s docstring).
- Rebuild the official record on or after 2026-12-07, when the test period's last forecast has come due, and open the
  test once (`--open-test`). Write the result into PLAN.md's step 6 and here.
- Q1's model is never a percentage on a card, whatever the test says; it orders the reported-only list. Q2's model is
  served if it passes.
- No more news is backfilled for forecasting.
- Then PLAN.md's step 7: remove what is no longer used of `odds.py`, `seed/odds.json` and their tests, and bring
  `docs/matching/SPEC.md`, the READMEs and `CLAUDE.md` up to date with this plan.

## Not in this plan

- **A track record.** Dropped for now. The news forecasts shown so far start coming due in January 2027, and Q1 and
  Q3 are no longer shown. The forecast log goes on (step 1), so a record of Q2 can be published later.
- **Lead time as a promise or a score.** The measurement does not support it.
- **More backfill**, a change to the storyline grouping (`storylines.py`), other countries' measures, and the
  disruption line.

## After this plan: three lines that can run side by side

Written on 2026-12-06, after the LLM linker experiment of step 6 (`src/api-service/tests/eval/links/README.md`). Each
has its own plan and changes none of the steps above.

| Plan | What | Where it works | Status |
|---|---|---|---|
| [PLAN_VERIFY.md](PLAN_VERIFY.md) | "Check a report": a small agent takes any report (a link or its text), finds the official measure it is about and sets the report's rate, date and stage beside the record's | API and web app | built, see its last section |
| [PLAN_READING.md](PLAN_READING.md) | An experiment: a model reads each official document for the fields the rules miss (goods in annexes, exemptions, dates), checked against the document's own text | the measure registry | not started |
| [PLAN_LINKS.md](PLAN_LINKS.md) | Links between reports and measures made once by the LLM linker and stored, instead of by rules at each request | the processor and the API | recommended, waits for a decision |

They share one resource, the Vertex AI quota of the project.

## Alongside the code: user interviews

Still open from PLAN.md, and it matters more now: show a dozen importers, brokers and compliance staff the same real
measure as "official status and next date" and as "a percentage", and ask which they would act on.

## To decide

1. **The rule for step 7**, before the test is opened. Decided 2026-12-09: as written in `forecast_train.py`'s
   docstring, with Q2's model also held to the official date on all units.
2. **Unconfirmed news**: collapsed by default (this plan), or shown in full below the measures.
3. **The news track record**: off the page and kept in the code (this plan), or removed from the code as well.
4. **Where the VM deploys from.** The live deployment is in one teammate's home folder, and `vm.sh` deploys into the
   home folder of whoever runs it. A shared folder (`/opt/trade-risk`) would let anyone deploy.
5. **The duty rates the rules read** ([KNOWN_ISSUES.md](KNOWN_ISSUES.md), issue 1, found 2026-12-10). In the AD/CVD
   cases nearly all of these rates are wrong, and 12 of 31 other measures show a wrong one. They add wrong links
   between reports and measures, and they hold back rates a model read. The choice is between tightening the rule and
   keeping only the rates a model also reads. Either one changes the linker, which is stopped, and needs new labels.

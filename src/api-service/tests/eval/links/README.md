# Storyline linker: evaluation set

The frozen set `scripts/links_eval.py` scores the linker (`trade_risk_api.v2.official.link`) on. The first round is
step 2 of `docs/official-verification/PLAN.md`; the second (2026-12-05) is step 6 of `PLAN_V2.md`, for the rule on
links that name no law and no legal basis; the third (2026-12-12) measures a change of the record the linker reads
(the duty rates its rules read, `docs/official-verification/KNOWN_ISSUES.md`), with the linker itself untouched.

| File | What |
|---|---|
| `storylines.jsonl` | 227 storylines, each with every report in it (layer 3's fields, no full text): 147 of the first round, 80 of the second. Then the third round's 25 rows: parts of weekly storylines, 267 reports |
| `measures.json.gz` | the official record the first round's labellers saw: `registry official-build` as of 2026-12-02 02:49 UTC, 359 measures |
| `measures_20261205.json.gz` | the record the second round's labellers saw: the build of 2026-12-05 22:33 UTC, 357 measures (a measure now starts at its first official step, so ids differ from the first build's) |
| `measures_20261210_rates.json.gz` | the record the third round's labellers saw: the build as of 2026-12-10 19:58 UTC with the rate rule of 2026-12-12, 357 measures |
| `measures_20261210.json.gz` | the same build with the rate rule before it (`data/official` as it stood): the "before" of the third round (`BEFORE` in the script) |
| `GUIDELINE.md` | the labelling guideline, version 2 |
| `labels.jsonl` | per storyline, per report, the measure ids it is about (blind Claude Code subagents), under version 2 |
| `labels_v1.jsonl` | the first 87 storylines' labels under version 1 of the guideline, kept for the record |
| `live/20261213/` | the blind reading of the stored links on the live feed (its own section below): what the labellers saw (`guideline.md`, `instructions.md`, `measures.txt`, `in/`), their answers (`out/`), the scorer's `key.json` and `score.json`, and the sheet `links sample` drew (`sample.tsv`) |
| `change/20261213-countries/` | the blind reading of the rule links that the countries the registry reads move (its own section below): the labellers' package, their answers (`out/`), the scorer's `key.json` and `score.json`, and the diff's counts (`diff_summary.json`) |
| `events/20261213/` | the blind reading of the news under a measure once the event pipeline's grouping was served (last section): `draw/` (60 slots a way on the rule links, 146 reports) and `census/` (every slot with the stored links, 120 more reports), each with the labellers' package, their answers (`out/`), `key.json` and `score.json` |

Each set is scored against the record its labellers saw (`RECORDS` in the script).

## The storylines

Storylines holding at least one policy report with the US among its implementers, whatever the linker says about
them. They are grouped by `storylines.build` over each stretch on its own; the grouping is taken as given.

| Stretch | Source | Storylines | Set |
|---|---|---|---|
| 2026-09-26 and 27 | `seed/stories.jsonl.gz` | 30 (all) | tune |
| 2026-09-21 | the processor's layer 3 run of that day (prompt v1) | 47 (all) | dev |
| 2026-09-01 00:00-01:45 | `tests/eval/storylines/stories_20260901_0000_0145.jsonl` | 10 (all) | dev |
| 2026-09-02 to 06 | the backfill's layer 3 runs (prompt v5, US-policy prefilter), built as one stretch | 60, drawn at random from the 95 of at most 100 reports (seed 20261202) | test |

Tune and dev are for developing the linker. Dev was the first round's test set: it was scored once on 2026-12-02
and its errors were read, so it is development data since. Test was labelled after that and scored once, with the
linker fixed. It is read now too, so all three are development data.

### The second round: dev2 and test2

`scripts/links_eval.py sample STORIES RECORD` drew them on 2026-12-05 (seed 20261205).

- **The pool.** The backfill's eleven fitting weeks, 2026-05-18 to 08-02. Stories after 08-02 are dropped on read:
  the news model's sealed test period starts there. Each week's stories are grouped as the product groups its feed
  at the end of that Sunday (`replay.feed` over 7 days, then `storylines.build`). Kept: the storylines of at most 100
  reports that hold a report about a US measure, 1,070 of 1,097.
- **Strata.** A random 60 of the pool would hold about one storyline the rule could change, so the pool was split by
  what the linker did with each storyline before the change, as of its last report plus 90 days:

| Stratum | What the linker did | In the pool | test2 | dev2 |
|---|---|---|---|---|
| unlinked | no link | 782 | 15 | |
| named | every link names a law or a legal basis | 148 | 15 | |
| supported | a link names neither, and shares an HS heading or a word of the measure's documents beyond the goods | 73 | 10 | |
| weak | a link names neither and rests on a country, goods' words, a rate or a date | 67 | 20 | 20 |

- **dev2** (20 storylines, 123 reports) was read to choose the rule. **test2** (60 storylines, 228 reports) was
  scored once, with the rule in its first form, and its errors were read after that (the form changed later, on
  other evidence, and no link of test2 depends on it: see the results). A test2 storyline carries the weight of its
  stratum (how many of the pool it stands for); the weighted figures estimate the whole pool.

Both are read now: the next change to the rules needs new storylines again.

### The third round: test3

It measures one change: the official record built with the rate rule of 2026-12-12 instead of the one before it
(`KNOWN_ISSUES.md`, issue 1). The linker's code is the same on both sides.

- **The diff.** `scripts/links_diff.py` linked each of the 30,700 backfilled reports (2026-05-18 to 09-06) against
  both records, as of the end of its own day: 227 links go and 44 come, on 268 reports. 212 of the 227 fall in
  2026-08-03 to 09-06. Those weeks were the news model's sealed test period, opened on 2026-12-09, so they are drawn
  from here (`UNTIL3`); the earlier rounds stop at 08-02.
- **The set is a census, not a draw.** `scripts/links_eval.py sample3` took every report with a changed link that no
  earlier set holds: 267 (one is in an earlier set and left out). No seed, no weights.
- **The unit is the report.** The plan asked for whole storylines of at most 100 reports. That would have covered
  about 12 of the 271 changed links: 259 sit in weekly storylines of 192 to 2,320 reports, most of them the Canada
  trade-war storyline of late August. A labeller therefore reads a weekly storyline's changed reports only, in time
  order, in parts of at most 30 (`<storyline id>~<k>`; `of` and `of_reports` name the whole). 25 parts of 19 weekly
  storylines.
- **What that costs.** The set says nothing about the reports whose links did not change, so its precision and
  recall are not the linker's: they are the linker's on the reports the change touches.

Read now, like the others.

## The labels

`scripts/links_eval.py prepare WORKDIR` writes what a labeller sees: the labellers' part of `GUIDELINE.md`, the
instructions, the record as text (`measures.txt`) and the storylines not yet labelled, in batches of about 90
reports. Each batch is labelled by one Claude Code subagent (Opus 5.5) in a clean context that sees only those files:
no linker output, no code. `scripts/links_eval.py ingest WORKDIR` checks every answer (each report listed, each
measure id in the record, a reason when a storyline is about none) and writes `labels.jsonl`.

Two rounds, both on 2026-12-02:

1. **Version 1 of the guideline**, 87 storylines (a pilot batch first, whose four judgment calls were written into
   the guideline before the other six batches). About 970,000 subagent tokens.
2. **Version 2**, after the team's decision that a link rests only on evidence in the report itself, never on timing
   or context, and that a bill links to the action carrying it out only by a shared name. `prepare --revise` gave the
   50 storylines whose label could change (a link, an unsure mark, or "no specific measure") back to labellers with
   their previous labels shown; the 60 test storylines were labelled fresh. One reading differed between batches
   (does "the Russia sanctions bill", without "Graham", name the law?); it was settled in the guideline (it does,
   beside a word for a bill or a law) and each labeller re-checked the reports it touches. About 810,000 tokens.
   Under version 2 the first 87 storylines hold 111 report links, against 191 under version 1.

3. **The second round** (2026-12-05), 80 storylines in six batches, under version 2 as it stands; only its sentence
   on what the record holds changed (USTR's announcements are in it now). All 80 answers passed the checks at the
   first try. About 760,000 subagent tokens. dev2 holds 60 report links (18 of 20 storylines have a measure), test2
   157 (39 of 60). What the labellers found hard, in their own reports: whether a measure named as the reason for
   the report's main story is its subject or its background (an expiring surcharge beside its replacement, a plant
   closure blamed on tariffs); whether a country that only the model's reading names adds that country's own IEEPA
   measure; and a threatened change to a measure already in force (the generic-drug tariffs) with no document for
   that step within 90 days. They listed such measures and marked them unsure (41 of the 80 storylines carry an
   unsure mark).

4. **The third round** (2026-12-12), 267 reports in four batches, under version 2 as it stands. The labellers saw
   the record with the new rates and nothing of what the linker did under either record. All 25 answers passed the
   checks at the first try. About 580,000 subagent tokens. The labels hold 363 report links; 11 reports have none;
   21 of the 25 parts carry an unsure mark. What the labellers found hard, in their own reports:
   - **The threat of 2026-08-24** (50% on Canadian cars, trucks, parts and steel from 2027-01-01, no legal basis
     named) is most of the set. All four linked it to the Section 338 duties on Canadian motor vehicles, by country,
     goods and rate, and left the Section 232 measures on vehicles and steel out, each marking that call unsure.
   - **Totals of several measures**: Brazil's "combined 37.5%" (two batches linked both Section 301 actions, one
     linked neither).
   - **Reports where the tariffs are background**: retaliation, market round-ups, opinion pieces.

The labels are one annotator's reading, not human-verified. The user waived the hand check of 20 labels on
2026-12-02 (`scripts/links_eval.py check` still writes the sheet for one).

## Results of the first round (2026-12-02, guideline version 2)

`official.link` with its defaults, over (storyline, measure) pairs. "Later": as of the storyline's last report plus
90 days, capped at the record's build. "Then": as of its last report. "Verdict right": the storyline is correctly
news-only or correctly linked.

| Set | Reading | Labelled pairs | Linked pairs | Precision | Recall | F1 | Verdict right |
|---|---|---|---|---|---|---|---|
| tune + dev (87) | later | 49 | 40 | 0.88 | 0.71 | 0.79 | 93% |
| tune + dev (87) | then | 39 | 30 | 0.83 | 0.64 | 0.73 | 93% |
| **test (60)** | **later** | 35 | 35 | **0.69** | **0.69** | 0.69 | 83% |
| **test (60)** | **then** | 32 | 33 | **0.70** | **0.72** | 0.71 | 85% |

Over (report, measure) links on the test set: precision 0.82, recall 0.73. The linker as it was before this round
(threshold and timing evidence as first tuned) gets, on the same test set and labels: storyline pairs precision
0.22, recall 0.57; report links 0.27 and 0.49.

## Results (2026-12-05, after step 6 of PLAN_V2.md)

The rule: a report that layer 3 reads as about a trade agreement (its talks, its review, a deal) and that names no
law and no legal basis links to a measure on countries (anything but Section 232, Section 201 and AD/CVD, which are
about named goods by their nature) only when something in it singles the measure out: an HS heading, the day of one
of its steps, or a duty rate no other measure sets. A country and goods in common are not enough: the reports on the
USMCA review named Canada, dairy and autos, and so do the Section 338 duties. Two smaller fixes came from the hand
check below: goods a report lists as left out ("many imports excluding beef, coffee and aircraft") are not read as
the measure's goods, and "various" and "propose" single out nothing.

Storyline pairs, "later" reading; before and after on the same storylines and labels:

| Set | Labelled pairs | Before: P / R / verdict right | After: P / R / verdict right | Report links changed |
|---|---|---|---|---|
| tune + dev (87) | 49 | 0.88 / 0.71 / 93% | 0.90 / 0.71 / 94% | 1 dropped, wrong |
| test, first round (60) | 35 | 0.69 / 0.69 / 83% | 0.71 / 0.69 / 85% | 1 dropped, wrong |
| dev2 (20, all weak) | 35 | 0.88 / 0.86 / 90% | 0.94 / 0.83 / 95% | 3 dropped: 2 wrong, 1 right |
| **test2 (60), scored once** | 66 | 0.67 / 0.77 / 87% | **0.67 / 0.77 / 87%** | **none** |

On test2, weighted to the pool: precision 0.60, recall 0.69, verdict right 90%; "then" reading 0.65 / 0.71 (weighted
0.61 / 0.74). Over report links: precision 0.82, recall 0.76 (119 right, 27 wrong, 38 missed).

**What test2 says.** It confirms the rule does no harm and cannot confirm that it helps: none of its 146 report
links is of the kind the rule drops. test2 was scored once, with the rule's first form (below); the form changed
after that, on the two checks below and not on test2's errors, and no link of test2 changes under the final form
either. Those links are rare and sit on one group of measures. In the whole pool the rule drops 17 of 1,233 report
links, in 9 storylines: 16 to the Section 338 measures on Canada (11 to the duties, 5 to the import bans) and one to
the Section 301 investigation of Brazil; it adds none. On the labelled development sets it drops 5: 4 wrong, 1 right
(a report on tariff talks with Brazil that names ethanol).

test2 by stratum (plain counts, "later"):

| Stratum | Storylines | Labelled pairs | Linked pairs | Precision | Recall |
|---|---|---|---|---|---|
| weak | 20 | 32 | 30 | 0.83 | 0.78 |
| supported | 10 | 10 | 11 | 0.91 | 1.00 |
| named | 15 | 23 | 35 | 0.46 | 0.70 |
| unlinked | 15 | 1 | 0 | - | 0.00 |

**The weaker links are the named ones, not the unnamed.** Most links that rest on a country, goods and a rate were
right: on dev2 they are reports on the forced-labour Section 301 tariffs (12.5% from 24 July, a rate and a day no
other measure has) and on the Section 232 metals. The wrong pairs of test2 are mostly reports that name a legal
basis shared by many measures: one storyline on Nvidia's sales rules is tied to eight Entity List rules by "list"
and "entity" (9 of the 19 wrong pairs of the named stratum), CBP evasion findings to AD/CVD cases on the same goods,
a Section 232 steel report to the aluminum measure. That is the next rule to look at, with new labels.

### How the rule got its form

The first form asked the same of every report that names no law and no legal basis, not only of reports on an
agreement, and also let a word of the measure's documents or a goods' word no other measure has single it out. Two
checks on the backfill's fitting weeks (2026-05-18 to 08-02), outside the labelled sets, changed it:

- **Before the document.** As of the day the three Section 338 duties on Canada were signed (2026-07-20), 17 reports
  written before that day linked to them: the links the plan names. The first form left 7 ("dairy" was a word no
  other measure had until the bans on Canadian goods came).
- **On the report's own day**, which is what the page shows that day. The fitting weeks hold 4,035 report links read
  that way. Asked of every report, the rule dropped 129 of them (61 with the goods' word let through), 120 (59) to
  the Section 338 duties in the two weeks after they were signed. Those are right links: "Trump imposes 50% tariffs
  on Canadian dairy" states the country, the goods and the rate and nothing else, and on that day the record holds
  only the proclamation. The "later" reading does not show it, because the measure's later documents add words, and
  the pool leaves out storylines of more than 100 reports.

What tells the two kinds apart is in the report itself: layer 3 reads 12 of the 17 early reports as about a trade
agreement ("USMCA review", "CUSMA renegotiation") and 117 of the 120 as an import barrier. With the rule asked only
of reports on an agreement, 5 of the 4,035 links are dropped (3 to the Section 338 duties) and 5 of the 17 early
links remain: four reports on the 25% car tariffs already in force (Section 232, which the linker ties to the
Section 338 duties on cars by Canada, autos and 25%) and one that states the rate and the day.

On the first round's three sets and dev2 together (167 storylines), each form on its own; the last two columns are
the two checks:

| Form | Report links P / R / F1 | Storyline pairs P / R / F1 | Verdict right | Lost on the report's day (of 4,035) | Early Section 338 links (17) |
|---|---|---|---|---|---|
| the linker as the first round left it | 0.86 / 0.75 / 0.80 | 0.82 / 0.75 / 0.78 | 89% | | 17 |
| every such report needs a heading or another word (`strict`) | 0.89 / 0.70 / 0.79 | 0.84 / 0.66 / 0.74 | 86% | 323 | 2 |
| ... or the day of a step, or a rate no other measure sets (`any`) | 0.89 / 0.75 / 0.81 | 0.85 / 0.74 / 0.79 | 91% | 129 | 3 |
| ... or a goods' word no other measure has (`word`) | 0.88 / 0.75 / 0.81 | 0.84 / 0.75 / 0.79 | 91% | 61 | 7 |
| **only a report on an agreement; a heading, the day or such a rate (kept)** | 0.87 / 0.75 / 0.80 | 0.85 / 0.74 / 0.79 | 91% | 5 | 5 |

`any` has four wrong report links fewer on the labelled sets (26 against 30) and was not kept for the 120 right ones
it loses on the days they matter. `strict` lost 13 right report links for 10 wrong ones: on dev2 its recall fell
from 0.63 to 0.45 and the verdict from 90% to 55%. The two word fixes change no labelled link; they are kept for the
nine reports of the hand check.

### Hand check of "decided lower than announced"

PLAN_V2.md step 6; fitting weeks, every report that states a rate: 120 report links had a decided rate below the
announced one. 23 were read; at most two are real. The rest:

- 98 unnamed and 4 named links to the Section 232 pharmaceuticals measure: Trump's generic-drug schedule (0% for two
  years, then 100%, then 200% from 2029) against a CBP message of September on the measure already in force. One
  announced figure, the last step of a schedule, was set against every rate of a later document.
- 9 of the 14 named links to the forced-labour investigation were reports on the Brazil tariff of 25%, which was
  decided at 25%. They shared "exclude" (from "excluding beef, coffee"), "various" and "propose" with the
  investigation's title, and the sibling rule then kept the wrong Section 301 measure. Fixed above.
- A cap from a trade deal, a digest and a rate of another measure read as this measure's announced rate.

So the count "x% of announced rates were decided lower" is not shown, and the card's line (`official.landings`) is
built to avoid each cause: only a measure's first decision, only reports tied to that measure alone by name or legal
basis and reporting something still ahead, the rate most of them state, and the rates every decision document
agrees on (the Brazil notice also carries a commenter's 37.5%). Of the 11 measures decided in the fitting weeks, two
get a line, and both are right against the documents: "Announced 25%; decided 25%." (Brazil, 40 reports) and
"Announced 12.5% from 24 July 2026; decided 10% and 12.5% from 24 July 2026." (forced labour, 342 reports).

## Results of the third round (2026-12-12): the duty rates the rules read

`scripts/links_eval.py change [--errors]`: each of the 267 reports linked under the record before the change and
after it, as of the end of the report's own day, against its label. Over (report, measure) links.

**The rule**, fixed before the labels were read: the new rates are served if (1) right links added plus wrong links
removed exceed right links removed plus wrong links added, and (2) precision does not fall. Scored once.

| | Links | Right | Wrong | Missed | Precision | Recall |
|---|---|---|---|---|---|---|
| Before (the rates as they were) | 470 | 238 | 232 | 125 | 0.51 | 0.66 |
| After (the new rate rule) | 288 | 261 | 27 | 102 | 0.91 | 0.72 |

| Links that changed | Right by the label | Wrong by the label |
|---|---|---|
| 226 gone | 14 | 212 |
| 44 come | 37 | 7 |

Better 249, worse 21: **both parts of the rule are met.** 94% of the links that go were wrong.

- **One measure carries most of it.** 197 of the links that go tied reports of the 50% threat to the Section 232
  measure on medium- and heavy-duty vehicles, through "50 percent import penetration" in its proclamation. 196 are
  wrong by the label. Without that measure the count is 53 better (37 right added, 16 wrong removed) against 20
  worse (13 right removed, 7 wrong added), so the rule is met without it too.
- **Right links lost (14).** Each rested on a rate the record no longer shows:
  - four on copper's 30%, the Secretary's recommended rate for refined copper, which is what those reports were
    about: here a value the audit read as not set did useful work;
  - three on the 37.5% a commenter gave in the Brazil Section 301 notice, three on Canada's own 25% in the Section
    338 duties, one on the vehicles measure's 50%;
  - three on values from documents shared with other measures, which the audit did not read by hand (10% for
    copper twice, 25% for the fentanyl duties on China).
- **Wrong links added (7).** Four tie Canada commentary to the Section 338 duties and two tie reports on Canada to
  steel, by 50%, which fits fewer measures now (`OPT["unique"]`). One ties an auto-parts report to the vehicles
  measure by 25%.
- **The labellers' doubt.** 186 of the 270 changed links carry an unsure mark, 135 of them the vehicles links. On
  the links marked sure: 80 better, 4 worse. Were every unsure link read against the change, it would be 80 better,
  190 worse. So the result rests on one reading, which all four labellers made on their own: a threat of 50% on
  Canadian vehicles is not about a Section 232 measure that sets 10% and 25%.
- **Not independent of the change.** The labellers saw the new record, where the vehicles measure shows 10% and
  25%. Shown the old one (10%, 25%, 50%) they might have linked the threat to it. The audit of 2026-12-10 read that
  50% in the proclamation's own words (import penetration), so the new record is the true one; the caveat stands
  all the same.
- **Guard.** The earlier sets, scored against their own frozen records, give the numbers above unchanged, as they
  must: the linker's code did not move.

## What was tried (`scripts/links_explore.py`)

Each change on top of the one before, on tune + dev, as of 90 days after the last report:

| Change | Report links P / R / F1 | Storyline pairs P / R / F1 |
|---|---|---|
| the linker as first tuned | 0.51 / 0.50 / 0.50 | 0.55 / 0.67 / 0.61 |
| no timing evidence (a document near the report no longer counts) | 0.51 / 0.41 / 0.46 | 0.54 / 0.51 / 0.53 |
| a report on dumping links the AD case only, on subsidies the CVD case | 0.54 / 0.41 / 0.47 | 0.61 / 0.51 / 0.56 |
| of one legal basis, only the measures whose own name the report uses best | 0.70 / 0.39 / 0.50 | 0.74 / 0.47 / 0.58 |
| naming the law a measure carries out links it ("the Russia sanctions bill") | 0.81 / 0.71 / 0.76 | 0.78 / 0.59 / 0.67 |
| a report on a bill or a law links to nothing else | 0.82 / 0.71 / 0.76 | 0.81 / 0.59 / 0.68 |
| a duty rate the report states and the measure's documents set | 0.81 / 0.77 / 0.79 | 0.81 / 0.61 / 0.70 |
| more for a report naming no country and a measure on every partner | 0.82 / 0.80 / 0.81 | 0.82 / 0.67 / 0.74 |
| a rate or a date alone links only when it singles out one measure | 0.86 / 0.80 / 0.83 | 0.82 / 0.63 / 0.71 |
| a rate counts by how few measures set it | 0.87 / 0.81 / 0.84 | 0.82 / 0.65 / 0.73 |
| an HS heading counts by how few headings the measure lists | 0.89 / 0.80 / 0.84 | 0.89 / 0.63 / 0.74 |
| an export-control rule or an AD/CVD case needs more than basis and country | 0.90 / 0.80 / 0.85 | 0.91 / 0.63 / 0.75 |
| a word only one measure uses counts in full | 0.89 / 0.84 / 0.86 | 0.83 / 0.71 / 0.77 |
| words only another document of the timeline uses count half; rate weight 2 | 0.90 / 0.84 / 0.87 | 0.88 / 0.71 / 0.79 |

Also tried, and not kept:

- **Timing as supporting evidence** (a document within weeks of the report, on top of evidence in the report): no
  better once the other rules are in (storyline F1 0.75 against 0.77), and against the rule.
- **A law only by a word of its own name** ("Graham"): report recall falls from 0.84 to 0.47; most reports call it
  the Russia sanctions bill or law.
- **Weights fitted by logistic regression** on the evidence values, 5-fold by storyline: F1 0.74 without the timing
  feature, the same as the hand-set weights in the same simplified comparison (0.74 to 0.76). Worth trying again with
  more labelled weeks; 106 positive pairs, half of them one law, are few to fit on.
- **Dropping the sibling rule** raises storyline recall to 0.80 and lowers precision to 0.78 (same F1); it is kept
  for precision, since a wrong link puts a wrong official stage on a card.

What the development errors that remain are: bans and duties on the same goods under one legal basis (the six
Section 338 measures on Canada); goods named with nothing else, just under the threshold (beef, steel in a general
trade-war report); retrospective reports on measures that have ended; and digests that touch many measures.

## An LLM linker, tried once (2026-12-05, `scripts/links_llm.py`)

One experiment. (It stopped the work on the linker until 2026-12-12, when its linker was built into the package,
switched off: see "What storing links would take" below.) Rules shortlist
candidate measures for each report. Then one Gemini call per report decides which of them the report is about,
with the labellers' part of `GUIDELINE.md` as its instructions; only their answer format is replaced, by a JSON
answer (the measures, and one sentence of evidence).

- **The shortlist.** `official.score` on every measure visible at the time asked, with the five rules that drop a
  measure for want of evidence in the report switched off (`evidence`, `narrow`, `weak`, `bill`, `kind`: the model
  judges that now). Kept at a score of 0 or more, the best 12, with no sibling, margin or unique rule. On tune, dev
  and dev2 it holds 112 of the 121 labelled report–measure pairs at each report's own time; the rules' threshold
  alone, without that pruning, holds 79. About 7 candidates a report; 23% of the reports get none and cost no call.
- **The call.** The report as the labellers read it (`links_eval.storyline_text`), and the candidates as the record
  stood at the time asked: only the documents public by then, the stage and dates known then, in the record's order,
  not ranked. gemini-3.8-flash (layer 3's quality profile) on Vertex AI, temperature 0, thinking low. An id copied
  with a slip is read as the candidate with the same closing hash (once in 209). Answers are cached by the text
  sent, outside git, in `data/links_llm/answers.jsonl`.
- **Readings.**
  - "Own": each report asked once, with the record as of its own time, which is what a pipeline would store on
    arrival. Scored over storyline pairs (the labelled measures that had a document by each report's time) and over
    report links.
  - "Then" and "later": as above, with one difference that comes from storing. A report is asked again only when the
    record at that time gives it a candidate it did not have on arrival; otherwise its first answer stands.

### Tuning: tune, dev and dev2 (107 storylines, 521 reports)

Storyline pairs, P / R / F1; the rule linker on the same readings, from the same script.

| Variant | Own | Later | USD per report |
|---|---|---|---|
| **v1: the guideline only** | 0.90 / 0.85 / 0.88 | 0.95 / 0.86 / 0.90 | 0.0046 |
| v2: v1 plus two notes (goods alone can be enough; a law described with a word for a law is named) | 0.84 / 0.85 / 0.85 | 0.89 / 0.89 / 0.89 | 0.0049 |
| v3: v2 with thinking medium | 0.95 / 0.84 / 0.89 | 0.90 / 0.89 / 0.90 | 0.0077 |
| rule linker | 0.89 / 0.65 / 0.75 | 0.91 / 0.76 / 0.83 | |

v1 was kept. v3 ties it at two-thirds more cost, and v2's notes added about as many wrong links as right ones.
"Then" equals "own" on these sets.

### Test and test2, scored once with v1

`LLM_TEST_OPENED.jsonl` logs the openings; each set's second line is a pass that asked nothing new. The rule
linker's figures are those of the tables above, reproduced by the script.

| Set | Reading | LLM: P / R / F1 | Rule linker: P / R / F1 |
|---|---|---|---|
| test (60) | later | **0.91 / 0.86 / 0.88** | 0.71 / 0.69 / 0.70 |
| test (60) | then | 0.90 / 0.84 / 0.87 | 0.70 / 0.72 / 0.71 |
| test (60) | own, report links | 0.96 / 0.87 / 0.91 | 0.81 / 0.71 / 0.76 |
| test2 (60) | later | **0.87 / 0.80 / 0.84** | 0.67 / 0.77 / 0.72 |
| test2, weighted | later | 0.87 / 0.81 / 0.84 | 0.60 / 0.69 / 0.64 |
| test2 (60) | then | 0.87 / 0.77 / 0.82 | 0.65 / 0.71 / 0.68 |
| test2, weighted | then | 0.88 / 0.78 / 0.83 | 0.61 / 0.74 / 0.67 |
| test2 (60) | own, report links | 0.86 / 0.77 / 0.81 | 0.80 / 0.73 / 0.76 |

Precision is about 0.2 higher on both sets, and recall 0.03 to 0.17 higher. What it still gets wrong, on the "later"
reading of both sets (11 extra pairs, 18 missed):

- 8 of the missed pairs were never shortlisted.
- Reports on IEEPA refunds, "reciprocal tariffs" or de minimis are tied to "Addressing Certain Tariffs on Imported
  Articles" as if it were the all-partners reciprocal tariff, which the shortlist often left out (6 extra pairs).
- Goods named with little else ("US tariffs on metals", tariffs weighed on semiconductors, Volkswagen hit by "US
  tariffs") are read as too general where the labellers linked the Section 232 measure (5 missed).
- A refund storyline whose labels add the four IEEPA measures on single countries (4 missed).
- The report on the new 10% to 12.5% tariffs of 23 July gets the forced-labour Section 301, not also the Section
  122 surcharge it says they replace (1 missed).
- Single extras: Syria sanctions revoked, beef, a BIS rule, copper, a 10% rate (5).

One caution: the labels are Claude subagents' readings of the same guideline the model gets, so a model that
follows the guideline closely may agree with them more than a person would.

### Cost

- **Per call.** About 3,600 to 4,300 tokens in and 100 out (thinking low uses about 35): $0.006 to $0.007 at the
  online price ($1.50 and $7.50 per million tokens, `src/data-processor`'s `config.PRICES`).
- **Per report**, counting the reports with no candidates, on arrival: $0.0046 on the tuning sets, $0.0057 on test,
  $0.0070 on test2. The re-asks added about half again.
- **In the pipeline.** The backfill averaged 154 US-policy reports a day (17,220 in 16 weeks): about $0.90 a day on
  arrival, $1.40 with re-asks (about $10 a week), at today's price. Linking the whole backfill once: about $100,
  $155 with re-asks.
- **This experiment** cost $17.50: $13.50 on tuning (three variants), $4 on the test sets.

### What storing links would take

**Built 2026-12-12** as steps 1 to 5 of `docs/official-verification/PLAN_LINKS.md` (off by default; on on the
pipeline VM since 2026-12-13, after the paid check below): the job is
`trade_risk_api.v2.links`, the reader `v2/link_store.py` inside `official.link` (the API README, "Links stored
once"). `scripts/links_llm.py` now imports the call from the package. Checked on these sets with the cache above
and no new call: the text sent has the same key for all 787 calls on arrival, and the job replayed over test and
test2, read through `official.link`, gives the "then" row of the table above (0.90 / 0.84 and 0.87 / 0.77).

**The re-links, checked with paid calls (2026-12-13, `scripts/links_llm.py store --set test,test2 --open-test`).**
The job asks a report again when the record gives it a candidate it was never shown, as the record stood when that
measure got its first document; the experiment asked once, as of the "later" time. That is new text, so it was
paid for: 231 calls, USD 1.69, every answer readable. The replay runs the job at each report's arrival and each
time the record gains a measure, as an hourly job would, then reads the store through `official.link`:

| Set | Reading | Stored links: P / R / F1 | Rule linker: P / R / F1 | The experiment's own |
|---|---|---|---|---|
| test (60) | then | 0.90 / 0.84 / 0.87 | 0.70 / 0.72 / 0.71 | 0.90 / 0.84 / 0.87 |
| test (60) | later | **0.91 / 0.83 / 0.87** | 0.71 / 0.69 / 0.70 | 0.91 / 0.86 / 0.88 |
| test2 (60) | then | 0.87 / 0.77 / 0.82 | 0.65 / 0.71 / 0.68 | 0.87 / 0.77 / 0.82 |
| test2 (60) | later | **0.87 / 0.79 / 0.83** | 0.67 / 0.77 / 0.72 | 0.87 / 0.80 / 0.84 |
| test2, weighted | later | 0.87 / 0.80 / 0.83 | 0.60 / 0.69 / 0.64 | 0.87 / 0.81 / 0.84 |

- The rule said before the test sets were first read (precision 0.8, recall no lower than the rules') holds on the
  built job too, on both sets.
- 74 of test's 224 reports and 98 of test2's 228 were asked again at least once (83 and 146 re-asks): more than the
  experiment's "half again", because a report is asked each time a new candidate appears, not once at the end.
- A first paid pass ran the job at the reports' times only (130 calls): 0.91 / 0.86 on test and 0.88 / 0.76 on
  test2, later reading. It missed the re-asks for measures that appeared after a set's last report, which a live job
  makes, so the table is the second pass (101 calls more). Both are logged in `LLM_TEST_OPENED.jsonl`; nothing was
  changed between them but the replay's run times, and nothing in the job was tuned on either.
- The paid answers are in the cache (`data/links_llm/answers.jsonl`, 2,519 lines), so the command reproduces the
  table with no call.

What was planned, as written on 2026-12-05:

The calls cannot be made per request, as the rule linker is run today: the page asks for links again and again,
for every card and every list. Links would be computed once and stored.

1. **A linking job**, hourly in the API image like `forecast-live`. For each new US-policy report: the shortlist
   against the current record, one call, and a line appended to `<data>/links/<day>.jsonl`. The line holds the report
   id and a hash of the fields read, when it was linked and against which record build, the candidates, the answer
   and its evidence, the model and prompt fingerprint, and the tokens. Lines are never edited; a re-link is a new line.
2. **Re-linking.** When a record build gains a measure or a measure's first document, the reports of the last 90
   days whose shortlist now holds a candidate they did not have are asked again. That needs 90 days of the reports'
   fields kept by the job, not the page's 7-day feed.
3. **Reading.** `official.link(reports, data, as_of)` reads, per report, the latest line linked by `as_of`, which
   keeps it point in time; a report with no line yet falls back to the rules. Its callers keep their signature: the
   cards, the live batches, "Your measures", the alerts, the forecasts' freeze and settlement, the track record and
   `landings`. Links become the same on every page and every reload.
4. **Beyond the 7 days.** Today every page links on the fly over the feed's 7 days. Stored links would let a measure
   and an alert list older news, and settlement at 90 days would read the links stored by then.
5. **What follows.** Q1's base rates and the news model were fitted on the rule linker's links: the backfill would
   be linked once (about $100 to $155) and both fitted again, on the fitting weeks only.

## The stored links on the live feed: a blind reading (2026-12-13, `scripts/links_live_reading.py`)

The two test sets were scored on the records of 2026-12-02 and 12-05 and on news from May to September. The job
that stores links (`trade_risk_api.v2.links`) has run on the pipeline VM since 2026-12-13 05:20 UTC, on today's
record and today's news, where nothing had measured it. This is its first measurement. It is **not** the plan's
weekly hand check, which is a person's (`links sample`, `links tally`): it is the labelling practice of the sets
above, pointed at what the job stored.

**What the job had stored** when the reading was drawn (two runs, the day's budget of USD 3 used: USD 2.99): an
answer for 665 reports of 7 to 13 December. 210 had no candidate in the record (no call); 455 were asked; 70 of
those were linked, to 80 measures in all, and 385 to nothing; no answer was invalid. About 340 more reports were
waiting for the next day's budget. Two of the job's own alerts were up: 32% of the reports had no candidate (the
range measured on the backfill is 5 to 30%), and 15% of the answers linked a measure (20 to 70%).

**Three groups**, one report a storyline, shuffled together so that a labeller cannot tell them apart:

- **A**, the 40 (report, measure) pairs `links sample --n 40 --since 2026-12-13` drew from the answers that link
  (38 reports);
- **B**, 40 of the 385 reports asked and linked to nothing (seed 20261213);
- **C**, 20 of the 210 reports with no candidate.

**Labels.** Three Claude Code subagents (Opus 5.5), each in a clean context with a third of the reports, under
guideline version 2 as it stands and one added note (each storyline is a single report). They saw the record as the
job's last run read it (the VM's build of 2026-12-13 06:20 UTC, code `6d73317`, 360 measures) and none of the job's
answers, candidates or evidence. All 98 answers passed the checks at the first try; about 150,000 subagent tokens a
batch. The scoring rule is in the script's docstring and was written before any label was read; it was run once.

| Group | Counted | Result |
|---|---|---|
| A, links the job stored | 40 pairs | **37 right** (the hand check's bar is 8 in 10). The labellers marked 9 of the 37 unsure, and 2 of the 3 they did not list as nearly listed |
| B, asked and linked to nothing | 40 reports | **37 right**. In none had the model passed over a measure it was shown. In 3 the labellers list a measure the shortlist had not given it, each marked unsure |
| C, no candidate, never asked | 20 reports | **20 right** |

Over the 38 linked reports the job stored 47 links and the labellers list 51; 44 are the same, and 30 reports carry
the same set under both.

**The three links the labellers did not list.**

- Nvidia rewriting its risk disclosures, linked to the remote-access rule (`export_control-rin-0694-ak50`) on the
  date 2026-11-19, which is more likely the filing's own. Nearly listed.
- A dispute inside the administration over diverted chips, linked to the Entity List additions of 2026-11-23
  (`export_control-rin-0694-ak59`), which the report mentions as background. Nearly listed.
- "Roombas are doomed in New York State as ban looms": expected restrictions on Chinese robot vacuums, with no
  agency and no legal basis named, linked to the Section 232 investigation of robotics (`s232-fr-2025-18749`). The
  one clear error of the 40.

**The seven links only the labellers list** are measures a report covers beside its main one: Section 232 steel,
aluminum and lumber in a report on a deal over Canadian autos (3), the other half of the Section 301 story below
(2), a scheduled rise on furniture, and a second export-control rule.

**What it found in the record, not in the linker.** All three reports of group B that the labellers link are about
USTR's Section 301 investigations of structural excess capacity (Mexico's finding of 12 December; proposed tariffs
on India), and so are the two split links of group A. The record of 2026-12-13 holds that story badly:

- the investigation (`s301-ustr-2026-0067`, opened in March on 16 economies) lists three countries: China, the EU
  and Singapore;
- the 14 determinations of 25 November, one notice an economy, are one measure under the title and the country of
  Malaysia's notice and the docket number of Cambodia's (`s301-ustr-2026-0729`), not joined to the investigation
  they conclude.

So a report on India's or Mexico's finding gets neither as a candidate (the shortlist reads a measure's
countries), and a user whose goods come from Japan, Korea, Taiwan, India, Thailand, Vietnam, Indonesia,
Bangladesh, Cambodia or Switzerland is not shown the proposed tariffs on "Your measures". This is
`docs/official-verification/KNOWN_ISSUES.md`, issue 3.

**What it says, and what it does not.**

- On this reading the stored links are right about as often as on the test sets (0.87 to 0.91 there, 37 of 40
  here), on a record and on news the linker was never measured on.
- The low share of answers that link (15%, under the alert's range) is not the job passing over measures: in 60
  reports it linked to nothing, the labellers found no candidate it should have taken. The range comes from the
  backfill's weeks; one day of December does not move it, and it was not changed.
- It is one model's blind reading of another model's answers, not a person's check, on one day's lines. The 40
  pairs sit on 12 measures (16 on four export-control rules, 8 on the Section 301 story, 4 on the Section 338
  duties on Canadian vehicles): a few stories carry the news of a week. The labellers read each report against the
  record as it stood after it, which is the job's own reading on arrival.
- Recall is not estimated: 3 unsure reports in a sample of 40 is too little to scale up to 385.

Reproduce (no call): `uv run python scripts/links_live_reading.py score tests/eval/links/live/20261213 --show`.
A next round: `prepare` on a copy of the VM's `links/` folder and record, three labellers, `score`.

## The countries the registry reads: which rule links move (2026-12-13, `scripts/links_change_reading.py`)

The reading above led to a change of the record's rules (`docs/official-verification/KNOWN_ISSUES.md`, issue 3): the
two Section 301 investigations of many economies now name them (16 and 60), their later documents are one measure
with the investigation, and export-control rules name the destinations their summaries give. The linker's code is
unchanged, but it reads a measure's countries, so its links move. This section measures that, as the third round
measured the rates: the same build of the record before and after (`data/official_staging/record-fixes` and
`data/official_staging/countries`, same raw files, as of 2026-12-13 01:48 UTC), every report of the 16 backfilled
weeks linked against both as of the end of its own day (`scripts/links_diff.py`).

**The change.** 7,107 links before, 7,867 after: 304 go and 1,064 come, on 1,134 reports. 895 of the links that
come are to the forced-labor action (`s301-ustr-2026-0265`, 10% and 12.5% on 60 economies since 24 July), which had
no country before; 113 to the excess-capacity investigation (`s301-ustr-2026-0067`).

**The sample.** A census as in the third round would be 1,134 reports, so this is a stratified draw (seed 20261213),
one report a storyline, 158 reports. A report falls in the first stratum that fits:

| Stratum | Reports | Drawn |
|---|---|---|
| `export_control`: a link to an export-control measure comes or goes | 116 | 30 |
| `forced_labor_gone`: a link to the forced-labor action goes | 55 | 20 |
| `excess_capacity`: a link to the excess-capacity investigation comes or goes | 154 | 30 |
| `forced_labor_come`: only a link to the forced-labor action comes | 791 | 60 |
| `other` | 18 | 18 |

**Labels.** Five Claude Code subagents (Opus 5.5), each in a clean context with a fifth of the reports, under
guideline version 2 as it stands and the note that a storyline is one report. They saw the record after the change
and nothing of what the linker did under either record. All 158 answers passed the checks at the first try; about
130,000 subagent tokens a batch. As in the third round, the labellers saw the new record: a country in a measure's
list is a fact of its documents, but a labeller who sees it may list the measure more readily.

**The rule**, in the script's docstring before any label was read: a link that comes is better if the labeller
lists it and worse if not; one that goes is better if not listed and worse if listed; a report weighs its stratum's
reports over the reports drawn from it; the change is kept if weighted better exceeds weighted worse and the
weighted precision of the sampled reports' links does not fall. Scored once.

| | Before | After |
|---|---|---|
| Links on the 1,134 reports (weighted) | 1,031 | 1,775 |
| ... right | 152 | 585 |
| ... wrong | 879 | 1,190 |
| Precision | 0.15 | **0.33** |
| Recall | 0.19 | **0.72** |

Better 747, worse 625 (weighted; 118 and 93 as drawn): **both conditions hold, so the record's countries go to the
linker as the rules read them.** It is a narrow pass, and the strata differ:

| Stratum | Links that come: right / wrong | Links that go: wrong / right | Precision | Recall |
|---|---|---|---|---|
| `export_control` | 0 / 7 | 25 / 1 | 0.01 to 0.00 | 1 of 2 to 0 of 2 |
| `forced_labor_gone` | 3 / 1 | 3 / **17** | 0.68 to 0.42 | 0.83 to 0.22 |
| `excess_capacity` | 14 / 30 | 27 / 0 | 0.21 to 0.41 | 0.33 to 1.00 |
| `forced_labor_come` | 31 / 29 | none | 0.08 to 0.35 | 0.07 to 0.74 |
| `other` | 1 / 2 | 14 / 6 | 0.59 to 0.88 | 0.83 to 0.62 |

**What it says.**

- The linker now finds most of what these reports are about (recall 0.19 to 0.72): "US confirms new 12.5pc tariff
  for Australia" had no link to the action that set it.
- **About half of the new links are wrong** (weighted 490 right, 568 wrong), and of two kinds. A report on any ban
  on Chinese goods (the FCC's robot ban, Polestar under the connected-vehicles rule, a drafted ban on optical
  transceivers) links to the forced-labor action on China plus the title's words ("prohibition on the importation
  of goods"); and a report on trade talks with India that mentions "Section 301" links to both investigations,
  where the labellers list none or one (24 of the 44 new links in `excess_capacity` are marked unsure). With 60
  economies on a measure, a country is weak evidence, and the linker weighs it as before.
- **One kind of right link is lost**: a report on the forced-labor duties as a whole, naming no country ("Trump
  admin announces new double-digit tariffs on 60 countries", the states' lawsuit), linked on the legal basis and
  the rate while the measure named no country, and does not now that it names 60 (17 of the 20 drawn; about 47 of
  55 reports).
- The rule linker's export-control links on these reports are wrong before and after (1 of 70, then 0 of 51); the
  destinations remove 25 wrong ones and add 7.
- Over all rule links, precision probably falls a little while recall rises: the net change is 744 more links of
  which 433 are right (58%), against 0.80 to 0.82 for the rule linker's report links on the test sets. This is an
  estimate from the sample, not a count.
- The stored links of the LLM linker come first on the live feed (the section above); the rule links are what the
  backfilled weeks, the base rates of Q1 and Q3 and a report still waiting for its answer rest on.

This sample is read: the next change of what the linker reads, or of the linker, needs new labels.

Reproduce (no call): `uv run python scripts/links_change_reading.py score tests/eval/links/change/20261213-countries
--key tests/eval/links/change/20261213-countries/key.json --show`. The record after the change carries the code
version of the commit before it: it was built from the working tree.

## The news under a measure, by event: a blind reading (2026-12-13, `scripts/events_reading.py`)

On 2026-12-13 the event pipeline's grouping reached the app (PR #47): a card is an event (a cluster of the
pre-trained BGE model), and a storyline is the events its relation rules tie together. The measures page
(`v2/user_measures.py`) had listed under a measure every storyline with a report that links to it, and inherited
the new storylines unchanged. On that day's feed (4,628 reports of seven days, grouping revision
`20261213T172102261567Z-ed9671`) the largest storyline held 1,475 reports in 320 events (the India-Canada deal, the
India-US deal, a Chinese-car bill, export controls on chips) and stood among the rows of 26 measures (34 on the
rule links alone); its newest report, "Canada, India to slash or eliminate most tariffs", was listed under each.
The rows' ids no longer matched the cards' either: for four example users no row's id was a card's, so the first
page hung no card under its measure.

**What was tried.** A row is the card's unit (an event's primary members) and is told only by its reports that link:
how many link, their sources, the newest three of them; the event's other reports are a count beside
(`group_reports`). The linker and the grouping are untouched.

**Three ways** on one copy of the serving bucket (feed, grouping, record of 16:44 UTC with 359 measures, stored
links), as of the feed's newest report: `before` (storyline rows on the archived rule grouping, served until PR #47),
`now` (storyline rows on the event grouping, served since) and `tried`. A slot is one report listed under one
measure (five rows a measure, three reports a row). A fourth kind, `mates`, is a report that does not link itself
and belongs to an event `tried` lists: what counting an event's other reports would add.

**Labels.** Claude Code subagents (Opus 5.5), each in a clean context with one batch, under guideline version 2 as
it stands and the note that a storyline is one report: each lists the measures of the whole record its report is
about. They were told nothing of ways, slots or links. All answers passed the checks. Three of the first five
labellers said they used the shell once to three times to count or search the files they were given, against
their brief; the second four had no search tool and read the record instead (one of them the duty cases' list only
in part).

**The rule**, in the script's docstring before any label was read: a slot is right when the labeller lists its
measure (or another duty case on the same product, which the page shows as one row); `tried` is kept if its share
of right slots is above both others'; `mates` decides nothing, and at 0.80 or more would be worth building.

**A flaw in the draw, found after it was scored.** `prepare` loads `scripts/links_eval.py` for its texts, and that
module switches the stored links off. So the draw (60 slots a way, 146 reports) compared the ways on the rule links
alone: what the app served before and after PR #47, but not what this branch serves, where a stored answer comes
first. The draw stands as it was scored. A census was added, its rule written before any of its labels: every slot
of the three ways with the links as served, the 120 reports not yet read labelled the same way, and `tried` kept
only if it is above both there as well.

| | `before` | `now` | `tried` | `mates` |
|---|---|---|---|---|
| **Draw, rule links alone:** right of 60 | 9 (0.15) | 5 (0.08) | **19 (0.32)** | 0 |
| ... slots whose report links itself / listed for its group | 14 / 46 | 13 / 47 | 60 / 0 | 0 / 60 |
| **Census, stored links first:** slots | 185 | 272 | 177 | |
| ... right | 41 (0.22) | 48 (0.18) | **86 (0.49)** | |
| ... wrong | 144 | 224 | 91 | |
| ... wrong, and not a report on US policy at all | 2 | 52 | 0 | |
| ... listed for its group only: right of | 5 of 132 | 3 of 201 | none listed | |

With no label needed, on the census's links: 53 measures have news under each way; the largest group listed is 767
reports (`before`), 1,475 under 26 measures (`now`) and 92 (`tried`); the first row under a measure holds 33, 164
and 3 reports at the median, of which one links.

**Both rules hold: rows by event, told by the reports that link, are kept.** What it says:

- **A group's other reports are not about the measure.** Of the slots listed only because they share a storyline
  with a report that links, 8 of 333 are right in the census and none of 93 in the draw; of an event's other
  reports (`mates`), none of 60. So counting them as news about a measure is not built, and the count beside the
  row stays a count. The guideline is strict here: a report on enforcement of chip export controls is about no one
  rule.
- **The event grouping alone made this page worse**: larger storylines put more unrelated reports under a measure.
  On the links the app served then (the draw) 9 of 60 fell to 5 of 60; on the census 0.22 to 0.18, where 52 of
  `now`'s 272 slots are not about US policy at all. With event rows the page lists more right reports than either
  (86 against 41 and 48) and fewer wrong ones (91 against 144 and 224).
- **Half of what is listed is still wrong, and that is the rule linker, not the grouping.** Counted after the
  score: of `tried`'s 177 slots, 56 rest on a stored answer of the linking job and 53 are right; 121 rest on a rule
  link, for a report the store holds no answer for yet, and 33 are right. The wrong ones are export-control rules (53
  of 75 slots wrong) and Section 301 actions (26 of 40): for 45 the labeller lists a sibling measure of the same
  legal basis, for 45 no measure. Section 232, duty cases and safeguards are right in 36 of 39.

**Once the job had answered every report** (`events_reading.py recount`, the same evening; a count on the labels
already read, after the score: it decides nothing). The 121 rule-link slots stood because the linking job had spent
its USD 3 of the day before it reached those reports, and the record's new rules had given 473 answered reports a
new candidate. With the cap raised to USD 10 the run of 19:10 to 20:12 UTC made 854 calls for USD 4.90 (119 linked,
735 to no measure, none failed, none waiting; USD 7.90 that day). The census's feed and record listed again on
those links:

| | Census (17:45 UTC links) | After the run (20:12 UTC links) |
|---|---|---|
| Reports listed under a measure | 177 | 98 |
| ... resting on a stored answer / on a rule link | 56 / 121 | 98 / 0 |
| ... read by a labeller | 177 | 85 |
| ... right, of those read | 86 (0.49) | **80 (0.94)** |
| Measures with news | 53 | 32 |

Of the census's 91 wrong slots 88 are gone; of its 86 right ones 11 are gone too (six reports the labellers gave
the Section 301 investigation of excess capacity, two that welcome the Syria export rule). The 13 slots no labeller
read are links the model made where the rules made none (6 export control, 4 Section 301, 2 IEEPA, 1 Section 232):
not counted either way, so the share right over all 98 lies between 0.82 and 0.95. The five wrong: reports the
labellers say are about no measure of the record. Every slot is in
`tests/eval/links/events/20261213/recount/links-20261213T2012Z.json`; the links are a copy of the bucket's, outside
git (`data/serving_snapshot/20261213-links-2012Z`). What it does not say: how many reports about a measure the page
now fails to list (the labels cover only reports some way listed), and the same on another day.

**Limits.** One day's feed and one grouping revision. A slot counts a report once per measure it is listed under,
so a report the rules tie to six sibling measures weighs six. The labellers are a model, and saw the record the
links were made on. `before` with stored links was never served: it is the like-for-like comparison, not history.
The breakdown by who made the link was made after the labels were read.

Not measured here: that the rows' ids are the cards' again (the page folds a card under its measure: a test), and
that the forecast job keeps issuing on the archived rule grouping its base rates were counted on
(`replay.grouped`).

This sample is read: showing only stored-answer links under a measure, or any other change of these rows, needs
new labels.

Reproduce (no call): `uv run python scripts/events_reading.py score tests/eval/links/events/20261213/draw --key
tests/eval/links/events/20261213/draw/key.json --show`, and for the census `... score
tests/eval/links/events/20261213/census --key tests/eval/links/events/20261213/census/key.json --labelled
tests/eval/links/events/20261213/draw --show`. The census package's `measures.txt` and `guideline.md` are the
draw's, byte for byte, and are filed once. The snapshot itself is outside git (`data/serving_snapshot/20261213`).

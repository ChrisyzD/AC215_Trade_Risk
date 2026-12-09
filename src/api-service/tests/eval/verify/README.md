# The verify agent: what was measured

The verify agent (`trade_risk_api/v2/verify.py`, [PLAN_VERIFY.md](../../../../../docs/official-verification/PLAN_VERIFY.md))
checks one news report against the official record. This folder holds the log of its test-set openings
(`TEST_OPENED.jsonl`) and this account. Everything here was measured on 2026-12-06 with gemini-3.8-flash on Vertex AI
and the instructions of fingerprint `75393ac6f049`.

| Question | Answer | Section |
|---|---|---|
| Does it name the right measures? | Precision 0.92 to 0.97 on two test sets. Recall 0.74 to 0.88: it names fewer measures than the labels | [Which measure](#which-measure) |
| Does it pass the plan's rule? | Precision yes. Recall yes over storylines, no over single reports on one test set | [The plan's rule](#the-plans-rule-applied) |
| Is its verdict right when there is no measure? | Official or not: 89% of test reports. The kind of "not": 81% | [The verdict](#the-verdict) |
| Is the comparison of rate, start and stage right? | 30 of 30 on the last hand check, after two corrections. No real "differs" has been seen yet | [The comparison](#the-comparison-of-rate-start-and-stage-hand-checks) |
| Does it work on a link from the open web? | 84 of 90 pages fetched; 13 and 14 of 15 answers right in two passes | [Live links](#any-report-live-links) |
| Does it give the same answer twice? | The same measures for 102 of 102 stored readings, and for 13 of 15 fetched pages | [Asked twice](#asked-twice) |
| What does a run take? | 2.2 model calls, USD 0.021, 7 seconds | [What a run takes](#what-a-run-takes) |
| On a "reported only" answer, are the measures the run opened worth listing? | On the test sets 23 of 51 such answers list one or two; 18 of the 28 listed are the labelled measure, and they hold 18 of the 23 links those answers missed | [Measures the check looked at](#measures-the-check-looked-at) |

## What is run

`scripts/verify_eval.py` runs the agent on the labelled storylines of the linker's evaluation set
([../links/README.md](../links/README.md)): the same reports, the same labels, the same guideline.

- **Reports.** Every report of a storyline that layer 3 read as a US policy report. The agent gets what the
  labellers saw: the title, the source and layer 3's fields. It does not get the full text.
- **Time.** Each report is checked against the record as it stood at the report's own time, which is what a user
  checking fresh news gets. The record is the one the set's labellers saw.
- **Scored.** A report's labelled measures are those that had a document by its time. Report links are (report,
  measure) pairs. Storyline pairs are the union over a storyline's reports. The rule linker (`official.link`) and
  the LLM linker's cached answers (`scripts/links_llm.py`) are scored on the same reports by the same code.
- **Sets.** `tune`, `dev` and `dev2` (107 storylines, 521 reports) were used to write the instructions. `test` (60
  storylines, 220 reports) and `test2` (60, 216) were run once, after the instructions were fixed. A different
  fingerprint is refused for them.

```bash
uv run python scripts/verify_eval.py run --set tune,dev,dev2 --errors      # calls the model; cached after that
uv run python scripts/verify_eval.py score --set test                      # from the cache, no call
uv run python scripts/verify_eval.py one <report id>                       # one report, the whole answer
uv run python scripts/verify_eval.py spend
```

Answers are cached in `data/verify_eval/answers.jsonl` (outside git), keyed by the model, the instructions'
fingerprint and the message sent. Every paid run is a line of `data/verify_eval/ledger.jsonl`.

## Which measure

Precision / recall / F1. "Given" is how many report links each method gave.

| Set | Method | Report links | Given | Storyline pairs |
|---|---|---|---|---|
| tune, dev, dev2 (121 links, 74 pairs) | **agent** | **0.93 / 0.83 / 0.88** | 109 | **1.00 / 0.81 / 0.90** |
| | LLM linker | 0.89 / 0.86 / 0.87 | 117 | 0.90 / 0.85 / 0.88 |
| | rule linker | 0.85 / 0.60 / 0.71 | 86 | 0.89 / 0.65 / 0.75 |
| test (85 links, 32 pairs) | **agent** | **0.96 / 0.78 / 0.86** | 69 | **0.97 / 0.88 / 0.92** |
| | LLM linker | 0.96 / 0.87 / 0.91 | 77 | 0.90 / 0.84 / 0.87 |
| | rule linker | 0.81 / 0.71 / 0.75 | 74 | 0.70 / 0.72 / 0.71 |
| test2 (141 links, 62 pairs) | **agent** | **0.92 / 0.74 / 0.82** | 113 | **0.93 / 0.81 / 0.86** |
| | LLM linker | 0.86 / 0.77 / 0.81 | 125 | 0.87 / 0.77 / 0.82 |
| | rule linker | 0.80 / 0.73 / 0.76 | 129 | 0.65 / 0.71 / 0.68 |

test2 is stratified, so its storylines carry weights (see the links README). Weighted storyline pairs: agent 0.92 /
0.82, LLM linker 0.88 / 0.78, rule linker 0.61 / 0.74.

- The agent is at least as precise as the LLM linker on every set (level on test's report links, 66 of 69 against
  74 of 77), and it names fewer measures.
- Over storylines its recall is above both linkers' on both test sets. Over single reports it is below the LLM
  linker's: it more often leaves one report of a storyline without a measure.

### The plan's rule, applied

The plan's rule was fixed before the test sets were opened: precision at least 0.85 on both test sets, and recall
not more than 0.03 below the LLM linker's.

| | test | test2 |
|---|---|---|
| Precision, report links | 0.96: met | 0.92: met |
| Precision, storyline pairs | 0.97: met | 0.93: met |
| Recall against the LLM linker, storyline pairs | 0.88 against 0.84: met | 0.81 against 0.77: met |
| Recall against the LLM linker, report links | 0.78 against 0.87 (66 and 74 of 85 links): **short by 0.09** | 0.74 against 0.77 (104 and 108 of 141): met, 0.03 below |

Precision is met and recall is short in one of four cells. The plan's consequence for that case applies: the agent
stays as it is for checking one report, and links that are stored
([PLAN_LINKS.md](../../../../../docs/official-verification/PLAN_LINKS.md)) come from the LLM linker, not from this
agent.

### What it gets wrong

Read after the one scoring. 56 missed and 12 extra report links, in 22 of the 120 test storylines.

| Missed links | Count | What the agent said |
|---|---|---|
| Tariff-refund reports after the Supreme Court ruling, labelled with the reciprocal tariff or a country's IEEPA measure (two storylines of test2) | 21 | "No specific measure" for 15: it applied the guideline's refund rule to reports whose text names no legal basis. For 6 it named a measure, but not this one |
| A threatened new step on a measure that exists: Lutnick's "phase two" chip tariffs (8), generic-drug tariffs from 2028 (3), an India exemption under three Section 232 measures (3) | 14 | "Reported only": no document yet for the step. The labellers' note on the chip storyline names this as the other reading |
| The forced-labour Section 301 action, in reports that give only "10% on most partners" or "60 partners", or a 7.5% threat tied to two investigations | 10 | "Reported only" or "no specific measure" for 8; another measure for 2 |
| Goods and little else: a Korean minister asks for relief on steel mill equipment (3), commentary on metals tariffs (3), Volkswagen's layoffs (1) | 7 | "No specific measure" |
| Others: an old article on the 2024 China tariffs, a feed-additive antidumping case the search did not find, the surcharge a new tariff replaces, India's own IEEPA measure in a report on leather exports | 4 | |

| Extra links | Count | |
|---|---|---|
| The 2025 order revoking Syria sanctions, in reports of July 2026 on Syria's removal from the terrorism list | 5 | The labels call the order background |
| The AGOA extension, linked to the proclamation "To Implement Certain Provisions in the Consolidated Appropriations Act, 2026" | 2 | **The agent is right.** It opened the document, which extends AGOA. The labellers saw only its title and wrote that the record has no AGOA action |
| "Addressing Certain Tariffs on Imported Articles" in refund reports (2), copper (1), beef (1), the forced-labour action in a commentary (1) | 5 | |

The pattern is the one seen on the development sets. The agent reads the guideline more strictly than the
labellers do, above all when a report is about a plan to change a measure that already exists: the labels link the
measure, and the agent answers that the plan has no document yet. Both readings are defensible for a user who asks
"is this official?". A page that showed the existing measure beside "no document yet for this step" would serve
both. Its full form, where the model names the existing measure, is not built: it changes the answer's form and the
instructions, and so needs new labels. A form that needs neither is shown since 2026-12-07: the measures the run
opened ([below](#measures-the-check-looked-at)).

## The verdict

| | tune, dev, dev2 | test | test2 |
|---|---|---|---|
| Official or not, per report | 503 of 521 (97%) | 201 of 220 (91%) | 186 of 216 (86%) |
| ... said official, labelled none | 5 | 3 | 6 |
| ... said none, labelled official | 13 | 16 | 24 |
| The kind of "not", on storylines labelled with no measure | 188 of 351 (54%) | 70 of 85 (82%) | 32 of 41 (78%) |

The labels give one reason for a whole storyline (`not_in_record`, `not_yet_official`, `no_specific_measure`); the
agent gives a verdict for each report. `outside_record` is scored as `not_in_record`, `reported_only` as
`not_yet_official`, and `not_us` as `no_specific_measure`. The development figure is low because of two large
storylines: 62 reports of one labelled `not_in_record` and 50 of one labelled `not_yet_official` were answered "no
specific measure". On the test sets the commonest disagreement is `not_in_record` answered "reported only" (12 of
24).

## What a run takes

| Per run | tune, dev, dev2 (521) | test and test2 (436) |
|---|---|---|
| Model calls | 2.4 | 2.2 |
| USD | 0.021 | 0.021 |
| Seconds | 7.2 | 7.3 |
| Tokens in / out | 12,900 / 250 | 13,400 / 225 |
| Runs that searched the record | 68% | 44% |
| Runs that opened a measure | 13% | 33% |
| Runs that read a document | 6% | 10% |
| Answers sent back by a check | 0.6% | 0.9% |
| Parts dropped after the second try | 0 | 0 |

Every run ended with an accepted answer; none fell back to the rule linker. A run on a fetched page costs more,
because the full text is sent: USD 0.036 and 15 seconds on the 15 live links below. Prices are today's list prices
with the `us` endpoint's 10% (they double on 2027-01-01).

## Asked twice

The model does not give the same answer every time, at temperature 0.

- **Stored readings**, the evaluation's setting: 102 development reports (30 storylines) were asked a second time.
  All 102 named the same measures. Five changed the kind of "not" (for example "reported only" and "no specific
  measure").
- **Fetched pages**: the 15 live links below were run twice. 13 named the same measures both times. One went from
  "no specific measure" to three measures, the right ones; one from one measure to two.

A longer text gives the model more ways through the tools. The page reuses a stored answer for 6 hours
(`API_VERIFY_REUSE_H`), so a user sees one answer unless they ask to check again. The test sets were run once, so
their figures are one draw.

## The comparison of rate, start and stage: hand checks

The answer sets the rate, the start date and the stage the report gives beside the record's. There are no labels
for this, so it was checked by hand: each line read against the report's title and summary and the measure's
fields. The reader was the agent that wrote the code, and the checks were not blind.

| Pass | Sample | Right | Unclear | Wrong | What followed |
|---|---|---|---|---|---|
| 1 | 30 of the 111 comparisons on the development sets | 27 | 1 | 2 | Outside the sample, both "differs" on a start date were wrong, and four "record further along" misled. A report about a new step on a measure (a rate cut from a new date, a plan to widen it) was being read as a contradiction. Corrected: a date one of the measure's documents sets agrees; a date far from its start is "not in the record" |
| 1, again | the same 30, after the correction | 29 | 1 | 0 | |
| 2 | a fresh 30 of the 157 on the test sets | 28 | 1 | 1 | The wrong one was a "differs" on a rate. All three "differs" on the test sets were this one event: a threatened extra 7.5% on a measure in force at other rates. Corrected: a rate or a date in a report that gives the measure an earlier stage than the record holds is "not in the record" |
| 3 | another fresh 30 of the remaining 127 | 30 | 0 | 0 | |

The plan's bar is 9 in 10 right, and each pass met it, so the comparison stays on (`API_VERIFY_COMPARE`). After the
two corrections the 268 comparisons on all the sets are: agrees 195, not in the record 35, record further along 22,
report ahead of the record 16, differs 0.

- **Every "differs" the first logic gave on the labelled sets was wrong** (8 of 8: five on a start date, three on a
  rate). Each was a report of a new step, not a contradiction. After the corrections none is left, so nothing here
  shows that a "differs" is right when it does appear. One was seen and checked by hand outside the sets: a report
  gave a start of 1 December where the proclamation sets 4 December.
- **"Agrees" on a rate is weaker than it reads.** It says one of the measure's documents sets that rate, not that
  the rate applies to the same goods or country.
- **An old report checked later.** On the live links a report of 21 September about a measure decided then was told
  that "a new plan or decision would be a new step", when the measure had simply taken effect since. The answer now
  compares the report's day with the record on that day and says "it reached that after the report's date". A
  pasted text with no day gets a sentence that leaves both readings open. This third correction was checked on that
  report only.
- A feed report's quotes are layer 3's summary of the report, not the report's own words. The page labels them so.

## Any report: live links

The evaluation above uses stored readings. A link a user gives goes through the guarded fetch and the model reads
the page itself.

- **Fetching.** 90 links of development reports were fetched with `agent/fetch.py` on 2026-12-06: 84 returned a
  usable text. The six others: an HTTP error (4), a timeout (1), too little text (1).
- **End to end.** 15 of those links, chosen to cover the labels' kinds (7 linked, 3 `not_in_record`, 3
  `not_yet_official`, 2 `no_specific_measure`), were checked through the API as the page does it, against today's
  record, and judged by hand against the page's text. They were run twice.

| | First pass | Second pass |
|---|---|---|
| Right | 13 | 14 |
| Named no measure where the report gives enough | 2 | 1 |
| Named a wrong measure | 0 | 0 |

- Both passes missed the same report. It says the President "signed a sweeping expansion of sanctions against
  Russia into law". By the guideline that names the law well enough to link the action that carries it out; the
  agent called the report outside the record.
- The first pass also answered "no specific measure" for a report on tariffs on Canadian steel, lumber and alcohol.
  The second pass named the three measures the labels have.
- Two reports labelled "no specific measure" from their summaries were rightly linked from their full text (the
  Section 301 investigation on excess capacity; the Section 338 duties on Canada, with rate and date agreeing).
- Three of the 15 links were reports the development feed holds, so they were answered from the stored reading with
  no fetch, as designed.

## Measures the check looked at

Added on 2026-12-07. A "reported only" answer lists the measures the run opened (its `get_measure` steps) under
"Measures the check looked at", in fixed words, each with the record's facts: "The check opened these measures of the
official record and tied the report to none of them. If the report is about a new step on one of them, such as a new
rate, a later start or more goods, the measure is official and the step is not yet." It is presentation only: code
builds it from the run's steps (`verify.looked_at`), with no model call, and the instructions and tools are unchanged
(fingerprint `75393ac6f049`). The reason was read from the test sets: of the 23 links that "reported only" answers
missed there, the run had itself opened the measure in 18.

Measured from the cache, no call (`uv run python scripts/verify_eval.py looked --set test`). The cached answers
predate the steps carrying the measure's id, so a step's measure is found by its title in the record at the report's
time; every title named exactly one measure.

| "Reported only" answers | tune, dev, dev2 | test | test2 |
|---|---|---|---|
| Answers | 108 | 25 | 26 |
| ... that list a measure | 3 | 13 | 10 |
| ... listing none / one / two measures | 105 / 3 / 0 | 12 / 11 / 2 | 16 / 7 / 3 |
| Measures listed per answer | 0.03 | 0.60 | 0.50 |
| Listed measures that are labelled for the report | 3 of 3 | 13 of 15 | 5 of 13 |
| Answers labelled with a measure where the list holds one | 3 of 4 | 11 of 12 | 4 of 7 |
| Links missed by these answers whose measure is listed | 3 of 5 | 13 of 14 | 5 of 9 |

- **Both test sets together:** 23 of 51 answers list a measure, 28 measures in all, never more than two; 18 of the 28
  are the labelled measure (64%), and they hold 18 of the 23 missed links.
- **The other 10** were opened and set aside: in test, the proclamation that extends AGOA (two reports); in test2,
  the Brazil IEEPA order, the critical-minerals and timber Section 232 measures, two antidumping cases on rail
  couplers, the Syria sanctions revocation and its export rule, and the AI diffusion export rule. test2 is the weaker
  set (5 of 13), so the list is a pointer for the reader, not a link, and the wording says the check did not tie the
  report to these measures.
- **Not shown with the other verdicts.** There the measures a run opened are not the labelled ones: on the test sets
  25 opened in "outside the record" answers and 13 in "no specific measure" answers, none labelled (development: 5,
  none labelled). An "official" answer already names its measures.
- **A caution.** The sets were read before the list was designed, and the reason for it came from them: these
  figures describe the list, they do not test it. The development sets list a measure in only 3 of 108 answers, so
  how often a user sees the list depends on the reports asked.

One check through the containers on 2026-12-07 shows it on a live link: a Korea Times report of a "targeted"
semiconductor tariff policy was answered "reported only", and the list holds the Section 232 semiconductor measure,
in force since 15 January 2026.

## Not built: the rule linker as a hint

On the development sets, giving the rule linker's links when the agent names none would raise recall over report
links from 0.83 to 0.88 and lower precision from 0.93 to 0.88 (storyline pairs 0.93 / 0.86). The added links are
right 6 times in 12. It was not built: the page would have to mark such a measure as a weaker kind of answer.

## Cautions

- The labels are Claude subagents' readings of the same guideline the model gets, from the title and layer 3's
  fields. A model that follows the guideline closely may agree with them more than a person would. Where the agent
  read a document the labellers did not see, a label can be the one that is wrong (AGOA, above).
- All five sets are read now. A change to the instructions or the tools needs new labelled storylines.
- The test sets measure checking a report at its own time from a stored reading. Links from the open web were
  checked on 15 reports only.
- The comparison's hand checks had one reader, who also wrote the code.

## Spend

All on Vertex AI, from the ledgers. The budget for this plan is USD 100.

| Part | Runs | USD |
|---|---|---|
| Writing the instructions: the development sets, several versions | 735 | 15.34 |
| The two test sets, once | 436 | 9.15 |
| 102 development reports asked a second time | 102 | 2.17 |
| The development API: the page end to end, the 15 live links twice | 33 | 1.16 |
| First trials before the ledger existed | | about 0.60 |
| The API and the page in containers, 2026-12-07 (ledger in `<data>/verify`) | 3 | 0.08 |
| **Total** | | **about 28.48** |

"Measures the check looked at" was measured from the cache, with no call.

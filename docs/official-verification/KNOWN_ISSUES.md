# Known issues

Problems that were found and recorded. Each entry gives its status and covers four things:

- what is wrong;
- how it was checked;
- what it affects;
- how it could be fixed.

## 1. The duty rates the rules read (found 2026-12-10)

**Status.** Fixed in the rules on 2026-12-12 (branch `fix/official-rates`) and measured. The local `data/official`
was rebuilt with the new rule the same day (from the same raw files; the record before it is kept in
`data/official_staging/record-before-rates-fix/`), and `seed/base_rates.json` was rebuilt on it. On the pipeline
VM since 2026-12-13 16:44 UTC (the registry image of commit `9875c48`). Two parts stay open: three rates
the rule still takes from other actions, and what a rate should mean on the page ("What is left").

### The fix (2026-12-12)

The rest of this entry describes the record as it was on 2026-12-10. This section is what changed.

**What changed.**

- **The rule** (`text.rates`; fix 1 below). A percentage counts only when the words of its own clause make it a duty
  rate the text sets or proposes: a duty word attached to the number, the later rates of the same clause, or a
  table of rates under a duty heading. A recommendation, an example, a ceiling, a commenter's figure, a foreign
  country's own tariff and the rate another replaces are left out. The registry README has the full rule.
- **AD/CVD notices give no rate by rule** (`documents.no_case_rates`). A case's margins are the model's (`read`).
- **The merge** (`readings.block`; fix 3 below). A model's rate is added wherever the rules do not hold it. Display
  only, as before.
- **Not changed:** the linker's code. No rule reads a model value: the model's readings were the check, never an
  input.

**The rates, checked on the same record built again with the new rule**
(`src/measure-registry/scripts/rates_check.py`, with the hand verdicts of 2026-12-10 in
`tests/eval/rates/verdicts.jsonl`). The four bars were fixed before the rule was tuned:

| Bar | 2026-12-10 | New rule | |
|---|---|---|---|
| 1. No AD/CVD case shows a rule-read rate | 40 cases | 0 | met |
| 2. None of the 53 values that are not rates remains | 53 | 0 | met |
| 3. Wrong values at most 10% of the values shown | 98 of 161 (61%) | 3 of 61 (4.9%) | met |
| 4. At least 54 of the 60 right values on other measures stay | 60 | 56 | met |

- Every other rules-built field of the record is identical.
- The model's rates: 440 shown on 173 measures (327 on 133 before), none held back (326 on 40 before).
- No held-out figure is claimed for the rule. The audit read every document that gives a measure a rate, so the
  check is the whole record.

**The links, measured on new labels** (`src/api-service/tests/eval/links/README.md`, third round).

- **The change.** Over the 30,700 backfilled reports, each linked as of the end of its own day
  (`scripts/links_diff.py`): 227 links go and 44 come, close to the 234 and 37 estimated below.
- **The labels.** Every report with a changed link that no earlier set holds, 267 of them, labelled by four blind
  subagents under guideline version 2.
- **The rule, fixed before the labels were read:** serve the new rates if right links added plus wrong links removed
  exceed right links removed plus wrong links added, and precision does not fall. Scored once.

| On the 267 reports | Links | Right | Wrong | Precision | Recall |
|---|---|---|---|---|---|
| Old rates | 470 | 238 | 232 | 0.51 | 0.66 |
| New rates | 288 | 261 | 27 | 0.91 | 0.72 |

- **Result: 249 better, 21 worse; both parts met.** 212 of the 226 links that go were wrong, and 37 of the 44 that
  come are right.
- **Without the vehicles measure** (197 of the links that go): 53 better, 20 worse.
- **Three limits.**
  - These figures hold on the reports the change touches, not on the linker as a whole. The earlier sets give
    their old numbers unchanged.
  - The labellers marked 186 of the 270 changed links unsure, most of them the vehicles links. On the links marked
    sure it is 80 better and 4 worse. Had every unsure link been read against the change, it would be 80 against
    190.
  - The labellers saw the record with the new rates, where the vehicles measure shows 10% and 25%, not 50%.
- **Unit.** The plan asked for whole storylines of at most 100 reports. Nearly all changed links sit in weekly
  storylines of hundreds of reports, so single reports were labelled instead, in parts of at most 30.

**What rests on links and rates, run again with nothing re-tuned.**

- **Base rates** (`scripts/base_rates.py` on both records, the same 16 weeks). Q2: all 48 cells unchanged. Q1 and
  Q3 move a little: six more storylines are reported only, and one that was linked to the Section 338 duties no
  longer is.

  | Cell | Old rates | New rates |
  |---|---|---|
  | Q1, all kinds, 90 days | 58 of 1,033 | 57 of 1,039 |
  | Q1, import barriers, 90 days | 51 of 618 | 50 of 623 |
  | Q3 rate | 90 of 142 | 93 of 145 |
  | Q3 date | 15 of 24 | 16 of 25 |

  No case that existed before settles differently in Q3. `seed/base_rates.json` was rebuilt on the rebuilt record
  (`20261213-e4dae012`); its cells are the ones counted on the staging record. (Counted again on 2026-12-13 after issues 2 and 3:
  `20261213-232fd837`.)
- **The news model** is not refitted: its test period is used.
- **Q3's rate question** is asked as before: no proposal showed a rate, before or after.
- **Announced against decided** (`official.landings`): the decided rates change on several measures; no line that is
  served changes.
- **Check a report.** A report of 50% on Canadian trucks, checked against the vehicles measure, now differs instead
  of agreeing (the measure shows 10% and 25%). Steel's list is 10%, 25%, 50%. The Section 338 duties show 50%, so a
  report's 25% no longer agrees with Canada's own tariff.

**What is left.**

- **Three values from other actions,** recitals of earlier proclamations in words that read like a rate set:
  steel's 10% (the rate on aluminum derivatives) and 50% (Turkey's rate of 2018), and aluminum's 10% (its own rate
  of 2018, which the proclamation raises to 25%).
- **Four right values lost:** the April 2025 reciprocal order's 17%, 31% and 50% (set in an annex that is not in
  the body text; the old rule had them from other countries' tariffs in the recitals) and the 100% USTR proposed
  on Chinese ship-to-shore cranes (`s301-fr-2025-01540`: "additional duties of up to 100 percent", which the rule
  reads as a ceiling).
- **Recall is low.** Against the reading labels' development documents other than AD/CVD: precision 0.80, recall
  0.44 (0.53 and 0.55 before). Rates in annex files and tables are mostly missed. The model's rates beside them
  cover this on the page, not in the linker.
- **14 right links are lost,** four of them reports of copper's recommended 30%, which the record no longer shows.
- **What a rate means on the page** (fix 4) is not decided: steel still shows 50% for the wrong reason.
- **The linker reading the model's rates** (fix 2) was not needed and stays ruled out.

### What is wrong

As found on 2026-12-10, before the fix. `text.rates` reads a document's duty rates
(`src/measure-registry/src/trade_risk_registry/official/text.py`).

- **What it takes.** Every percentage within 160 characters of a duty word ("ad valorem", "rate of duty", "duty",
  "tariff", "surcharge").
- **How many.** At most twelve per document, highest first.
- **Background figures.** Its docstring calls the field "rates stated", so it keeps them on purpose.

In practice it also takes two kinds of number it should not:

- **Numbers that are not rates at all:**
  - import shares and import growth;
  - capacity utilization ("the 80 percent target level") and import penetration;
  - a product's make-up in an AD/CVD notice's scope: "less than 99.99 percent silicon", a "20%-60%-20%" cladding
    ratio, "38 percent steel by weight", "15% minimum elongation";
  - a worked example;
  - "2.5 percentage points": the pattern also matches "percentage".
- **Rates that are not the measure's:**
  - an earlier action's rate, or another country's tariff;
  - a rate the Secretary only recommended;
  - a statutory ceiling ("up to 15 percent") or an example ("for example, 25 percent");
  - a commenter's figure;
  - export-subsidy offsets in an AD/CVD notice's footnotes.

The rule also misses most AD/CVD margins: they sit in tables, with no "percent" after each number.

### How it was checked

**What was checked.** The record built on 2026-12-10 (`data/official`, built at 2026-12-10T19:58:06Z). The check
covered every rate the record shows for a measure from its own documents:

- the API's `View.rates`;
- the three highest values of the registry's `rates`, which Explore shows.

That is 161 values on 71 measures, from 165 documents.

**How.** Each value was compared with the model's reading of the same document. The reading came from the reading-v4
cache, with no new model call; on the sealed test, its rates had precision 1.00.

- The 58 values the model reads as set, proposed or conditional count as right.
- The other 103 were read one by one in the words of their documents.

| Verdict | Values |
|---|---|
| A rate the measure sets | 63 (5 of them ones the model left out) |
| Not a rate at all | 53 |
| A rate, but not one the measure sets | 45 |

**By measure.** 52 of the 71 measures show at least one wrong value, and on 40 every value is wrong.

- **AD/CVD: all 40 cases with a rule-read rate are wrong, 38 of them entirely.**
  - Eight silicon metal cases show 99.99%.
  - Fourteen corrosion-resistant steel cases show 20% and 60%.
  - Four brake drum cases show 38%, and two tin mill cases show 15%.
  - The model's margins for these cases are in `read`, and contradict these values.
- **Other measures: 12 of 31.**
  - Steel shows 10% to 80%. The 80 is capacity utilization; 11.2, 14.8, 18 and 18.6 are import figures.
  - Medium- and heavy-duty vehicles shows 50%, which is import penetration.
  - The April 2025 reciprocal order shows other countries' tariffs (60.3%, 70%, 80%).
  - Copper shows the Secretary's recommended 15% and 30%.
  - Section 122 shows its statutory ceiling.
  - Brazil's Section 301 measure shows a commenter's 37.5%.
  - Nicaragua's Section 301 measure shows "up to 100%".
  - The Section 338 duties on Canada show a 22% fall in imports and Canada's own 25% tariff.

**Even the right values are not the current rate.**

- **A row takes only the measure's own documents.** Steel's 50% rate since June 2025 is set in proclamations that
  steel shares with aluminum. With the wrong values removed, steel would show 25%.
- **Explore's chip shows the three highest values**, so a wrong high value comes first. For steel it shows 80%, 50%,
  25%.

### What it affects

#### 1. The news linker (the largest effect)

The linker treats a duty rate as evidence in three places:

- `official.score`: a rate a report states that a measure's documents give, weighted by how rare the rate is;
- the agreement rule (`OPT["weak"]`): a rate no other measure sets;
- the loose form of naming a law (`names_law`).

**The test.** The linker was run twice over the 30,700 reports of the 16 backfilled weeks
(`forecast-history/step6/stories_20260518_20260906.jsonl`). Each report was linked as of the end of its own day.

- **Run 1:** against the record as built.
- **Run 2:** against a copy in which each document keeps only the rates the model also reads in it, plus the five
  values the hand check restored. This dropped 291 values. Not all of them were hand-checked: values from documents
  shared with other measures were not.

**Overall.**

| | Report links | Reports linked |
|---|---|---|
| Run 1 (as built) | 7,294 | 5,181 |
| Run 2 (cleaned rates) | 7,097 | 5,185 |

**234 links go.**

- **197 come from one wrong value.** The vehicles proclamation's "50 percent import penetration" ties these reports
  to that Section 232 measure:
  - they are reports of the threatened 50% duties on Canadian cars and trucks, most from 2026-08-24 to 08-30;
  - they also link, rightly, to the Section 338 duties on Canada, and they keep that link.
- **The other 37 links:**
  - 13 rest on Canada's own 25% tariff, linking to the Section 338 duties;
  - 7 rest on the 50% the steel proclamation quotes for Turkey;
  - 5 rest on copper's recommended rates;
  - 5 rest on Brazil's 37.5%;
  - 7 more.
- Read by eye, nearly every link that goes rested on a coincidence of numbers.

**37 links come.**

- **29 go to the Section 338 duties on Canada.**
  - 27 of them tie Canada trade-war commentary to the duties, by Canada, "auto" and 50%. The uniqueness rule
    (`OPT["unique"]`) says a rate that several measures fit singles out none of them. It had dropped these links
    while 50% also fit the vehicles measure. Whether these links are right is arguable under the guideline.
  - The other 2 link by the legal basis and a date.
- **3 tie the 2026-06-02 reports on steel, aluminum and copper to the steel measure**, rightly by eye.
- The rest are mixed.

**What the measurements cover.**

- No labels cover these links, so the net effect on precision is not known.
- 215 of the 234 links that go fall in step 6's test period, 2026-08-03 to 09-06.
- 191 of the 197 vehicle links fall outside the weeks that any link label set was drawn from, so no measurement has
  seen them.

**Where the effect shows downstream.**

- A card's official links, and the stage a card takes from its linked measure.
- A measure's "News about it".
- The news listed under a record alert.
- Q1's settlement and its base rates, which rest on links.

#### 2. Rates a model read are held back

The merge (`readings.block`) adds a model's rates only where the rules read none in that document. Where the rules
read a wrong value, the model's right values are `held` and not shown.

- That holds back 326 values on 40 measures, 32 of them AD/CVD cases.
- 38 of those 40 measures show no model rate at all. For example, float glass from China has 96 held values.

#### 3. Check a report

`verify.py` uses the record's rates, own and shared, in two places:

- in the tools' output to the model (`duty_rates_percent`);
- in the comparison with the report.

Consequences:

- A report's rate equal to any of these values "agrees". For example, a report of 50% on Canadian trucks, checked
  against the vehicles measure, would agree.
- The answer quotes the whole list ("Its documents set 10%, 11.2%, … 80%").
- The hand checks of the comparison (`src/api-service/tests/eval/verify/README.md`) report no such case. The effect
  is not measured.

#### 4. Small, or not checked

- **Q3's rate part** settles on the highest rate in the decision documents (`settle.py`).
  - None of the 13 Q3 rate cases in `forecast-history/base_rate_cases.jsonl` rests on a wrong value.
  - Q3 asks a rate question only of a proposal with no rate (`forecast.py`). A wrong value can therefore stop a
    question from being asked. Not counted.
- **Announced against decided** (`official.landings`) takes the rates that every decision document states. Not
  checked.
- **Step 6's hand check** of "decided lower than announced" had already met one of these values: Brazil's 37.5%.

#### 5. Not affected

- Q2.
- Matching measures to a user's lanes.
- What raises an alert.
- Q1's signal "the report states a rate", which is read from the report itself.

#### On the page

The web app redesign under way on `feat/frontend-redesign` (2026-12-10, not committed) stops showing the record's
rates. The user decided this.

- **Removed:** the rate on each row and in a measure's own view.
- **Still shown:** Explore's chip, and Check a report's comparison.
- **Still sent:** alerts carry the rates in their JSON.

### How it could be fixed

Fixes 1 and 3 were made on 2026-12-12 ("The fix" above); 2 and 4 were not.

1. **Tighten the rule.** This uses rules only, so model readings stay display only. Possible changes:
   - count "percent" only as a whole word, never as part of "percentage";
   - require the duty word to be attached to the number: "N percent ad valorem", "a rate of duty of N percent", "an
     additional duty of N percent";
   - skip an AD/CVD notice's scope section and its footnotes;
   - read AD/CVD margins from their tables.

   The check above is the test of a new rule: compare every value with the model's reading of its document.
2. **Keep only the rates that a model also reads in the same document**, as run 2 above did.
   - This is direct.
   - But the linker would then read a model value. On 2026-12-10 it was decided that the linker, matching, alerts,
     forecasts and settlement never read a model value, so this goes against that decision.
3. **Separately, change the merge.** It could add a model's rates where the rules' rate in that document is not one
   the model reads. This stays display only; it is a change to `readings.block`.
4. **Decide what a rate means on the page.** This is a design question of its own: which goods pay which rate, and
   the current rate rather than every rate ever stated.

### Before fixing

Written on 2026-12-10. The fix met these conditions with a third round of labels, drawn from the weeks of step 6's
test period now that it is opened, and with the linker's code untouched.

Fixes 1 and 2 change which reports link to which measures. Three things stand in the way:

- the user has stopped work on the linker;
- every link label set has been read;
- step 6's test period is used.

So a change needs newly labelled storylines to show that it does better.

The checks of 2026-12-10 were one-off scripts. They are kept, with their outputs, outside git in
`data/official_staging/rates-audit-20261210/`. Their repeatable forms are `src/measure-registry/scripts/rates_check.py`
and `src/api-service/scripts/links_diff.py`; the fix's outputs are in `data/official_staging/rates-fix/`.

| Script | Environment | What it does |
|---|---|---|
| `rates_audit.py` | registry | Each value, its documents and the model's reading of them |
| `verdicts.py` | plain Python | The hand check and the counts above |
| `links_rates.py` | API | The two linker runs |

## 2. Dates and stages the record read wrongly (found 2026-12-13)

**Status.** Fixed in the rules on 2026-12-13 (branch `feat/stored-links`) and measured on the record built again
with them (`data/official_staging/record-fixes/`, same raw files, same time). `seed/base_rates.json` and
`seed/backtest.json` are counted on the fixed record since the same day. **Served since 2026-12-13 16:44 UTC**:
the pipeline VM builds the record with these rules (the registry image of commit `9875c48`), and `data/official`
on the development machine holds the fixed build. The pages take the new rates with the merge into `milestone5`.

### What was wrong

Found by the two checks of [docs/evaluation/README.md](../evaluation/README.md): the replay of the rates (its
misses) and the comparison with two public trackers.

| | Error | Measures |
|---|---|---|
| 1 | A duty case read the ITC's record of its whole investigation as its own: the first order issued on any country started every country's case, and the outcome of all countries together ended or kept each | 27 cases with a wrong start day; 9 shown in force that never got an order |
| 2 | A step of the ITC's record was dated by the day the record was first seen | Two mushroom cases decided six months early |
| 3 | A finished ITC record with no vote date ended nothing | Glass wine bottles from China never ended |
| 4 | Most ITC determination notices were read as procedural (the text has no line breaks), and two printed headers were not read | 35 notices; two cases missing from the record |
| 5 | Commerce's final with a negative finding on critical circumstances was read as a negative final | 11 notices |
| 6 | A start counted from the signing ("7 days after the date of this order") was not read, so a later notice's time became the start | IEEPA duties on Brazil and India |
| 7 | The time a suspension begins was read as the measure's start | Section 301, Chinese maritime equipment |
| 8 | An IEEPA order not about imports came into scope on the bare word "duties" | The cybersecurity order of January 2025, the end of the Syria sanctions |

### How it was checked

Each rule has a test that fails on the rule before it. The checks on the build, with their numbers, are in the
[registry README](../../src/measure-registry/README.md) ("The record's rules after the checks of 2026-12-13") and in
section 7 of the evaluation document:

- every changed measure (153) read against its documents;
- each duty case in force against its own order notice (`scripts/orders_check.py`): 135 of 162 before, 162 of 162;
- the two trackers (`scripts/outside_check.py`): start day 20 of 22 before, 22 of 22;
- the replay of the rates, the base rates and the report links, run again with their code unchanged.

### What it affects

- **The measures page and the alerts.** A case shown in force months before its order, or in force when it had
  ended, is the wrong row for a user. The alerts date a case's "in force" by the same start.
- **The rates.** Q2's counts rest on the record: 22 of its cells move (a duty case after Commerce's final: in force
  within 8 weeks in 1,067 of 1,474 measure-weeks, against 921 of 1,376). In the replay the Brier score at 8 weeks
  goes from 0.058 to 0.039 and "Likely" from 56% to 66% coming true.
- **Report links.** 5 of 7,111 go and 1 comes, through how rare a word is among the measures; none is labelled.
- **Forecasts already issued** stay as issued. Those settled after a rebuild settle on the fixed record.

### What is left

- The IEEPA duty on India ends with "Ending Certain Tariff Actions" (2026-02-20) in the record; the order that
  ended it on 2026-02-07 is titled "Modifying Duties ...". Reading an ending from such a text risks ending
  measures that an order only narrows, so it is not done.
- There is no suspended status: the maritime action reads as decided with no start date.
- The ferrosilicon cases on Russia have their orders of November 2024 only from the ITC's record.

## 3. Measures that name no country, so no user is shown them (found 2026-12-13)

**Status.** Fixed in the rules on 2026-12-13 (branch `feat/stored-links`) and measured on the record built again
with them (`data/official_staging/countries/`, same raw files, same time). Whether it is served is in the status
line of [docs/evaluation/README.md](../evaluation/README.md).

### What was wrong

A measure meets a user's lane only if it names the lane's country or applies to every trading partner. The record
of 2026-12-13 held 33 measures with neither, 29 of them in force, so "Your measures" and the alerts showed them to
nobody, and the linker's shortlist offered them for no report that names a country:

| | Error | Measures |
|---|---|---|
| 1 | A USTR notice with no country in its title took the first three countries of its summary, or none when the summary names none | The Section 301 forced-labor action, 10% and 12.5% on all products of 60 economies since 2026-07-24: no country. The investigation of structural excess capacity, 16 economies: China, the EU and Singapore only |
| 2 | An export-control rule gave a country only from its title | 25 of 31 export-control measures: no country |
| 3 | Two Commerce country codes were missing | Three melamine cases (Trinidad and Tobago, Qatar) |
| 4 | A Section 301 determination under its own docket was a measure of its own, named by whichever docket the grouping met first | The 14 determinations of 25 November 2026: one measure under Malaysia's title and Cambodia's docket number, apart from the investigation they conclude |

Found through the blind reading of the stored links: the three reports the labellers linked and the job did not
were all about the excess-capacity investigations of India and Mexico, which the record did not offer as
candidates (`src/api-service/tests/eval/links/README.md`).

### How it was checked

The rules and their numbers are in the [registry README](../../src/measure-registry/README.md) ("The countries
the rules read, checked 2026-12-13"); each has a test that fails on the rule before it.

- Measures no lane can meet (`scripts/countries_check.py`): 33 on the record before the fixes, 14 with the rules. Countries
  that the rules and a model's reading both give: 28, then 143; given by the model only: 172, then 56.
- The rules' subject countries on the 120 labelled development documents: recall 0.28 to 0.35 at precision 0.97
  to 0.98.
- Eight example users, record only: laptops from Japan, Korea and Taiwan are shown 3 measures instead of 1;
  garments from Bangladesh, Vietnam and India 3 instead of 1; chips sold to China and the UAE 15 instead of 4;
  machine tools sold to Turkey and Singapore 9 instead of 2; melamine from Qatar and Trinidad and Tobago 5 instead
  of 1.
- Each duty case against its own order, and the two public trackers: unchanged.

### What it affects

- **The measures page and the alerts**: more measures for the users above, and a long list of countries on two of
  them (the page shows the reader's own countries first and counts the rest).
- **Report links by the rules**: 304 go and 1,064 come on the 16 backfilled weeks. Labelled blind on a sample and
  scored once by a rule fixed before, the change is kept: precision on the changed reports 0.15 to 0.33, recall
  0.19 to 0.72. About half of the new links are wrong (a ban on any Chinese goods links to the forced-labor action
  on China plus the words of its title), and a report on the forced-labor duties as a whole, naming no country,
  no longer links.
- **The stored links of the LLM linker**: its shortlist reads the same countries. On the live reports of 7 to 13
  December, reports with a candidate go from 781 to 925 of 985, so about 144 more calls for a week of news, and
  most reports already answered are asked once more, since their shortlist gains a candidate (about USD 6, inside
  the job's USD 3 a day).
- **Base rates**: no Q2 cell moves. Q1 and Q3 rest on rule links and move with them: a report with no official
  document got one within 90 days in 63 of 961 storylines (57 of 1,040 before), and an announced rate was not
  imposed in 67 of 138 cases (93 of 145), since the forced-labor action's decision is now found for the
  storylines that announced it.

### What is left

- 14 measures still name no country: 11 export-control rules whose summaries name no destination, and three
  others.
- One measure for an investigation of 16 or 60 economies cannot say which economy's action is in force or ended.
- The linker weighs a country on a list of 60 as it weighs the one country of a duty case. That is the linker's
  rule, not the record's, and a change to it needs new labels.

## 4. One export-control rule on one country is shown to every exporter (found 2026-12-13)

**Status.** Fixed in the rules 2026-12-13 (`documents.reach`) and served since 20:39 UTC the same day: the pipeline
VM builds the record with the rule, and `data/official` on the development machine holds a build with it.

### What is wrong

The record gives `export_control-rin-0694-ak55` ("Revisions to Syria's Country Group Status Under the Export
Administration Regulations", in force since 2026-12-08) the country Syria and also marks it as reaching all
partners (`all_partners`). A measure that reaches all partners meets every lane on its side of the border, so the
rule is listed under "Your measures", and raises an alert, for any US exporter: a chips exporter to China and the
UAE sees it.

### The cause

The rule quotes the regulations it amends: "General Prohibitions One (Exports and Reexports), Two (Parts and
Components Reexports), and Three (Foreign-Produced Direct Product Reexports) for all countries except: Cuba, Iran,
and North Korea". The reader of countries (`text.target_countries`) takes "all countries" as the document's reach.
That reading is right for a proclamation or a Section 232 notice. In an export-control rule the words describe the
regulations, not whom this rule falls on.

### The fix

`documents.reach`: an export-control rule of BIS that names its destination (in its title, or in its summary by
`documents.destinations`) is not marked as reaching every partner, whatever its text says of all countries. Every
other document keeps the reading of its text. The linker's code and the reader of countries are unchanged.

### How it was checked

- **Found** on the first page and the alerts page run against the record of 2026-12-13 18:44 UTC. Of the record's
  33 export-control measures, 3 are marked all partners and this is the only one that names a country as well. The
  mark was there before the rule fixes of 2026-12-13 (the record built at 16:20 UTC with the old rules has it), so
  it is not one of theirs.
- **The document.** The VM's published copy of `fr:2026-25027`, read with the new rule: export control, Syria, not
  all partners. Its words alone still read as every partner. Of the VM's 5,632 documents (16:38 UTC), it is the
  only export-control rule of BIS that is marked all partners and names a country, so no other document changes.
- **The record built again** from the local raw files (same time, no pull, no model call:
  `data/official_staging/syria-reach/`), against `data/official`: 5,592 documents and 356 measures, the same ids;
  one document's mark and one timeline entry differ, both this rule's. Nothing dated before December 2026 differs,
  so no backfilled link, base rate or replayed forecast can move, and both seeds stand. (The local raw files hold
  the rule only as its public-inspection copy, which sits in another measure, so the local build does not show the
  measure itself.)
- **Unchanged on that build**: `scripts/countries_check.py` (14 measures no lane can meet; 143 countries the rules
  and the model both give), `scripts/orders_check.py --strict` (162 of 162), `scripts/outside_check.py`.
- **The pages**, on a copy of the served record of 18:44 UTC with only this measure's mark taken off (a simulation
  of the rebuilt record, not the build): a chips exporter to China and the UAE goes from 16 measures to 15 and a
  soybean exporter to Japan from 3 to 2, the Syria rule gone from both; an exporter of aircraft parts to Syria
  keeps it. Of the feed's report links, one goes and none comes, with the stored links and on the rules alone: a
  report on a Chinese CEO charged with smuggling Nvidia chips, which linked to the Syria rule only because the
  rule stood for every destination. One link is too few for a label round; none was drawn.

### Served (2026-12-13, on the project owner's word)

- **The VM.** A dry run first, beside the running job: the image in service and the new one each built the record
  from the VM's own files as of 20:30 UTC. 5,632 documents and 359 measures in both, the same ids; one document's
  mark differs (`fr:2026-25027`) and one measure (`export_control-rin-0694-ak55`: not all partners, Syria, in
  force); 24 measures marked all partners become 23. Each duty case against its own order 162 of 162, the two
  trackers as before. The countries check now compares this measure too, and counts Syria as named by the rules
  only: the model's reading of its documents names no country (6 such countries become 7; the title names Syria).
  The record job then went onto the new image (first build 20:39 UTC, no error); the image before it is kept.
- **The site**, read from its public API at 20:43 UTC: a chips exporter to China and the UAE is shown 15 measures
  and a soybean exporter to Japan 2, neither the Syria rule; an exporter of aircraft parts to Syria is shown it.
  The chips exporter's one alert of the last 12 weeks was this rule's; there is none now.
- **`data/official`** on the development machine: built again from the same raw files as of 2026-12-13 01:48 UTC
  with the committed code, no pull and no model call. One document's mark and one timeline entry differ from the
  build before, which is kept in `data/official_staging/record-before-reach-20261213/`.

### What is left

- Two other export-control measures carry the mark by the same accident and name no country:
  `export_control-rin-0694-aj98` ("reexports from all countries") and `export_control-rin-0694-aj46` ("Not all
  countries require an import certificate"). They are left as they are: with no country and no mark they would be
  shown to nobody (issue 3), and which is worse was not measured.
- The rule looks only at export-control rules of BIS. Another kind of document that names one country and quotes
  "all countries" in passing would still be marked. None is in the record today: of the 24 measures marked all
  partners in the record of 18:44 UTC, the Syria rule was the only one that also names a country.

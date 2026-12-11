# Known issues

Problems that were found and recorded but not fixed yet. Each entry covers four things:

- what is wrong;
- how it was checked;
- what it affects;
- how it could be fixed.

## 1. The duty rates the rules read (found 2026-12-10)

**Status.** Recorded, not fixed. A fix changes the news linker, and the user has stopped work on the linker (see
"Before fixing").

### What is wrong

`text.rates` reads a document's duty rates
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

Fixes 1 and 2 change which reports link to which measures. Three things stand in the way:

- the user has stopped work on the linker;
- every link label set has been read;
- step 6's test period is used.

So a change needs newly labelled storylines to show that it does better.

The checks were one-off scripts. They are kept, with their outputs, outside git in
`data/official_staging/rates-audit-20261210/`:

| Script | Environment | What it does |
|---|---|---|
| `rates_audit.py` | registry | Each value, its documents and the model's reading of them |
| `verdicts.py` | plain Python | The hand check and the counts above |
| `links_rates.py` | API | The two linker runs |

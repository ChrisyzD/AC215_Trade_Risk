# A model reads the official documents: the pilot

2026-12-07. The pilot of [PLAN_READING.md](../../../../../docs/official-verification/PLAN_READING.md), before any
labels: 42 development documents read by gemini-3.8-flash and set beside the rules' values, with 27 values
checked by hand. Nothing is adopted. official-build does not call the reader, and no model value is in
documents.parquet or measures.json.

**In short.** The model reads rates and dates better than the rules, and tells excluded goods from covered ones
better. The rules read long code lists better. The code check almost never drops anything, so it is not what
keeps the model honest: its mistakes are omissions and wrong roles, and only labels can measure those.
Recommendation: run the experiment, narrowed to rates, dates and the role of each goods list (see Recommendation).

**Second round, 2026-12-09.** The narrowed reader (`reading-v2`) was built and run on the same 42 documents, and
11 labelling readings were tried with Opus 5.5 at medium effort to measure what labels cost. Both are in
[Second round](#second-round-reading-v2-and-a-labelling-trial). Still nothing adopted, and no test document drawn.

## Results

**Cost and time.** The text readings covered 42 documents in 48 calls, all finished with STOP, for USD 2.68 in all.

- Per document: median USD 0.022 and 7.7 s, mean USD 0.064 and 24 s.
- The 30 documents under 30,000 characters cost USD 0.02 and 8 s each, as the plan expected.
- Long annexes pull the mean up, and their cost is the output (writing the codes out). The Section 301 action
  (181k characters, 3 parts) cost USD 0.86 and 354 s for 76,610 output tokens; the reciprocal tariff order (173k)
  cost USD 0.46 and 194 s.

With the PDF readings the ledger stands at USD 3.18 for 53 calls.

**The check.**

| Field | Values given | Dropped | Kept with their quote found |
|---|---|---|---|
| Goods codes | 7,985 | 0 | 7,966 |
| Rates | 290 | 2 (a rate of 0 the text never states) | 140 of 288 |
| Dates | 125 | 0 | 122 |
| Countries | 284 | not checked by code | 281 |

The model invented no code, rate or date in the text readings. Half the kept rates have no quote found, because
the quote copies a table row whose dot leaders and spacing differ from the text. Those rates still pass because
the rule accepts the number anywhere in the document, which is weak: a "10" is in almost every document. A value
read from an image can never pass (see PDFs).

**Per field.** Text readings, 42 documents. Goods are compared at six digits, as the rules keep them.

| Field | Both | Model only | Rules only | What the differences are |
|---|---|---|---|---|
| Step | Agrees with the rules' stage on 39 of 42 | | | The memorandum on EO 14257 exceptions: model "decides", rules "procedural"; the model is right, since it modifies the HTSUS. USTR's request for comments on quartz: model "none", rules "proposal"; the rules are right. BIS's inclusions rule: either |
| Legal basis | 42 of 42 agree | | | |
| Countries | 41 | 190 | 1 | Mostly the per-country annexes (reciprocal order, Section 301 actions), which the rules leave to "all partners". Also Hong Kong under the China order and Argentina in the beef quota. The rules' one: China, from a cited order's title |
| All partners | | 4 documents | 3 documents | Section 232 duties on all imports (trucks, autos, pharmaceuticals): the model is right |
| Goods covered | 519 | 0 | 615 | 463 codes from a CBP message's attached list, which the model skipped. 143 codes of the pharmaceutical proclamation's Annex IV, which the rules count as covered and the model as exempt. The model is right: Annex IV lists codes "not covered under the Annex I actions" |
| Goods exempt | 1,531 | 207 | 1,530 | Model: Annex IV (186), the memorandum's 17 exceptions, an antidumping scope exclusion. Rules: 1,253 codes of a Section 301 action's exemption lists, which the model left out in one part, and 277 from the CBP attachment |
| Goods removed | 16 | 5 | 0 | Five codes taken off the zero-rate Annex IV. The model calls them removed from the measure, which is wrong: they leave an exemption |
| Chapter 99 | 76 | 197 | 72 | Model: the headings an action inserts. Rules only: 66 headings that one Section 301 notice cites |
| Rates | 41 | 58 | 21 | The model gives rates for 23 documents, the rules for 17. Model only: antidumping and countervailing rates (7 documents where the rules have none), safeguard rates by year with their headings, the EU and Japan rates. Rules only: every "N percent" in the text, such as MFN averages, other countries' tariffs, import shares and a statute's ceiling |
| Dates | 36 | 77 | 7 | The model gives dates for 38 documents, the rules for 23. Model only: USITC and USTR schedules (conference, briefs, hearing, comments), the next determination due, the end of a suspension. Rules only: dates of earlier orders quoted as background (5 of 7) |
| Other documents | 61 | 14 | 152 | Not comparable: the rules keep every citation, the model only the documents the text acts on |

**Hand check.** 27 values or lists where the two sides differ, read against the documents:

| # | Document | Value | Model | Rules | Who is right |
|---|---|---|---|---|---|
| 1 | Pharmaceuticals proclamation (2026-04) | Annex IV codes (143 at six digits) | exempt | covered | Model: "not covered under the Annex I actions", at a zero rate |
| 2 | CSMS 69990649 | 8413.91 | exempt | covered | Model: four exclusions extended |
| 3 | Paper plates AD order (fr:2025-04764) | 4823.70 | exempt | covered | Model: "Excluded from the scope of these orders" |
| 4 | CSMS 70054007 | five codes taken off Annex IV | removed | covered | Rules, roughly: the codes leave a zero-rate list, not the measure |
| 5 | Trucks proclamation | heading 8702 (buses, 10%) | missing | covered | Rules |
| 6 | CSMS 70314289 | the attached list of the full scope (463 codes) | missing | covered | Rules: the model gave only the 22 codes removed |
| 7 | Section 301 action (2026-07) | exemption list under 9903.05.86 (1,253 codes) | missing | exempt | Rules: part 2 of 3 gave no codes for subdivisions (b) to (j); part 3 gave all of its lists |
| 8 | Memorandum on EO 14257 exceptions | 20 codes (8471, 8517.13, ...) | exempt | none | Model |
| 9 | fr:2025-04764 | 159.74%, Vietnam-wide entity | given | none | Model |
| 10 | Quartz safeguard proclamation | the rate for each year under each of its two headings (25% in 2026-27 down to 19% in 2029-30 under 9903.45.30) | given | none | Model |
| 11 | Section 301 initiation on Brazil (fr:2025-13498) | 12.2, 3.3, 100% | not given | given | Model: Brazil's MFN averages, not duties |
| 12 | Reciprocal tariff order | 60.3, 70, 80% | not given | given | Model: other countries' tariffs, given as examples |
| 13 | Section 338 duty on Canada | 22% | not given | given | Model: a fall in U.S. car exports to Canada |
| 14 | Trucks proclamation | 50% and 15% | 15 | 50 | Model: 50 is an import share; 15 is the rate for EU and Japanese car parts |
| 15 | Section 122 surcharge (FR) | 15% | not given | given | Model: "up to 15 percent" is the statute's ceiling. Both have the 10% the surcharge sets |
| 16 | USITC institution (fr:2025-07458) | conference May 15, requests to appear May 13, testimony May 14, briefs May 20, preliminary determination June 9 | given | none | Model |
| 17 | Section 301 initiation on Brazil | hearing | Sept 3 (and Aug 18 for comments and requests to appear) | Aug 18 | Model |
| 18 | CBP notice (fr:2025-07325) | Feb 4 start, Apr 10 in-transit cutoff | not given | given | Model: both belong to earlier orders the notice quotes |
| 19 | CSMS 70314289 | Aug 22 start | not given | given | Model: the earlier proclamations' start, given as background |
| 20 | Trucks proclamation | 2030-10-31 and 2030-04-30 as "end" | given | none | Half: the dates are right, but they end the offset program, not the duties |
| 21 | BIS rule (fr:2025-19846) | 2026-11-09, end of the suspension | given | none | Model |
| 22 | CBP notice (fr:2025-07325) | Hong Kong | given | none | Model: "products of the PRC (which include products of Hong Kong)" |
| 23 | Beef proclamation | Argentina | given | none | Model: the added 80,000 t go to Argentina |
| 24 | Memorandum on EO 14257 exceptions | China | none | given | Model: China appears only in a cited order's title |
| 25 | Same memorandum | step | decides | procedural | Model |
| 26 | USTR quartz notice (fr:2026-09809) | step | none | proposal | Rules |
| 27 | Trucks, autos, pharmaceuticals | all partners | yes | no | Model |

The model is right on 21, the rules on 5, and one is half right. The values were chosen where the two sides
differ, so this says who is right in a disagreement, not how often either is right overall.

- **The rules' errors are of one kind.** They take every number before "percent" and every date in the text,
  background included, and they file excluded codes as covered.
- **The model's errors** are omissions on long lists, one step, and one date's kind.

**Long annexes.** Where both read the same list in full, they agree: the reciprocal order's Annex II, the
pharmaceutical Annex I, the Section 338 annex, the trucks annex. But the model's lists are not complete, and its
gaps are not predictable. In the Section 301 action, one part gave the chapter 99 headings and none of the codes in
its lists, while the next part wrote out 4,300 codes. In CBP's message 70314289 it skipped the attached list. Writing
codes out is also most of the cost. The rules read every code a text holds; what they get wrong is the list's role.

**PDFs.**

| Document | Pages | Cost, time | Result |
|---|---|---|---|
| Quartz proclamation's annex (White House PDF) | 5 | USD 0.06, 30 s (text: 0.04, 14 s) | The same values as from the text, less one end date |
| Pharmaceutical annexes (White House PDF) | 12 | USD 0.12, 51 s (text: 0.14, 63 s) | The same values |
| Autos proclamation, FR printing, Annex I as images | 10 | USD 0.04, 20 s | 153 codes from the images. All 66 on page 14712 match the page read by eye, and the check dropped all 153 |
| Section 122 surcharge, FR printing, annexes as images | 94 | USD 0.10, 17 s | No list: the 11 chapter 99 headings and a note ("Annexes I and II list extensive exemptions ... in tables on pages 9 to 94") |
| The same, pages 9 to 18 only | 10 | USD 0.18, 101 s | 1,721 codes. Every one is in the White House's text of the same Annex I, and none of its goods codes is missing |

The model reads image pages well ten at a time, but not 94 at a time. The check cannot confirm a value read from an
image: it needs a text copy of the same annex (the White House's or CBP's, as here) or OCR. Some image annexes
already have such a copy in the record, such as the surcharge's on the White House site and the Section 338 lists
from CBP.

## Recommendation

Run the experiment, narrowed and changed in four ways:

1. **Rates and dates: yes.** This is where the rules are weakest and the model adds most:
   - It reads antidumping and countervailing rates, safeguard rates by year, USITC and USTR schedules, and the next
     determination due.
   - It leaves out the background numbers and dates that the rules take.
   - First, tighten the check for rates: the number must be in the value's quoted words, next to "percent" or "%",
     not anywhere in the document.
2. **Goods: roles, not codes.** Keep the rules' codes. Ask the model for each list's role (covered, exempt,
   removed) and the heading it sits under, and score the roles. In 3 of the 4 role conflicts read, the rules filed
   excluded codes as covered. The model's code lists have gaps the check cannot see, and writing them out is most
   of the cost.
3. **PDFs: only where no text exists.** Read FR documents whose annexes are images and have no White House or CBP
   copy in the record, 10 pages per call, with OCR for the check. Low priority.
4. **Leave out** step (39 of 42 agree), legal basis (42 of 42) and other documents (not the same thing as the
   rules' citations). Countries can stay in the guideline at no cost (Hong Kong, Argentina), but they are no
   reason to run.

**The experiment's model cost.** At the pilot's rates, a stratified sample of 200 documents costs:

- about USD 13 a variant with code lists written out (mean USD 0.064 a document);
- about half that without them.

Prices double on 2027-01-01.

Reading the whole record once (1,305 documents, 10.6 million input tokens) would cost about USD 40 with lists
(input alone about 18), against the plan's USD 25, and twice that from 2027-01-01.

## Labelling 200 documents: an estimate

- **Readings.** 120 development documents once, 80 test documents twice, and a third reading for about a third of
  the test documents: about 305 readings.
- **Tokens per reading, in:**
  - the document: a stratified sample runs longer than the record's median of 13,800 characters (the pilot's mean
    was 35,000 characters, about 11,000 tokens);
  - a guideline of about 4,000 tokens;
  - a subagent's own instructions, about 20,000 tokens.
- **Tokens per reading, out:** about 8,000 (thinking and the label).
- **Price.** Opus 5.5 costs USD 4 in and USD 20 out per million tokens; cache writes cost USD 5 and reads USD 0.20.
  - That is about USD 0.35 to 0.40 a reading, or USD 110 to 120 for all of them.
  - The dozen or so long annexes add about USD 15.
  - **About USD 120 to 150 in all** at medium effort. At xhigh effort, as layer 3's reference labels were made,
    roughly double.
  - Run as Claude Code subagents, as the earlier label sets were, the labelling counts against the plan's usage
    instead of a bill. With 4 to 8 subagents at a time it takes a few hours.
- **Labellers do not transcribe code lists.** A labeller who writes out thousands of codes fails the way the model
  does, and pays for it in output.
  - The guideline should label each list by its role, its heading, its count, and its first and last codes.
  - Code-level recall should be scored against the rules' reading of the same text, which is exact for text, as
    this pilot shows.

## Second round: reading-v2 and a labelling trial

2026-12-09. Two things, on the pilot's 42 development documents only.

### reading-v2

What changed from `reading-v1` (which stays in the code, with its cache):

- **Fields.** Countries, goods lists, rates and dates. Step, legal basis, product and other documents are gone.
- **Goods lists are described, not copied.** The model gives each list's role, the heading it sits under, where it
  is, a count, and its first and last code. The codes are then read from the text between those two codes
  (`list_codes`): the model says what a list is, the text says what is in it.
- **One call a document.** Without the code lists the answer is short, so a document up to 300,000 characters is
  read whole. No document in the pilot needed parts.
- **A stricter check** (`check2`):
  - a rate's number must be written in the rate's own quote, and the quote must be in the text;
  - a date must be written in its quote, or within 120 characters of it;
  - a quote's pieces must be in the text in order, at most 240 characters apart;
  - a list is kept when its first or last code is in the text.
- **Tables with mixed columns.** The registry's text of some tables mixes the columns line by line, so a row the
  model put together again is nowhere in one piece. Such a quote is taken when all its words are within one
  stretch of the text, and the value is marked `loose` and counted apart.

**Cost and time, 42 documents.**

| | reading-v1 | reading-v2 |
|---|---|---|
| Total | USD 2.68 | USD 1.47 |
| Mean a document | USD 0.064 | USD 0.035 |
| Dearest document | USD 0.86 | USD 0.28 |
| Mean time | 24 s | 9.5 s |
| Longest | 354 s | 40 s |

**The check.**

| Field | Given | Kept | Notes |
|---|---|---|---|
| Goods lists | 76 | 75 | both ends found for all 75; 13,897 codes read from the text. The one dropped has no codes in the text (its annex is printed as images). |
| Rates | 170 | 169 | 158 by the quote in order, 11 loose. The one dropped is a table row with no percent sign beside the number. |
| Dates | 128 | 127 | 1 loose, none by the 120-character rule. The one dropped quotes an e-mail address the text holds as "[email protected]". |
| Countries | 377 | 377 | reported, not dropped; 303 quotes found |

**Against the rules**, as distinct values (both / model only / rules only):

| Field | reading-v1 | reading-v2 |
|---|---|---|
| Covered codes | 519 / 0 / 615 | 982 / 0 / 152 |
| Exempt codes | 1,531 / 207 / 1,530 | 3,061 / 222 / 0 |
| Rates | 41 / 58 / 21 | 30 / 53 / 32 |
| Dates | 36 / 77 / 7 | 35 / 88 / 8 |

- The omissions of the first round are gone: no code the rules read as exempt is missing. Of the 152 covered codes
  only the rules have, 143 are the pharmaceutical proclamation's Annex IV, which the model files as exempt (below).
- reading-v2 gives fewer rates than reading-v1 because it is told to leave out a rate of zero and is held to the
  stricter check; the first round's rates only had to be a number somewhere in the document.

**Against the trial's labels** (9 documents, one labeller's reading as the reference; precision / recall):

| Field | reading-v2 | reading-v1 | Rules |
|---|---|---|---|
| Countries | 1.00 / 0.99 | 0.99 / 1.00 | 1.00 / 0.10 |
| Covered codes | 1.00 / 0.57 | 1.00 / 0.57 | 0.93 / 1.00 |
| Exempt codes | 0.92 / 1.00 | 0.85 / 0.53 | 0.98 / 0.99 |
| Removed codes | 1.00 / 1.00 | 1.00 / 1.00 | none read |
| Rates | 1.00 / 1.00 | 0.98 / 0.94 | 0.65 / 0.41 |
| Dates, the day | 0.90 / 0.93 | 0.90 / 0.93 | 0.89 / 0.29 |
| Dates, day and kind | 0.69 / 0.76 | 0.65 / 0.67 | 0.70 / 0.21 |

Read with care: nine documents, a draft guideline, one labeller.

- **Every covered code missed and every exempt code extra is Annex IV** of the pharmaceutical proclamation (128
  and 252). Its goods are "not covered under the Annex I actions" but stay under the Section 232 action at a zero
  rate. One labeller called the list covered, the other exempt. The guideline has to decide it.
- **Rates.** All 49 labelled rates read, none extra.
- **Dates.** The days are mostly right. The kinds differ where the guideline is thin: a USITC conference and its
  briefs (`other` in the labels, `hearing` and `comments_close` from the model), the end of a part of an action,
  and the in-transit day ("before 12:01 a.m. on July 28": the 27th or the 28th).

### Labelling trial

A draft guideline ([GUIDELINE.md](GUIDELINE.md), v0) and 11 readings by Claude Code subagents on Opus 5.5 at medium
effort: 9 documents once, 2 of them a second time. Each labeller saw the guideline and the document's text only.
The labels are in `data/reading_labels/trial/`, outside git. USD is what the tokens would cost through the API
(cache writes at USD 5 a million, reads at USD 0.20, output at USD 20).

| Document | Characters | Turns | Cache written | Cache read | Output | Seconds | USD |
|---|---|---|---|---|---|---|---|
| csms:69990649 | 4,067 | 5 | 50,057 | 179,366 | 3,204 | 27 | 0.35 |
| fr:2025-07458 | 8,999 | 4 | 51,064 | 131,192 | 2,363 | 20 | 0.33 |
| csms:70054007 | 10,899 | 6 | 56,085 | 239,909 | 6,517 | 52 | 0.46 |
| fr:2025-03639 | 16,932 | 5 | 54,686 | 188,802 | 2,952 | 25 | 0.37 |
| fr:2025-03639, second | 16,932 | 4 | 53,800 | 134,306 | 2,181 | 18 | 0.34 |
| fr:2025-13498 | 27,565 | 4 | 57,394 | 138,178 | 1,781 | 18 | 0.35 |
| Pharmaceuticals proclamation | 45,357 | 5 | 70,889 | 214,963 | 6,589 | 55 | 0.53 |
| Pharmaceuticals, second | 45,357 | 5 | 70,253 | 213,240 | 5,912 | 48 | 0.51 |
| Trucks proclamation | 72,840 | 8 | 80,768 | 443,786 | 6,497 | 55 | 0.62 |
| Reciprocal tariff order | 172,964 | 13 | 86,400 | 804,885 | 8,975 | 77 | 0.77 |
| Section 301 actions | 180,811 | 14 | 121,599 | 1,130,035 | 15,038 | 122 | 1.14 |
| **All 11** | | | 753,000 | 3,820,000 | 62,000 | 517 | 5.77 |

- **Where the tokens go.** Each subagent starts with about 36,400 tokens of its own instructions and tools, more
  than the pilot assumed (20,000). For a short document that is most of the cost: a 4,000-character message costs
  USD 0.35, a 27,000-character notice the same.
- **Time.** 18 to 122 seconds a reading. The 11 ran together in about two minutes.
- **Scaled to 305 readings** on a sample shaped like the pilot's (30 of 42 documents under 30,000 characters, 8 up
  to 100,000, 4 longer): about USD 0.46 a reading, **about USD 140**, three to four hours of agent time, about half
  an hour with 8 at a time. This agrees with the pilot's estimate (USD 120 to 150). As Claude Code subagents it
  counts against the plan's usage instead of a bill.
- **A cheaper way.** One API call a document (guideline and document in, the label out) has no 36,400-token start
  and no turns: roughly USD 0.05 to 0.30 a reading. It was not tried.
- **Agreement.** The two documents read twice agree on every rate, date, list and country, except Annex IV's role.
  Where the labels meet the pilot's hand check they agree with it.

**What the guideline does not yet say.** The labellers left 2 to 6 open questions a document. A v1 needs a rule
for each of these before real labels are made:

- **Zero rates:** a list at a zero rate (covered at 0 percent, or exempt), and a rate written "zero" or "+ 0%".
- **Rates:** the "all others" rate has no kind; a rate repeated in the body and an annex table; a total against
  an additional duty; a conditional rate with no date; a CBP message repeating what a proclamation set.
- **Dates:** "the date of publication" when the date is only in the header; deadlines counted in days; the
  in-transit day; the start or end of a part of an action; a hearing over several days; USITC's conference and
  briefs.
- **Countries:** an investigation with no measure yet; exempt only for USMCA-qualifying goods; US-origin goods.
- **Lists:** the same codes inserted by three notes (one list or three); an informational copy against the formal
  list; exemptions given only by chapter 99 headings; one list under a range of headings.
- **Quotes:** a table row cannot be copied word for word where the text mixes the columns.

### What this leaves

- reading-v2 is the variant to take into the experiment. A stratified 200 documents would cost about USD 7 at
  this round's mean (USD 14 from 2027-01-01).
- The experiment still needs the labels: about 305 readings.

**Since then (2026-12-09, later the same day).** The user settled the three main questions, and the round was set up:

- **Guideline v1** ([GUIDELINE.md](GUIDELINE.md)), frozen for the round.
  - A list the action keeps at a zero rate is `covered`, and the zero is a rate.
  - The USITC's conference is a `hearing`, and briefs are `comments_close`.
  - A date is the day the document writes ("before 12:01 a.m. on July 28" is the 28th).
  - The labellers' other questions each have a rule in it; those rules are this session's and await the user's eye.
- **The sample** (`sample.tsv`, drawn once by `scripts/reading_labels.py draw`): 200 documents, one per act.
  - 120 for development (the pilot's 42 and 78 drawn) and 80 for the test, none of them a `dev_pilot.txt` id.
  - Drawn by stratum at fixed numbers, every kind inside a stratum present. The USITC's schedule records have no
    text and are left out.
  - The plan asked for every document behind a "needs review" reason. There are 204, more than the sample, so the
    strata where those measures sit are drawn heavily instead: 69 of the 200 are behind one, 25 of them in the test.
- **The briefs** ([BRIEFS.md](BRIEFS.md)): what a labeller and a third reader are told, word for word.
- **The checks** (`scripts/reading_labels.py check | agree | final | usage`): a label's format against its
  document, the test documents whose two labels differ, the final label of each document, the subagents' tokens.
- The texts and the labels are in `data/reading_labels/v1/`, outside git. The reader has not been run on a test
  document, and reading-v2's prompt still leaves zero rates out: it changes on the development set before the test.
- Spent so far on Vertex AI: USD 4.64 of the USD 10 allowed (first round 3.18, this round 1.47).

## The labelling round, and a first score on the development documents (2026-12-09)

### The labels

Another session ran the round with the briefs as written: Opus 5.5 at medium effort, one subagent a reading, eight at
a time. The guideline and the briefs were not changed, and no label was edited by hand.

| | |
|---|---|
| First labels | 200 (120 development, 80 test) |
| Second labels (test) | 80 |
| Test documents whose two labels agree | 66 of 80 |
| Third readings | 14, settling 23 differences: 9 for the first label, 13 for the second, 1 for neither |
| Differences by field (documents) | dates 9, countries subject 3, all partners 1, goods lists 1 document |
| `check` | 0 errors; 98 warnings in 43 files, nearly all a quote the check cannot find |
| Final labels (`final/`) | 200 of 200 |
| Usage | 295 subagents, about 2 hours with eight at a time, USD 90.73 at API prices (estimate: 130) |

Two faults in `reading_labels.py` showed in the run and are fixed, each with a test: `agree` stopped on its count of
fields (the list of differences it writes was not affected), and `usage` counted a third reading as a first label.

**What `agree` does not compare.** A rate is compared by its number, which is the unit the adoption rule scores.
Counted without opening a label: of the 66 test documents that agree, 32 have rates, and in 3 of them the two labels
differ in a rate's status (2) or in the number of entries (1). Their final label is the first one. The adoption rule
is not touched; the figure "rate with its status" below is, a little.

**What the labellers found unclear** (their replies, grouped by keyword, so the counts are rough): values a document
restates from an earlier action (98 replies); `all_partners` when no country is named, groups, the EU (94); whether
a procedural notice's "Applicable" line is `effective` (73); `sets`, `proposes` or `conditional` (65); scope codes
"classified" and "may also enter" (56); measures the guideline was not written for, such as export controls and
quotas (50); a date no kind fits (47). The guideline stays as it is for this round: its test labels are made.

### Scoring, and where reading-v2 and the rules stand

`scripts/reading_score.py` scores a reading and the rules against `final/`, on what two labels were compared on. It
reads the development documents; the test documents need `--open-test`, which is logged. `reading_pilot.py run` and
`pdf` now refuse a test document or its twin without the same flag.

No model was called for this: the rules are scored on all 120 development documents, reading-v2 on the 42 it read
in the second round. Those 42 are the documents its prompt and the guideline were written on, so its figures flatter
it; the other 78 it has not read.

| Field | Labelled values (42 documents) | reading-v2 P / R | Rules P / R, same documents | Rules P / R, all 120 |
|---|---|---|---|---|
| All partners (share of documents alike) | 42 | 0.95 | 0.81 | 0.88 |
| Countries, subject | 278 | 1.00 / 0.81 | 0.98 / 0.15 | 0.97 / 0.28 |
| Countries, exempt | 126 (2 documents) | 0.84 / 1.00 | none read | none read |
| Codes, covered | 1,126 | 1.00 / 0.87 | 0.99 / 1.00 | 0.98 / 0.98 |
| Codes, exempt | 2,919 | 0.89 / 1.00 | 0.94 / 0.99 | 0.95 / 0.99 |
| Codes, removed | 21 | 1.00 / 1.00 | 1.00 / 0.76 | 0.69 / 0.78 |
| Rates | 88 | 0.98 / 0.92 | 0.48 / 0.34 | 0.48 / 0.29 |
| Dates, day and kind | 132 | 0.87 / 0.81 | 0.91 / 0.30 | 0.80 / 0.26 |
| Dates, day only (not in the rule) | 121 | 0.97 / 0.90 | 0.93 / 0.31 | 0.82 / 0.28 |
| Rates with status (not in the rule) | 89 | 0.95 / 0.89 | | |

The sums are over values, so a few long lists and country tables weigh most in the code and country rows.

Where reading-v2 departs from guideline v1, all of it expected since its prompt is older than the guideline:

- **Zero rates.** It leaves them out (5 documents) and files a list kept at zero as exempt: that is the 144 covered
  codes it misses and the 364 exempt codes too many.
- **Countries.** A country only some of whose goods are out is filed as exempt, where the guideline keeps it
  subject (2 documents: the 24 exempt countries too many, most of the 52 subject ones missed).
- **Kinds of date.** Briefs and written submissions are `other`, not `comments_close`; the start and end of a quota
  window are `other`, not `effective` and `end`. The day itself is nearly always right.
- **Restated dates.** An order's dates of the provisional measures that came before it are not given.

### What this leaves

- A next reading (reading-v3: v2's prompt brought into line with guideline v1, with `conditional` among a rate's
  statuses) is tuned on the 120 development documents, one variant is written down, and only then the test is read.
- Cost by reading-v2's price a character: about USD 3.4 for one pass over the 120 development documents and USD 1.3
  for the 80 test documents. The USD 10 allowed (4.64 spent) holds one pass and the test, not a second pass.

The user agreed the same day to tune reading-v3 on the development documents and raised the cap to USD 15.

## reading-v3 on the development documents (2026-12-09)

### What changed from reading-v2

The same fields, the same call (one a document, up to 300,000 characters) and the same check. The prompt
(`SYSTEM_V3`) follows guideline v1, which the labels were made with:

- **Countries.** `exempt` only when all of a country's goods are out; a country only some of whose goods are out
  stays `subject`. Never the United States. `EU`, or its member states when named one by one. Under all partners,
  each country named for a treatment of its own is still given.
- **Goods.** A list kept at a zero rate is `covered`, not `exempt`. First and last code as they stand in the text.
  One list per purpose; an exemption stated only by chapter 99 headings gives no list.
- **Rates.** A zero is a rate; "Free" without a number is not. Status `conditional` (a rate that applies only if
  something happens later) beside `sets`, `proposes` and `mentions`. All-others and country-wide rates are of kind
  `company`; an additional duty is given, not the total it leads to.
- **Dates.** The day as written; a date of publication from the header's line. The guideline's kinds: a USITC
  conference is a `hearing`, briefs and written submissions are `comments_close`, the start and end of a relief
  (a quota window, an exclusion, an offset) are `effective` and `end`, a report due is `other`. A start or an end
  stated for the action the document carries out counts also when it lies in the past (a CBP message's start of
  the duties, an order's suspension of liquidation), and a notice's "Applicable <date>" line is `effective`.

Three changes to the check, for every version: a rate of 0 may be written as the word ("zero tariff"); a date of
publication may be quoted as the header's "Published:" line and the body's words, at any distance (`published_span`);
an e-mail address reads the same as the archive's "[email protected]".

The last two rules of the dates and the one on countries under all partners were added after four development
documents were read, and checked against how the development labels had treated those cases (for instance an order's
provisional-measure dates: labelled in 6 of the 6 orders).

### reading-v3's score

All 120 development documents, USD 3.46 (mean 6.7 s, longest 64 s), no part failed. Scored after a fourth change to
the check (below), applied to the cached answers without a call:

| Field | Labelled values | reading-v3 P / R | Rules P / R |
|---|---|---|---|
| All partners (share of documents alike) | 120 | 0.975 | 0.883 |
| Countries, subject | 392 | 0.995 / 0.946 | 0.973 / 0.281 |
| Countries, exempt | 126 (2 documents) | 1.00 / 1.00 | none read |
| Codes, covered | 1,349 | 1.00 / 0.995 | 0.982 / 0.981 |
| Codes, exempt | 4,565 | 0.97 / 1.00 | 0.954 / 0.99 |
| Codes, removed | 23 (3 documents) | 1.00 / 1.00 | 0.69 / 0.78 |
| Rates | 185 | 0.968 / 0.984 | 0.477 / 0.286 |
| Dates, day and kind | 311 | 0.898 / 0.910 | 0.802 / 0.260 |
| Dates, day only (not in the rule) | 284 | 0.928 / 0.958 | 0.823 / 0.278 |
| Rates with status (not in the rule) | 187 | 0.931 / 0.941 | |

**The fourth change to the check.** Most of the rates v3 missed (9 of 12) were given and then dropped: an
antidumping table that wraps a company's name onto a second line ("Kukdo Chemical Co., Ltd/Kukdo 5.68 5.62 /
Finechem") cannot hold the row the model rebuilt in one piece. A rate quoted as a table row (cells with " | ") may
now be found as its words together (`quote_scattered`), as a rate written before "percent" already could; it is
counted `loose`. Recall of rates went from 0.935 to 0.984, precision from 0.966 to 0.968.

**Where v3's dates differ** (32 given that the labels lack, 28 missed; a right day under another kind counts once
each way). Most are conventions the guideline leaves open, on which the development labels mostly agree:

| Case | Labels | reading-v3 |
|---|---|---|
| A Commerce notice's "DATES: Applicable <date>" | `effective` in 31 of 36 | `effective` in all 36 |
| A USITC notice's bare "DATES: <date>" (the day the Commission acted) | not labelled in 5 of 10, another kind in 2 | `effective` in all 10 |
| End of provisional measures | the day they "ended", else the first day "on or after" which liquidation is no longer suspended | sometimes the last day, sometimes both |
| Responses to the quantity and value questionnaire | `other` (4 of 4) | `comments_close` in 3 |
| A prehearing conference | `other` (6 of 6) | `hearing` in 1 |
| Written testimony | `comments_close` | `other` in 3 |
| An export rule's savings clause; goods imported before a day that may still be entered | `in_transit_cutoff` (6 of 6) | `end`, or left out |

The rest are single cases: a window for requests, dates that are conditions on a company, a CBP system date.

Countries: an export rule's entities are labelled under the countries they are listed in (2 of 2 rules), which v3
leaves out; all partners is missed in 3 documents (a safeguard, a Section 232 measure, an order on the reciprocal
duties' scope), never given wrongly.

**A label error found.** In fr:2025-04764 the Thai table's margins (5.57 and 73.17) are labelled 57 and 17: v3 reads
them right and is counted wrong on 2 rates. The label is left as it is (a development label, one reading).

### reading-v4: v3 with those conventions

`SYSTEM_V4` is written as its edits of `SYSTEM_V3` (`_edited`): the conventions in the table above; an export
control's countries; all partners for a safeguard and a Section 232 measure on a product, and the countries named for
a USMCA or CAFTA-DR treatment; the EU's member states instead of `EU` when they are named one by one; and an
initiation's estimated margins left out. Each comes from the development labels; nothing from a test document.

All 120 development documents, USD 3.42. The project's quota was shared with other work at the time: 25 calls were
refused (429) and retried, none lost, and a document took 34 s on average instead of 7.

| Field | reading-v3 P / R | reading-v4 P / R | Rules P / R |
|---|---|---|---|
| All partners (share of documents alike) | 0.975 | 0.983 | 0.883 |
| Countries, subject | 0.995 / 0.946 | 0.973 / 0.995 | 0.973 / 0.281 |
| Countries, exempt | 1.00 / 1.00 | 1.00 / 1.00 | none read |
| Codes, covered | 1.00 / 0.995 | 1.00 / 0.998 | 0.982 / 0.981 |
| Codes, exempt | 0.97 / 1.00 | 0.976 / 1.00 | 0.954 / 0.99 |
| Codes, removed | 1.00 / 1.00 | 1.00 / 1.00 | 0.69 / 0.78 |
| Rates | 0.968 / 0.984 | 0.984 / 0.978 | 0.477 / 0.286 |
| Dates, day and kind | 0.898 / 0.910 | 0.922 / 0.910 | 0.802 / 0.260 |
| Dates, day only (not in the rule) | 0.928 / 0.958 | 0.941 / 0.947 | 0.823 / 0.278 |

What v4 changed: the extra dates fell from 32 to 24 and the missed stayed at 28. The USITC rule removed seven extra
dates and lost the three labels that call that day `effective`; the rule on the end of provisional measures fixed
some orders and gave an end where other labels have none. Countries: the export rules' countries and the USMCA
countries brought recall to 0.995 and eleven countries the labels do not list. By stratum, dates are weakest in
Commerce's antidumping notices (P 0.87) and the USITC's (R 0.80), where the development labels themselves differ on
the same conventions.

### The variant for the test, written down before it is opened

**reading-v4** (fingerprint `a9c6e05c9afe2b46`, `PROMPT_VERSION`), with the check as it stands. Chosen because it is
the better of the two on every field the adoption rule can reach. No further round on the development set: the
remaining date differences are mostly where the labels disagree with each other, and the USD 15 allowed (11.65
spent) holds the test (about USD 1.32) but not another pass (3.4).

On the development set, which its prompt was written on and so flatters it, v4 meets the adoption rule for all
partners (0.983 against the 0.983 needed), the subject and exempt countries, the removed codes and the rates. It
does not for the covered and exempt codes (the rules already read 98 to 99 percent of them) or for dates (precision
0.922). The test decides; it is read once.

**The rule for dates, changed before the test was opened.** Shown these figures, the user set the precision asked of
dates at 0.90 instead of 0.95 (2026-12-09; written into PLAN_READING.md, and `PRECISION_OF` in
`scripts/reading_score.py`). Every other field keeps 0.95, and every field still needs a recall 10 points above the
rules'. The rule is compared on the counts, so a recall exactly 10 points above passes. Then:

    uv run --with google-genai==2.32.0 python scripts/reading_pilot.py run --version v4 --set test --open-test
    uv run python scripts/reading_score.py --dir DIR --variant v4 --open-test

## The test, scored once (2026-12-09)

reading-v4 read the 80 test documents once: USD 1.71, 7.7 s a document on average, no part failed (the ledger is at
USD 13.35 of the 15 allowed). The score was run once and logged (`TEST_OPENED.jsonl`, 19:21 UTC). The labels are the
final ones: 66 documents where two labellers agreed, 14 settled by a third reading.

| Field | Labelled values | reading-v4 P / R | Rules P / R | Asked of the model | Adopted |
|---|---|---|---|---|---|
| Rates | 109 (37 documents) | **1.00 / 0.972** | 0.685 / 0.339 | P 0.95, R 0.439 | **yes** |
| Countries, subject | 262 (60 documents) | **0.963 / 1.00** | 0.955 / 0.244 | P 0.95, R 0.344 | **yes** |
| Dates, day and kind | 182 (69 documents) | 0.897 / 0.907 | 0.938 / 0.247 | P 0.90, R 0.347 | no: precision |
| All partners (share of documents alike) | 80 | 0.912 | 0.875 | 0.975 | no |
| Countries, exempt | 16 (1 document) | 0.615 / 1.00 | none read | P 0.95 | no |
| Codes, covered | 327 (34 documents) | 0.646 / 0.798 | 0.637 / 0.801 | P 0.95, R 0.901 | no |
| Codes, exempt | 190 (4 documents) | 1.00 / 0.021 | none read | P 0.95, R 0.10 | no |
| Codes, removed | none labelled | 68 given | 79 given | | no |
| Dates, day only (not in the rule) | 171 | 0.925 / 0.942 | 0.957 / 0.263 | | |
| Rates with status (not in the rule) | 114 | 0.982 / 0.965 | | | |

**Dates miss by one value.** 165 of the 184 dates given are right: 0.897. With one wrong date fewer it would be
0.902. Recall is 0.907 against the rules' 0.247. The sampling error of a precision on 184 values is about ±0.02, so
the test cannot tell 0.897 from 0.90; but the line was fixed before the test, and the plan does not move it after.
Of the 19 dates given that the labels lack, 6 are a right day under another kind and 13 a day the labels do not
have. They sit in the dates that matter most to an importer:

| | reading-v4 P / R | Rules P / R |
|---|---|---|
| Start, in-transit and end dates (99 labelled) | 0.849 / 0.909 | 0.906 / 0.293 |
| Procedural deadlines (83 labelled) | 0.962 / 0.904 | 1.00 / 0.193 |

and in Commerce's antidumping and countervailing notices (precision 0.83 on 47 labelled dates), where the development
set had shown the labels' conventions to differ (provisional measures, "Applicable" lines). Splitting dates this way
was offered before the test and not chosen; it cannot be chosen now on these numbers.

**From the development set to the test.** Rates (0.984 / 0.978 to 1.00 / 0.972) and subject countries (0.973 / 0.995
to 0.963 / 1.00) held. Dates fell a little (0.922 to 0.897 in precision), all partners more (0.983 to 0.912). The goods
fields are scored on the codes between a list's two ends, for the labels as for both readers; on the test the
labels' lists differ from both readers' alike (the rules: 0.637 / 0.801), so those rows say little about either.

### What this leaves

- **Meet the rule: rates and the countries a measure falls on.** The user chose the same day to take the model's
  dates as well, against the rule (a decision, not a pass).
- **Step 5 put off, and the experiment closed (2026-12-09).** Step 5 would have `official-build` read the documents
  it has not read, store the model's values beside the rules' with `read_by: "model"`, mark a measure for review
  where both differ and serve the rule's value there, and mark the value on the page. It first needs the 1,200
  in-scope documents that have a text read once (24 million characters, about USD 28 at today's prices, twice that
  from 2027-01-01; from the 200 readings: USD 0.009 a document plus 0.73 per million characters). The user did not
  want that; nothing in the build or the product changes.
- **What stays for a later start:** the reader (`official/reading.py`, reading-v4), its check, the scorer, and the 200
  final labels (`data/reading_labels/v1/final/`) as its regression test. The test set is read: a change to the
  reader is checked on the development set only, and a new claim needs new labels. A cheaper start than the full
  backfill would read only new documents (about ten a day, cents).
- Vertex AI spent: USD 13.35 of the USD 15 allowed. Labelling: USD 90.73 at API prices.

## What was run

**The documents** (`dev_pilot.txt`): 42 in-scope documents chosen by hand to cover the sources and legal bases.

| Stratum | Documents | Kinds |
|---|---|---|
| AD/CVD, Commerce | 9 | initiations (AD, CVD), preliminary determinations, a final determination, orders on three countries (one behind `country_unknown`), a postponement, a termination |
| AD/CVD, USITC | 3 | institution, final-phase schedule, negative final determinations |
| Section 232 | 8 | BIS investigation notice and inclusions rule, proclamations (trucks with its annex, automobiles with Annex I printed as images, robotics decided without a start, pharmaceuticals with annexes), a 156k-character CBP proposed rule, a CSMS message |
| Section 301 | 6 | USTR initiation, determination with its annex printed as images, a 171k-character notice of actions, a modification, the presidential action with a 193k-character annex, a CSMS message |
| Section 201 | 3 | USITC institution, USTR hearing notice, the quartz proclamation with its annex |
| IEEPA | 6 | the reciprocal tariff order with Annexes I-III, the first China order, a short amendment, a CBP implementation notice, "Ending Certain Tariff Actions", a memorandum on exceptions |
| Section 338 | 4 | a duty on Canada with a 54k-character annex, the temporary suspension, CBP's message with its HTS list attached, a CBP error-dictionary update the rules hold in scope |
| Section 122, other, export controls | 3 | the surcharge (annexes printed as images in the FR), the beef proclamation, a BIS rule |

Seven are behind a "needs review" reason of the record of 2026-12-06. Each document's twin (a White House post and
its Federal Register printing are one act) is listed with it: 56 ids in all, none of which may enter the sealed
test sample.

**The reader** (`src/trade_risk_registry/official/reading.py`, prompt `reading-v1`):

- **Input.** The text the registry holds, as the rules read it (FR text, White House or CSMS page, each attached
  file's pdftotext), but with its lines kept, so tables stay tables. A header gives what the source publishes
  beside the text (title, agency, type, publication and signing dates, citation), never what the rules read.
- **Parts.** A document over 100,000 characters is read in parts. Each later part carries the first 40,000
  characters of the document, because the body is where an annex's role is said ("shall not apply to ... Annex
  II"; EO 14257's Annex II itself says its goods "are covered by the action"). It also carries the first 3,000
  characters of the attachment it continues (the list's heading and note). The answers are merged.
- **Answer.** One JSON object per part (`SCHEMA`): step, legal basis, countries (subject, exempt, all partners),
  goods as lists (role covered, exempt or removed, the chapter 99 heading it sits under, the words that say what
  the list does, every code as written), product, rates (number, what it applies to, sets, proposes or mentions),
  dates (kind, date, time, what), the documents it acts on, a note. Every value carries the words it was read from.
- **The check.** Every code, rate and date must be in the document's text: a code's digits with only dots or
  spaces between them and no digit on either side; a rate's number anywhere; a date in a form the rules read
  ("July 24, 2026", "Sept. 2, 2025"). A value not found is dropped and counted. Quotes are checked the way the
  verify agent checks them and are reported, not dropped.
- **Cache and ledger.** One file per part, keyed by the part's text, the model and the prompt's fingerprint
  (`pilot/cache/`). Every call goes to `pilot/ledger.jsonl` with its tokens and price, and no call is made once the
  ledger reaches the cap (USD 4.50 here; the brief allowed 5).
- **Model.** gemini-3.8-flash on Vertex AI's `us` endpoint, ADC, temperature 0, thinking LOW, structured output
  with the schema, at most 4 workers.
- **PDF readings.** These give the model the PDF as pages.
  - A Federal Register printing goes with the header alone.
  - A White House post goes with its text, and its attachment as the PDF.
  - The check reads the text the registry holds plus the PDF's text layer.
  - `--pages 9-18` cuts a printing to those pages (poppler's `pdfseparate` and `pdfunite`).
  - The 94-page call ran with the client's timeout raised to 900 s at run time. It took 17 s.

```bash
cd src/measure-registry
uv run python scripts/reading_pilot.py sample          # dev_pilot.txt (done; do not redraw)
export GOOGLE_CLOUD_PROJECT=...                         # the project in the repo's .env
uv run --with google-genai==2.32.0 python scripts/reading_pilot.py run
uv run --with google-genai==2.32.0 python scripts/reading_pilot.py pdf fr:2025-05930 fr:2026-03824 \
    wh:2026-07-to-facilitate-positive-adjustment-to-competition-from-import-76c57d30 \
    wh:2026-04-adjusting-imports-of-pharmaceuticals-and-pharmaceutical-ingr-5fab50de
uv run --with google-genai==2.32.0 python scripts/reading_pilot.py pdf fr:2026-03824 --pages 9-18
uv run python scripts/reading_pilot.py compare [--variant pdf]

# second round
uv run --with google-genai==2.32.0 python scripts/reading_pilot.py run --version v2 --cap 6.0   # the ledger is past 4.5
uv run python scripts/reading_pilot.py compare --variant v2
uv run python scripts/reading_pilot.py export --out <dir>/docs --only <doc_id> ...   # the text a labeller reads
uv run python scripts/reading_pilot.py labels --dir <dir> [--show]                   # labels beside v2, v1, rules
```

`run` defaults to `--version v4`; `--version v1`, `v2` or `v3` repeats an earlier round from its cache.

google-genai is layered on for the run (`--with`) and is not a dependency of the registry: its tests and image
are unchanged. `pilot/` (readings, ledger, downloaded PDFs, reports) is not in git.

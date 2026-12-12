# A model reads the official documents: one experiment

2026-12-06. Status: the experiment was scored once on 2026-12-09. Step 5 put the model's rates, countries and dates
into the record and the API on 2026-12-10 (below; not deployed). Not yet confirmed by the team. One experiment with a
rule fixed in advance
for what happens after it, like the LLM linker's (`src/api-service/tests/eval/links/README.md`). It runs in
`src/measure-registry` and touches neither the API nor the page, so it can run beside
[PLAN_VERIFY.md](PLAN_VERIFY.md) and [PLAN_LINKS.md](PLAN_LINKS.md). It changes no step of [PLAN_V2.md](PLAN_V2.md).

**In one sentence.** Measure whether a model reads an official document's goods, rates, dates and step better than
the registry's rules do, on documents labelled blind, and adopt it field by field only where it is clearly better
and every value it gives can be found in the document.

## Why

The official record is the product's backbone, and it is built by rules alone (`official/text.py`,
`official/classify.py`, `official/measures.py`). The record of 2026-12-06 (357 measures) shows where they stop:

| What the rules leave open | Numbers |
|---|---|
| Measures marked for review | 38: several start times in one document (13), decided with no start time read (11), ended by a broad act (9), goods only in shared documents (5), country unknown (3) |
| Duty rates | Read for 40 of 274 antidumping and countervailing cases, 10 of 16 Section 232 measures, 8 of 12 IEEPA measures, 5 of 11 Section 301 |
| Goods | Own HS headings for 7 of 16 Section 232 measures and 2 of 11 Section 301. The Section 338 annexes are images in the Federal Register; their goods came from CBP's lists (`7ce5fff`) |
| Start dates | Read for 173 of 274 antidumping and countervailing cases |
| Misreadings found by hand | "5 CFR 1320.13" read as a heading (`7ce5fff`); a sibling's codes lent through a shared document (`ed8a778`) |

Each of these was found by a person reading a document. A model can read every document; the question is whether
it reads them right.

## The experiment

**The unit is one document.** A document does not change once published, so a reading is made once and cached by the
document's hash, the model and the prompt's fingerprint. Point in time holds by construction: a reading uses the
document alone.

**What is read** (one JSON answer per document, every value with the words it was read from):

| Field | Values |
|---|---|
| Step | What the document does to its measure: starts an investigation, proposes, decides, sets or changes a start, suspends, ends, gives filing guidance, none of these |
| Legal basis and countries | The basis it invokes; the countries its duties fall on, "all partners", and the countries it exempts |
| Goods | HTS headings and subheadings, chapter 99 numbers, each as covered, exempt or removed; the product in words when no code is given |
| Rates | Each duty rate with what it applies to (a country, a product, a company for antidumping margins) |
| Dates | Start of duties, in-transit cutoff, hearing, comment deadline, the next determination due |
| Other documents | The measure or document it amends, suspends or ends |

**Inputs tried.**

1. The text the registry already holds (`raw/fr/text`, the White House and CSMS pages, the attachments' text).
2. For a document whose text says a graphic was omitted, or whose attachment is a scan: the PDF itself, read by the
   model as pages (multimodal).

**Models.** gemini-3.8-flash on Vertex AI (layer 3's quality profile), temperature 0; gemini-3.5-flash-lite as the
cheap variant. Structured output with the schema above.

**A check by code, before anything is scored or stored.** Every code, rate and date in an answer must appear in the
document: the code's digits in the text (dots and spaces ignored), the number of a rate, the date in any of the
forms the registry's rules know. A value that is not found is dropped and counted. This is the same rule as the
verify agent's quotes.

## Labels

- **Sample.** About 200 in-scope documents, drawn by source and legal basis so that the rare kinds are present
  (presidential actions with annexes, Section 232 and 301 notices, CBP messages, antidumping determinations and
  orders), plus every document behind a "needs review" reason. 120 for development, 80 sealed for the test.
- **Who.** Blind Opus subagents with a written guideline, two per document on the test set; they see the document,
  never the rules' output or the model's. Disagreements are settled by a third reading.
- **Kept** in `src/measure-registry/tests/eval/reading/`, with the guideline and the frozen documents' hashes.

## What is measured

Per field, on the test set, for the rules and for each model variant:

- precision and recall of the values against the labels;
- values the model adds where the rules have none, and how many are right;
- values where model and rules disagree, and who is right;
- the share of the model's values the code check dropped;
- cost and time per document.

## The rule for adopting, fixed now

A field is adopted from the model only when, on the sealed test set, scored once:

1. the precision of its checked values is at least 0.95 (the record is what the user acts on), and
2. its recall is at least 10 points above the rules'.

For dates the precision asked is 0.90. The user decided this on 2026-12-09, on the development set's numbers and
before the test was opened: there, the chosen reading (reading-v4) gave dates at precision 0.92 and recall 0.91, the
rules 0.80 and 0.26. A model's date is never served in place of a rule's (below): it is stored beside it and marked.

A field that fails stays with the rules, and the experiment's numbers go in the registry's README. Nothing in
between: no hand-tuned mix per document kind after the test is read.

**Result (2026-12-09, the test scored once; account in
`src/measure-registry/tests/eval/reading/PILOT.md`).** reading-v4 on 80 test documents: rates P 1.00 R 0.97 (rules
0.34) and the countries a measure falls on P 0.96 R 1.00 (rules 0.24) meet the rule and are adopted. Dates do not
(P 0.897 of the 0.90 asked, R 0.91 against the rules' 0.25), nor all partners, exempt countries or codes. The user
decided the same day, after the test, to take the model's dates as well: a decision against the rule, not a pass of
it. Step 5 (rates, subject countries and dates into the build) was put off by the user the same day: it needs the
1,200 in-scope documents read first, about USD 28. The experiment ends here; nothing in the build or the product
changes, and the reader, its check and the 200 labels stay for a later start. The user restarted step 5 the same
evening (below, "Step 5, built").

## If a field is adopted

- `registry official-build` gains a reading step: documents with no cached reading are read, and the cache lives in
  `<data>/official/readings/` beside the raw files.
- A model's value never replaces a rule's value silently. It is stored beside it with `read_by: "model"`, the model
  and prompt fingerprint and the words it was read from; where both exist and differ, the measure is marked for
  review and the rule's value is served.
- The API passes `read_by` on, and the page marks such a value "read by a model".
- The labelled documents become a test that runs with every prompt or model change.

### Step 5, built, read and served (2026-12-09 and 10; not deployed)

The build side, with no new model call (`src/measure-registry/src/trade_risk_registry/official/readings.py`; the
registry README has the detail):

- **Cache.** `<data>/official/readings/cache/`, one file per part, keyed as the pilot keyed it.
  `registry official-read --seed-from tests/eval/reading/pilot/cache` copies the 200 labelled documents' reading-v4
  answers.
- **Reading.** `registry official-read` reads the documents in scope that the cache lacks, newest first, at most 4
  calls at a time.
  - It needs a cap: `--cap` USD for the run, `--daily-cap` for the UTC day, counted on
    `<data>/official/readings/ledger.jsonl`. `--dry-run` prices a scope.
  - A public-inspection filing waits for its Federal Register printing, so that a document is read once.
  - `official-pull --read-daily-cap USD` does the same after each pull of the live loop. It is off by default.
- **Merge.** `official-build` merges what the cache holds, with no network and no credentials. With no readings its
  tables are byte for byte what they were (proved on a copy of the archive, 2026-12-09).
- **Counting and the test.** A reading's values are counted as the scorer counted them (a test compares them). A
  test pins reading-v4's fingerprint: a change to the reader fails it, and the development documents must then be
  read and scored again.
- **On each measure: `read`.** Nothing that reads the rules' fields changes. Per document and field:
  - where the rules read nothing, the model's values are `added`, marked `read_by: "model"`, each with its
    document and words;
  - where the rules read other values, the rules' stand, the model's are `held`, and the measure is marked in
    `read.review`, not in `needs_review`;
  - a value the rules hold too `agrees`.
- **Which documents a field draws on.** The same as the rules' fields: rates from the own documents of decided acts,
  countries from the root act (an AD/CVD case keeps its case number's country), dates from every document. Other
  documents' values are `elsewhere`: a proposal's rates, a preliminary determination's margins, a CBP message's
  countries. An AD/CVD case takes rates only from acts that are its alone: a notice shared by several cases (AD and
  CVD orders in one notice, several countries' orders) lists each case's rates without saying whose. The hand
  check found this (5 of 15 sampled AD/CVD rates were the companion case's). A measure the rules read as reaching
  every partner keeps that reach: the countries a model reads in it are held. A proclamation names partners for
  other reasons (exemptions that end, rates of their own, exemptions: the Section 122 surcharge's exempt partners
  were read as subject). This was found when the API showed them (5 measures, 88 countries). A document an AD/CVD
  case shares with other cases gives it only the dates that are not plainly another case's, by the model's words for
  each (`readings.Case`): a start or end naming only the other kind (an order notice states both cases' provisional
  periods), or a day naming only another case's country. Found on the page (2026-12-10): 104 dates on 62 cases,
  none still ahead.

**The reading (2026-12-09).** The user chose the full scope and a cap of USD 26.

- **What was read.** 1,026 documents (1,029 calls) on Vertex AI's `us` endpoint, 4 at a time, in about 40 minutes:
  no failure, no refusal. USD 22.88 on the ledger (the estimate was 24.02; real calls cost about 95% of it). The
  pilot's 199 readings were reused, and 3 public-inspection filings wait for their printing.
- **Where the cache is.** It was read into a staging folder, `data/official_staging/readings/` (gitignored), while
  another agent built and scored against `data/official`. It was copied into `data/official/readings/` on
  2026-12-10 (below).
- **In the record.** 1,225 of 1,228 documents read, 116 values dropped by the check, 354 of 357 measures with a
  reading. With the merge rules above (record rebuilt on 2026-12-10 with the third, for a shared notice's dates;
  4,070 dates before it):

  | Field | Measures added to | Of which had none | Values added | Measures for review |
  |---|---|---|---|---|
  | rates | 133 | 126 | 327 | 50 |
  | countries | 23 | 23 | 156 | 2 |
  | dates (the user's decision against the rule) | 301 | 12 | 3,966 | 209 |

  Rates are almost all AD/CVD margins and subsidy rates, which the rules do not read (131 of 133 measures; 318 of the
  327 values are one company's). Countries are mostly export controls (20 of 23), which have none from the rules.
  Dates are mostly AD/CVD schedules: comment and brief deadlines, hearings, the ITC's steps (`other`), applicable
  dates (`effective`; on an initiation notice that is the notice's date, not a start of duties).
- **Hand check.** Values from documents outside the 200 labelled ones, checked against the text:
  - **Rates.** In the first draw (6 cases), every value matched its table, but 5 of 15 belonged to the companion
    case, through joint AD and CVD order notices. Hence the AD/CVD rule above. After it, 21 distinct rates on 13
    cases were all right, each on its own case.
  - **Countries.** 28 values on 8 measures: 26 right, 2 doubtful (the UAE in an export rule that may exclude it;
    "the Maduro regime" read as Venezuela).
  - **Dates.** 18 values on 6 measures, all right. One case's 40 dates were traced to its 10 documents: all the
    case's own schedule. One wrong year is the notice's own typo.
- **If the consumers read these values (they do not).** Counted on the record of 2026-12-10 (a scratch script
  reading what each consumer reads):
  - Matching: 23 measures would gain countries (156); none of them matches a lane today.
  - `next_date`: 49 measures' next date would change; 20 of them have none today.
  - Alerts: 551 document-measure pairs would set a start ahead that the rules do not see, on 253 measures (most are
    AD/CVD applicable dates a day after printing). 4 CBP messages would name countries.
  - The linker: 279 decided documents on 206 measures would gain rates, 481 of them a rate no measure sets today.
    100 documents would gain countries.
  - Settlement: 27 decided documents on 26 measures that state no rule rate would give Q3 one. 94 measures with
    no start would get one for Q2.

**Served (2026-12-10).** The user's decision: this release is display only for all three fields.

- **The record.** The staged cache was copied into `data/official/readings/` (6.5 MB), and `registry
  official-build` rebuilt the record from the same raw files, with no new pull. Every rules-built field is identical
  to the record before the readings, which the base rates and the tested news model were built on:
  - `documents.parquet` is the same file, byte for byte;
  - `measures.parquet` keeps its 49 columns unchanged and gains `read`;
  - each `measures.json` row is the same with `read` left out;
  - the manifest differs only in its times, its code version and `readings`.

  The record before is kept in `data/official_staging/record-before-readings/`.
- **The API.** `official.read_shown` shapes each measure's block for the pages, as it stood at the view's time
  (only documents public by then count):
  - rates and countries: the `added` values, with their document and words;
  - dates: what a reader plans by, not the whole list. `ahead` holds every kind from the view's day on (none once
    the measure has ended); `starts` (effective, in-transit cutoff) and `ends` hold those before that day; `more`
    counts the rest, mostly past deadlines and the ITC's steps;
  - `review`: the fields where the rules' values stand against the model's.
- **Where `read` appears.**
  - `GET /v2/official`, the list and one measure. The record's own block, with `held` and `elsewhere`, stays in
    `measures.json`.
  - `POST /v2/official`. A row of AD/CVD cases has one merged block, each value naming its case.
  - `POST /v2/official/alerts`, as of the alert's moment.
  - The cards' `official.links`.
  - Check a report's measures. The agent's tools are not given it: its instructions, tools and fingerprint are
    unchanged.
- **Read by nothing else.** `src/api-service/tests/test_official_read.py` runs the same record with and without
  the readings through matching, the measures page, alerts, next dates, the linker, forecasts and their
  settlement. All of them are the same except for the `read` fields.
- **The hand-over** for the page: [HANDOVER_READING.md](HANDOVER_READING.md): the fields, the endpoints, a real
  example, which date kinds to show, the counts and the two doubtful country readings.
- **To deploy (not done).**
  - The cache: copy `data/official/readings/` into the data volume (`<data>/official/readings/`). The hourly
    `official-live` build merges it offline, and the API serves `read` from the new `measures.json`. Both images
    need the new code.
  - To read new documents as they come: `google-genai==2.32.0` in the registry's image (it is no dependency today),
    Application Default Credentials and `GOOGLE_CLOUD_PROJECT` in `official-live` (as `data-processor-layer3` has
    them), and `--read-daily-cap 1` added to its command. About two documents a day, USD 0.05; the busiest of the
    last 90 days would have cost about 0.50, and prices double on 2027-01-01.
  - Without these, the live loop builds as before, merges what the cache holds, and later documents have no
    reading.

## Cost

- A document is about 3,000 tokens at the median and 9,000 at the 90th percentile; a few annexes are far longer and
  are read in parts. About USD 0.01 to 0.03 a document at today's price ($1.50 and $7.50 per million tokens for
  gemini-3.8-flash; prices double on 2027-01-01).
- The experiment: about 200 documents, three or four variants: under USD 30. Budget USD 40.
- If adopted: the 1,305 in-scope documents once, about USD 25; then about ten new documents a day, cents.
- Vertex AI allows the project about 6,700 calls a day, shared with layer 3 and the verify agent.

## Steps

| Step | What | Done when |
|---|---|---|
| 1 | The sample, the guideline, the labels | 200 documents labelled, the test set sealed, hashes frozen |
| 2 | The reader: prompt, schema, the code check, the cache | Runs on the development set; unit tests for the check |
| 3 | Tuning on the development set | One variant chosen, written down before the test is opened |
| 4 | The test, once | The table above in the registry's README; the adoption rule applied per field |
| 5 | Only for adopted fields: the build step, `read_by`, the page's mark | Registry and API tests; the record rebuilt |

## Not in this experiment

- Whether a measure covers one user's goods (a judgment per user and measure, not per document): a second
  experiment, after this one.
- The grouping of documents into measures (`official/measures.py`).
- Any change to the antidumping forecast (Q2) or to the linker.

## To confirm

1. The adoption rule (precision 0.95, recall plus 10 points, per field).
2. That a model's value is stored beside the rule's and never replaces it.
3. The budget (USD 40) and who runs it: a new agent on `src/measure-registry`, on the same branch.

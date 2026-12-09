# A model reads the official documents: one experiment

2026-12-06. Status: draft, not started, not yet confirmed by the team. One experiment with a rule fixed in advance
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
changes, and the reader, its check and the 200 labels stay for a later start.

## If a field is adopted

- `registry official-build` gains a reading step: documents with no cached reading are read, and the cache lives in
  `<data>/official/readings/` beside the raw files.
- A model's value never replaces a rule's value silently. It is stored beside it with `read_by: "model"`, the model
  and prompt fingerprint and the words it was read from; where both exist and differ, the measure is marked for
  review and the rule's value is served.
- The API passes `read_by` on, and the page marks such a value "read by a model".
- The labelled documents become a test that runs with every prompt or model change.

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

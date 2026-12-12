# Check a report: the verify agent

2026-12-06. Status: draft, not yet confirmed by the team; built and measured on `feat/official-verification`,
committed and pushed (2026-12-09), not deployed (see "Status of the build" at the end). The user settled the open
questions on 2026-12-07 and kept that day's additions (measures a run opened, the card link, the check in
containers) as built on 2026-12-09 ("Confirmed"). It follows [PLAN_V2.md](PLAN_V2.md) and changes none of its steps. Two other lines can run
beside it: [PLAN_READING.md](PLAN_READING.md) (a model reads the official documents) and
[PLAN_LINKS.md](PLAN_LINKS.md) (links stored once, from the LLM linker).

**In one sentence.** The user gives a news report, as a link or as pasted text, and gets back a short checked answer:
which official US measure the report is about, where that measure stands, whether the rate, the date and the stage
the report gives agree with the official record, or that nothing official stands behind it yet.

## Why

| What was measured | Numbers | Where |
|---|---|---|
| Most news about US measures has nothing official behind it | 73% to 81% of the storylines about US measures link to no measure | step 6's replay cache; `tests/eval/links/README.md` |
| A model tells which measure a report is about better than the rules | Storyline pairs on two test sets: precision 0.91 and 0.87, recall 0.86 and 0.80, against the rules' 0.71 / 0.69 and 0.67 / 0.77 | `tests/eval/links/README.md` |
| The page only knows the news it collected, for 7 days | `config.LIVE_DAYS = 7`; a headline the user saw elsewhere, or last month, cannot be looked up | `src/api-service` |
| The record's fields are not the whole document | Goods in an image annex, exemptions and conditions are in the text, not in `measures.json` | `7ce5fff`, `ed8a778` |

"Verify" is the first of the three things PLAN_V2 says the news is for. Today the page does it only for the reports
it happens to hold, with the rule linker, and it cannot compare what a report says with what the document says.

**Why an agent and not one more model call.** The task has steps whose number is not known in advance: read the
report, look for candidate measures, search again when the first candidates do not hold what the report names (8 of
the LLM linker's 18 missed pairs were never shortlisted), open a document when the record's fields do not answer.
A loop with a few read-only tools does this; a fixed call cannot. The loop stays small: it is our own code on the
Gemini calls we already make, not a framework.

## What the user gets

One page, `/verify`: a field for a link, a box for pasted text, and the answer as a short report.

| Verdict | When | What the page shows |
|---|---|---|
| **Official** | The report is about one or more measures in the record | Each measure: its stage, its documents with their dates, the next official date. Then a comparison, line by line: the rate, the start date and the stage as the report gives them, beside what the record holds, marked "agrees" or "differs" |
| **Reported only** | The report names a specific US measure of a kind the record holds, and no document exists | "No official document yet", the report's claims quoted as claims, which document would come first for this kind of measure, and the sentence of history the cards use (k of n reports like this got an official document within 90 days) |
| **Outside the record** | A US measure of a kind the record does not hold (OFAC designations, FDA or USDA import rules, FCC lists, visa rules) | That the record cannot confirm or deny it, and where such a measure is published |
| **Not a US measure** | Another government's measure | The same, in one line |
| **No specific measure** | Tariffs in general, commentary, forecasts | That there is nothing to check, and why |
| **Not finished** | The run reached a limit before an accepted answer (added while building) | The measures the rule linker gives, marked as such; or that the check did not finish |

Every answer also carries:

- the evidence: the words of the report that tie it to the measure, and the official documents, as links;
- "How this was checked": the steps the agent took (what it searched, which documents it opened);
- the label "Read by a model. Check the document before acting."

The answer is assembled by code from the record and from quotes that were checked. The model's own sentence of
reasoning is shown only inside "How this was checked". No probability is shown.

## How it works

```
link or text
   │
   ▼
1. The report      a report already in our feed: its stored reading, no fetch.
                   a link: one guarded fetch of the page, then its text. pasted text: as given.
   ▼
2. The agent       gemini-3.8-flash on Vertex AI, temperature 0, a loop of at most 8 turns.
   (tools,         find_candidates   the model hands in its reading of the report (who acts, on whom, legal basis,
    read-only)                       goods, rate, date, stage); rules return up to 12 candidate measures
                   search_measures   words, legal basis, country: more measures from the record
                   get_measure       one measure: stage, dates, rates, headings, its documents
                   read_document     passages of one official document's text
                   finish            the answer, in a fixed form
   ▼
3. Checks, by code every measure id is in the record and was shown to the model; every quote from the report is in
                   the report; every quote from a document is in that document. A failed check goes back to the
                   model once; what still fails is dropped and counted.
   ▼
4. The answer      built by code: the verdict, the measures' facts from the record, the comparison of rate, date and
                   stage (the report's side from the model with its quote, the record's side from `measures.json`),
                   the history sentence from `seed/base_rates.json`, the trail.
```

- **The linking rule is the labellers' guideline.** The agent's instructions hold the labellers' part of
  `tests/eval/links/GUIDELINE.md`: evidence in the report itself, never timing or context. A test keeps the two
  copies equal.
- **Candidates.** `official.score` with the five rules that drop a measure for want of evidence switched off, score
  0 or more, the best 12: the LLM linker's shortlist. It runs with its own switches and never touches the served
  linker's.
- **Point in time.** A run reads the record as it stands when asked, and stores the record's build with the answer.
  For evaluation the same code runs with the record as of a past time.
- **The harness** (`trade_risk_api/agent/`): the loop, the tool registry, the cost ledger and the trace. It knows
  nothing about trade. The verify task (`v2/verify.py`) is its first user; the brief for an alert (below) would be
  the second.

## Guardrails

| Risk | What is done |
|---|---|
| The model invents a measure, a document or a quote | The checks of step 3. Facts shown about a measure come from the record, never from the model |
| The page a user links to is hostile (instructions hidden in its text) | The tools only read our own record. The text is passed as data. The answer's wording is built by code |
| A link that points inside our network | Only http and https on ports 80 and 443; every address the name resolves to must be public, the connection is made to the address that was checked, and each redirect is checked again; 2 MB, 10 seconds |
| A site that refuses robots | robots.txt is honoured with the processor's user agent; when the page cannot be read the user is asked to paste the text |
| Cost and quota (Vertex AI allows about 6,700 calls a day for the project, shared with layer 3) | At most 8 turns and USD 0.25 a run; a daily cap for verify of its own (USD 3 and 200 runs by default), on disk; two runs at a time; the same link or text asked again within 6 hours gets the stored answer |
| A slow answer (10 to 60 seconds) | The run is a job: the page posts, then polls, and shows the steps as they happen. Runs are stored, so an answer can be opened again by its link |
| Privacy | A run stores the link, or for a pasted text its title, length and hash, the steps and the answer; nothing about the user. A pasted text is never written to disk (2026-12-07). The text goes to Vertex AI, as the profile assistant's does |

## Steps

| Step | What | Done when |
|---|---|---|
| 1 | **The harness.** `agent/`: loop, tools, Gemini on Vertex AI behind a small interface, cost ledger, trace | Unit tests with a scripted model: tool calls, a tool that fails, the turn cap, the cost cap |
| 2 | **The verify task.** `v2/verify.py`: the instructions, the four record tools, `finish`, the checks, the answer; a command line (`scripts/verify.py`) | A run on a labelled report gives a checked answer; unit tests for each check and each verdict |
| 3 | **Measured.** `scripts/verify_eval.py` on the links labels: which measures (precision and recall, per report and per storyline, beside the rule linker and the LLM linker), the verdict against the labels' `none` reasons, steps, cost and time per run | Developed on `tune`, `dev` and `dev2`; `test` and `test2` scored once, logged |
| 4 | **Any report.** The guarded fetch, the page's text, pasted text, and the model's own reading of the report | Unit tests for the address rules and the extraction; a hand check on about 15 live links |
| 5 | **Served.** `POST /v2/verify`, `GET /v2/verify/{id}`, the job runner, the run store, the caps | API tests; a run from the page end to end |
| 6 | **The page.** `/verify` in the dock, the answer as a report, the trail | Web tests and a look in the browser |

**Version V7** when step 6 is done (PLAN_V2 ends at V6).

## How it is judged

- **Which measure.** Precision and recall over report links and storyline pairs, as `links_llm.py` reports them, with
  the record as of each report's own time. To keep: precision at least 0.85 on both test sets and recall not below
  the LLM linker's by more than 0.03.
  - Precision below 0.85: the answer names measures only when the rule linker agrees, and the page says so.
  - Precision met, recall short: the agent stays as it is, the shortfall is stated in the status below, and links
    that are stored ([PLAN_LINKS.md](PLAN_LINKS.md)) come from the LLM linker, not from this agent. (This line was
    added on 2026-12-06, after the development run and before the test sets were opened. The first draft had one
    consequence for both failures. On development the agent turned out the more careful of the two, precision 0.93
    against the LLM linker's 0.89 and recall 0.83 against 0.86 over report links, so narrowing it to the rule
    linker's links would only lose more.)
- **The verdict.** On the storylines whose labels are all empty, agreement with the labelled reason
  (`not_in_record`, `not_yet_official`, `no_specific_measure`).
- **The comparison of rate, date and stage** has no labels. A hand check of 30 answers, counted in
  `tests/eval/verify/README.md`: a "differs" that is wrong is the costly error, so the line is shown only if at least
  9 in 10 are right.
- **Cost and time** per run, and how many runs used a tool beyond the first candidates.

A caution carried over from the linker: the labels are Claude subagents' readings of the same guideline the model
gets.

## Cost

- A turn sends about 5,000 to 9,000 tokens (instructions, report, candidates, what the tools returned) and gets about
  150 back: USD 0.01 to 0.02 at today's price ($1.50 and $7.50 per million tokens; prices double on 2027-01-01).
  A run of two to four turns: about USD 0.02 to 0.06.
- Building and measuring: at most USD 100, all on Vertex AI, counted in the ledger and reported in the status below.

## Later, not in this plan

- **The brief for an alert.** When the record raises an alert (`v2/record_alerts.py`), the same harness reads the
  new document and writes "what changed, for your goods": needs alerts stored and a supplier country in the profile.
- **Checking the "Unconfirmed news" list by itself.** Each reported-only storyline of the first page is run once
  and the card carries the answer. Cheap once [PLAN_LINKS.md](PLAN_LINKS.md) stores links.
- **A live search of the Federal Register** as a fifth tool, for documents the hourly record has not read yet.
- **Other countries' measures.** The record is US only.

## Confirmed

The user, 2026-12-07, on the questions this section listed:

1. **The verdicts and their wording**: as built, the sixth ("Not finished") included, and the model's own reason
   shown, marked as the model's.
2. **The comparison of rate, date and stage**: shown.
3. **The daily caps** stay at USD 3 and 200 runs. **A pasted text is not stored**: a run keeps its title, its length
   and its hash (for the reuse of an answer within 6 hours), and holds the text in memory only until the run has read
   it. Built the same day; a run written before then may still hold its text on disk, and the API no longer serves it.
4. **A "Check this report" link** on a card of "Unconfirmed news", to `/verify?report=<id>`: wanted.
5. **The judging rule's second consequence** (precision met, recall short: the agent stays, stored links come from
   the LLM linker), added before the test sets were opened: accepted.

The user, 2026-12-09, on the three points the additions of 2026-12-07 left open: all kept as built.

6. **"Measures the check looked at"**: the row and its wording as built.
7. **The card link** on every card about a US measure, not only on the cards of "Unconfirmed news".
8. **The `/verify` volume** stays written as root by the API container; the API does not run as the host's user.
   A command-line run pointed at the same folder (`API_VERIFY_DIR`) needs the folder's owner changed first.

## Status of the build

2026-12-06, updated 2026-12-07 and 2026-12-09. Steps 1 to 6 are built on `feat/official-verification`, committed
and pushed (2026-12-09), not deployed; the additions of 2026-12-07 below were kept as built ("Confirmed", 6 to 8).
The full account of
what was measured is
[tests/eval/verify/README.md](../../src/api-service/tests/eval/verify/README.md); how the code is laid out is in
the API's README ("Check a report").

| Step | Built | Checked by |
|---|---|---|
| 1. The harness | `trade_risk_api/agent/`: `loop.py`, `gemini.py`, `ledger.py` | 15 unit tests with a scripted model |
| 2. The verify task | `v2/verify.py`, `v2/verify_prompt.py`, `v2/official_docs.py`, `scripts/verify.py` | 25 unit tests: each check, each verdict, the comparison, the measures a run opened |
| 3. Measured | `scripts/verify_eval.py`; the development sets; `test` and `test2` run once (`tests/eval/verify/TEST_OPENED.jsonl`) | See "Judged" below |
| 4. Any report | `agent/fetch.py`; the model's own reading of a page or a pasted text | 38 unit tests of the address rules and the extraction; 84 of 90 real pages fetched; 15 live links by hand |
| 5. Served | `v2/verify_runs.py`, `v2/verify_routes.py`; the compose volume `<data>/verify` | 14 unit tests; runs started from the page; run in containers (2026-12-07) |
| 6. The page | `/verify`, in the dock ("Check a report"); a "Check this report" link on the feed's cards | 13 web tests and one for the card's link; looked at in a browser at 1280 and 390 px, light and dark |

On 2026-12-07 the API's whole suite passes (543 tests, 2 skipped) and the web app's (84).

**Judged, by the rule above.**

| | test | test2 |
|---|---|---|
| Precision, report links (at least 0.85) | 0.96: met | 0.92: met |
| Precision, storyline pairs | 0.97: met | 0.93: met |
| Recall against the LLM linker, storyline pairs (not more than 0.03 below) | 0.88 against 0.84: met | 0.81 against 0.77: met |
| Recall against the LLM linker, report links | 0.78 against 0.87: **short by 0.09** | 0.74 against 0.77: met |

- **Which measure.** Precision is met. Recall is short in one cell of four, so the second consequence applies: the
  agent stays as it is for checking one report, and stored links ([PLAN_LINKS.md](PLAN_LINKS.md)) come from the LLM
  linker. The shortfall has one main cause: for a report of a plan to change a measure that exists (a "phase two"
  of the chip tariffs), the labels link the measure and the agent answers "reported only".
- **The verdict.** Official or not is right for 91% and 86% of the test reports. On storylines labelled with no
  measure the kind of "not" agrees for 82% and 78%.
- **The comparison of rate, date and stage.** Three hand checks of 30: 27, then 28, then 30 right. Each met the bar
  of 9 in 10, so the line is shown. The first two each found a rule to correct: a report of a new step on a
  measure was being called a difference. No "differs" is left on the labelled sets, so that outcome is the least
  tested.
- **Cost and time.** USD 0.021 and 7 seconds a run from a stored reading (2.2 model calls); about USD 0.036 and 15
  seconds from a fetched page. 44% of the test runs searched the record beyond the first candidates, 33% opened a
  measure and 10% read a document.

**What changed from the plan as first written.**

- **The endpoint.** The agent calls Vertex AI's `us` multi-region endpoint, not `global`. On 2026-12-06 `global`
  took 2 to 68 seconds a call, with gateway timeouts; `us` took 1.4 to 3.5. It costs 10% more.
- **A sixth verdict**, "not finished", for a run that reaches a limit. It did not occur in 957 evaluation runs.
- **The judging rule** got a second consequence before the test sets were opened (see "How it is judged").
- **A feed report layer 3 read as not about a US measure** is answered from that reading, with no model call.
- **The search tool** answers twice in a run. A model that finds nothing kept trying other words.
- **An old report.** The comparison reads the record as it stood on the report's day too, so a report older than
  the step the record holds is not told it differs.

**Added on 2026-12-07** (the instructions and tools are unchanged, fingerprint `75393ac6f049`).

- **Measures the check looked at.** A reported-only answer lists the measures the run opened (its `get_measure`
  steps, which now carry the measure's id), each with the record's facts, under fixed words: the check opened them
  and tied the report to none; if the report is about a new step on one of them, the measure is official and the
  step is not yet. Code builds it from the run's steps; no model call. From the cache: on the test sets 23 of 51
  reported-only answers list one or two measures, 18 of the 28 listed are the labelled measure, and they hold 18 of
  the 23 links those answers missed (test 13 of 15 listed are labelled, test2 5 of 13; development 3 of 3, in 3 of
  108 answers). With the other verdicts none of the 38 measures runs opened was labelled, so it is not shown there.
  The sets were read before, so the figures describe the list; they do not test it.
- **"Check this report" on the feed's cards** ("Confirmed", 4 and 7): in a card's footer, to `/verify?report=<id>`, with
  the report the card stands for, or the one matched to the reader when that one is not about a US measure. It is on
  every card about a US measure (those that carry the official record's block): the cards of "Unconfirmed news", as
  confirmed, and also those linked to a measure, as the brief for the day asked ("each card of the feed"). Not on a
  disruption or another government's measure, which the check answers from our reading alone.
- **Containers.** The API and the web app ran under compose (`app` profile, a project of its own beside a running
  stack). The API writes its runs and ledger to the `/verify` volume (as root: the files are root's on the host),
  the ADC file reaches it through the read-only gcloud mount, and three checks ran end to end through the web app's
  nginx: a feed report by its id, the same from a card's link in a browser, and a fetched link (a Korea Times report
  of a "targeted" semiconductor tariff policy: reported only, with the Section 232 semiconductor measure under
  "Measures the check looked at"). After a restart the day's runs and cost came back from the ledger, and the same
  report asked again got the stored answer. USD 0.08.

**What is not done.**

- **Not deployed.** The live deployment needs `API_VERIFY_DIR` on a writable volume and the API's
  service account allowed to call Vertex AI in `us`. On Kubernetes, with several API pods, that volume is one Cloud
  Storage bucket every pod mounts (2026-12-11): a check started on one pod is polled on another. The folder's files
  have one writer each and nothing is appended to (`v2/verify_runs.py`), so the daily cap and the reuse of an answer
  hold across the pods.
- **The answers are not always the same twice.** On stored readings the measures were the same for 102 of 102
  reports asked again. On fetched pages they were the same for 13 of 15.
- **The model naming the existing measure beside "no document yet for this step"**, which would close most of the
  recall gap. It changes the answer's form and the instructions, so it needs new labelled storylines: all five sets
  are read. The list of the measures a run opened (above) is the part of it that needs neither.

**Spend.** About USD 28.48 of the 100, all on Vertex AI: 15.34 on the development sets, 9.15 on the two test sets,
2.17 on asking 102 reports twice, 1.16 on the page and the live links, about 0.60 before the ledger existed, 0.08 on
the check in containers.

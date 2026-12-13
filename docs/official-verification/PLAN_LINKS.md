# Links stored once, from the LLM linker

2026-12-06. **Status (2026-12-13): steps 1 to 5 are built and tested, the re-links were checked with paid
calls (USD 1.69: the built job holds the rule on both test sets), and the job is switched on on the pipeline VM
since 2026-12-13 05:20 UTC, on the user's word.** The API on Kubernetes reads the stored links once this branch is
merged into `milestone5`. Step 6 waits for a decision: see
[Built](#built-2026-12-12) below. It is the step
[PLAN_V2.md](PLAN_V2.md) left open under step 6 ("whether to build that step is open").

**In one sentence.** Each report about a US measure is linked once, by the rule shortlist and one Gemini call, and
the answer is stored; every page reads the stored links instead of running the rule linker on each request.

## The decision

The rule was said before the test sets were read: switch if "which measure" reaches a precision of 0.8 with recall no
lower than the rules'. Both test sets pass it (`src/api-service/tests/eval/links/README.md`, scored once):

| Set | LLM linker, P / R | Rule linker, P / R |
|---|---|---|
| test (60 storylines), later reading | 0.91 / 0.86 | 0.71 / 0.69 |
| test2 (60 storylines), later reading | 0.87 / 0.80 | 0.67 / 0.77 |
| test, as of each report's own time | 0.90 / 0.84 | 0.70 / 0.72 |
| test2, as of each report's own time | 0.87 / 0.77 | 0.65 / 0.71 |

So the recommendation is to build it. Linking is what "Your measures", the alerts' news, the unconfirmed list and
the forecasts all rest on, and three in ten of the rule linker's links are wrong.

One caution stays: the labels are Claude subagents' readings of the same guideline the model gets. Step 5 below is
the check that does not share it.

Added 2026-12-06, after the verify agent was measured on the same two test sets
(`src/api-service/tests/eval/verify/README.md`). Over single reports the agent is as precise as the LLM linker on
test and more precise on test2 (0.96 and 0.92 against 0.96 and 0.86), but it links fewer reports (recall 0.78 and
0.74 against 0.87 and 0.77), and a report costs three to four times as much (USD 0.021 against 0.006 to 0.007). So
the links stored here stay the LLM linker's, which is what PLAN_VERIFY's rule says for that outcome.

## Steps

The design is the one in the links README ("What storing links would take"); this is its order of work.

| Step | What | Done when |
|---|---|---|
| 1 | **Into the package.** The shortlist and the call move from `scripts/links_llm.py` into `trade_risk_api/v2/`, with the instructions as package text. The shortlist takes its switches as an argument and no longer changes `official.OPT` (the verify agent already needs this) | The script imports them; its cached answers reproduce the README's tables with no new call |
| 2 | **The linking job.** Hourly, in the API image, beside `forecast-live`: for each new US-policy report the shortlist against the current record, one call, one appended line in `<data>/links/<day>.jsonl` (report id, hash of the fields read, time, record build, candidates, answer, evidence, model and prompt fingerprint, tokens). A report with no candidate gets a line and no call | A day of the backfill linked twice gives the same lines; a failed call is retried on the next run |
| 3 | **Re-linking.** When a record build gains a measure, or a measure its first document, the reports of the last 90 days whose shortlist gains a candidate are asked again; a new line, the old one kept | Replay of the fitting weeks: the "then" reading of the README is reproduced |
| 4 | **Reading.** `official.link(reports, data, as_of)` returns, per report, the latest stored line linked by `as_of`, and the rules' answer for a report with no line. Callers keep their signature. Each link says where it came from (`by: "model"` or `"rules"`) | The API's tests pass with an empty store (rules) and with a store; the page shows the same links on every reload |
| 5 | **Watching it.** Per day: reports asked, share with no candidate, share linked, cost; an alert outside the backfill's range. Each week 30 stored links are drawn for a hand check by a person, counted in the README | A week of live links checked by hand: at least 8 in 10 right, or the reading step falls back to the rules |
| 6 | **The backfill and what was fitted on rule links.** The 16 backfill weeks are linked once (17,220 reports). Q1's base rates and the news model's weights are fitted again on the fitting weeks only; the sealed test period stays closed | `seed/base_rates.json` and `seed/news_model.json` rebuilt, their versions changed |
| 7 | **Deployed**, with the job as a compose service of profile `live` | Links on the VM come from the store |

## Built (2026-12-12)

On branch `feat/stored-links` (from `fix/official-rates`). With `API_LINKS_JOB` unset, which is the default, nothing
is asked, nothing is spent and every report is linked by the rules as before.

| Step | Built | Checked |
|---|---|---|
| 1 | `trade_risk_api/v2/links.py` holds the call: the adapter, the report and the candidates as text, the reading of an answer. The guideline is `verify_prompt.GUIDELINE` (already a checked copy) and the shortlist is `verify.shortlist` (it passes its switches to `official.score`, so `official.OPT` is not touched). `scripts/links_llm.py` imports them | The text sent has the experiment's key for every one of its 787 calls on arrival, on all five label sets, and the script reproduces the tuning table from its cache with no call (own 0.90 / 0.85, later 0.95 / 0.86) |
| 2 | `links.run`, the first step of `forecast-live`'s loop (`forecast watch`), so the freeze and the settlement of a run read what it stored. One line per answer in `<data>/links/lines/<day>.jsonl`; the reports it read in `reports/<day>.jsonl`; cost in `ledger.jsonl`. A report with no candidate gets a line and no call | Tests: a second run asks nothing and writes nothing; a failed call leaves no line and the next run asks; an answer that cannot be read is asked once more |
| 3 | A report asked before is asked again when its shortlist holds a candidate none of its answers was shown, for 90 days (`API_LINKS_DAYS`). It is read as the record stood when that candidate got its first document | Replayed over test and test2 with the experiment's cached answers (no call): the "then" reading through `official.link` is the README's, 0.90 / 0.84 and 0.87 / 0.77 (rules 0.70 / 0.72 and 0.65 / 0.71). The re-asks themselves were not in the cache. **Paid check, 2026-12-13** (231 calls, USD 1.69; `scripts/links_llm.py store`): on the "later" reading, the one a settlement uses, 0.91 / 0.83 on test and 0.87 / 0.79 on test2, against the rules' 0.71 / 0.69 and 0.67 / 0.77 and the experiment's 0.91 / 0.86 and 0.87 / 0.80 |
| 4 | `official.link` reads, per report, the stored answer that rests on nothing later than `as_of` (`v2/link_store.py`), else the rules. A link says `by`: `model` or `rules`. An answer that names no measure stands. Callers are unchanged | The API's 561 tests pass with no store; 21 new tests with one (`tests/test_link_store.py`) |
| 5 | `links status` (per day: lines, share with no candidate, share linked, cost, alerts outside the measured ranges), `links sample` (30 stored links as a sheet for a person) and `links tally` (the bar: 8 in 10 right) | Tests only: there is no live week yet |

**Where it differs from the steps above.**

- **One service, not two.** The job is the first step of `forecast-live`'s loop, not a service of its own: a
  settlement that ran minutes before a re-link would settle a forecast on the old links, and a settlement is never
  redone.
- **What a line is read by.** Not the clock time it was asked at, but the time everything it was shown was public
  (`as_of`: the report's time, or its candidates' newest document). A page reads the record as of the newest report
  in the feed, which is behind the clock: by the clock, every new answer would wait for the next batch of news.
- **A re-link is read as of the new measure's first document**, not as of the hour the record came to hold it, so a
  settlement as of a due time reads it when the document was public by then.
- **A report the live path reads again** (its fields change under one id) is a new report to the store; a forecast
  frozen on the first reading keeps the first reading's answer.
- **`landed`** (announced against decided) stays on the rule linker: it needs the rules' reason for a link (the name,
  the law or the legal basis), which an answer does not give.
- **Budget.** USD 3 a UTC day and 600 calls a run by default (`API_LINKS_DAY_USD`, `API_LINKS_RUN_CALLS`), the newest
  reports first. On the first run the feed's 7 days are about 1,000 reports: the backlog clears in two to three days.

**Not built, and what it means.**

- **Step 6.** The backfill is not linked. So with the job on, Q1 forecasts are issued on stored links while their
  base rates ("k of n reports like this got an official document within 90 days") and the news model's order of the
  reported-only list were counted on rule links. Since the plan was written the news model's test period was opened
  (2026-12-09): base rates can be counted again on stored links, the model cannot be tested again without new weeks.
- **Step 7, on the VM since 2026-12-13 05:20 UTC.** `forecast-live` runs the image built from `fe9d393` with
  `API_LINKS_JOB=1`, `API_ASSUME_ADC=1`, USD 3 a day and 300 calls a run (USD 10 and 1,000 since 19:10 UTC the same
  day, on the user's word: after the record's rules changed, 854 reports were waiting, 473 of them to be asked
  again, about USD 5.60; the steady flow is about USD 1 a day; that run ended at 20:12 UTC: 854 calls, USD 4.90, 119
  linked, none failed, none waiting, USD 7.90 that day), through a
  `docker-compose.override.yml` beside the VM's compose file (so the repository's default stays off); the VM's
  publish script copies `links/lines/` to the serving bucket. The first run (05:20 to 05:37 UTC): 1,001 US-policy
  reports in the feed, 209 with no candidate (no call), 300 asked (the run's cap) for USD 1.93, of which 50 linked
  to a measure and 250 to none, no invalid or failed answer, 492 waiting for the next runs; the freeze, the
  settlement and `land` ran after it as before. To go back: delete the override file and recreate `forecast-live`
  (the folder of lines can stay: nothing reads it with the switch off).
- **Not on Kubernetes yet.** The API pods read `/serving/links` only from this branch's code: until it is merged
  into `milestone5`, the pages link by the rules, and only `forecast-live` (the freeze and the settlement) reads
  the stored links.
- **On today's record the linker has one measurement, a model's.** The two test sets were scored on the records of 2026-12-02 and
  12-05. On 2026-12-13 the job's first day of answers was read again blind by model labellers
  (`scripts/links_live_reading.py`; `tests/eval/links/README.md`, "The stored links on the live feed"): 37 of 40
  stored links right, and right to link nothing in 37 of 40 reports asked and 20 of 20 never asked. The weekly hand
  check by a person (step 5) is still to come.

## Cost

- Live: about 154 US-policy reports a day, USD 0.90 on arrival and USD 1.40 with re-asks (about USD 10 a week) at
  today's price; prices double on 2027-01-01.
- Step 6, once: about USD 100 on arrival, USD 155 with re-asks.
- Calls: about 120 to 200 a day against the project's 6,700, shared with layer 3 and the verify agent.

## What it changes elsewhere

- **PLAN_V2 step 7** (closing the news-model line) should come after step 6 here: the model and the base rates were
  fitted on rule links, and opening the sealed test on them would test something no longer served.
- **Beyond 7 days.** Stored links let a measure and an alert list older news, and let settlement at 90 days read the
  links stored by then.
- **The verify agent** ([PLAN_VERIFY.md](PLAN_VERIFY.md)) answers a report that is in the store from the store, and
  shares the instructions of step 1.
- **The rule linker stays** as the fallback and as the shortlist. Its rules are not tuned further.

## To confirm

1. ~~Build it at all.~~ Built on the user's word of 2026-12-12 ("deal with the linker first"), steps 1 to 5.
2. ~~Switching it on, which spends about USD 1 to 1.5 a day (USD 3 a day while the first backlog clears).~~ On on
   the VM since 2026-12-13 05:20 UTC, on the user's word (see "Built").
3. The USD 100 to 155 for step 6, or the cheaper start: live reports only, with base rates and the news model left
   as they are until step 6.
4. ~~The order with PLAN_V2's step 7.~~ Step 7 was done on 2026-12-09, on rule links.
5. ~~A paid check of the re-links before switching on.~~ Done 2026-12-13 on the user's word: 231 calls, USD 1.69
   (more than the USD 1 estimated: a report is asked each time a candidate appears). The rule holds.

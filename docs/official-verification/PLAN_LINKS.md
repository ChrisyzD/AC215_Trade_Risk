# Links stored once, from the LLM linker

2026-12-06. Status: recommended, not started; the build waits for the user's word, because the work on the linker
was stopped after the experiment. It can run beside [PLAN_VERIFY.md](PLAN_VERIFY.md) and
[PLAN_READING.md](PLAN_READING.md). It is the step [PLAN_V2.md](PLAN_V2.md) left open under step 6 ("whether to
build that step is open").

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

1. Build it at all (the recommendation above), and who: the backend agent that ran the experiment.
2. The USD 100 to 155 for step 6, or a cheaper start: steps 1 to 5 on live reports only, with base rates and the news
   model left as they are until step 6.
3. The order with PLAN_V2's step 7.

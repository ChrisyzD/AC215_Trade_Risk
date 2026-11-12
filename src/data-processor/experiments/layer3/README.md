# Layer-3 evaluation

`layer3-eval` measures layer 3 (Gemini on the full text) against reference labels on frozen weeks. It compares
prompts and models, and it holds the sealed test week that accepted the production profile.

- **Decisions and numbers:** [PROMPTS.md](PROMPTS.md).
- **Definitions** the labellers and the prompts share: [GUIDELINE.md](GUIDELINE.md).
- **Result files:** `results/` (numbers only, no article text).

## Data

The frozen files live under layer 1's data dir, in `layer3/` (`$COLLECTOR_DATA_DIR/layer1/layer3`). They are
registered in `experiments/layer1/manifest.json`, so `layer1-eval verify` checks them too.

| Path | What |
|---|---|
| `kept/week_<week>.parquet` | The week's layer-2 kept set: the rows of the frozen frame that v2_mean's frozen full scores keep at 0.605. Each row has a random `order`; any prefix of it is a simple random sample. Rows Cindy's human audit labelled carry their `audit_id`. |
| `texts/week_<week>.parquet`, `texts/html_<week>/` | The fetch attempts for the first 600 rows of the order and the audited rows: one pass, then one retry pass for transient failures, with the processor's `fulltext.py`. Raw pages are kept gzipped, named by their SHA-256. |
| `labels/<round>.parquet` | Reference labels, one round each (the dev rounds and `test_r1`), flattened like Gemini's answers by `layer3.normalise`. |
| `labels/check/<round>.parquet` | A check round: rows that already have a reference label, labelled again by another labeller. They are kept apart, so the reference never holds a row twice. |
| `labels/maps/` | Each round's private map (blind id → row), and a check round's rows. |
| `labels/work/<round>/` | A copy of each round's workdir: the instructions, guideline, inputs, outputs and `models.json`. |
| `llm/<prompt>-<fingerprint>-<week>[-card][-repeat].jsonl` | Each variant's Gemini answers (working caches, not frozen). |

The weeks:

- **20260921 (dev):** prompts and models are compared here.
- **20260928 (test):** read only by `--final`. `final_runs.jsonl` logs every variant that reached it: two planned
  slots, and one run after the results were seen, marked `post_hoc`.

## Reference labels

The labellers are Claude Code subagents: Opus 5.5 at effort medium for the dev week, xhigh for the check round and the
test week. Each subagent works blind, in a clean context, on a batch of 20–26 articles. It sees only:

- the labellers' part of `GUIDELINE.md`;
- the instructions (`layer3_eval/label.py`);
- the article as Gemini gets it: title, source, date, URL words, and the text or the card.

It sees no Jev score, no Gemini answer and no project background. About 10% of a round's rows are labelled again under
new ids, to measure the labeller's consistency.

```bash
uv run layer3-eval label-batches --week 20260921 --round dev_r2 --workdir DIR --start 40 --stop 300 --audit
# a subagent per batch: label.TASK with the workdir and the batch name; then, for each batch
uv run layer3-eval label-record --workdir DIR --batch dev_r2m001 --model claude-opus-5-5 --effort medium --tokens N
uv run layer3-eval label-check  --round dev_r2 --workdir DIR    # every output checked; the workdir is copied to the data dir
uv run layer3-eval label-ingest --round dev_r2 --workdir DIR    # freezes the labels; prints consistency and token use
uv run layer3-eval check-batches --round check_xhigh --workdir DIR --n 100 --against v2 "v1,model=gemini-3.8-flash,thinking=LOW"
uv run layer3-eval check-report check_xhigh --variants v2 "v1,model=gemini-3.8-flash,thinking=LOW"
```

## Gemini runs

A variant is `prompt[,model=M][,thinking=T][,card][,repeat]`:

- `card` sends the GKG card instead of the text, which measures what the text adds;
- `repeat` is a second, independent run, which measures the run-to-run noise.

Inputs are built by the processor's own `layer3.state`, and calls go through its `gemini.py`, so a variant with the
production settings has the production fingerprint.

```bash
uv run layer3-eval plan v1,model=gemini-3.8-flash,thinking=LOW              # calls and cost; nothing is called
uv run layer3-eval run  v1,model=gemini-3.8-flash,thinking=LOW --yes        # paid: Vertex AI (GOOGLE_CLOUD_PROJECT)
uv run layer3-eval eval v1,model=gemini-3.8-flash,thinking=LOW              # writes results/<variant>-<week>.json/.md
uv run layer3-eval compare v2 v1,model=gemini-3.8-flash,thinking=LOW       # b - a on the same rows and draws
uv run layer3-eval run  v1,model=gemini-3.8-flash,thinking=LOW --final --yes   # the test week: 2 planned slots
```

The rules for runs:

- `run` refuses without `--yes` or a typed "yes", after printing the plan.
- `--final` refuses a third variant unless it is given `--post-hoc`. Such a run is logged as post hoc and can only be
  reported, never used to choose.

## What the numbers are

Every rate is computed on the week's labelled simple random sample (300 rows), so all rows weigh the same.

- **Intervals** are percentile bootstrap intervals over 1,000 draws of those rows. Every variant is scored on the
  same draws, so a difference between two variants is paired.
- **Classes:** policy, disruption, borderline and none. An answer that is not ok counts as unjudged, never as
  relevant.
- **Fields** are compared on the rows both sides call relevant policy (or relevant disruption).

All of it is agreement with the reference labeller, not accuracy. On the dev week, the xhigh check labeller agreed
with the medium reference on relevance for 93% of rows.

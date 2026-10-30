# Data Processor

Layer 1 of the news filter: from the collector's clean GKG Parquet, it keeps each day the articles worth sending to
Jev. The rule is `mine_vocab_x`, selected and accepted on a sealed test week
([experiments/layer1/FINAL.md](experiments/layer1/FINAL.md)): recall 96.0% against every relevant article, passing
14.7% of a week's articles.

Layer 2 (Jev) and the steps after it are not built yet; this service will grow into them. The milestone-2 processor
(V2Themes filter, chunks, embeddings, Chroma) is archived in
[src/trade_risk_processor/legacy_rag/](src/trade_risk_processor/legacy_rag/README.md).

## Run

```bash
uv sync
export PROCESSOR_DATA_DIR=../../data                       # the folder that holds the collector's clean/gkg/
uv run processor layer1 20260921000000 20260921234500      # one day
uv run processor layer1 20260921000000 20260927234500      # a whole week, day by day
uv run pytest
```

START and END are whole UTC days, from the day's first batch (`…000000`) to its last (`…234500`). Each day gets its
own output folder, and the command prints a summary for each day. In compose, the window comes from `PIPELINE_START`
and `PIPELINE_END`.

## What a day's run does

The rule was measured on a deduplicated week, so a day is processed as part of its calendar week (Monday 00:00 to
Sunday 23:45 UTC):

1. **Check the week so far.** Every batch from the week's Monday to the end of the day must be collected. The day
   before must already be processed, and on exactly the batches now on disk; its manifest records them.
2. **Deduplicate the week so far.** Key each article by `dedupe_key(title)`, which strips the site suffix and tag
   prefix, lower-cases the text and collapses punctuation. For each key keep the copy with the earliest
   `crawl_time`, with its own fields.
3. **Judge the day's first copies.** Run the rule only on stories whose first copy is in the day's batches. A story
   first seen earlier in the week was judged on that day, so its later copies are skipped.
4. **Write** the day's passing articles and a manifest.

Together, the seven days of a week hold exactly what the rule passes on the whole deduplicated week, the data it was
evaluated on. Each day uses only batches up to its own end. This was checked on two weeks against the frozen frames
of `layer1-eval`, article for article (20261019: 58,955 of 400,224 kept; 20260928: 56,881 of 392,365).

**Cadence and backfills:**

- **When to run.** Process each day once its last batch (23:45) is collected.
- **Weeks.** A week's days go in order, and a new week starts over on Monday: a story that is still running then is
  judged again.
- **Refusals.** The run refuses a day when a batch is missing, or when a batch up to the day before was added or
  changed since that day was processed (a backfill). In the second case, process the week again from its Monday:
  `processor layer1 <Monday>000000 <day>234500`.
- **Batches GDELT never publishes.** `--allow-missing` processes the day without them and lists them in the
  manifest. The collector records such batches as `missing` and keeps retrying them.
- **Batch times.** Every row's `crawl_time` must equal its batch's timestamp, which is what makes the day split
  exact. The run checks it.

**Cost.** One day takes about 25 s and peaks at about 600 MB of memory. A Sunday also deduplicates the six days
before it and peaks at about 720 MB, so compose gives the container 2 GB. A day keeps 3,900-10,500 articles (fewest at weekends).

## Output

`processed/layer1/<YYYYMMDD>/` under `PROCESSOR_DATA_DIR`. It is not `<data>/layer1/`, which is where `layer1-eval`
keeps its frozen weeks.

| File | Contents |
|---|---|
| `articles.parquet` | Every passing article first seen that day, with all its GKG fields. `title` is cleaned (HTML entities unescaped, stripped), and `dkey` is the dedupe key. |
| `manifest.json` | The data version record: `day`, `week_start`, `method` (name and the fingerprints below), `dedupe`, every input batch from Monday on (file, SHA-256, rows), `missing`, `stories` (first copies judged), the output's rows and SHA-256, `code_version` (the git commit, passed as build arg `GIT_SHA` by `make run`), `created_at`. A day without a manifest counts as not processed. |

## The rule and its pins

`layer1.keep` calls `layer1_eval.mine_vocab.keep(frame, exclude=True)`. This is the same function the test week
accepted, imported rather than copied. The processor imports only `mine_vocab`, `mine_rules`, `rules` and
`jev_lab.inputs`. It never imports `layer1_eval.config`, which resolves repo paths that do not exist in the image; a
test checks this.

Two pins in `config.py` tie the code to the accepted version:

- `FINGERPRINT` (`abb84651834f`) is `layer1-eval`'s method fingerprint.
- `DISRUPTION_FINGERPRINT` covers the parts of `jev_lab/inputs.py` the rule uses (`DISRUPTION_KW`, `slug`), which
  that fingerprint leaves out.

`tests/test_layer1.py` fails when either pin changes. To change the rule, evaluate the new version first
([experiments/layer1/README.md](experiments/layer1/README.md)), then update the pins.

## Jev question lab

`jev-lab` compares sets of Jev questions for the layer-2 news filter on the gold weeks, with a shared leaderboard. It
is not part of the pipeline and needs `uv sync --group jev` plus `TYPESAFE_API_KEY`. See
[experiments/README.md](experiments/README.md).

## Layer-1 evaluation

`layer1-eval` scores a layer-1 filter against frozen weekly frames and blind relevance labels on a stratified sample.
It reports exact pass counts and recall against every relevant article, and applies the selection rules that chose
`mine_vocab_x`. It is also outside the pipeline. See [experiments/layer1/README.md](experiments/layer1/README.md).

## Code

| File | Role |
|---|---|
| `config.py` | Constants and env-driven settings, the method's pins |
| `layer1.py` | Week start, dedupe keys, first copies, the rule (pure, no I/O) |
| `steps.py` | One day with its I/O: checks, the two passes over the batches, output and manifest |
| `cli.py` | CLI |
| `jev_lab/`, `layer1_eval/` | The Jev question lab and the layer-1 evaluation |
| `legacy_rag/` | The archived milestone-2 processor |

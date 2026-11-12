# Data Processor

The news filter's first two layers, one UTC day at a time, on the collector's clean GKG Parquet.

- **Layer 1** keeps the articles worth sending to Jev, with the rule `mine_vocab_x`: recall 96.0% against every
  relevant article, passing 14.7% of a week's articles, on a sealed test week
  ([experiments/layer1/FINAL.md](experiments/layer1/FINAL.md)).
- **Layer 2** asks Jev about every article layer 1 passes and keeps those scoring at least 0.605 (question set
  `v2_mean`, set to keep 12% of layer 1's pass set): recall 96.2% on three labelled weeks
  ([experiments/layer2/QUESTION_SETS.md](experiments/layer2/QUESTION_SETS.md), step 5).

The steps after layer 2 are not built yet. The milestone-2 processor is archived in
[src/trade_risk_processor/legacy_rag/](src/trade_risk_processor/legacy_rag/README.md).

## Local development

You only need Docker. The processor reads the batches the collector writes, so collect a little input first, then
open a shell in the development container. From the repo root:

```bash
cd src/data-processor
../data-collector/docker-shell.sh collect --backfill 20260921000000 20260921001500   # two batches
./docker-shell.sh
```

The first run builds the image; later runs reuse it. Inside the container:

```bash
processor layer1 20260921000000 20260921234500 --allow-missing   # the two batches stand in for the day
processor layer2 20260921000000 20260921234500 --plan            # Jev calls and cost; calls nothing
pytest -q
exit
```

- **Data**: the container's `/data` is `data/dev/` at the repo root, the folder the collector's shell writes to, apart
  from the pipeline's `data/`. Outputs go to `data/dev/processed/`. Set `PIPELINE_DATA_DIR` before
  `./docker-shell.sh` to use another folder.
- **Code**: the source is mounted into the container, so edits take effect at once, with no rebuild.
- **Dependencies**: the image has them installed, and they are synced with `pyproject.toml` and `uv.lock` each time
  the container starts. To add one, run `uv add <package>` (`uv add --dev` for tests) inside the container, then
  commit `pyproject.toml` and `uv.lock`.
- **Rebuild** with `./docker-shell.sh --build` after a change to the `Dockerfile`, or to reset a broken environment.
- `./docker-shell.sh pytest -q` runs one command instead of opening a shell. `jev-lab`, `layer1-eval` and
  `layer2-eval` are on the PATH too.

`--allow-missing` is for partial days like this one. A whole day needs its 96 batches (about 530 MB):
`../data-collector/docker-shell.sh collect --backfill 20260921000000 20260921234500`.

## Layer 1

```bash
processor layer1 START END [--allow-missing]
```

START and END are whole UTC days, from a day's first batch (`…000000`) to its last (`…234500`). Each day is processed
as part of its calendar week (Monday 00:00 to Sunday 23:45 UTC), because the rule was evaluated on a deduplicated week:

1. **Check the week so far.** Every batch from Monday to the end of the day must be collected, and the day before must
   be processed, with the same rule, on exactly the batches now on disk.
2. **Deduplicate** the week so far by a normalized title, keeping each story's earliest copy.
3. **Judge** only the stories first seen that day; later copies were judged on their own day.
4. **Write** the passing articles and a manifest into a new run, and select it (see [Output](#output)).

Together, a week's seven days hold exactly what the rule passes on the whole deduplicated week (checked article for
article on two weeks).

- **When to run**: once a day's last batch (23:45) is collected. A week's days go in order.
- **Refusals**: a day is refused when a batch is missing, when a batch up to the day before was added or changed since
  that day was processed (a backfill), or when the day before used another rule. In the last two cases, process the
  week again from Monday: `processor layer1 <Monday>000000 <day>234500`. Unchanged days keep their runs.
- **`--allow-missing`** processes a day without batches GDELT never published, and lists them in the manifest.
- **Cost**: about 25 s and 600 MB per day; a Sunday peaks at about 720 MB. A day keeps 3,900-10,500 articles.

## Layer 2

```bash
processor layer2 START END --plan              # the Jev calls and cost a run would need; calls nothing
processor layer2 START END [--allow-unscored]  # asks Jev; needs TYPESAFE_API_KEY (see below)
```

Each day layer 1 has processed, in order:

1. **Read layer 1's selected run.** Its articles must match their recorded hash, and its week must be consistent.
2. **Ask Jev** about each article (a three-way category, trade_effect and five tags). Answers are cached per week, per
   question-set fingerprint and Jev model, so a day processed again pays only for articles its week has not seen, and
   changing the questions or the model starts a new cache.
3. **Score and decide**: the mean of 1 − P(none) and P(trade_effect); kept when at least `THRESHOLD` (0.605), with
   the pinned model `jev-1.14.0`.
4. **Write** a row for every article, kept or not, and a manifest into a new run, select it, and update the week's
   record.

- **Cost**: about 8,300 calls a day, about $0.77 a day ($5.4 a week); about a minute a day at 50 concurrent calls.
- **Failures**: a failed call is retried in up to three passes. If an article still has no score, no run is published,
  the day keeps its selected run, and the command exits with an error; run it again later, and the answers so far are
  kept. `--allow-unscored` publishes anyway, keeping unscored articles marked `scored=false`.
- **Monitoring**: each day rewrites `processed/layer2/weekly/<monday>.json` (counts, kept share, score quantiles,
  categories, cost, models, run IDs). It logs an alert when a full week keeps under 10% or over 14%, over 0.5% of
  articles are unscored, an answer came from another model, layer 1 changed under layer 2, or a week mixes threshold
  versions.

## Configuration and Jev credentials

| Variable | Default | Meaning |
|---|---|---|
| `PROCESSOR_DATA_DIR` | `data` (`/data` in the containers) | Holds the collector's `clean/gkg/` and the processor's `processed/` |
| `TYPESAFE_API_KEY` | unset | Jev API key; needed only by layer 2 without `--plan`, and the Jev lab |
| `CODE_VERSION` | `dev` | Recorded in every manifest; the pipeline image sets the git commit |

The default shell has no API key: layer 1, `--plan` and the tests (which use a fake Jev) need none. Real Jev calls
cost money, so run `--plan` first, then open a shell with `--jev`, which passes `TYPESAFE_API_KEY` alone from your
shell or the repo `.env` and refuses to start when it is empty:

```bash
./docker-shell.sh --jev
processor layer2 20260921000000 20260921234500    # inside the container
```

In the pipeline (`make run`, see the [root README](../../README.md)), compose runs layer 1 and then layer 2 over
`PIPELINE_START` to `PIPELINE_END`.

## Output

Under `PROCESSOR_DATA_DIR`. Every processing of a day writes a new, immutable run; read a day through its
`CURRENT.json`:

```
processed/layer1/<YYYYMMDD>/CURRENT.json              {"run_id", "manifest_sha256", "updated_at"}: the selected run
processed/layer1/<YYYYMMDD>/runs/<run_id>/            articles.parquet, manifest.json
processed/layer2/<YYYYMMDD>/CURRENT.json
processed/layer2/<YYYYMMDD>/runs/<run_id>/            scores.parquet, manifest.json
processed/layer2/jev/<fingerprint>-<model>/<monday>/<day>.jsonl   the Jev answer cache
processed/layer2/weekly/<monday>.json                 the week's monitoring record
```

- **Runs are never changed or deleted.** A run is written to `runs/.<run_id>.partial/`, checked against its manifest,
  renamed, and only then selected by replacing `CURRENT.json` atomically, so a failed run leaves the selected one as
  it was. A day without `CURRENT.json` counts as not processed.
- **Unchanged inputs make no new run.** Each manifest has an `input_fingerprint` (layer 1: the batches' hashes, the
  missing batches and the rule; layer 2: the layer-1 articles' hash, the question set, model, score and threshold).
  When the selected run has the same one, it stays selected.
- **Lineage.** A layer-1 manifest lists every input batch since Monday with its SHA-256, and the run of the day before
  it was checked against. A layer-2 manifest names the layer-1 run it read and its hashes.
- **Earlier layouts** (`<YYYYMMDD>/manifest.json` next to the data, and Jev caches under `layer2/jev/<monday>/`) are
  left on disk but never read or reused; process those weeks again from Monday.

| File (in a run) | Contents |
|---|---|
| `layer1/…/articles.parquet` | Every passing article first seen that day, with all its GKG fields; `title` cleaned, `dkey` the dedupe key |
| `layer1/…/manifest.json` | `day`, `week_start`, `method` and its fingerprints, the input batches (file, SHA-256, rows), `missing`, `stories`, the output's rows and SHA-256, `code_version`, `created_at`, `run_id`, `input_fingerprint`, `checked_against` |
| `layer2/…/scores.parquet` | One row per layer-1 article, kept or not: `GKGRECORDID`, `dkey`, `scored`, `score`, `kept`, the probabilities, `trade_effect`, the tags, `tokens`, `model`. Join the kept rows to the layer-1 run named in the manifest by `GKGRECORDID` |
| `layer2/…/manifest.json` | The layer-1 run read and its hashes, `question_set`, `threshold`, `allow_unscored`, `counts`, `jev` (calls, tokens, cost), the output's rows and SHA-256, `code_version`, `created_at`, `run_id`, `input_fingerprint` |

## Changing the rule or the questions

Pins in `config.py` tie the code to the evaluated versions: `FINGERPRINT` (`abb84651834f`) and
`DISRUPTION_FINGERPRINT` for layer 1; `LAYER2_FINGERPRINT` (`5dcdcfe96ff5`), `LAYER2_SCORE_SOURCE` (`9dc0a629cbcc`)
and `THRESHOLD` for layer 2. `tests/test_layer1.py` and `tests/test_layer2.py` fail when one changes. Evaluate a new
version first ([layer 1](experiments/layer1/README.md), [layer 2](experiments/layer2/README.md)), then update the
pins. Layer 1 imports the evaluated rule from `layer1_eval` rather than copying it.

The evaluation tools run outside the pipeline: `jev-lab` compares Jev question sets on the gold weeks, and
`layer1-eval` scores layer-1 filters against frozen weeks and blind labels. See
[experiments/README.md](experiments/README.md).

## Code

| File | Role |
|---|---|
| `config.py` | Constants, settings from the environment, the method's pins |
| `layer1.py` | Week start, dedupe keys, first copies, the rule (no I/O) |
| `steps.py` | Layer 1's day with its I/O: checks, output, manifest |
| `runs.py` | Immutable runs and `CURRENT.json` |
| `layer2.py` | The Jev input, the score, the keep decision (no I/O) |
| `steps_layer2.py` | Layer 2's day with its I/O: the cache, retries, output, manifest, the week's record |
| `cli.py` | The `processor` command |
| `jev_lab/`, `layer1_eval/`, `layer2_eval/` | The Jev question lab and the layer-1 and layer-2 evaluations |
| `legacy_rag/` | The archived milestone-2 processor |

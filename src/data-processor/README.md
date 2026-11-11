# Data Processor

The news filter's first two layers, one UTC day at a time.

- **Layer 1** keeps, from the collector's clean GKG Parquet, the articles worth sending to Jev. The rule is
  `mine_vocab_x`, selected and accepted on a sealed test week ([experiments/layer1/FINAL.md](experiments/layer1/FINAL.md)):
  recall 96.0% against every relevant article, passing 14.7% of a week's articles.
- **Layer 2** asks Jev about every article layer 1 passes and keeps those whose score reaches 0.605: question set
  `v2_mean`, threshold set to keep 12% of layer 1's pass set ([experiments/layer2/QUESTION_SETS.md](experiments/layer2/QUESTION_SETS.md),
  step 5): recall 96.2% against the relevant articles layer 1 passes, on three labelled weeks.

The steps after layer 2 are not built yet. The milestone-2 processor (V2Themes filter, chunks, embeddings, Chroma) is
archived in [src/trade_risk_processor/legacy_rag/](src/trade_risk_processor/legacy_rag/README.md).

## Run

```bash
uv sync
export PROCESSOR_DATA_DIR=../../data                       # the folder that holds the collector's clean/gkg/
uv run processor layer1 20260921000000 20260921234500      # one day
uv run processor layer1 20260921000000 20260927234500      # a whole week, day by day
uv run processor layer2 20260921000000 20260921234500 --plan   # Jev calls and cost a run would need; calls nothing
uv run processor layer2 20260921000000 20260921234500      # asks Jev (TYPESAFE_API_KEY, from the repo .env in compose)
uv run pytest
```

No uv or Python on the host? The same commands run in Docker: see [Development container](#development-container).

START and END are whole UTC days, from the day's first batch (`…000000`) to its last (`…234500`). Each day gets its
own run (see [Runs](#runs)), and the command prints a summary for each day. In compose, the window comes from
`PIPELINE_START` and `PIPELINE_END`.

## Development container

The same commands, in Docker, with nothing installed on the host but Docker. Run from the repo root, and point
`PIPELINE_DATA_DIR` at a folder of your own first, so development outputs never land in the pipeline's `data/processed`:

```bash
export PIPELINE_DATA_DIR=./data/dev       # host folder mounted at /data, for this shell (gitignored)
docker compose build dev-processor        # once, and after every dependency change

# A little input: two batches of a Monday, collected by the collector's development container into the same folder
docker compose run --rm dev-collector collect --backfill 20260921000000 20260921001500

docker compose run --rm dev-processor processor layer1 20260921000000 20260921234500 --allow-missing
docker compose run --rm dev-processor processor layer2 20260921000000 20260921234500 --plan   # calls and cost; no key
docker compose run --rm dev-processor pytest -q     # the tests, on the mounted source
docker compose run --rm dev-processor bash          # a shell; the venv is already on PATH

# Real Jev calls (they cost money; run --plan first). Needs TYPESAFE_API_KEY in the shell or the repo .env
docker compose run --rm dev-processor-jev processor layer2 20260921000000 20260921234500
```

`--allow-missing` is for such partial days only. A whole day needs its 96 batches (about 530 MB):
`docker compose run --rm dev-collector collect --backfill 20260921000000 20260921234500`.

The `Dockerfile` has two targets built from one base (same Python image, same uv, same `uv.lock`):

| Target | Built by | Python environment | Code |
|---|---|---|---|
| `prod` | compose's `data-processor` and `data-processor-layer2` (`target: prod`), so `make run`, also on the VM | `/app/.venv`: runtime dependencies only | Copied into `/app`; `CODE_VERSION` is the build's `GIT_SHA` |
| `dev` | `docker compose build dev-processor` | `/opt/venv`: runtime + the `dev` group (pytest) | `src/data-processor` bind-mounted over `/repo/src/data-processor`; `CODE_VERSION=dev` |

- **The repo's own paths.** `layer1_eval` and `jev_lab` find the repo root by walking up from their files, and the
  tests and `jev-lab` read `src/data-collector/dev` (the scripts the rule copies are checked against, the gold weeks).
  So the dev container keeps the repo layout under `/repo`, with `src/data-collector/dev` mounted read-only beside the
  processor. Nothing else is mounted: no repo-root `.env`, so the `.env` fallback of `jev_lab` and `layer1_eval`
  finds nothing in the container.
- **Dependencies are installed at build time.** The container never installs anything when it starts
  (`UV_NO_SYNC=1`; the tests pass with `--network none`). The venv lives in `/opt/venv`, so the mount hides neither
  the venv nor the editable install, which points at `/repo/src/data-processor/src`: code edits under `src/` and
  `tests/` are live in the next `docker compose run`. A host `.venv` is never used.
- **What needs a rebuild:** a change to `pyproject.toml` / `uv.lock` (dependencies, or a new `[project.scripts]`
  entry point) or to the `Dockerfile`. Update the lock in the container, then rebuild:

  ```bash
  docker compose run --rm dev-processor uv add <package>   # or edit pyproject.toml, then: ... uv lock
  docker compose build dev-processor
  ```

- **Data**: `/data` in the container is `${PIPELINE_DATA_DIR:-./data}` on the host. The processor reads
  `clean/gkg/` there and writes `processed/layer1/<YYYYMMDD>/` and `processed/layer2/` (each day, the Jev answer
  cache, the weekly record). `dev-collector` uses the same variable, so with the same `export` it collects into the
  folder the processor reads. Without `PIPELINE_DATA_DIR` both use `./data`, the pipeline's own folder, and a
  development run of a day the pipeline has processed overwrites that day's output; manifests a dev container writes
  say `"code_version": "dev"`.
- **Jev is off by default.** `dev-processor` gets no API key: layer 1, `--plan` and the tests (a fake Jev) need none,
  and a layer-2 run stops with "set TYPESAFE_API_KEY" before calling anything. `dev-processor-jev` is the same
  container plus `TYPESAFE_API_KEY` alone (from the shell or the repo `.env`; nothing else from `.env` is passed), and
  it refuses to start while the key is empty.
- `jev-lab`, `layer1-eval` and `layer2-eval` run in the same containers (`COLLECTOR_DATA_DIR=/data`); their commands
  that call Jev need `dev-processor-jev`.

## What a day's run does

The rule was measured on a deduplicated week, so a day is processed as part of its calendar week (Monday 00:00 to
Sunday 23:45 UTC):

1. **Check the week so far.** Every batch from the week's Monday to the end of the day must be collected. The day
   before must already be processed, with the same rule, and on exactly the batches now on disk; its manifest
   records them.
2. **Deduplicate the week so far.** Key each article by `dedupe_key(title)`, which strips the site suffix and tag
   prefix, lower-cases the text and collapses punctuation. For each key keep the copy with the earliest
   `crawl_time`, with its own fields.
3. **Judge the day's first copies.** Run the rule only on stories whose first copy is in the day's batches. A story
   first seen earlier in the week was judged on that day, so its later copies are skipped.
4. **Write** the day's passing articles and a manifest into a new run, and select it (see [Runs](#runs)). When the
   selected run was made on the same batches and rule, it is kept and nothing is written.

Together, the seven days of a week hold exactly what the rule passes on the whole deduplicated week, the data it was
evaluated on. Each day uses only batches up to its own end. This was checked on two weeks against the frozen frames
of `layer1-eval`, article for article (20261019: 58,955 of 400,224 kept; 20260928: 56,881 of 392,365).

**Cadence and backfills:**

- **When to run.** Process each day once its last batch (23:45) is collected.
- **Weeks.** A week's days go in order, and a new week starts over on Monday: a story that is still running then is
  judged again.
- **Refusals.** The run refuses a day when a batch is missing, when a batch up to the day before was added or
  changed since that day was processed (a backfill), or when the day before was processed with another rule. In the
  last two cases, process the week again from its Monday: `processor layer1 <Monday>000000 <day>234500`. Days that
  are unchanged keep their runs, so this only recomputes the days whose batches or rule changed.
- **Reprocessing an earlier day.** A new run of a day logs the later days of its week that no longer agree with it.
  Layer 2 refuses such a day until layer 1's week is processed again from Monday.
- **Batches GDELT never publishes.** `--allow-missing` processes the day without them and lists them in the
  manifest. The collector records such batches as `missing` and keeps retrying them.
- **Batch times.** Every row's `crawl_time` must equal its batch's timestamp, which is what makes the day split
  exact. The run checks it.

**Cost.** One day takes about 25 s and peaks at about 600 MB of memory. A Sunday also deduplicates the six days
before it and peaks at about 720 MB, so compose gives the container 2 GB. A day keeps 3,900-10,500 articles (fewest at weekends).

## Output

`processed/layer1/` and `processed/layer2/` under `PROCESSOR_DATA_DIR`. It is not `<data>/layer1/`, which is where
`layer1-eval` keeps its frozen weeks.

### Runs

Every processing of a day writes a new, immutable run. Read a day through its `CURRENT.json`:

```
processed/layer1/<YYYYMMDD>/CURRENT.json              {"run_id", "manifest_sha256", "updated_at"}: the selected run
processed/layer1/<YYYYMMDD>/runs/<run_id>/            articles.parquet, manifest.json
processed/layer2/<YYYYMMDD>/CURRENT.json
processed/layer2/<YYYYMMDD>/runs/<run_id>/            scores.parquet, manifest.json
```

- **A run is never changed or deleted.** It is written into `runs/.<run_id>.partial/`, checked (each output's rows
  and SHA-256 against the manifest), renamed to `runs/<run_id>/`, and only then selected by replacing `CURRENT.json`
  atomically. A run that fails leaves the selected run as it was. Earlier runs stay on disk for comparison.
- **Run IDs** sort by start time: `20261104T211808123456Z-3f9a1c`.
- **Unchanged inputs make no new run.** Each manifest has an `input_fingerprint`: for layer 1, the input batches'
  hashes, the missing batches and the rule; for layer 2, the layer-1 articles' hash, the question set, model, score
  and threshold. When the selected run has the same one (and, for layer 2, scored every article), it stays selected.
  A new commit that changes none of these reuses the run.
- **Lineage.** A layer-2 manifest names the layer-1 run it read (`layer1.run_id`, its `path`, the manifest's and the
  articles' SHA-256). A layer-1 manifest lists every input batch with its SHA-256, and the run of the day before it
  was checked against (`checked_against`).
- **A week is one dataset.** `steps.week_problems(day)` compares a day's selected run with those of its week's
  earlier days: the same rule, and the same batch hashes up to each day. Layer 2 reads a day only when this holds.
  Layer 2's runs count as stale when layer 1's selected articles have other content than the ones they read, so a
  new layer-1 run with the same articles changes nothing downstream.
- **Earlier layout.** Output written before runs (`<YYYYMMDD>/manifest.json` next to the data) is not read and is left
  on disk; a warning names it. Process those weeks again from Monday.

| File (in a run) | Contents |
|---|---|
| `articles.parquet` | Every passing article first seen that day, with all its GKG fields. `title` is cleaned (HTML entities unescaped, stripped), and `dkey` is the dedupe key. |
| `manifest.json` | The data version record: `day`, `week_start`, `method` (name and the fingerprints below), `dedupe`, every input batch from Monday on (file, SHA-256, rows), `missing`, `stories` (first copies judged), the output's rows and SHA-256, `code_version` (the git commit, passed as build arg `GIT_SHA` by `make run`), `created_at`, `run_id`, `input_fingerprint`, `checked_against`. A day without `CURRENT.json` counts as not processed. |
| `layer2/<YYYYMMDD>/runs/<run_id>/scores.parquet` | One row per article layer 1 passed that day, kept or not: `GKGRECORDID`, `dkey`, `scored`, `score`, `kept`, `p_policy`, `p_disruption`, `p_none`, `trade_effect`, the tags (`category`, `sector`, `affected`, `instrument`, `stage`, `evidence`), the call's `tokens` and `model`. Downstream takes the kept articles from the layer-1 run named in the manifest, by `GKGRECORDID`. |
| `layer2/<YYYYMMDD>/runs/<run_id>/manifest.json` | `layer1` (the day, `run_id` and path of the layer-1 run read, its manifest's and articles' SHA-256), `question_set` (name, fingerprint, score source, model), `threshold` (value, version, budget), `allow_unscored`, `counts` (articles, scored, unscored, kept, kept unscored), `jev` (cached, new calls, failed calls, passes, tokens, cost, cache file), the output's rows and SHA-256, `code_version`, `created_at`, `run_id`, `input_fingerprint`. |
| `layer2/jev/<fingerprint>-<model>/<monday>/<day>.jsonl` | Jev's answers, one line per call (key, answers, tokens, model, question set, fingerprint): the week's cache for one question-set fingerprint and Jev model. |
| `layer2/weekly/<monday>.json` | The week's record for monitoring (above). |

## Layer 2

`processor layer2 START END` processes each day that layer 1 has processed, in order.

1. **Read layer 1's day.** Its selected run must exist, its `articles.parquet` must match the hash the manifest
   records, and its week must be consistent (`week_problems`).
2. **Ask Jev** about every article. Jev answers v2_scope's questions (a three-way category, trade_effect and five tags)
   on the title, source, URL words, locations, organizations and date. The input is built exactly as the
   evaluation built it, and a test compares the two. Answers are cached per question-set fingerprint and model, then
   per calendar week, one file per day, in `processed/layer2/jev/<fingerprint>-<model>/<monday>/<day>.jsonl`
   (currently `5dcdcfe96ff5-jev-1.14.0`). A day processed again pays only for articles its week has not seen.
   An answer is reused only for the same input, the same fingerprint (questions and inputs) and the same model: each
   line records them, and a line that does not match, or records none, is asked again. Changing the questions or
   the model therefore starts a new cache instead of reusing old answers. Files of the earlier layout
   (`processed/layer2/jev/<monday>/<day>.jsonl`, before 2026-11-04) record no fingerprint: they stay on disk, are
   counted by `--plan` (`legacy_cache_files`) and logged, and are never reused.
3. **Score and decide.** The score is the mean of 1 − P(none) and P(trade_effect). An article is kept when its score
   is at least `THRESHOLD` (0.605). The decision depends only on the article, the pinned Jev model (`jev-1.14.0`) and
   the threshold version. A new threshold is a new version: processing a day again with it makes a new run, and the
   runs made with the earlier one stay on disk.
4. **Write** a row for every article, kept or not, and the manifest into a new run, select it, and rewrite the week's
   record.

**Policy, disruption and borderline** (working decision, [docs/policy-and-disruption.md](../../docs/policy-and-disruption.md)).

- **What counts as relevant.** Both policy and disruption stories are relevant. Each row of `scores.parquet` carries
  Jev's category (`p_policy`, `p_disruption`, `p_none`, `category`), so later steps can send the two kinds to their own
  product lines.
- **Threshold.** One threshold applies to both kinds. Thresholds by category are a possible later change, for example
  to tighten disruption. It would change `config.py` and the keep rule in `layer2.py`, not the question set. It is not
  built yet.
- **Borderline stories.** These are price news with no named supply event, summits with no named measure, and
  commentary. `v2_mean` does not single them out: they are about a third of what is kept at 0.605.

**Failures.** A failed call is not cached. It is asked again in up to three passes, 10 s and then 20 s apart. A chunk
of 2,000 calls that fails whole (no credits, a bad key, an outage) ends its pass. If an article still has no score
after the last pass, no run is published: the day's selected run (if any) stays as it was, and the command stops
with an error. Run it again later; the answers so far are kept. `--allow-unscored` is the manual way out. Articles
without a score are then kept and marked `scored=false`, and the manifest counts them.

**Cost.** About 8,300 calls a day (58,000 a week), 2,622 tokens each: about $0.77 a day, $5.4 a week. At 50
concurrent calls a day takes about a minute. `--plan` prints the calls and the cost a run would need.

**Monitoring.** Every processed day rewrites `processed/layer2/weekly/<monday>.json` for its week so far. The record
holds:

- the articles, the kept count and kept share, and the unscored count;
- score quantiles, and the threshold the week alone would have needed to keep 12%;
- category shares;
- tokens and cost, and the models that answered;
- per day, those counts, the layer-2 and layer-1 run IDs, and whether layer 1 changed since.

These conditions raise alerts, which are logged:

- a full week keeps less than 10% or more than 14% (the three labelled weeks kept 10.9-13.2% at 0.605);
- more than 0.5% of articles are unscored;
- an answer came from a model other than the pinned one;
- layer 1's selected articles of a day differ from the ones layer 2 read, or layer 1's week is inconsistent;
- a week mixes threshold versions.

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

Layer 2 has pins of its own: `LAYER2_FINGERPRINT` (`5dcdcfe96ff5`, the questions, inputs and Jev model) and
`LAYER2_SCORE_SOURCE` (`9dc0a629cbcc`, `score()`), plus `THRESHOLD`. `tests/test_layer2.py` fails when one changes. To
change the questions or the score, evaluate the new version first
([experiments/layer2/README.md](experiments/layer2/README.md)).

## Jev question lab

`jev_lab` holds what layer 2 runs on: the Jev client (`client.py`), the Jev input (`inputs.py`) and the question sets
(`questions/`, one module each; `template.py` explains the contract). Its CLI, `jev-lab`, scores a set on the two small
gold weeks and writes `experiments/results/<set>.json` and `experiments/LEADERBOARD.md`. It came before `layer2-eval`,
which scores sets on layer 1's pass set against the frozen labels and is how layer 2 was chosen
([experiments/layer2/README.md](experiments/layer2/README.md)).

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
| `layer2.py` | The Jev input, the score, the keep decision, the scores table (pure, no I/O) |
| `steps_layer2.py` | Layer 2's day with its I/O: the week's cache, passes over failed calls, output, manifest, the week's record |
| `cli.py` | CLI |
| `jev_lab/`, `layer1_eval/`, `layer2_eval/` | The Jev question lab and the layer-1 and layer-2 evaluations |
| `legacy_rag/` | The archived milestone-2 processor |

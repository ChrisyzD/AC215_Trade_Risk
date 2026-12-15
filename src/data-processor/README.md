# Data Processor

The news filter's three layers, one UTC day at a time, on the collector's clean GKG Parquet. On the pipeline VM the
same code also runs live after each 15-minute batch (`processor-live`: `make live` locally,
`src/deployment/vm/vm.sh live` on the VM); see [Live](#live-after-each-15-minute-batch).

- **Layer 1** keeps the articles worth sending to Jev, with the rule `mine_vocab_x`: recall 96.0% against every
  relevant article, passing 14.7% of a week's articles, on a sealed test week
  ([experiments/layer1/FINAL.md](experiments/layer1/FINAL.md)).
- **Layer 2** scores every article layer 1 passes. By default (since 2026-11-28) the Jev student scores it (see
  "Who scores" below); with `LAYER2_SCORER=jev` Jev does, keeping those scoring at least 0.605 (question set
  `v2_mean`, set to keep 12% of layer 1's pass set): recall 96.2% on three labelled weeks
  ([experiments/layer2/QUESTION_SETS.md](experiments/layer2/QUESTION_SETS.md), step 5).
- **Layer 3** fetches the full text of every article layer 2 keeps, and Gemini labels it relevant, borderline or none,
  with a category (policy / disruption) and tags. The default profile `quality` (gemini-3.8-flash) reached
  precision 88.4% and recall 88.4% against the reference labels on a sealed test week with prompt v1; it now runs v5,
  which is v1 plus `announced_rate`, the duty rate a policy article states
  ([experiments/layer3/PROMPTS.md](experiments/layer3/PROMPTS.md)).

The event steps after layer 3 are separate components: [src/event-extractor](../event-extractor/README.md),
[src/event-clustering](../event-clustering/README.md) and [src/event-clustering-model](../event-clustering-model/README.md)
(see [Event clustering: migrated](#event-clustering-migrated)); forecasts are built by
[src/forecaster](../forecaster/README.md) and the API's daily `forecast-live` job. The milestone-2 processor is archived in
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
- `./docker-shell.sh pytest -q` runs one command instead of opening a shell. `jev-lab`, `layer1-eval`, `layer2-eval`
  and `layer3-eval` are on the PATH too.
- **Without Docker**, with uv on the host, the tests run as `make test` and CI run them; the `events` group adds the
  extractor that the event reference annotation imports:

  ```bash
  cd src/data-processor && uv run --group events pytest -q
  ```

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
processor layer2 START END --plan              # the calls and cost a run would need; scores nothing
processor layer2 START END [--allow-unscored]  # scores with the student; LAYER2_SCORER=jev asks Jev (TYPESAFE_API_KEY)
```

**Who scores.** `LAYER2_SCORER=student` (the default since 2026-11-28) calls the Jev student, the model this project
distilled from Jev's answers and serves on Cloud Run (`student.py`, `LAYER2_STUDENT_URL`): one call per 256 articles,
no key, no cost per call, and its own keep threshold. `LAYER2_SCORER=jev` asks Jev as described below. The two write
separate runs and caches. Results and a comparison on new data:
[experiments/student](experiments/student/README.md#in-production-since-2026-11-28). The steps below describe Jev;
with the student, step 2 is one request per batch of articles and the tags are empty.

Each day layer 1 has processed, in order:

1. **Read layer 1's selected run.** Its articles must match their recorded hash, and its week must be consistent.
2. **Ask Jev** about each article (a three-way category, trade_effect and five tags). Answers are cached per week, per
   question-set fingerprint and Jev model, so a day processed again pays only for articles its week has not seen, and
   changing the questions or the model starts a new cache.
3. **Score and decide**: the mean of 1 − P(none) and P(trade_effect); kept when at least `THRESHOLD` (0.605), with
   the pinned model `jev-1.14.0`.
4. **Write** a row for every article, kept or not, and a manifest into a new run, select it, and update the week's
   record.

- **Policy, disruption and borderline** (working decision, [docs/policy-and-disruption.md](../../docs/policy-and-disruption.md)):
  both policy and disruption stories are relevant, and each row keeps Jev's category (`p_policy`, `p_disruption`,
  `p_none`, `category`) so later steps can route them. One threshold applies to both; thresholds by category are not
  built. `v2_mean` does not single out borderline stories (price news, summits, commentary with no named measure):
  they are about a third of what is kept.
- **Cost**: about 8,300 calls a day, about $0.77 a day ($5.4 a week); about a minute a day at 50 concurrent calls.
- **Failures**: a failed call is retried in up to three passes. If an article still has no score, no run is published,
  the day keeps its selected run, and the command exits with an error; run it again later, and the answers so far are
  kept. `--allow-unscored` publishes anyway, keeping unscored articles marked `scored=false`.
- **Monitoring**: each day rewrites `processed/layer2/weekly/<monday>.json` (counts, kept share, score quantiles,
  categories, cost, models, run IDs). It logs an alert when a full week keeps under 10% or over 14%, over 0.5% of
  articles are unscored, an answer came from another model, layer 1 changed under layer 2, or a week mixes threshold
  versions.

## Layer 3

```bash
processor layer3 START END --plan              # pages to fetch, Gemini calls and cost; fetches and calls nothing
processor layer3 START END [--allow-unjudged]  # fetches the texts and asks Gemini; needs credentials (see below)
```

Each day layer 2 has processed, in order (`--plan` too refuses a day layer 2 has not processed):

1. **Read layer 2's selected run.** Its `scores.parquet` must match its manifest and must not be stale against layer 1.
   The articles are those layer 2 kept, read from the layer-1 run its manifest names.
2. **Fetch the texts** (`fulltext.py`): httpx and trafilatura, an honest user agent, robots.txt honoured, at most 2
   requests at a time per host, no paywall workarounds. A body of at least 500 characters is the article's text;
   otherwise the article is judged on its GKG card. Every attempt is appended to the week's fetch log; a URL that
   worked is never fetched again, and a transient failure is retried by later runs of the day (at most 3 attempts
   within 72 h).
3. **Ask Gemini** (`gemini.py`) on Vertex AI: one call per article (text capped at 8,000 characters), temperature 0,
   a JSON answer constrained by the prompt's schema. Answers are cached per week, per prompt fingerprint and model.
   Blocked, cut-off and twice-invalid answers are cached as terminal; transient failures are retried, then asked
   again in up to 3 passes; a request the API rejects (400/401/403/404) stops the day at once.
4. **Normalise** each answer (`layer3.normalise`): fields that do not belong to the label are dropped, country and HS
   codes are checked, dates are parsed, and every repair is recorded.
5. **Write** a row for every article, the texts it was sent and a manifest into a new run, select it, and update the
   week's record. The same kept articles, texts and prompt keep the selected run.

- **Labels**: `label` is relevant, borderline or none; `category` is policy, disruption or none (for a borderline
  article, the category it would have if counted); `borderline_type` says why it is borderline. Borderline is kept as
  its own class. Policy fields are filled only for relevant policy articles, disruption fields only for relevant
  disruption ones. Definitions: [experiments/layer3/GUIDELINE.md](experiments/layer3/GUIDELINE.md); a threat that
  names a specific measure is policy at stage rumor.
- **Point in time**: `available_at` is the latest of the crawl, fetch and answer times; work as of a date uses only
  rows available before it.
- **Profiles**: `LAYER3_PROFILE` picks `quality` (default: gemini-3.8-flash, prompt v5 = v1 + `announced_rate`; v1's
  test week precision 88.4%, recall 88.4%; on the dev week v5's labels stay within v1's run-to-run noise, precision
  +2.3 pt; ~$47 a week at the online price) or `economy` (gemini-3.5-flash-lite, prompt v2, no `announced_rate`;
  precision 79.7%, recall 90.8%; ~$11 a week), or `quality-3.7` (gemini-3.7-flash, prompt v5; the 2026 backfill's
  second model for days gemini-3.8-flash refuses calls; dev week, paired with `quality`, precision -1.6 pt, recall
  -4.9 pt). Switching changes the fingerprint, so later days are new runs with new
  answers.
- **Input** (`LAYER3_INPUT`): `all` (the default, the live path) sends every article layer 2 keeps; `us_policy`, for the
  2026 backfill (`src/api-service/scripts/backfill2026.sh`), sends only those layer 2 calls policy that mention the US
  in the title, a GKG location (country code US) or an organization (`layer3.us_policy`). Each run's manifest records
  the mode, the rule's hash and how many articles it passed; `--plan` and `layer3_guard` follow it.
- **Explicit caching** (`LAYER3_EXPLICIT_CACHE=1`) is built but off: our project's org policy refuses cache resources
  in the global location. **Batch prediction** is not built; the probe is in
  [experiments/layer3/PROMPTS.md](experiments/layer3/PROMPTS.md).
- **The ambition plan**: where layer 3 differs from the draft plan is listed in
  [docs/archive/layer3-and-ambition-plan.md](../../docs/archive/layer3-and-ambition-plan.md).
- **Cost**: about 1,000 calls a day, about $6.7 a day with `quality` at the online price ($1.6 with `economy`). A day needing more than
  4,000 new calls is refused: that means something upstream changed.
- **Failures**: if an article still has no answer after the last pass, no run is published and the selected run
  stays. `--allow-unjudged` publishes anyway, with those rows at `judge_status` failed and no label.
- **Monitoring**: each day rewrites `processed/layer3/weekly/<monday>.json` (full-text share and fetch statuses,
  labels, categories, borderline types, cost, model versions, fingerprints, per-day counts). It logs an alert on full
  text for under 75% of articles, a median text under 1,000 characters, over 0.5% unjudged or over 1% blocked or
  invalid, a week above `WEEK_BUDGET_USD` ($30), several model versions or prompts in a week, or layer 2 changed since
  a day was processed.
- **Hard USD cap** (`layer3_guard.py`): `python -m trade_risk_processor.layer3_guard DAY --cap-usd 13.5 --max-calls
  1500 --ledger /data/guards/l3_DAY.jsonl` runs one day without changing layer 3. Before each chunk of calls it
  reserves the chunk's worst case and stops if spent + reservation exceeds the cap; it charges the returned usage at
  the Vertex standard online list price ($1.50 / $7.50 per 1M for gemini-3.8-flash, the same price as `PRICES`
  above), plus each failed attempt at its worst case, except a 429, which Vertex refuses before the model
  runs and does not bill (guard v3, 2026-12-02; v2 charged 429s too, and during bursts of them its ledger read about
  three times the tokens' cost). The ledger carries the spend across re-runs. `--concurrency N` lowers
  `LLM_CONCURRENCY` for the run, when Vertex answers many calls with 429. `--stop-failed-per-call X` ends the run
  after a chunk with more than X charged failed attempts per call, so that hours of timeouts (Vertex answered most
  calls with 504 on 2026-12-02) do not use up the cap; `--timeout-s S` gives each call a longer deadline than
  `LLM_TIMEOUT_S` (60 s); `--allow-unjudged` publishes a day with articles still unanswered, as `processor layer3`
  does. It refuses to run unless the calls go to Vertex AI (GEMINI_API_KEY empty) and explicit caching is off.
- **Event extraction input** moved to [src/event-extractor](../event-extractor/README.md). That component reads layer
  3's output and routes policy and disruption articles to their extractors (policy-input-v1: `event-extractor input
  DAY --version policy-input-v1`).

## Event clustering: migrated

The Milestone 3 clustering and evaluation packages (`event_cluster`: Full LLM, BGE embedding baseline, selective LLM,
stability; `event_eval`: scoring and comparison; the `policy_input` alias; `experiments/event_cluster/`) were removed
from this branch. Production inference is now [src/event-clustering](../event-clustering/README.md); datasets,
evaluation and fine-tuning are [src/event-clustering-model](../event-clustering-model/README.md), which keeps the
Milestone 3 prompts byte for byte (`prompts_v1.py`) and the same B-cubed formula. The historical implementation and its
development reports remain on the `milestone3` branch (commit `2417367`).

## Event reference annotation and datasets

What stays here builds the reference labels and dataset versions that event-clustering-model consumes. These packages need
the extractor in this environment: `uv sync --group events`. None of them is deployed; every output is an immutable run under
`$PROCESSOR_DATA_DIR/events/` (local, not committed). Paid model calls run only with `--live`, under a hard USD budget.

| Package | Role | Status |
|---|---|---|
| `event_data` | **moved to [src/event-extractor](../event-extractor/README.md)**; these names are aliases of its modules (`uv sync --group events`) | the extract-v2 policy extraction is frozen |
| `event_versions` | Event dataset versions. Selected runs are copied create-only to `gs://trade-risk-ml/event-clustering/datasets/<artifact>/...` with `layer2_eval.gcs`, then logged as W&B `dataset` artifacts holding `gs://` references only. `plan` is local; `push` needs `--execute` | implemented; nothing uploaded yet |
| `event_protocol` | frozen evaluation partitions (development / locked evaluation), leakage controls, blind reference input, shared contracts | implemented; protocol run `20261113T161932665333Z-6346d0` |
| `event_reference` | Gemini 4 Argon reference annotation: R1 mentions, R2 pairwise relations, constrained clusters, review-packet export | Milestone 3 development pilot; **silver** labels |
| `event_identity` | Event identity reference v2: frozen cohort and mention table, candidate pairs, multi-provider annotation, reconciliation, dataset exports (`refbuild`, `exports`) | the Milestone 4 reference; **silver** labels |

Docs: [../../docs/event-protocol/](../../docs/event-protocol/README.md) (guidelines, contracts, evaluation protocol,
reference annotation); experiment scripts in [experiments/event_identity/](experiments/event_identity/).
Entry points: `python -m trade_risk_processor.event_data.cli`, `python -m trade_risk_processor.event_protocol.cli`,
`python -m trade_risk_processor.event_reference.cli`, `python -m trade_risk_processor.event_identity.cli`,
`python -m trade_risk_processor.event_identity.exports`, `python -m trade_risk_processor.event_versions`.

## Live: after each 15-minute batch

```bash
uv run processor live                    # the newest batch on disk
uv run processor live --through TS       # up to one batch (replays a past moment)
uv run processor live --watch 30         # stay up: look for a newer batch every 30 seconds
make live                                # from the repo root: the app plus this, in Docker
```

One run takes the day in progress, up to a batch, through layers 1, 2 and 3 with the same code as a whole day, and
writes the stories the app reads. Layer 1 makes a partial run of the day (its manifest says `partial` and the batch it
goes `through`); layers 2 and 3 read it as they read any day. Every layer caches its answers per article, so a run
pays only for the articles of the new batch. The day's last batch gives the whole day's run.

Written under `data/live/`, which the API reads (`API_LIVE_DIR`):

| File | What |
|---|---|
| `stories/<day>.jsonl` | The day's stories so far: layer 3's relevant and borderline rows, one per dedupe key, each with the card the relevance model reads (`stories.py`). Replaced atomically after each run |
| `batches.jsonl` | One line per run: the batch, when the run started and ended, what the batch held at each layer, the stories that are new and the ones whose card changed, calls and cost |
| `unfinished.jsonl` | One line per run that paid for calls and then stopped (an earlier day caught up, then the limit reached): the day, the batch and the cost. Both spending limits count these lines |
| `LATEST.json` | The last line, so the API can tell cheaply that there is something new |

Rules:

- **The week's batches since Monday must be on disk**, as for any day: layer 1 keeps a story once a week. A day of the
  week that was left partial is processed whole first. Starting in the middle of a week therefore means collecting
  and processing that week's earlier days (about $7 a day in Jev and Gemini calls).
- **Layer 2 is strict, layer 3 is not.** Without layer 2's scores (the student's, or Jev's with `LAYER2_SCORER=jev`) nothing new is published and the run fails with the
  selected runs as they were. An article Gemini could not answer is left out of the stories and asked again on the
  next run.
- A page that fails to load is read from its GKG card first and read again from the full text when a later run
  fetches it: the story's card changes, and `batches.jsonl` lists it under `updated`.

Measured on eight real batches (two hours of 1 September 2026, real Jev and Gemini calls, on a laptop):

| | Per batch |
|---|---|
| Articles collected | 920 to 1,300 |
| Past layer 1, past layer 2, stories | 69 to 131, 2 to 24, 2 to 21 |
| Run time | 7.5 to 10.3 s |
| Cost at list price | $0.02 to $0.17; $0.72 for the eight |

These are the first two hours of a week, when every story is new to the week; later in a week fewer articles pass
layer 1. At this rate a day costs about $8.70 and a week about $60. Costs use the standard online price of
gemini-3.8-flash ($1.50 / $7.50 per million tokens, Cloud Billing Catalog, read 2026-11-28); the run itself recorded
half of that, because `config.PRICES` then held the batch price. The `economy` profile (gemini-3.5-flash-lite) costs
about a quarter per call.

**Daily budget.** `LIVE_DAY_BUDGET_USD` (default 12) caps what one UTC day spends on new calls, catch-up of earlier
days included. Before each paid step the day's spending so far plus the step's planned cost must fit; otherwise the
run stops before the step, nothing is sent, and the page shows the feed as behind. Each line of `batches.jsonl`
records `usd`, `day_usd` and `day_budget_usd`. Tests: `tests/test_live.py` (a day processed batch by batch ends with the same articles, scores, judgments
and stories as the day processed whole, and costs the same calls).

## Configuration and credentials

| Variable | Default | Meaning |
|---|---|---|
| `PROCESSOR_DATA_DIR` | `data` (`/data` in the containers) | Holds the collector's `clean/gkg/` and the processor's `processed/` |
| `TYPESAFE_API_KEY` | unset | Jev API key; needed only with `LAYER2_SCORER=jev` (layer 2 without `--plan`), and by the Jev lab |
| `LAYER2_SCORER`, `LAYER2_STUDENT_URL` | `student`, the student API on Cloud Run | Who scores layer 2 (`student` or `jev`) and where the student is served |
| `GOOGLE_CLOUD_PROJECT` | unset | Layer 3: the project Gemini on Vertex AI is billed to, with Application Default Credentials |
| `GOOGLE_CLOUD_LOCATION` | `global` | Layer 3: the Vertex AI location |
| `GEMINI_API_KEY` | unset | Layer 3: the fallback when no project or credentials are set |
| `LAYER3_PROFILE` | `quality` | Layer 3: `quality`, `economy` or `quality-3.7` |
| `LAYER3_EXPLICIT_CACHE` | `0` | Layer 3: `1` turns on explicit caching of the prompt |
| `CODE_VERSION` | `dev` | Recorded in every manifest; the pipeline image sets the git commit |
| `LIVE_DAY_BUDGET_USD` | `12` | Live: what one UTC day may spend on new Jev and Gemini calls, catch-up of earlier days included |
| `LIVE_TOTAL_BUDGET_USD` | `150` | Live: what the live path may spend over all days in `batches.jsonl` and `unfinished.jsonl`; once reached it stops until this is raised |
| `LIVE_SOURCE` | unset | Live: the collector's clean folder in Cloud Storage; the week's batches not on disk are copied to `clean/gkg/` before each look. Unset: only batches on disk are read. The VM sets `gs://trade-risk-data/clean/gkg` (`vm.sh live`) |
| `TRADE_RISK_REPO_ROOT` | the checkout around the code | The repo root (`repo.py`): where the `.env`, the default data folder and `src/data-collector/dev` are. An image without the repo sets it (the `pipeline` image: `/app`) |

The default shell has no credentials: layer 1, `--plan` and the tests (which use a fake Jev, a fake web and a fake
Gemini) need none. Real Jev and Gemini calls cost money, so run `--plan` first, then open a shell with the opt-in
credentials:

```bash
./docker-shell.sh --jev       # passes TYPESAFE_API_KEY alone; refuses to start when it is empty
LAYER2_SCORER=jev processor layer2 20260921000000 20260921234500    # inside the container

./docker-shell.sh --gemini    # passes the layer-3 variables and mounts ~/.config/gcloud read-only
processor layer3 20260921000000 20260921234500    # inside the container
```

`--gemini` refuses to start when neither `GOOGLE_CLOUD_PROJECT` nor `GEMINI_API_KEY` is set (in the shell or the repo
`.env`). Run `gcloud auth application-default login` on the host first; without `~/.config/gcloud`, only
`GEMINI_API_KEY` can work. Fetching the pages needs the network, which the container has.

In the pipeline (`make run`, see the [root README](../../README.md)), compose runs layer 1, layer 2 and then layer 3
over `PIPELINE_START` to `PIPELINE_END`.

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
processed/layer3/<YYYYMMDD>/CURRENT.json
processed/layer3/<YYYYMMDD>/runs/<run_id>/            judgments.parquet, texts.parquet, manifest.json
processed/layer3/text/<monday>/<day>.jsonl            the fetch log
processed/layer3/llm/<fingerprint>-<model>/<monday>/<day>.jsonl   the Gemini answer cache
processed/layer3/weekly/<monday>.json                 the week's monitoring record
```

- **Runs are never changed or deleted.** A run is written to `runs/.<run_id>.partial/`, checked against its manifest,
  renamed, and only then selected by replacing `CURRENT.json` atomically, so a failed run leaves the selected one as
  it was. A day without `CURRENT.json` counts as not processed.
- **Unchanged inputs make no new run.** Each manifest has an `input_fingerprint` (layer 1: the batches' hashes, the
  missing batches and the rule; layer 2: the layer-1 articles' hash, the question set, model, score and threshold;
  layer 3: the kept set, what each call is sent, the prompt and its settings). When the selected run has the same one,
  it stays selected.
- **Lineage.** A layer-1 manifest lists every input batch since Monday with its SHA-256, and the run of the day before
  it was checked against. A layer-2 manifest names the layer-1 run it read and its hashes; a layer-3 manifest names
  the layer-2 run it read and the layer-1 run behind it.
- **Earlier layouts** (`<YYYYMMDD>/manifest.json` next to the data, and Jev caches under `layer2/jev/<monday>/`) are
  left on disk but never read or reused; process those weeks again from Monday.

| File (in a run) | Contents |
|---|---|
| `layer1/…/articles.parquet` | Every passing article first seen that day, with all its GKG fields; `title` cleaned, `dkey` the dedupe key |
| `layer1/…/manifest.json` | `day`, `week_start`, `method` and its fingerprints, the input batches (file, SHA-256, rows), `missing`, `stories`, the output's rows and SHA-256, `code_version`, `created_at`, `run_id`, `input_fingerprint`, `checked_against` |
| `layer2/…/scores.parquet` | One row per layer-1 article, kept or not: `GKGRECORDID`, `dkey`, `scored`, `score`, `kept`, the probabilities, `trade_effect`, the tags, `tokens`, `model`. Join the kept rows to the layer-1 run named in the manifest by `GKGRECORDID` |
| `layer2/…/manifest.json` | The layer-1 run read and its hashes, `question_set`, `threshold`, `allow_unscored`, `counts`, `jev` (calls, tokens, cost), the output's rows and SHA-256, `code_version`, `created_at`, `run_id`, `input_fingerprint` |
| `layer3/…/judgments.parquet` | One row per article layer 2 kept, relevant or not: `GKGRECORDID`, `dkey`, the times (`crawl_time`, `pub_date`, `fetched_at`, `judged_at`, `available_at`), what was read (`text_source` full_text or gkg_card, `fetch_status`, `text_chars`, `text_sha256`), the judgment (`judge_status`, `relevant`, `label`, `category`, `borderline_type`, `summary`, …), the policy fields (`implementers`, `instrument`, `stage`, `hs_codes`, `effective_date`, `announced_rate` in percent from prompt v5 on, …), the disruption fields (`disruption_type`, `place`, `chokepoint`, …), `repairs`, `model`, `model_version`, tokens |
| `layer3/…/texts.parquet` | The text each article's call was sent (capped at 8,000 characters; empty for a card), with its URL, fetch status and time |
| `layer3/…/manifest.json` | The layer-2 run read (hashes, kept set) and the layer-1 run behind it, `prompt` (profile, fingerprint, model, settings), `fetch` counts, `counts` (labels, categories, text sources), `llm` (cached, new and failed calls, tokens, cost, model versions), `allow_unjudged`, the outputs' rows and SHA-256, `code_version`, `created_at`, `run_id`, `input_fingerprint` |

## Changing the rule, the questions or the prompt

Pins in `config.py` tie the code to the evaluated versions: `FINGERPRINT` (`abb84651834f`) and
`DISRUPTION_FINGERPRINT` for layer 1; `LAYER2_FINGERPRINT` (`5dcdcfe96ff5`), `LAYER2_SCORE_SOURCE` (`9dc0a629cbcc`)
and `THRESHOLD` for layer 2; each profile's fingerprint in `LAYER3_PROFILES` (`quality` `bab11a8108d2`, `economy`
`a00e2202a943`, `quality-3.7` `c253ad3476d7`) and `LAYER3_NORMALISE_SOURCE` (`0bd91e5a49bd`) for layer 3. `tests/test_layer1.py`,
`tests/test_layer2.py` and `tests/test_layer3.py` fail when one changes. Evaluate a new version first
([layer 1](experiments/layer1/README.md), [layer 2](experiments/layer2/README.md),
[layer 3](experiments/layer3/README.md)), then update the pins. Layer 1 imports the evaluated rule from `layer1_eval`
rather than copying it.

The evaluation tools run outside the pipeline: `jev-lab` compares Jev question sets on the gold weeks (`jev_lab` also
holds the Jev client, input and question sets layer 2 runs on), `layer1-eval` scores layer-1 filters against frozen
weeks and blind labels, `layer2-eval` scores question sets on layer 1's pass set, and `layer3-eval` compares layer-3
prompts and models against blind reference labels.

## The Jev student's pipeline image

The Dockerfile's `pipeline` target is the build snapshot step of the Jev student's Vertex AI pipeline
([src/ml-workflow](../ml-workflow/README.md); [experiments/student](experiments/student/README.md)). It runs
`layer2-eval student-snapshot --gcs gs://trade-risk-ml`: download the frozen inputs, check them against
`experiments/layer1/manifest.json` (in the image), build the training snapshot, and reproduce or upload it.

```bash
uv sync --group gcp
uv run layer2-eval student-inputs              # the snapshot's input files and their sizes; nothing sent
uv run layer2-eval student-inputs --upload     # copy them to gs://trade-risk-ml/frozen/layer1/ (never replaces)
deploy/gcp.sh build                            # push us-central1-docker.pkg.dev/<project>/trade-risk-ml/data-processor:<commit>
```

## Code

| File | Role |
|---|---|
| `config.py` | Constants, settings from the environment, the method's pins |
| `repo.py` | Where the repo root is: `TRADE_RISK_REPO_ROOT`, else the checkout around the code |
| `layer1.py` | Week start, dedupe keys, first copies, the rule (no I/O) |
| `steps.py` | Layer 1's day with its I/O: checks, output, manifest |
| `runs.py` | Immutable runs and `CURRENT.json` |
| `layer2.py` | The Jev input, the score, the keep decision (no I/O) |
| `steps_layer2.py` | Layer 2's day with its I/O: the cache, retries, output, manifest, the week's record |
| `layer3.py` | Layer 3's input, normalisation of an answer, the judgments and texts tables, cost (no I/O) |
| `layer3_vocab.py`, `layer3_prompts/` | Layer 3's controlled vocabulary, and its prompts (one module per version) |
| `fulltext.py` | Fetching and extracting article text, the fetch log |
| `gemini.py` | The Gemini client (Vertex AI, API-key fallback), retries, explicit caching, the answer cache |
| `steps_layer3.py` | Layer 3's day with its I/O: texts, the cache, passes, output, manifest, the week's record |
| `cli.py` | The `processor` command |
| `jev_lab/`, `layer1_eval/`, `layer2_eval/`, `layer3_eval/` | The Jev question lab and the layer-1, layer-2 and layer-3 evaluations |
| `legacy_rag/` | The archived milestone-2 processor |

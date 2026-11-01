# Layer-2 evaluation

Layer 2 is Jev, asked a *question set* about each article layer 1 passes; its answers give a score per article, and a
threshold on that score decides what goes on to the LLM layer. This folder scores question sets on layer 1's pass set
against the frozen relevance labels of [layer 1's evaluation](../layer1/README.md). It reuses that evaluation's
frames, labels, weights and bootstrap, and the [Jev question lab](../README.md)'s client and question-set plugins. It
is not part of the pipeline.

Layer 1 is fixed: `mine_vocab_x` ([FINAL.md](../layer1/FINAL.md)), fingerprint `abb84651834f`. The baseline question
set is named in [BASELINE_REPORT.md](BASELINE_REPORT.md); `v2_scope` (max(1 − P(none), P(trade_effect))) was the
first, `v2_mean` (the mean of the same two parts) the candidate to replace it. Question sets and what each targets:
[QUESTION_SETS.md](QUESTION_SETS.md).

## What is measured

Everything is a function of the threshold. No threshold is chosen here: results are curves, the retention at recall
targets, and paired differences between sets.

- **Main metric: recall** against every article labelled `relevant` that layer 1 passes, English titles only, weighted
  by the label design (1 / (design pi × label pi)). Reported overall, per category (`policy` / `disruption`, from the
  label), and per week. Intervals are a stratified bootstrap within the label strata (1,000 draws, seed 215).
- **Retention:** articles kept per week, and as a share of layer 1's pass set. From the retention sample (below),
  post-stratified to the exact size of the coarse-hit and coarse-miss parts of the pass set; the standard error of
  the sampling is reported next to the bootstrap interval.
- **Recall at retention budgets:** the curve read the other way. The smallest threshold that keeps at most 15% or
  20% of the pass set, and the recall there; the interval takes both errors (per replicate the threshold from the
  retention draw, then the recall on the label draw). Thresholds are steps, so a recall target can only be met with
  slack (a set whose next step falls below 0.95 sits at 0.965); the budget view compares sets at the same volume.
- **What is kept**, by label: weighted counts and shares of relevant / borderline / none among the kept English
  articles, at every threshold. **Borderline is not a target.**
- **Jev's `category` against the label** (when the set tags one): a confusion matrix over the labelled pass rows,
  weighted and sampled, with the label split into relevant/policy, relevant/disruption, borderline/<type>, none.
- **End-to-end recall:** relevant articles kept by both layers against every relevant English article, including
  those layer 1 drops. With everything kept it equals layer 1's recall (a check the report prints).
- **Cost:** Jev tokens per article (from the cached calls), USD per article, and USD per week at layer 1's volume.
- **Conservative lower bound** (reported only): every label stratum's dropped relevant articles at their 97.5%
  Clopper-Pearson upper limit at once. The label strata follow v2_scope's score bins; the low bins have 0 relevant
  among their labels, and the bound says how much they could still hide.

**Output per set** (`results/<set>.json`, `.md`, `_curve.csv`, `_missed.csv`): the curve at every threshold where
recall changes plus a 0.01 grid; the retention at recall 0.90, 0.95 and 0.98 (threshold, recall by category and
week, kept share and count, kept by label, end-to-end, bound); the recall at the 15% and 20% budgets; the same at
fixed thresholds 0.1 ... 0.9; the confusion matrix; cost. The missed csv lists the dropped relevant rows at the three
targets, by `row_id` without titles.

**Comparisons** (`compare a b`): b minus a on the same bootstrap draws, at matched recall (retention), at matched
retention (recall, overall and per category) and at given thresholds (recall, retention, borderline share).
`_rows.csv` lists the relevant rows kept by exactly one of the two sets at each matched point (no titles). Both
sets are read on the same retention rows of a week: the whole pass set when both have `full` scores, else the
retention sample (a set scored on `full` is read on the sample's rows), so retention differences are paired too.

**Working points** (`working-point <set> --vs <baseline>`): at each retention budget (8, 10, 12, 15, 20% by default)
the threshold, recall overall and per category, what is kept by label, articles per week, Jev's cost per week, and
the paired recall difference against the baseline (`results/working_point_<set>.md`). `--include-test` pools the
test week with the tune weeks, only for sets whose test-week result is already in: that is how the production
threshold is set.

**Subset check** (`subset-check <set> --ref <ref> --thresholds ...`): whether a set that asks a subset of another's
questions gets the same answers to them. It asks the set on rows the reference has answered, and the reference again
on the same rows as the yardstick (Jev is not deterministic); it reports per-question agreement, the score difference
and keep-decision flips at the thresholds (`subset_check_<set>_vs_<ref>_s<seed>.json`). Like `run`, it prints the
calls and their cost and calls nothing without `--yes`.

**Test-week report** (`final-report <set> --vs <baseline>`, after both sets ran with `run --final` and `eval --final`):
at the acceptance budget (`config.FINAL_BUDGET`), (1) each set at its tune-week threshold for the budget (a stand-in's
for a set that entered through a subset check), with what it actually keeps on the test week and its recall; and (2)
each set at the threshold that keeps the budget on the test week, with the paired recall difference: the acceptance
test (upper bound of its 95% interval ≥ 0). Written to `results/final_report_<set>_vs_<baseline>.md`.

## Weeks

| Weeks | Use |
|---|---|
| 20260921, 20260928 | Tune weeks: select a question set. Their v2_scope answers exist for every design row, so the baseline needs no Jev call; a new set is asked on the labelled pass rows and the retention sample. |
| 20261005 | Mining week: design question sets (look at what a set misses). `--week 20261005`; results are tagged with the week and never used for selection. 1,658 labelled pass rows, 168 relevant. |
| 20261012 | Mining week with coarse-miss labels only (140 pass rows, 14 relevant): good for looking at misses, not for recall. |
| 20261019 | Test week, sealed: `--final` only, at most 3 sets, once each, logged in `final_runs.jsonl`. A set enters after its own tune-week evaluation, or through a passed `subset-check` against the answers of an evaluated set with the same `score()` (its stand-in). |

## Frozen files

Under `LAYER1_DATA_DIR/layer2/`, registered in the shared [manifest](../layer1/manifest.json) (`layer1-eval verify`
covers them). Layer 1's frozen Jev caches are read as seeds and never written to.

| File | Made by | Contents |
|---|---|---|
| `passset/week_<d>.parquet` | `passset` | `row_id`, `region` (coarse-hit / coarse-miss) of every article layer 1 passes |
| `sample/week_<d>.parquet` | `sample` | the retention sample: `row_id`, `region`, `n_h`, `N_h`, `weight`, `source` |
| `scores/<set>-<fp>-<week>-<scope>.parquet` | `run` | `row_id`, `score`, `tag_*`, `tokens`; scope `labels` (the labelled pass rows), `sample` or `full` |
| `jev/<set>-<fp>-<week>.jsonl` | `run` | the set's working cache (append-only, not frozen); each line records the model that answered |
| `jev/pincheck/…` | `pin-check` | answers of the pinned model on rows cached under `jev-latest`; never read as a cache |
| `jev/check/…` | `subset-check` | answers of the subset set and of the reference asked again; never read as a cache |

**Retention sample.** Per week, a simple random sample of 10,000 coarse-hit pass rows, plus for coarse-miss every row
of layer 1's design sample that passes layer 1 (536 and 516 rows on the tune weeks, an SRS of the coarse-miss pass
rows that v2_scope already answered; on a week without a Jev design an SRS of 600). At a kept share of 25% the
standard error is about 0.4 points (about 230 articles a week). `run --scope full` scores the whole pass set instead
(no sampling error) and is meant for the finalists; `eval` uses `full` when it is frozen, else `sample`.

## The Jev model is pinned

`jev_lab.client.MODEL` names the version every call asks for (`jev-1.14.0`); the SDK's default is the alias
`jev-latest`, whose answers change when the alias moves. A response from another version is an error and is not
cached. The fingerprint includes the model, except for `client.LEGACY_MODEL`: every cache written before the pin
(2026-10-25 to 10-30) was made under `jev-latest`, which `GET /v1/models` dates to 2026-10-22 and the TypeSafe docs
resolve to jev-1.14.0, so those caches keep their fingerprint. `layer2-eval pin-check --week W` asks the pinned
model again on rows cached under `jev-latest` (150 random, 150 with a v2_mean score in 0.4-0.7, where a small shift
flips the keep decision) and reports the agreement; the same model asked twice agreed on 97.8-99.2% of 500 random
rows (`../layer1/jev_repeat_*.json`), so a version change would show as more. Result (`pin_check_20260921_s217.json`,
2026-10-30): the answers came from jev-1.14.0; on the random rows the keep decision at 0.55 agreed on 99.3%, the
category tag on 99.3%, median score difference 0.01, p95 0.04, max 0.06; in the band 94.0% / 95.3%, median 0.02,
p95 0.06, max 0.10. The same noise as the layer-1 repeat: the caches are one version.

## Add a question set

1. Copy `src/trade_risk_processor/jev_lab/questions/template.py` to `questions/<name>.py`. Set `NAME` to the file
   name, write `INPUTS`, `QUESTIONS`, `score()` and optionally `tags()` (the template's docstring has the contract).
   A set with the same `QUESTIONS` and `INPUTS` as another has the same fingerprint and reuses its answers: changing
   only `score()` costs nothing (`v2_mean` and `v2_geo` import `v2_scope`'s questions this way).
   - Questions in one call are evaluated independently, so one call per article with every question is right;
     there is no reason to split a set.
   - Write criteria in the structured form the [TypeSafe guide](https://docs.typesafe.ai/concepts/how-to-build-with-system-one)
     suggests: each Choice option a dict with the same fields (`what`, `not_for`, `examples`), a Noul with
     `NoulCriteria(true={...}, false={...})`. Examples name kinds of story, never an event or a place
     (`v3_background`, `v3_gate`).
   - `themes` is an input field: the GDELT GKG theme codes of the article as a list (up to 20, without the actor,
     language, species and party families; `jev_lab.inputs.themes`). Refer to it in the question with a
     backticked field name, as `v3_background_themes` does. A set that does not list it gets the same state as
     before the field existed.
2. `uv run layer2-eval plan <name>` prints the calls a run would make (rows in scope minus cached), the tokens and
   USD, and the minutes. **Show this to the user and wait for their go-ahead.** `--limit 200` runs a pilot on 200
   rows, so the next `plan` uses the set's own measured tokens per call.
3. `uv run layer2-eval run <name> --yes` asks Jev and freezes the scores (`--scope full` for the whole pass set).
   Without `--yes` the run asks for confirmation on the terminal and makes no call otherwise. Failed calls are never
   cached; the run prints the most common error messages, and a chunk of 2,000 in which every call fails (no
   credits, a bad key, an outage) stops the run. Nothing is frozen until a run has no errors; run it again.
4. `uv run layer2-eval eval <name>`, then `uv run layer2-eval compare <baseline> <name>` (the baseline named in
   BASELINE_REPORT.md). A set is read at the recall-0.95 retention and at the recall under the 15% and 20% budgets;
   0.98 is for reference.

Cost at 2,615 tokens per call and $0.035 per million tokens: a new set on both tune weeks with the retention sample
is about 26,000 calls (3,300 labelled pass rows and 10,500 sample rows a week, less the overlap), about 68M tokens,
about $2.40, one to three minutes; with `--scope full` about 116,000 calls and $10.60. A set with fewer questions or
inputs costs proportionally less.

```bash
cd src/data-processor && uv sync --group jev        # TYPESAFE_API_KEY in the repo .env for calls
uv run layer2-eval passset --week 20260921          # once per week: freeze layer 1's pass set
uv run layer2-eval sample --week 20260921           # once per week: freeze the retention sample
uv run layer2-eval plan v2_scope                    # 0 calls on the tune weeks
uv run layer2-eval run v2_scope --scope full        # reads layer 1's frozen cache, freezes the scores
uv run layer2-eval eval v2_scope
uv run layer2-eval baseline-report --set v2_mean    # -> BASELINE_REPORT.md
uv run layer2-eval pin-check --week 20260921 --yes  # 300 calls: the pinned model vs the jev-latest cache
uv run layer2-eval working-point v4_nogate --vs v2_mean   # threshold, recall, kept, cost at the budgets
uv run layer2-eval subset-check v4_prod --ref v4 --thresholds 0.62 0.505 0.405 0.30 0.195   # 600 calls after --yes
uv run layer2-eval run v4_prod --final --yes         # the test week, after the user has seen `plan v4_prod --final`
uv run layer2-eval final-report v4_prod --vs v2_mean  # fixed threshold and fixed budget (acceptance)
uv run layer2-eval list                             # sets and what is frozen for them
```

## Caveats

- Jev is not deterministic: asked twice, its keep decision at one threshold agreed on 97.8-99.2% of 500 articles
  (`../layer1/jev_repeat_*.json`). Differences of that size between two sets are noise; a set is never compared with
  itself asked again.
- About 15% of the pass rows have no `Locations` or `Organizations`; `inputs.state` leaves the field out, as the
  frozen v2_scope run did.
- Scores cluster at a few values; `threshold_for` treats a tie group as one step, and retention uses `>=` throughout.
- A row whose answer is missing or whose `score()` raises gets NaN and is never kept; `run` refuses to freeze a week
  with any such row.

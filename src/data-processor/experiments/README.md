# Jev question lab

Find the Jev questions that classify trade news best. Everyone writes their own question set, runs it on the same two gold weeks, and the results land in one [leaderboard](LEADERBOARD.md).

This is the layer-2 filter of the news cascade (keyword rule → **Jev** → LLM, see [docs/jev-preprocessing](../../../docs/jev-preprocessing/README.md)). The pipeline (`processor layer1`, layer 1 only) does not use it yet. Question sets are also scored on layer 1's pass set, against the frozen relevance labels, by [layer2-eval](layer2/README.md).

## Setup (once)

```bash
cd src/data-processor
uv sync --group jev                      # adds typesafe-sdk; the pipeline image does not install it
echo "TYPESAFE_API_KEY=..." >> ../../.env  # or export it; .env is gitignored
uv run jev-lab run v2_scope              # the baseline, ~2,300 Jev calls (about $0.10), a minute or two
```

Run the baseline yourself first. Its answers are cached under `experiments/cache/` (gitignored), so later runs of the same set are free.

## Try your own questions

1. Copy the template: `cp src/trade_risk_processor/jev_lab/questions/template.py src/trade_risk_processor/jev_lab/questions/<name>_<idea>.py`, for example `ares_single_noul.py`. Set `NAME` to the file name.
2. Edit `QUESTIONS`, `INPUTS`, `score()` and optionally `tags()`. The template's docstring explains the contract and the answer format.
3. Run `uv run jev-lab run <name>_<idea>`.
4. Commit your question file **and** `experiments/results/<name>_<idea>.json` and the updated `LEADERBOARD.md`, then open a PR.

`uv run jev-lab list` shows every set and its last test score.

## What a run does

| Step | Detail |
|---|---|
| Layer 1 | Only articles the coarse rule keeps are sent to Jev (about 1,200 of 1,500 per gold week). `--all-articles` sends all of them. |
| Ask Jev | One call per article with all of the set's questions. Jev sees only the fields in `INPUTS`. |
| Pick the threshold | On the **tune week (9/21)**: the largest threshold whose weighted recall is still ≥ 0.95 (`--target-recall`, `--unweighted`, or a fixed `--threshold`). |
| Score | The same threshold on the **test week (9/28)**, reported once. |

Reported per week: stories kept per week, recall (weighted with a 95% interval, and unweighted), recall for policy and for disruption, precision, whether the `category` and `sector` tags match gold, the relevant stories it missed, and the cost of the run.

## How to read the leaderboard

This layer's job is to **lose almost nothing and cut volume**: a set is better when test recall stays ≥ 0.95 and it keeps fewer stories per week. Precision is shown but matters less, because the LLM layer after it raises precision.

- `recall` (unweighted) counts the 1,500 sampled articles. It is the steadier number.
- `recall_w` is weighted to the whole week and swings a lot: one stratum (articles no existing filter keeps, ~250 samples standing for ~340,000 articles) carries ~1,370 per sampled article.

## Rules that keep the comparison fair

- Design and tune on the **9/21 week only**. Do not read the 9/28 labels or the test week's missed list while writing questions.
- Report your **first** test result. If you change the questions after seeing it, give the new version a new name.
- Do not edit `v2_scope.py`: it is the frozen baseline.

## Caveats

- **The gold is AI-annotated** against [GUIDELINES_v2_scope.md](../../data-collector/dev/gold/GUIDELINES_v2_scope.md), and about half of its positive labels have medium or low confidence. A blind human check is still to do. Treat small differences between sets as noise.
- **Locations and organizations are missing from the gold files.** The frozen 0.97 result had them; without them Jev sees title, source, URL words and date, so `v2_scope` here scores a little differently. Compare sets with each other, not with the old number. To add them, collect the gold week and run `uv run jev-lab build-inputs --week 20260921 --clean-dir ../../data/clean/gkg` (same for 20260928); cached answers are not reused after that because the input changes.
- Cost per run is estimated from the team's TypeSafe usage (about $0.035 per million tokens).

## Files

| Path | Role |
|---|---|
| `src/trade_risk_processor/jev_lab/questions/` | One file per question set; `v2_scope.py` is the baseline, `template.py` the starting point |
| `src/trade_risk_processor/jev_lab/cli.py` | `jev-lab run / list / leaderboard / build-inputs` |
| `src/trade_risk_processor/jev_lab/evaluate.py` | Recall, precision, bootstrap interval, threshold choice |
| `src/trade_risk_processor/jev_lab/gold.py` | Loads the gold weeks from `src/data-collector/dev/gold/` |
| `src/trade_risk_processor/jev_lab/client.py` | Jev calls with an on-disk cache |
| `experiments/results/` | One JSON per set (committed) |
| `experiments/LEADERBOARD.md` | Generated from `results/` |

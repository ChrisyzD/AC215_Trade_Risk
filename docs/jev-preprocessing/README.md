# How we filter the news with Jev

**In one sentence:** a loose keyword rule throws away the obviously irrelevant ~90% of GDELT articles, then Jev (TypeSafe's judgment model) answers a few multiple-choice questions about each remaining headline. Those answers decide whether the story could affect cross-border trade for *anyone*, and tag it so it can be matched to a user's question later.

Trade Risk Weekly is not only for US importers. Any importer, exporter, buyer or inventory planner asks a question ("I make toys, my ABS plastic comes from China and Vietnam — what are the risks?") and gets a report. So the database must keep every story that could change the cost, timing, legality or availability of traded goods, wherever they move.

## What counts as relevant

Two kinds of story (full guideline: `src/data-collector/dev/gold/GUIDELINES_v2_scope.md`):

| Kind | Examples |
|---|---|
| **policy**: a government trade measure, any country, any direction | US tariffs on Vietnamese furniture, China halting rare-earth exports, EU steel safeguards, a trade deal or talks |
| **disruption**: a non-policy event that hits the flow of goods | Hormuz or Red Sea shipping attacks, a port strike, a drought cutting a harvest, a refinery outage |

Not relevant: general markets and macro news, purely domestic events, sports "trades", sanctions that only list people.

## The pipeline

```mermaid
flowchart LR
  A["GDELT week<br/>~670,000 articles"] --> B["Clean<br/>English titles, decode HTML"]
  B --> C["Loose rule<br/>trade words + GDELT themes<br/>+ disruption words"]
  C --> D["Remove reposts<br/>~54,000 unique titles"]
  D --> E["Jev: questions<br/>per headline"]
  E --> F["Kept: ~7,000-9,000 stories<br/>tagged with category,<br/>sector, stage"]
```

1. **Loose rule (no judgment, only recall).** Keep an article if it has a trade-related GDELT theme or a broad trade word in the title or URL (tariff, export, sanction, customs, ...). We added disruption words (port, shipping, tanker, Hormuz, refinery, drought, shortage, strike, ...). Its only job is to not lose anything. On the unseen test week it kept 100% of the relevant stories.
2. **Jev (the judgment).** For each remaining headline Jev sees the title, the words in the URL, the source, the places and the organisations. It answers typed questions and gives a calibrated probability for each answer:

   | Question | Answer type | Used for |
   |---|---|---|
   | Policy, disruption or none? | choice | filter |
   | Could it change the cost, timing or availability of traded goods for anyone? | probability | filter |
   | Main product sector (14 options: energy, metals, electronics, toys, ...) | choice | matching a user's query |
   | Instrument and stage (for policy: tariff / export control / deal ...; rumor / proposal / in force / lifted) | choice | timelines |
   | Evidence type (signal / decision / effect report / commentary) | choice | timelines, back-testing |

   We keep a story when Jev gives "policy or disruption" a probability of at least 0.70 **and** the trade-effect probability is at least 0.60. Countries are not asked: GDELT already provides them.

Why Jev and not a general LLM here: every answer is a typed choice with a probability, not free text, so a threshold can be set and checked. It is also fast enough to judge every candidate (1,500 headlines take about 4 seconds with 50 parallel requests).

## How we measured it

- **Gold labels.** For each of two weeks (9/21–9/27 and 9/28–10/4) we drew a stratified random sample of 1,500 articles. Annotators labelled every article by hand, following the written guideline, and never saw any method's output. Sampling weights scale the results back to the whole week (~45,000–65,000 candidates).
- **No tuning on the test data.** Questions and thresholds were chosen on 9/21 only. The configuration was then frozen and scored **once** on 9/28.

## Results

Population-weighted precision, recall and F1 for "relevant (policy or disruption)". Brackets are 95% bootstrap intervals.

| Method | Tuning week 9/21 | **Unseen week 9/28** | Kept per week |
|---|---|---|---|
| Loose rule + **Jev** (ours) | 0.73 [0.52–0.87] | **0.54** [0.39–0.74] | ~7,000–9,000 |
| Strict keyword rule (baseline RAG) | 0.17 | 0.25 | ~4,000 |
| GDELT theme filter (data-processor) | 0.17 | 0.15 | ~45,000 |

On the unseen week:
- **Policy** recall 0.95 and **disruption** recall 0.42. The strict keyword rule finds no disruptions at all; the GDELT theme filter finds 56% of them but at 4% precision.
- On the relevant stories we keep, Jev's category is right 98% of the time and its sector matches the gold 86% of the time.
- Without weights, on the 1,500 sampled articles: precision 0.74, recall 0.88.

## Limits (honest list)

- **The test score is noisy.** One sampling stratum has a weight of ~1,370 (each sampled article stands for 1,370 in the week). On 9/28 one false positive and one miss in that stratum explain most of the drop from 0.73 to 0.54; without that stratum F1 is 0.69. A bigger sample would narrow the interval.
- **War news is the main error.** Headlines like "US weighs new strikes on Iran" or arms sales get kept as disruptions. Rewording the questions did not change Jev's answers (99% identical), and our own labels are not fully consistent on war news either. For now we treat general war news as macro background, not as a disruption.
- **"Who is affected first" (importer vs exporter) is unreliable** (about 50% agreement), so it is not used.
- **Headlines only.** The next step is to fetch the article body only for kept stories with low confidence.
- **The gold is AI-annotated** following the written guideline; a 100-item human spot check is prepared but not done.

## History

The first version (closed PR #6) asked "does this matter to US importers?" and scored F1 ≈ 0.78 on that narrower task. When the product scope widened to everyone, we rewrote the guideline, relabelled the two weeks and replaced the questions. The old scripts stay in `dev/` (`jev_preprocess.py`, `eval_holdout.py`) because their event-linking step (grouping articles into one timeline per measure, B³ F1 0.80) is reused for policy stories.

## Reproduce

Run from `src/data-collector`. Jev needs `TYPESAFE_API_KEY` in `.env`.

```bash
uv sync                                                        # dev group adds typesafe-sdk, sentence-transformers
COLLECTOR_RUN_BUDGET_S=36000 uv run collect --backfill 20260928000000 20261004234500
uv run python dev/week2_sample.py --start 20260928 --end 20261004 --out data/dev/gold3 --prefix x --seed 928
set -a; source ../../.env; set +a
uv run python dev/jev_v2_scope.py --week data/dev/gold3        # frozen questions and thresholds
uv run python dev/eval_scope.py --week 20260928 --jev data/dev/gold3/jev_v2scope.parquet
```

| File | What it is |
|---|---|
| `dev/jev_v2_scope.py` | The questions, the disruption keywords and the frozen thresholds |
| `dev/eval_scope.py` | Scores a run against a gold week |
| `dev/gold/GUIDELINES_v2_scope.md` | Labelling guideline (policy / disruption / none, countries, sectors) |
| `dev/gold/week_*.csv`, `dev/gold/scope_week_*.jsonl` | Gold samples with weights, and their labels |
| `dev/week2_sample.py` | Draws the stratified weekly sample |
| other `dev/*.py` | Earlier experiments (US-importer version, event linking) |

Everything lives in `dev/` and does not change the production collector or processor. Moving the filter into `data-processor` as a selectable method is the follow-up PR.

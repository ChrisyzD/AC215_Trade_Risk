# How we filter the news with Jev

**In one sentence:** a loose keyword rule throws away the obviously irrelevant 88% of GDELT articles, then Jev (TypeSafe's judgment model) answers six multiple-choice questions about each remaining headline, which tells us whether a US importer should care, how directly, and which ongoing policy event it belongs to.

On two weeks of news that we never used for tuning, this keeps the right stories with **F1 ≈ 0.78**, against 0.28–0.29 for the strict keyword baseline and 0.04–0.05 for the GDELT theme filter.

## The problem

GDELT publishes about 96,000 news articles a day (one batch every 15 minutes). For each article we get only the headline, the URL, the source site and machine-extracted places and organisations. There is no article body. Our users are small US importers sourcing from China and Vietnam. In a typical week only about 1,100–1,400 distinct stories matter to them, roughly 0.3% of what GDELT sends.

Keyword rules alone fail in both directions:
- **A strict rule misses stories.** Example: "China moves to curb tech exports" uses none of the expected words.
- **A loose rule floods us.** Example: "construction tenders" and sports "trades" match trade words.

## The pipeline

```mermaid
flowchart LR
  A["GDELT week<br/>~670,000 articles"] --> B["Clean<br/>English titles, decode HTML"]
  B --> C["Loose keyword rule<br/>~80,000 (12%)"]
  C --> D["Remove reposts<br/>~47,000 unique titles"]
  D --> E["Jev: 6 questions<br/>per headline"]
  E --> F["Kept: ~1,000 stories<br/>labelled direct / indirect,<br/>signal / decision / effect"]
  F --> G["Jev: same event?<br/>stories grouped into<br/>event timelines"]
```

1. **Loose rule (high recall, no judgment).** Keep an article if it has a trade-related GDELT theme or a broad trade word in the title: tariff, export, sanction, customs, quota, "diesel deal", waiver, and so on. Its only job is not to lose anything. On every gold week it kept **100%** of the relevant stories.
2. **Jev (the judgment).** For each remaining headline, Jev gets the title, the words in the URL, the source, and the places and organisations. It answers six typed questions and returns a calibrated probability for each answer:

   | Question | Answer type | Used for |
   |---|---|---|
   | Is the main subject a government trade measure? | choice | filter |
   | Could it change the cost or availability of goods imported into the US? | probability | filter |
   | Which instrument? (tariff, export control, sanctions, trade deal, ...) | choice | weekly report |
   | Which stage? (rumor, proposal, passed, in force, suspended) | choice | timeline |
   | Impact on US importers: direct / indirect / none | choice | ranking |
   | What does the article add: signal / decision / effect report / commentary | choice | timeline, back-testing |

   We keep an article when Jev says it is a trade measure (confidence ≥ 0.25) and gives it a US-import probability of at least 0.40.
3. **Event linking.** Reposts and follow-ups of the same story are merged. A text-embedding model proposes the 5 most similar earlier articles, and Jev picks which one (if any) reports the same event. Merged articles form one timeline per event, for example: diesel deal announced → senators object → sanctions waived → reactions.

Why Jev and not a general LLM for this step: every answer is a typed choice with a probability rather than free text, so a threshold can be set and checked. It also runs fast enough to judge every candidate. A full week of about 47,000 headlines takes a few minutes with 50 parallel requests.

## How we measured it

- **Gold labels.** For each test week we drew a stratified random sample of 1,500 articles and had annotators label each one by hand, following a written guideline (`src/data-collector/dev/gold/GUIDELINES.md`). The sample was stratified by which methods keep the article, and sampling weights scale results back to the whole week. The annotators never saw any method's output.
- **Is the gold reliable?** 500 items were labelled a second time by independent annotators. Agreement on "relevant" was 99%, Cohen's κ 0.97.
- **No tuning on the test data.** Questions and thresholds were tuned on half of one week (10/12–10/18). The configuration was then frozen and scored once on two unseen weeks: 9/21–9/27 and 9/28–10/4.

## Results

Population-weighted precision, recall and F1 for "relevant to US importers". Brackets are 95% bootstrap intervals.

| Method | Tuning week (held-out half) | Unseen week 9/21 | Unseen week 9/28 |
|---|---|---|---|
| Loose rule + **Jev** (ours) | **0.90** | **0.75–0.79** [0.60–0.90] | **0.78** [0.65–0.88] |
| Strict keyword rule (baseline RAG) | 0.15 | 0.28 | 0.29 |
| GDELT theme filter (data-processor) | 0.05 | 0.05 | 0.04 |

On the unseen week 9/28, for the 159 articles about trade measures:

| Label | Accuracy | Cohen's κ |
|---|---|---|
| Impact (direct / indirect / none) | 0.84 | 0.74 |
| Evidence type (signal / decision / effect / commentary) | 0.75 | 0.66 |
| Stage | 0.70 | 0.62 |
| Event linking (B³ F1) | 0.80 (precision 0.94) | |

The 9/21 range comes from two identical Jev runs; 98.9% of answers were the same between them.

## What it does not do yet

- **Headlines only.** Stage and evidence type are the weakest labels because a headline often cannot tell a reaction from a new decision. The next step is to fetch the article body only for kept articles with low confidence.
- **The gold is not hand-checked by us yet.** It was produced by AI annotators following the written guideline. A human spot check of 100 items is prepared (`human_check_100.csv`, kept locally) but not done.
- **Common misses.** Investment pledges inside trade deals (for example "South Korea to invest $200bn"), and foreign export bans, which the gold counts as only indirect.

## Reproduce

Run from `src/data-collector`. Jev needs `TYPESAFE_API_KEY` in `.env`.

```bash
uv sync                                                        # dev group adds typesafe-sdk, sentence-transformers
COLLECTOR_RUN_BUDGET_S=36000 uv run collect --backfill 20260928000000 20261004234500
uv run python dev/week2_sample.py --start 20260928 --end 20261004 --out data/dev/gold3 --prefix x --seed 928
set -a; source ../../.env; set +a
uv run python dev/jev_preprocess.py --week data/dev/gold3       # frozen config, labels + events
uv run python dev/eval_holdout.py --gold dev/gold/week_20260928.csv \
    --jev data/dev/gold3/jev_final.parquet --events dev/gold/event_map_20260928.jsonl
```

| File | What it is |
|---|---|
| `dev/jev_preprocess.py` | The final questions, thresholds and the frozen run |
| `dev/eval_holdout.py` | Scores a run against a gold week |
| `dev/try_jev_events.py` | Event linking (embedding candidates + Jev) and update chains |
| `dev/week_funnel.py`, `dev/gold_tune.py`, `dev/gold_jev_variants.py`, `dev/test_jev_impact*.py` | The experiments behind each choice |
| `dev/gold/` | Labelling guidelines and gold labels for the three weeks, impact labels, event maps, independent relabel |

All of this lives in `dev/` and does not change the production collector or processor. Moving the filter into `data-processor` as a selectable method (`themes` / `rules` / `jev`) is the follow-up PR.

# How we filter the news: rules first, then Jev

**In one sentence:** cheap layers go first. A keyword rule drops the ~85% of GDELT articles that are obviously off-topic. Jev (TypeSafe's judgment model) then drops three quarters of what is left while losing almost nothing relevant, and tags each kept story. Only those ~15,000 stories a week go on to the expensive LLM layer.

Trade Risk Weekly is for anyone who buys, sells, ships or stocks goods across borders: importers, exporters, inventory planners. A user asks a question ("I make toys, my ABS plastic comes from China and Vietnam — what are the risks?") and gets a report. So the database keeps every story that could change the cost, timing, legality or availability of traded goods, anywhere.

## What counts as relevant

Full guideline: `src/data-collector/dev/gold/GUIDELINES_v2_scope.md`.

| Kind | Examples |
|---|---|
| **policy**: a government trade measure, any country, any direction | US tariffs on Vietnamese furniture, China halting rare-earth exports, EU steel safeguards, trade talks |
| **disruption**: a non-policy event that hits the flow of goods | ships attacked in Hormuz or the Red Sea, a port strike, a drought cutting a harvest, a refinery outage |

Not relevant: general markets and macro news, purely domestic events, sports "trades", sanctions that only list people.

What the product does with each kind (a policy line that forecasts, a lighter disruption line that monitors) and how borderline stories are handled: [policy-and-disruption.md](../../policy-and-disruption.md) (working decision).

## The cascade

```mermaid
flowchart LR
  A["GDELT week<br/>~390,000 unique<br/>English articles"] --> B["1 Keyword rule<br/>~55,000-65,000"]
  B --> C["2 Jev<br/>~13,000-16,000<br/>+ tags"]
  C --> D["3 LLM (next PR)<br/>fine judgment,<br/>summaries"]
```

Each layer has one job, and is judged on that job:

| Layer | Job | Judged on | Cost |
|---|---|---|---|
| 1. Keyword rule | Drop the obviously off-topic | Recall ≈ 1 | free |
| 2. Jev (this PR) | "Could this touch traded goods at all?" + clean tags | Recall ≥ 0.95, volume cut | a few seconds per 1,500 headlines |
| 3. LLM (next) | Fine lines: policy vs disruption vs macro background, war news, summaries | Precision | most expensive per item, so it sees the fewest |

**Layer 1.** Keep an article if it has a trade-related GDELT theme, or a trade word or a disruption word in its title or URL: tariff, export, sanction, customs, port, shipping, tanker, Hormuz, refinery, drought, shortage, strike, and so on.

**Layer 2.** For each candidate, Jev sees the title, URL words, source, places and organisations. It answers typed questions, each with a calibrated probability:

| Question | Answer type | Used for |
|---|---|---|
| Policy, disruption or none? | choice | keep rule |
| Could it change the cost, timing or availability of traded goods for anyone? | probability | keep rule |
| Main product sector (14 options: energy, metals, electronics, toys, ...) | choice | tag, for matching a user's query |
| Instrument and stage (for policy) | choice | tag, for timelines |
| Evidence type (signal / decision / effect report / commentary) | choice | tag, for timelines |

A story is kept if P(policy or disruption) ≥ 0.55 **or** P(trade effect) ≥ 0.55.

The threshold rule was fixed in advance: the largest threshold that keeps recall ≥ 0.95 on the tuning week. Countries are not asked; GDELT already gives them.

**Why Jev does the coarse question and not the fine one.** Jev is good at "relevant at all?". It is not reliable at fine boundaries, such as whether a war headline is a supply disruption or macro background. When we reworded those boundaries in the questions, under 1% of its answers changed. Those boundaries are left to layer 3.

## How we measured it

- **Gold labels.** For two weeks (9/21–9/27 and 9/28–10/4) we drew a stratified random sample of 1,500 articles each. Annotators labelled every article following the written guideline, without seeing any method's output. Sampling weights scale results back to the whole week.
- **Tune once, test once.** Questions and the threshold rule were chosen on 9/21 only, then frozen and scored on 9/28.

## Results

"Unweighted" counts the 1,500 sampled articles. "Weighted" estimates the whole week (95% bootstrap interval in brackets).

**Layer 2 on its own** (among the layer-1 candidates):

| | Tuning week 9/21 | **Test week 9/28** |
|---|---|---|
| Share of candidates kept | 24% | **24%** |
| Recall, unweighted | 0.96 | **0.98** (policy 0.99, disruption 0.90) |
| Recall, weighted | 0.96 | 0.74 (see limits) |
| Category tag correct (kept relevant stories) | 0.96 | 0.97 |
| Sector tag matches gold | 0.78 | 0.83 |

**Layers 1 + 2 together**, against the existing filters:

| Method | Kept per week (9/28) | Recall unweighted | Recall weighted |
|---|---|---|---|
| Keyword rule + **Jev** (ours) | ~13,000 | **0.97** | 0.74 [0.46–0.99] |
| Strict keyword rule (baseline RAG) | ~4,000 | 0.66 | 0.22 |
| GDELT theme filter (data-processor) | ~45,000 | 0.53 | 0.66 |

Precision after layer 2 is about 0.3–0.5. That is intended: layer 3 is there to raise it.

## Limits

- **The weighted test recall rests on one article.** One sampling stratum has a weight of ~1,370, meaning each sampled article stands for 1,370 in the week. On 9/28 Jev's only loss in that stratum, "Farmers being affected by rising diesel prices", alone moves weighted recall from ~0.98 to 0.74. A bigger sample of that stratum would fix the estimate.
- **What Jev loses is mostly fuel-price stories.** Examples: "Texas declares disaster over diesel prices", "Sri Lanka's fuel import bill jumps". These are on the line between disruption and macro background, which is exactly the judgment we leave to layer 3.
- **Headlines only.** Fetching article bodies for low-confidence stories is a later step.
- **The gold is AI-annotated** following the written guideline. A 100-item human spot check is prepared but not done.

## History

The first version (closed PR #6) asked only "does this matter to US importers?". When the scope widened to everyone, we rewrote the guideline, relabelled both weeks, added disruption keywords and new Jev questions, and changed Jev's role from final filter to recall-first layer. The older scripts stay in `dev/` (`jev_preprocess.py`, `eval_holdout.py`). Their event-linking step, which groups articles into one timeline per measure (B³ F1 0.80), will be reused for policy stories.

## Try other questions

To compare other Jev question sets, add one to `src/data-processor/src/trade_risk_processor/jev_lab/questions/` and score it with `layer2-eval` on layer 1's pass set against the frozen relevance labels: see [src/data-processor/experiments/layer2/README.md](../../../src/data-processor/experiments/layer2/README.md).

## Reproduce

Run from `src/data-collector`. Jev needs `TYPESAFE_API_KEY` in `.env`.

```bash
uv sync                                                        # dev group adds typesafe-sdk, sentence-transformers
COLLECTOR_RUN_BUDGET_S=36000 uv run collect --backfill 20260928000000 20261004234500
uv run python dev/week2_sample.py --start 20260928 --end 20261004 --out data/dev/gold3 --prefix x --seed 928
set -a; source ../../.env; set +a
uv run python dev/jev_v2_scope.py --week data/dev/gold3        # frozen questions and threshold
uv run python dev/eval_scope.py --week 20260928 --jev data/dev/gold3/jev_v2scope.parquet
```

| File | What it is |
|---|---|
| `dev/jev_v2_scope.py` | Layer-1 disruption keywords, Jev questions, frozen threshold |
| `dev/eval_scope.py` | Scores layers 1 and 2 against a gold week |
| `dev/gold/GUIDELINES_v2_scope.md` | Labelling guideline |
| `dev/gold/week_*.csv`, `dev/gold/scope_week_*.jsonl` | Gold samples with weights, and their labels |
| `dev/week2_sample.py` | Draws the stratified weekly sample |
| other `dev/*.py` | Earlier experiments (US-importer version, event linking) |

Everything lives in `dev/`. The production collector and processor are unchanged.

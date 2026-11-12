# Policy and disruption: what the product does with each

**Working decision, 2026-11-10.** Not yet confirmed by the team. It answers the open question of whether disruption
belongs in the product.

## The two kinds of relevant story

The relevance guideline (`src/data-collector/dev/gold/GUIDELINES_v2_scope.md`) counts two kinds of story as relevant:

- **Policy:** a government measure on cross-border trade in goods, by any country, at any stage.
- **Disruption:** a non-policy event that hits the flow of goods, such as an attacked ship, a closed port, a plant
  outage, a strike, a disaster or a shortage.

## 1. Scope: disruption stays in the filter

Relevant = policy + disruption, as the guideline says. The evaluations and the production versions of layer 1 and
layer 2 do not change.

## 2. The product has two lines, with different promises

| | Policy line (the main line) | Disruption line (an add-on) |
|---|---|---|
| What it does | Forecasts trade-policy measures | Monitors supply and transport disruptions that affect trade flows: attacked ships, port closures, plant shutdowns, strikes, disasters, shortages |
| Promise | A forecast: will the measure take effect within 8 weeks, with a calibrated probability | Detect and summarise; no forecast |
| Ground truth | Global Trade Alert records (WTO ePing fills gaps) | None; not checked against GTA |
| Evaluated on | Hit rate and calibration in the report card | Detection precision and timeliness, later |
| Build | Complete: steps 3-7 of the main system | Light: monitoring plus a list; less effort than the main line |

## 3. Disruption also feeds the policy line

Shortages, crop losses and energy shocks often come before export bans and tariff changes. The forecasting step
(step 5, probability per event) may use disruption stories as features.

## 4. What the filter must provide

- **Separate metrics.** Every evaluation metric is reported for policy and for disruption separately. *Already done
  in `layer1-eval` and `layer2-eval`.*
- **Separate labels in the output.** Layer 2 keeps Jev's category, so its output tells the two kinds apart:
  `scores.parquet` has `p_policy`, `p_disruption`, `p_none` and `category` for every article. *Already done.*
- **One threshold for now.** Layer 2 uses one threshold for both kinds (0.605).
  - Thresholds by category are a later option, for example to tighten disruption.
  - That change would touch the configuration and the keep rule only, never the question set. The category is
    already in the output, and so are the scores, which lets past days be recomputed.
  - *Not built yet.*

## 5. Borderline stories

Borderline stories are:

- oil, gas or commodity price news with no named supply event;
- summits, visits and investment news with no named measure;
- commentary, forecasts and statements of intent that name no specific measure. A statement or threat that names a
  specific measure ("the president threatens a 50% tariff on European wine") is policy at stage rumor. *Added by
  layer 3's guideline on 2026-11-11, to be confirmed by the team.*

How they are handled:

- **In evaluation:** they are not counted as relevant. Each evaluation reports separately how many borderline
  articles are kept and what share of the kept articles they make up. *Already done.*
- **Layer 1** does not try to drop them.
- **Layer 2:** the current question set (`v2_mean`) does not single them out. At the production threshold, borderline
  stories are about a third of what layer 2 keeps: 34% on the three labelled weeks, against 47% relevant and 20%
  none (`src/data-processor/experiments/layer2/QUESTION_SETS.md`, step 5). v4's `background` option was built to
  separate them. It is kept as a starting point for a later iteration.
- **Layer 3** (the LLM layer) labels them as their own class: `label` borderline, with a `borderline_type`
  (`price_no_event`, `summit_visit_investment_no_measure`, `commentary_no_measure`, `other`). On the dev week they were
  about a quarter of what layer 2 keeps (Opus reference labels). *Built on branch `layer3`.*
- **In the product:** whether to show them is still open. Layer 3 keeps them, so the forecasting step or the brief can
  decide.

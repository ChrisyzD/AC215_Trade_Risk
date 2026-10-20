# Addendum: impact level and evidence type (Trade Risk Weekly gold, v2)

Every item below has already been judged to be about a government trade-policy measure. You add three fields. Read the main GUIDELINES.md first for the product and the definitions of measure, stage and instrument.

## 1. `impact` — how the measure reaches US importers
- `direct` — the measure itself changes the cost, legality or availability of goods entering the United States:
  US tariffs, duties, AD/CVD, quotas, import bans, de minimis or customs rules on imports (imposed, raised, cut, delayed, waived, struck down);
  US trade deals or negotiations whose terms cover goods entering the US;
  US sanctions or waivers that restrict or allow importing goods (e.g. Russian oil or diesel);
  another country's export restrictions on goods the US imports (e.g. China export controls on rare earths).
- `indirect` — the measure does not act on US imports itself but plausibly passes through to US importers via supply chains, prices, trade diversion or negotiations:
  third-country measures that divert trade toward or away from the US (e.g. EU or Canada steel safeguards, Mexico tariffs on Asian inputs);
  retaliation against US exports; US export controls on inputs or components;
  leader summits or high-level meetings where trade is on the agenda but no terms are reported;
  reported effects of an in-force measure that is itself direct (prices up because of US tariffs, firms hit by tariffs) — mark these `indirect` only if the measure is not a US import measure; if it is, use `direct` and set `evidence` = `effect_report`.
- `none` — no plausible path to US importers (e.g. India–EU anti-dumping on a product the US barely trades, Russia-only individual listings).

## 2. `evidence` — what kind of information the article gives about the measure
- `signal` — about the future: a threat, floated idea, proposal, investigation, negotiation, vote, court case pending, deadline approaching.
- `decision` — the measure was decided, signed, announced, suspended, waived or struck down (a new official fact about the measure's status).
- `effect_report` — the measure is already applying and the article reports its effects or reactions (prices, layoffs, trade flows, complaints).
- `commentary` — opinion or analysis that adds no new fact about status (op-eds, "what it means", criticism without a new development).

## 3. `measure_name` — a short canonical name for the measure, so articles about the same measure can be grouped
Examples: `US Section 232 tariffs on furniture`, `US waiver of Russia diesel sanctions`, `China export controls on AI models`, `US–China trade truce`, `Trump–Xi summit 2026-09`. Use the same wording for the same measure.

## Output
JSONL, one line per input item, same `id`, keys exactly: `id, impact, evidence, measure_name, confidence, note` (`confidence`: high | medium | low about `impact`; `note`: one short English sentence).

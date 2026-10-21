# Demo seed

`events.jsonl` holds one event per line. It is built by `scripts/build_seed.py` from the baseline run of 2026-10-18 (`src/rag-baseline/data/baseline/alerts/2026-10-18/run1.json`), which is gitignored and exists only where the baseline ran. The output is committed so the app runs anywhere.

| Part | Source | Flag |
|---|---|---|
| Measure fields: implementer, affected markets, instrument, direction, product text, product scope | Baseline model output | real |
| The latest version: stage, severity, probability, rationale, summary, effective date | Baseline model output, as-of 2026-10-18 | `synthetic: false` |
| Evidence: GKG record ids, URLs, sources, crawl times, titles | GDELT GKG via the baseline citations and its candidates file | `synthetic: false` |
| Grouping 25 alerts into 21 events | Rule: same implementer, instrument and direction, overlapping markets, product-word Jaccard ≥ 0.5 | derived |
| Titles, HS codes and sectors | Rules on the product text (`provenance.hs_source = "keywords"`) | derived |
| Impact channel | Rule table in `actions.py` | derived |
| Every earlier version | Fabricated so the brief and alerts have history to show | `synthetic: true` |
| 9 settled `[DEMO]` events for the report card | Fabricated, with `example.invalid` sources | `synthetic: true`, `settlement.source = "synthetic"` |
| GTA links | Not collected yet | always `unlinked` |

The API sets `meta.demo_data: true` on any response that contains a synthetic part, and the report card always carries `demo_data: true`.

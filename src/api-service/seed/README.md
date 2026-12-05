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

## `base_rates.json`

The probabilities of the three forecast questions (step 3 of `docs/official-verification/PLAN.md`), until the news model
of step 6 replaces them where it does better. Written by `scripts/base_rates.py`:

```
uv run python scripts/base_rates.py --record <data>/official \
    --stories $COLLECTOR_DATA_DIR/forecast-history/backfill_20260601_20260906.jsonl \
              $COLLECTOR_DATA_DIR/forecast-history/day_20260921.jsonl seed/stories.jsonl.gz
```

Each cell counts past cases (`k` came true of `n`, from `measures` distinct measures or storylines), replayed through the
same code the live forecasts run: Q2 from the official record's history (every measure, every week from 2025 on), Q1 and
Q3 from news (story rows as `processor stories` writes them from a layer 3 data folder). The file says which record and
which news it was counted on (`record_as_of`, `sources`). Rebuild it when the record or the backfilled news grows.

The news is replayed day by day with the live feed's window (`v2/replay.py`), and a storyline is counted once, on the
day it first appears. `--until TIME` counts only the cases issued before a time: step 6 fits its baseline that way
(`scripts/forecast_train.py`). The committed file was counted before the replay used the feed's window, on every
earlier day of each stretch; recounted on the same inputs, Q1's 30-day cell is 9 of 212, not 9 of 203, and Q2 and Q3
are the same.

## `news_model.json`

The news model of step 6 as `scripts/forecast_train.py` fitted it (`$COLLECTOR_DATA_DIR/forecast-history/step6/`,
version `20260802-54d55b78`): weights fitted on the news and the record before 2026-08-03, the start of the sealed test
period. The API reads one thing from it: Q1's weights, to order the "Unconfirmed news" list of `POST /v2/official`
(`v2/user_measures.py`). No probability from it is served. Copy the file again after a new fit.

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

The probabilities of the three forecast questions (step 3 of `docs/official-verification/PLAN.md`). Step 6's news
model was to replace them where it did better on its sealed test; none does (2026-12-09), so they price every
question. Written by `scripts/base_rates.py`; the committed file (`20261213-232fd837`) was counted on 2026-12-13 on
the record of 2026-12-13 01:48 UTC built again with that day's rule fixes (`docs/evaluation/README.md`, section 7;
the build is `data/official_staging/final/as-of-20261213T0148`, code `f165ae7`, 356 measures) and all 16 backfilled
weeks (the export `forecast_step6.sh` writes):

```
uv run python scripts/base_rates.py --record <the record's folder> --workers 10 \
    --stories $COLLECTOR_DATA_DIR/forecast-history/step6/stories_20260518_20260906.jsonl
```

The file before it (`20261209-c622ba56`) was counted on 2026-12-09 on the same weeks and the record with the old
rate rule. The new rule changes which reports link to which measures
(`docs/official-verification/KNOWN_ISSUES.md`, issue 1), so 13 Q1 and Q3 cells moved a little (Q1, all kinds, 90
days: 58 of 1,033 to 57 of 1,039; Q3 rate: 90 of 142 to 93 of 145); the 48 Q2 cells are the same. The one before
that (`20261202-2726d34e`) was counted on the two backfilled weeks finished then (24 August to 6 September), 21
September and 26-27 September; the last two stretches are outside the backfill and no longer counted.

Each cell counts past cases (`k` came true of `n`, from `measures` distinct measures or storylines), replayed through the
same code the live forecasts run: Q2 from the official record's history (every measure, every week from 2025 on), Q1 and
Q3 from news (story rows as `processor stories` writes them from a layer 3 data folder). The file says which record and
which news it was counted on (`record_as_of`, `sources`). Rebuild it when the record or the backfilled news grows.

The news is replayed day by day with the live feed's window (`v2/replay.py`), and a storyline is counted once, on the
day it first appears. `--until TIME` counts only the cases issued before a time: step 6 fits its baseline that way
(`scripts/forecast_train.py`).

## `backtest.json`

The rates on the measures page, replayed over the official record (`docs/evaluation/README.md`, section 1), which
`GET /v2/track-record/backtest` serves. Written by `scripts/backtest.py`; the committed file
(`20261213-3bd5ac5b`) was built on the same build of the record as `base_rates.json` (a test holds the two to
the same record):

```
uv run python scripts/backtest.py --record <the record's folder>
```

It counts nothing from news, so it needs only the record. Rebuild it whenever `base_rates.json` is rebuilt.

## `news_model.json`

The news model of step 6 as `scripts/forecast_train.py` fitted it and its sealed test scored it, once, on 2026-12-09
(`$COLLECTOR_DATA_DIR/forecast-history/step6/2026-12-09-test/`, version `20260802-5c511f29`): weights fitted on the
news and the record before 2026-08-03, the start of the test period. The API reads one thing from it: Q1's weights,
which passed the test, to order the "Unconfirmed news" list of `POST /v2/official` (`v2/user_measures.py`). No
probability from it is served. The test period is used: a new fit needs new weeks to be tested on.

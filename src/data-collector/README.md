# Data Collector

Collects GDELT GKG 2.0 batches (every 15 min), archives the raw zip, and writes one cleaned Parquet file per batch. No filtering and no Jev calls here — those belong in `data-processor`.

## Run

```bash
uv sync
uv run collect                                        # latest available batch (steps back up to 2h if GKG is late)
uv run collect --ts 20261016170000                    # one specific batch
uv run collect --backfill 20261016170000 20261016180000   # every batch in range, inclusive
```

Re-running is safe: a batch whose Parquet already exists is skipped. Batches that were `missing` (GDELT 404) are retried on the next run.

## Output (under `$COLLECTOR_DATA_DIR`, default `./data`)

| Path | Content |
|---|---|
| `raw/gkg/{ts}.gkg.csv.zip` | Original GDELT file, untouched |
| `clean/gkg/{ts}.parquet` | One row per article: the 27 GKG columns (all strings) + `title`, `pub_time` (UTC, ~40% null), `crawl_time` (UTC), `batch_ts` |
| `runs.jsonl` | One line per run: `ts`, `status` (ok / missing / error), `lookback`, `n_articles`, `duration_s`, `error` |

All timestamps are UTC (`YYYYMMDDHHMMSS`). Boston is UTC−4 (EDT) / UTC−5 (EST).

## Code

| File | Role |
|---|---|
| `config.py` | Constants and env-driven settings |
| `gdelt.py` | Latest timestamp, download one batch (404 → `None`) |
| `parse.py` | zip bytes → DataFrame (pure, no I/O) |
| `storage.py` | All disk I/O — the only file to change for GCS |
| `cli.py` | `collect(ts)` pipeline + CLI |

## Known behaviour

- GKG often lags `lastupdate.txt` by 15–60 min; `collect` steps back automatically.
- `pub_time` comes from `<PAGE_PRECISEPUBTIMESTAMP>` in `Extras` and is missing for ~40% of articles; fall back to `crawl_time`.

## TODO (handoff)

- [ ] `storage.py`: write raw + clean to GCS instead of local disk
- [ ] `append_run`: write to Postgres `ops.collector_runs` instead of `runs.jsonl`
- [ ] Schedule `collect` every 15 min (Cloud Scheduler → Cloud Run Job)
- [ ] Backfill the evaluation window (Aug–Sep 2026); consider BigQuery for large ranges
- [ ] `tests/test_parse.py` with a small fixture
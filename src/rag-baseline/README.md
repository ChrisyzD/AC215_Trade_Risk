# RAG Baseline

Proof-of-concept counterfactual for the main system: retrieve GKG news that was visible
before an as-of date, hand it to Gemini, and get back trade-policy alerts with an 8-week
probability. No event aggregation, no priors, no calibration — that is the point. It
establishes the floor the Jev pipeline has to beat.

**Status: legacy (milestone 2).** Nothing runs it in production: there is no compose service and no deployment. CI
and `make test` still run its tests. Its 2026-10-18 run (gitignored, under `data/baseline/`) is the source of the
API's committed v1 demo seed, `src/api-service/seed/events.jsonl`, which `src/api-service/scripts/build_seed.py`
builds (`make seed`).

Embeddings run **locally** (no API calls, no quota); only generation calls Gemini.

GTA labels are not collected yet, so there is **no evaluation here**. The output schema is
settlement-ready, and the only quality signals available are run-to-run stability and a
manual spot-check.

## Run

```bash
uv sync
uv run baseline doctor                     # embedding device, torch arch list, API key presence
uv run baseline build-corpus               # clean GKG -> candidates.parquet
uv run baseline build-index                # candidates -> index.parquet (local embeddings)
uv run baseline run --as-of 2026-10-18 --lookback-days 14 --repeats 3
uv run baseline audit     --as-of 2026-10-18    # independent leakage check over the traces
uv run baseline stability --as-of 2026-10-18    # agreement across repeats
uv run baseline spotcheck --as-of 2026-10-18 --n 10
```

`build-corpus` needs `COLLECTOR_DATA_DIR` pointing at what `data-collector` wrote.
`run` needs `GEMINI_API_KEY` in the repo-root `.env`.

Start small before spending quota: `--queries 1 --repeats 1`.

## Configuration

Environment variables, read in `config.py`. The nearest `.env` (from the working directory up, then from the
package) fills in those not set.

| Variable | Default | What it sets |
|---|---|---|
| `GEMINI_API_KEY` | none | Needed by `run` |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Generation model |
| `BASELINE_TEMPERATURE` | `0` | Generation temperature |
| `BASELINE_SLEEP_S` | `1.0` | Pause between Gemini calls (free-tier pacing) |
| `COLLECTOR_DATA_DIR` | `data` | What data-collector wrote; `build-corpus` reads `clean/gkg/` under it |
| `BASELINE_DATA_DIR` | `data/baseline` | Every output (see Output below) |
| `BASELINE_EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | Local embedding model |
| `BASELINE_EMBED_DEVICE` | `auto` | Embedding device |
| `BASELINE_FULLTEXT` | `1` | `0` turns off the late full-text fetch |

## Testing

```bash
cd src/rag-baseline && uv run pytest -q      # also in `make test` and CI
```

## Point in time

Everything for as-of `t` uses only records visible at `t`. The availability timestamp is
`crawl_time` (when GDELT published the batch), **never** `pub_time`. Measured on real data,
3.07% of rows carry a `pub_time` later than their `crawl_time` and 1.42% are more than a
week stale, so filtering on publication time would both leak and drop. The admissible
interval is half-open: `t - lookback_days <= crawl_time < t`.

The filter lives inside `retrieve.search()`, which takes `as_of` as a required argument —
callers cannot forget it. `tests/test_pit.py` locks this down, and `baseline audit`
re-checks it against the written traces as a separate safety net.

One known impurity: full text is fetched *now*, not as of `t`. News bodies rarely change,
but the trace records `fetched_at` so it is visible rather than assumed away.

## Country codes

GKG locations are **FIPS 10-4**; alert fields are **ISO 3166-1 alpha-2**. They collide on
real codes — FIPS `UK` is the United Kingdom while ISO `GB` is, FIPS `GB` is Gabon, FIPS
`AS` is Australia while FIPS `AU` is Austria, FIPS `CH` is China while ISO `CH` is
Switzerland. `vocab.py` holds both maps and `tests/test_vocab.py` pins every collision.

## Output (under `$BASELINE_DATA_DIR`, default `./data/baseline`)

| Path | Content |
|---|---|
| `candidates.parquet` | One row per de-duplicated article that passed the cheap filter, plus its `card` |
| `index.parquet` | `GKGRECORDID`, `crawl_time`, `vector` (L2-normalised) |
| `fulltext/{sha1}.txt` | Extracted article bodies, cached by URL |
| `traces/{as_of}.jsonl` | One line per LLM call: prompt, retrieved ids, raw output, model version, usage |
| `alerts/{as_of}/run{n}.json` | Validated alerts for one repeat |
| `reports/stability_{as_of}.md` | Agreement across repeats |
| `reports/spotcheck_{as_of}.md` | Manual review sheet |

## Code

| File | Role |
|---|---|
| `config.py` | Constants, env-driven settings, the 20 standing queries |
| `vocab.py` | Controlled vocabulary; FIPS/ISO maps |
| `schema.py` | `LLMAlert` (what Gemini returns) and `Alert` (what we store) |
| `corpus.py` | Cheap filter, dedupe, card building |
| `pit.py` | Point-in-time window and masks |
| `embed.py` | Local sentence-transformers index |
| `retrieve.py` | As-of-aware cosine retrieval |
| `fulltext.py` | Late body fetch for retrieved documents only |
| `generate.py` | Gemini structured call + citation verification |
| `trace.py` | JSONL call log |
| `report.py` | stability / spotcheck / audit |
| `cli.py` | Subcommands |

## Known behaviour

- The model cites documents **by GKG record id only**; URLs are filled in from the
  retrieval set, so a citation cannot be invented. Ids outside the set are dropped and
  counted in the trace as `dropped_alerts`.
- Empty `alerts` is a valid answer and is expected for queries with no live measure.
- `sps_tbt` alerts can never settle against GTA — GTA does not record SPS/TBT. Neither
  does it record UN Security Council sanctions, which matters because `SANCTIONS` is the
  highest-frequency trade theme in GKG.
- Only GDELT's English feed is collected, so non-English coverage of EU/JP measures is
  systematically missing.

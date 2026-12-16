# Forecaster

Forecasting for Trade Risk Weekly: the baselines both probability paths must beat, the H1/H5
analyses, and the Gemini knowledge-cutoff probe. The plan is in
[docs/archive/ambition/PLAN.md](../../docs/archive/ambition/PLAN.md); results go to [LOG.md](../../docs/archive/ambition/LOG.md).

**Status: offline.** A research and training tool (hazard models, baselines on the AD/CVD and Section 301 cases),
run by hand or in Docker; it is not deployed and nothing runs it on a schedule. Its one output the system uses is
`export-app`, which writes the committed `src/api-service/seed/measures.json.gz` that the API's `/v2` loads
(`make app-data`, compose service `forecaster-export`). The daily forecasts of the live path are written by the
api-service (`forecast-live`), not here.

## Run

```bash
uv sync
uv run pytest
export GOOGLE_GENAI_USE_VERTEXAI=true GOOGLE_CLOUD_PROJECT=dulcet-record-511903-t2 GOOGLE_CLOUD_LOCATION=global
uv run forecaster cutoff-probe --model gemini-3.5-flash-lite --out /tmp/trade-risk-cutoff-probe
```

Gemini goes through Vertex AI on `locations/global` with Application Default Credentials
(`gcloud auth application-default login`), with `GEMINI_API_KEY` as the fallback, as in the
api-service. Every call records the served `model_version`, thinking level and token counts (thought
tokens included). A version change for one model id logs `ALERT gemini model version changed`.

## Path (a) v0: hazard model

```bash
make train                      # from the repo root, in Docker: fit on development, score on validation
make train WANDB=online         # same, logged to Weights & Biases (WANDB_API_KEY in .env)
uv run forecaster train-path-a  # without Docker
```

One row per action candidate per week; each week ends in nothing, effective or terminated (withdrawal is a
competing outcome). A multinomial logistic regression gives the weekly hazards; P(effective by a date) is the
cumulative incidence over the weeks to that date, so it answers any PO date. Official features only for now.
Each run writes `metrics.json` (scores per period, paired Brier intervals by candidate bootstrap, calibration,
coefficients, the registry's sha256 and the commit) and `predictions.parquet` to `data/path_a/<UTC timestamp>/`.
A period with fewer than 10 settled events is reported `inconclusive`. Results go to LOG.md.

In Docker: `make test-docker` runs the tests in `dev-forecaster`; `docker compose run --rm dev-forecaster bash` opens
a shell with the source mounted and the registry at `/registry` (read-only).

## Model search (`experiment`)

```bash
uv run forecaster experiment --track adcvd      # 301, adcvd or all (default); log: data/experiments/<track>/
```

`experiments.py`: rolling-origin folds (fit on rows closed before 1 January of each test year 2020-2024, forecast that
year), a promotion rule fixed before the first run (paired log-loss upper bound below 0 by candidate bootstrap, mean
Brier no worse), and every run, winners and losers, appended to `runs.jsonl` in the log folder (`--log-dir`). It
prints each round and the champion. 2025 is sealed and never read.

## App export (`export-app`)

```bash
make app-data                                   # from the repo root, in Docker: writes src/api-service/seed/measures.json.gz
uv run forecaster export-app --out /tmp/m.json.gz
```

`app_export.py`: for every AD/CVD case, each Monday's forecast from the champion (`stage + dur_bins`, C=2, "main")
and the near miss that adds Commerce's deadline windows ("second opinion"), fitted per year on rows that closed
before 1 January of that year, as in `experiments.py`. It keeps the cumulative P(effective) for 0-52 weeks ahead, the
stage-duration baseline, each fold's weekly hazard by duration bin and the base rates per stage, and the case's ITC
and Commerce notices with availability times. HS headings come from the statistical reporting numbers in the ITC
notice text, the petition date from its `DATES:` line. News is hand-linked for the worked example only (design brief
Appendix A); the linker is C3. The panel stops before 2025, so nothing sealed is read.

## Modules

| File | Role |
|---|---|
| `gemini.py` | Client (Vertex AI first, API key fallback), one call with no tools and temperature 0, per-call record |
| `cutoff_probe.py` | Multiple-choice probe on executive-order titles by two-month block; trade titles dropped before use; measured cutoff and path (b)'s window start (PLAN 3.4) |
| `h5.py` | Days between Section 301 stages, development period only (PLAN 5, H5) |
| `baselines.py` | Weekly point-in-time panel and the three baselines: stage, stage + duration, announced date (PLAN 0, 3.6) |
| `hazard.py` | Path (a): weekly outcomes, features known at `t`, the hazard model and P(effective by a date) |
| `path_a.py` | Train on development, score against the baselines on validation, W&B logging, sealed-period guard |
| `tracks.py` | Weekly panels per track (Section 301, AD/CVD, both) with Commerce features known at `t`; the registry folders |
| `experiments.py` | `experiment`: rolling-origin evaluation, the fixed promotion rule, the run log |
| `h1.py` | H1: GDELT GKG mentions before each pre-registered episode's first Federal Register document (PLAN 5) |
| `app_export.py` | The web app's data: weekly out-of-fold forecasts, curves, basis and official records per AD/CVD case |
| `cli.py` | The `forecaster` command |

## Configuration

| Variable | Default | Used for |
|---|---|---|
| `FORECASTER_REGISTRY_DIR` | `../measure-registry/data/registry` | The Section 301 registry (`train-path-a`, `experiment`, `export-app`). The images set `/registry`; `forecaster-export` sets `/registry-data/registry` |
| `FORECASTER_ADCVD_DIR` | `registry_adcvd` next to the registry folder | The AD/CVD registry (`experiment --track adcvd\|all`, `export-app`) |
| `FORECASTER_DATA_DIR` | `data` (`/data` in the images) | Default output of `train-path-a`, `experiment` and `export-app` |
| `WANDB_PROJECT` | `trade-risk` | W&B project of `train-path-a --wandb` |

`h1 --registry` does not read `FORECASTER_REGISTRY_DIR`; it defaults to `../measure-registry/data/registry`. The Gemini
settings of `cutoff-probe` are under Run.

## Testing

```bash
cd src/forecaster && uv run pytest -q      # offline; also in `make test` and CI
```

## Caveats

- Settlement is **provisional**: scheduled effective dates from the notices, not yet verified
  against HTS releases. The announced-date baseline is therefore right by construction for now.
- H5 and the baselines read the measure registry (`../measure-registry/data/registry`). Until the
  adjudication queue links undocketed China modification notices to their investigations, those
  notices count as separate candidates. That shortens H5's "first document to effective" and
  lowers the panel's base rate.
- The cutoff probe reads 2025–2026 executive orders under a declared exception (PLAN 3.4): trade
  titles are filtered before use and only per-block accuracy is reported. Raw answers go to
  `/tmp`, never into the repo.

## H1: does news lead the Federal Register?

```bash
uv run forecaster h1 --dry-run          # bytes and cost per episode, nothing billed
uv run forecaster h1 --cap-usd 5        # refuses to run if the dry-run estimate is above the cap
```

Reads `gdelt-bq.gdeltv2.gkg_partitioned` only, always with a partition filter, on development-period
windows around the pre-registered episodes in `h1.py`. Needs gcloud ADC with BigQuery job rights on
the project. Matches and `h1_summary.json` go to `data/h1/` (gitignored). Results are in
`docs/archive/ambition/LOG.md`.

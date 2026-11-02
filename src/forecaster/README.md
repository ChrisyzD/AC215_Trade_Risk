# Forecaster

Forecasting for Trade Risk Weekly: the baselines both probability paths must beat, the H1/H5
analyses, and the Gemini knowledge-cutoff probe. The plan is in
[docs/ambition/PLAN.md](../../docs/ambition/PLAN.md); results go to [LOG.md](../../docs/ambition/LOG.md).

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

## Modules

| File | Role |
|---|---|
| `gemini.py` | Client (Vertex AI first, API key fallback), one call with no tools and temperature 0, per-call record |
| `cutoff_probe.py` | Multiple-choice probe on executive-order titles by two-month block; trade titles dropped before use; measured cutoff and path (b)'s window start (PLAN 3.4) |
| `h5.py` | Days between Section 301 stages, development period only (PLAN 5, H5) |
| `baselines.py` | Weekly point-in-time panel and the three baselines: stage, stage + duration, announced date (PLAN 0, 3.6) |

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
`docs/ambition/LOG.md`.

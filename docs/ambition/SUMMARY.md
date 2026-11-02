# Trade Risk Weekly: the plan on one page

Full plan: [PLAN.md](PLAN.md). Decisions and evidence: [LOG.md](LOG.md). Branch `feat/ambition-plan`, no PR yet.

## The goal

A small importer who uses this makes better purchase-order decisions than one who doesn't, and **we can show it on history**: early warning of a trade measure, a probability that is honest, and a public track record.

## What changes, and what stays

- **The unit is a candidate measure, not an article.** A candidate is registered the first time we see it, in the news or in an official document. It stays in the registry whether it takes effect, gets withdrawn or fades away, so the "didn't happen" cases are counted.
- **Official records are the judge.** The Federal Register and HTS releases settle whether and when a measure took effect. No model grades itself.
- **Our news pipeline stays central.** GDELT → layer 1 → layer 2 (Jev) → full-text fetch → **Gemini** reads the article. Gemini extracts the measure, stage, HS codes, countries, dates and which candidate a story belongs to, and writes the user's report. The news stream is the only source for the rumor stage, non-US measures and the evidence users read.
- **Two probability paths, compared head to head**, both against an "official announcements only" baseline:
  - **(a)** official features first, news features flagged, into a statistical hazard model. Backtested on 2018–2024 and on sealed 2025.
  - **(b)** Gemini's own probability (`gemini-3.5-flash-lite`, the default for all Gemini calls). Scored only after its measured training cutoff (January 2025): forecasts issued March 2025–September 2026, plus the live run from November. The 2025 part opens together with the sealed periods.
- **Section 301 first.** It is the only track with a free, dated, complete outside judge. Other measures are labelled "not backtested" until they have one.

## Rules that keep the numbers honest

- **2025 is sealed.** No query touches it until the model is frozen. Acceptance rules are written in PLAN §7 before any window is opened, and every final run is logged, pass or fail.
- **Gemini predicting outcomes is only scored on data it can't have seen.** Its extraction and report writing run on history, with a human leakage spot-check.
- **Underpowered results say "inconclusive", not "pass".** Path (b) has an expected 90–140 independent episodes, so only 2–3 calibration bins will have enough data.

## The 12/15 demo

1. **Query → report**: describe your business in one sentence and get the measures that hit your HS lines, with P(effective by your PO date), the duty change, a suggested action and sources, next to what the official-only feed would show.
2. **Event page**: the official timeline, the news timeline and three probability lines over time.
3. **Report card**: every matured forecast, three paths side by side.

If we fall behind, PLAN §9.4 lists what to cut and in what order. The **minimum demoable version** is path (a) on official features, Section 301, the three screens, on GKE.

## Checkpoints

| | Date | Delivers | Course |
|---|---|---|---|
| C1 | 11/06 | CI ✔, Section 301 registry ✔, H1/H5 tests, baselines | |
| C2 | 11/11 | Path (a) v0 plus baseline, W&B, pipeline, API on Cloud Run | MS3 |
| C3 | 11/24 | Fetch, Gemini extraction, leakage spot-check, news linked | |
| C4 | 11/30 | Post-cutoff comparison, Gemini reports, app on real data | MS4 |
| C5 | 12/12 | Sealed 2025 results, GKE, retrain gate, public URL | MS5 |

## Budget (approved 2026-11-01)

- **$20/week** while running.
- **One-time backfill up to $175**: first a pilot of at most $20. If it lands within ±20% of the estimate, the rest proceeds in batch mode and finishes before 12/31, when Gemini prices double.

## Done so far

- **CI** on every push: tests, lint and coverage for every service. Coverage today: collector 96%, processor 74%, api 94%, rag-baseline 71%, registry 87%.
- **`src/measure-registry/`**: 430 USTR documents → 74 Section 301 candidates, 2018–2024. 69 cases are queued for human adjudication.
- **Gemini moved to Vertex AI** in api-service, with the API key as fallback and no key files. That is the only change to an existing service, made at the team's request.

## What we need from you

1. An owner for each checkpoint, and two people for human validation: the adjudication queue and the leakage spot-check.
2. Someone with project IAM rights runs the Vertex AI setup in `src/api-service/README.md`: enable the API, create the `trade-risk-gemini` service account, and grant `roles/aiplatform.user`. Then confirm the pinned model id. Gemini then bills to our GCP credits, and the API key stays as a fallback.
3. A free api.data.gov key and a GTA demo key.
4. Views on disruption: test it against measurable delay or price outcomes before deciding whether it stays.

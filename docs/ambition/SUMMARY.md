# Trade Risk Weekly: the plan on one page

Full plan: [PLAN.md](PLAN.md). Decisions and evidence: [LOG.md](LOG.md).

> **Status on 2026-11-28.** This page describes the plan of 2026-11-01. C3 was not delivered and the plan has been
> cut: the main line is the GDELT news stream (storylines matched to the user, `docs/matching`); the official-records
> forecaster (path (a)) is a side track and gets no further work, so 2025 stays sealed; path (b) becomes Gemini's
> judgment of a storyline's next stage; and getting each 15-minute GDELT batch onto the page is added. The full list is at
> the top of [PLAN.md](PLAN.md#status-on-2026-11-28-what-is-cut-what-is-reduced-what-stays).

## The goal

A small importer who uses this makes better purchase-order decisions than one who doesn't, and **we can show it on history**: early warning of a trade measure, a probability that is honest, and a public track record.

## What changes, and what stays

- **The unit is a candidate measure, not an article.** A candidate is registered the first time we see it, in the news or in an official document. It stays in the registry whether it takes effect, gets withdrawn or fades away, so the "didn't happen" cases are counted.
- **Official records are the judge.** The Federal Register and HTS releases settle whether and when a measure took effect. No model grades itself.
- **Our news pipeline stays central.** GDELT → layer 1 → layer 2 (Jev) → full-text fetch → **Gemini** reads the article. Gemini extracts the measure, stage, HS codes, countries, dates and which candidate a story belongs to, and writes the user's report. The news stream is the only source for the rumor stage, non-US measures and the evidence users read.
- **Two probability paths, compared head to head**, both against an "official announcements only" baseline:
  - **(a)** official features first, news features flagged, into a statistical hazard model. Backtested on 2018–2024 and on sealed 2025.
  - **(b)** Gemini's own probability (`gemini-3.5-flash-lite`, the default for all Gemini calls). Scored only after its measured training cutoff (January 2025): forecasts issued March 2025–September 2026, plus the live run from November. 2025 (and the rest of this window) is opened once, for both paths together, after both are frozen.
- **Section 301 first.** It is the only track with a free, dated, complete outside judge. Other measures are labelled "not backtested" until they have one.

## Rules that keep the numbers honest

- **2025 is sealed.** No query touches it until paths (a) and (b) are both frozen; then it is opened once, for both together. With a ~1.7% weekly event rate, Brier alone would favour "never happens", so log loss and recall/lead on the events that did happen are reported beside it. Acceptance rules are written in PLAN §7 before any window is opened, and every final run is logged, pass or fail.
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
2. Vertex AI is set up (API enabled, `trade-risk-gemini` service account with `roles/aiplatform.user`). Teammates who run Gemini locally need `roles/aiplatform.user` on their own account, or use the API-key fallback.
3. A free api.data.gov key and a GTA demo key.
4. Views on disruption: test it against measurable delay or price outcomes before deciding whether it stays.

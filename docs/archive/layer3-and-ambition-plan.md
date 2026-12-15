# Layer 3 and the ambition plan

Status: note of 2026-11-11. The ambition plan (`docs/archive/ambition/PLAN.md`, draft 5, on the unmerged branch
`feat/ambition-plan`) is not settled yet. This note lists where layer 3, as built, differs from it, so the team can
decide once the plan is settled. Nothing here changes layer 3.

Layer 3 was built as a filter and tagger: one Gemini call per article layer 2 keeps, on the article's full text
(`src/data-processor/README.md`, section Layer 3). Candidate linking, historical replay and probabilities were left
out on purpose. The plan calls the same step "Gemini extraction" (§3.3–§3.5) and asks more of it.

## Where they agree

- **The cascade:** layer 2 → full-text fetch → Gemini reads the article (§0.6, §3.3).
- **Gemini access:**
  - Vertex AI with ADC, and the API key as the fallback;
  - tools off, temperature 0;
  - `model_version` and token counts (thought tokens included) recorded on every answer;
  - an alert when a week mixes model versions (§3.4).
- **Fetching:**
  - an honest user agent, at most 2 requests per host, no paywall workarounds;
  - a body of at least 500 characters, otherwise the GKG card;
  - `text_source` recorded (§3.5).
- **Disruption:** monitored, with no probability. This matches the plan's demo cut and H4.
- **Nothing is dropped.** Every article layer 2 keeps gets a row (relevant, borderline or none), so anything a
  later step of the plan needs to read is still there.
- **Two of the plan's open questions now have measurements:**
  - *Full text matters (H2).* With flash-lite on the same 300 dev articles, sending the GKG card instead of the text
    cut relevant recall by 36 points.
  - *Live fetch success.* 89% of kept articles about 7 weeks old gave a body. The plan's own probe also found 89%
    live on pages two months old.

One small difference: the plan alerts when weekly fetch success falls below 85%; layer 3 alerts below 75%
(`FETCH_OK_MIN_SHARE`).

## Decisions that differ

### 1. Model

**Plan (§3.4, §6).**
- `gemini-3.5-flash-lite` for every Gemini call.
- `gemini-3.8-flash` replaces it only if it is clearly better on extraction accuracy. The test is 120 articles from
  2019–2026, labelled by two people on four fields: measure, stage, HS codes and dates.
- Path (b) and report writing then use the winning model.

**Layer 3.**
- The default profile is `quality`: gemini-3.8-flash with prompt v1.
- It was chosen on relevance precision and recall against Opus reference labels, on 2026 weeks. On the test week
  its precision is 8.7 points higher than flash-lite's.
- The `economy` profile (flash-lite with prompt v2) is kept and has been evaluated. Switching is one environment
  variable.

**Knock-on effect.** If 3.8-flash also became path (b)'s model, path (b)'s window would start on 2025-10-01 instead
of 2025-03-01. That follows from the plan's own rule and 3.8-flash's measured cutoff of August 2025. Most of 2025
would fall outside the window.

**To decide:** whether layer 3 and path (b) must use the same model, and if so, which.

### 2. Weekly budget

**Plan (§6).**
- A $20 cap, with an alert at $16. The plan records it as approved by the team on 2026-11-01.
- Its line for Gemini extraction is $5.1 a week. That assumes batch prices and about 3,000 articles, because it
  reads at most 3 per story cluster per day.

**Layer 3.**
- Every kept article (about 7,000 a week) goes through an online call.
- That costs about $22 a week with `quality` (about $45 from 2027-01-01) and about $11 with `economy`.
- With Jev's $5.4, even `economy` reaches the plan's alert level before path (b), reports, BigQuery and Cloud Run
  are counted.
- Layer 3's own weekly alert is set at $30 (`WEEK_BUDGET_USD`).

**Why the volumes differ.** Layer 3 does not group articles before fetching. On the two evaluation weeks,
grouping similar titles within 3 days and reading at most 3 per group per day cut calls by only 6–7%. Reading 1 per
group cut them by about 20%. The gain is small because layer 1 already merges identical titles.

**Measured lever.**
- Batch prediction on the `us` endpoint costs 55% of the online price: about $12 a week with `quality`, $6 with
  `economy`.
- It has been probed but not built (`src/data-processor/experiments/layer3/PROMPTS.md`).
- Batch answers can take up to 24 h.

### 3. What counts as validation

**Plan (§4.1, §3.4).**
- Subagent labels are not validation; people from the team are.
- Every extraction field that path (a) uses on history needs a human leakage spot-check:
  - 60 items per field, stratified by later outcome;
  - a masking test;
  - a comparison before and after the model's cutoff.

**Layer 3.**
- It was accepted against Opus 5.5 subagent labels: effort medium on the dev week, xhigh on the check round and the
  test week.
- Its overlap with human labels is 18 test-week rows from the title-only human audit (PR #14).

**Consequence.** Under the plan, layer 3's numbers are diagnostics. Its fields still need the human checks before
path (a) uses them on history. Disruption in particular: the plan notes that AI labels over-call disruption (13 of 27
in the human audit), so layer 3's disruption precision of 70%, measured against an AI reference, may be optimistic.

### 4. Point in time for historical runs

**Layer 3.**
- `available_at` is the latest of the crawl time, the fetch time and the answer time. That is right for live runs.
- A 2019 article processed today gets an `available_at` in 2026. Under the point-in-time invariant, that row can
  never be used as of 2019.

**Plan (§3.1, §3.4, §3.5).** Historical extraction is allowed, with Wayback text first and the human spot-check.

**To decide before any backtest uses layer 3:** a replay rule. One option is a separate replay availability time
(crawl time plus a fixed delay) for rows from a historical run, kept apart from the live `available_at`.

## What the plan needs that layer 3 does not produce yet

Each item below adds to layer 3; none changes what exists.

Any change to the prompt changes its fingerprint, and the sealed test week (20260928) has been used. So a prompt
change needs a newly labelled week. Collecting the new fields into one prompt version is cheaper than adding them one
at a time.

| The plan needs | Layer 3 now | What it would take |
|---|---|---|
| The registry candidate a story belongs to, or "new candidate" (§3.4) | Not done, by design (step 4) | A linker step after layer 3, with its own human labels (§4.1) |
| Dates: announced, scheduled effective, comment deadline (§3.4) | `effective_date` only, and only when the text states it | New prompt fields |
| The legal basis, to route news to an instrument's model: Section 301, 232, AD/CVD (§0.4, §2) | `instrument` puts 301 and 232 tariffs both under `import_barrier`. The legal basis appears only in the free-text `measure_name` | A field such as `legal_basis`, or parsing `measure_name` |
| The registry's stages (`initiated`, `proposed`, `determination`, `final`, ...) | News stages: `rumor`, `proposal`, `passed`, `in_force`, `suspended_or_lifted`, `unknown` | A mapping table. The plan uses the news stage only before an official document exists, so the prompt need not change |
| Runs on history: layer 1 as BigQuery SQL, then stories in windows around candidates (§3.3) | `processor layer3` reads one day of layer 2's processed output | A second entry point that takes a list of articles. The functions in `layer3.py` are pure and can be reused |
| A Wayback snapshot first for articles before 2026, with `text_source` values `wayback` / `live` / `card` (§3.5) | Live pages only, with `text_source` values `full_text` / `gkg_card` | An archive source in `fulltext.py` (its fetch log already has a `via` field for one), and agreed value names |
| Story clusters (§3.5) | None. Every article is fetched (decision 2) | Still needed for linking in step 4 |
| Batch prediction for backfills (§6) | Probed on `us`, not built | See decision 2 |
| Candidate-level warning recall as the measure (§3.3, H3) | Article-level agreement only | Measurable once step 4 exists: does layer 3 lose any measure that layer 2 kept? |

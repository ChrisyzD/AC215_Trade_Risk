# Layer 3: prompts, models and decisions

The decision log of layer 3's design, in the order things happened. Numbers come from `layer3-eval`; the result
files are in `results/`. Every rate is agreement with the reference labeller, not accuracy.

## Setup (2026-11-11)

- **Weeks.** Dev week 20260921 (design); test week 20260928, sealed until the decision rules below are fixed.
  - Both weeks' layer-2 kept sets are rebuilt from the frozen v2_mean full scores at 0.605: 7,751 and 6,741
    articles.
  - Each set is frozen in a random order, and a sample is a prefix of that order.
- **Texts.** Fetched once on 2026-11-11, about 7 weeks after publication, with the processor's `fulltext.py`, then
  frozen. 89.4% of the first 600 dev URLs gave a body of at least 500 characters (88.6% on the test week).
- **Reference labels.** Claude Code subagents, model Opus 5.5 at effort medium (the user's choice, 2026-11-11), blind,
  in batches of 20. Each subagent sees only the labellers' part of `GUIDELINE.md` and the same text Gemini is sent.
  - Dev: 300 sample rows and the 30 human-audited rows outside the sample; 1.38M tokens.
  - Consistency: 29 rows labelled again under new ids gave the same label 96.6% of the time (kappa 0.94) and the
    same relevant-or-not decision every time.
  - One batch skipped one article; that article was labelled alone and added to its batch (the batch's token count
    includes it).
- **Model.** `gemini-3.5-flash-lite` on Vertex AI, temperature 0, thinking MINIMAL, no tools, safety off.

## v1 on the dev week (300 sample rows, 330 calls, $0.50)

The reference classes are 95 policy, 67 disruption, 78 borderline and 60 none.

| Rate | v1 |
|---|---|
| relevant precision | 70.7% [64.4, 76.8] |
| relevant recall | 89.5% [84.6, 93.9] |
| relevant F1 | 79.0% [74.4, 83.3] |
| share kept as relevant | 68.3% (the reference: 54.0%) |
| reference none marked relevant | 60.0% (36 of 60) |
| reference borderline marked relevant | 30.8% (24 of 78) |
| reference relevant lost to borderline / none | 9.9% / 0.6% |

- **Fields**, on the 84 rows both call relevant policy:
  - implementers 88% the same;
  - effective date 88%;
  - direction 86%;
  - instrument 74%;
  - stage 74%;
  - affected 63%;
  - HS codes overlap at chapter level whenever both give codes, but the 4-digit sets match in only 17%.
- **Cost:** 3,498 input and 192 output tokens per call, no thought tokens, no cached tokens: $0.0015 per call, about
  $10.7 for 7,000 articles a week.

### The diagnostics (paired with v1 on the same rows)

| Variant | Rows | Relevant precision | Relevant recall | Accuracy | Note |
|---|---|---|---|---|---|
| gemini-3.8-flash, thinking LOW | 200 | +20.9 pt [+14.2, +28.2] | +1.0 pt [−5.7, +7.8] | +17.5 pt [+10.0, +24.5] | $0.0032 per call; no thought tokens either |
| v1 on the GKG card only | 300 | −2.5 pt | −36.4 pt [−44.5, −29.6] | −12.0 pt | the full text is what finds the relevant articles |
| v1 again (repeat) | 300 | +1.9 pt | +0.6 pt | +1.3 pt | same class on 89.3% of rows, same relevant decision on 92.0%: temperature 0 is not deterministic |

gemini-3.8-flash would cost about $22 a week at its price until 2026-12-31, and about $45 a week from 2027-01-01.

### What v1 gets wrong

Where the reference says none or borderline and v1 says relevant (60 rows), the stories fall into a few kinds:

- passenger travel: flights, air traffic control, airports, ferries, road traffic;
- domestic measures that do not act at the border: subsidies, a GST cut, producer prices, consumer rules, fuel-economy
  standards, an internal carbon-market reform;
- sanctions on services or people: airline bans, sanctions on entities;
- war and military news that hits no trade target; arms deals;
- business news: a closure, a new shipping route; a customs drug seizure; a local strike;
- talks, memorandums, UN speeches and pledges, which v1 promotes to relevant.

Where the reference says relevant and v1 says borderline (16 rows), most are analysis, summits or talks whose main
subject is a specific named measure, such as the US-China truce extension or China's rare-earth export controls.

## v2 (written 2026-11-11, before any v2 result)

v2 changes only v1's section 1:

- a two-question test: a border measure on goods, or a named event that hits goods traded across borders;
- a main-subject rule: analysis, commentary or a summit about a specific named measure is policy;
- the exclusions the guideline already implies, listed explicitly.

The answer schema, the rendering of an article and `GUIDELINE.md` do not change, so the dev labels stay valid.

### Decision rules, fixed before v2 is run

1. **v2 replaces v1** if its relevant F1 on the dev sample is higher than v1's (the paired point estimate) and its
   relevant recall is at most 2 pt lower.
2. **Dev targets**, proposed and to be confirmed by the user before the test week: relevant recall ≥ 0.90 and
   relevant precision ≥ 0.80 against the reference.
3. **If the chosen flash-lite prompt meets both targets**, it goes to the test week.
4. **If it does not**, at most two more prompt versions are tried on the dev week (four in all). If none meets the
   targets, the choice between a weaker flash-lite and gemini-3.8-flash, with its cost, goes back to the user.

## v2 on the dev week (330 calls, $0.53)

Paired with v1 on the same 300 sample rows:

| Rate | v1 | v2 | v2 − v1 |
|---|---|---|---|
| relevant precision | 70.7% | 77.8% | +7.1 pt [+3.0, +11.3] |
| relevant recall | 89.5% | 88.9% | −0.6 pt [−4.3, +2.6] |
| relevant F1 | 79.0% | 83.0% | +4.0 pt [+0.7, +7.2] |
| reference none marked relevant | 60.0% | 30.0% | −30.0 pt [−43.8, −17.0] |
| disruption recall | 80.6% | 71.6% | −9.0 pt [−16.9, −1.5] |

- **Rule 1:** F1 is higher and recall is 0.6 pt lower, so **v2 replaces v1**.
- **Rule 3:** v2 misses both targets narrowly (recall 88.9%, precision 77.8%).
- **For reference:** gemini-3.8-flash with v1's prompt, on the first 200 sample rows, has precision 89.3% and recall
  88.5%.

Where v2 still disagrees with the reference:

- 23 borderline marked relevant: mostly talks, progress reports, pledges, defences of existing deals and exporter
  programmes with no new step on a particular measure;
- 18 none marked relevant: excluded kinds that v2 still lets through, such as airline sanctions, a state consumer rule,
  a domestic subsidy and an arms deal;
- 11 disruption not marked relevant: production losses read as company or domestic news, such as a plant halt, droughts
  and a heatwave cutting crops or milk, and a storm closing ports.

## v3 (written 2026-11-11, before any v3 result)

v3 is v2 with three changes:

- a decision order at the top of section 1;
- a "not specific enough" list for policy: talks, progress reports, pledges, defences of existing arrangements, and
  programmes that help exporters without changing a measure;
- a rule that a plant, farm region or port losing output of a traded good is disruption even in a story about one
  country; v2's "company closures" becomes "a firm going out of business".

The schema, the rendering and `GUIDELINE.md` are unchanged. The same rules apply: v3 replaces v2 under rule 1, and the
targets of rule 3 are unchanged.

## v3 on the dev week (flash-lite 330 calls, $0.54; gemini-3.8-flash on the first 200 sample rows, $0.71)

| Variant | Rows | Precision | Recall | F1 | Per call | 7,000 a week at list price |
|---|---|---|---|---|---|---|
| flash-lite v2 | 300 | 77.8% | 88.9% | 83.0% | $0.00160 | $11.3 |
| flash-lite v3 | 300 | 81.3% | 83.3% | 82.3% | $0.00160 | $11.4 |
| gemini-3.8-flash v1 | 200 | 89.3% | 88.5% | 88.9% | $0.00320 | $22.5 (about $45 from 2027) |
| gemini-3.8-flash v3 | 200 | 93.7% | 85.6% | 89.5% | $0.00360 | $24.9 (about $50 from 2027) |

Paired comparisons:

- **v3 − v2 on flash-lite:** precision +3.5 pt [−0.6, +8.1], recall −5.6 pt [−11.0, 0.0], F1 −0.7 pt
  [−4.7, +3.2]. By rule 1, **v2 stays**. On flash-lite the prompt now trades precision against recall rather than
  improving both. Its run-to-run noise (8% of relevant decisions flip between identical runs) is of the same size.
- **gemini-3.8-flash − flash-lite, both on v3:** precision +14.1 pt [+6.9, +21.3], recall +2.9 pt [−4.8, +10.3], F1
  +8.3 pt [+2.5, +13.9]. Most of the gain is on the reference's none articles: 2.6% marked relevant against 31.7%.
- **v3 − v1 on gemini-3.8-flash:** precision +4.4 pt [−1.2, +9.9], recall −2.9 pt [−9.8, +3.9], F1 +0.6 pt; disruption
  recall −8.9 pt [−19.1, 0.0].

No variant meets recall ≥ 0.90 against the reference. gemini-3.8-flash v1's 88.5% has an interval that reaches 94.5%.

### Explicit caching (an estimate, to be measured)

The prompt is the same for every call: about 3,150–3,300 of the 3,800–4,000 input tokens (v2–v3). Cached input costs
a tenth of the input price. Caching the prompt would bring flash-lite v2 to about $5.8 a week and gemini-3.8-flash to
about $9 a week until 2026-12-31 (about $18 from 2027), storage included. No variant has been measured with caching
yet.

## gemini-3.8-flash v1 on the whole dev sample (130 more calls, $0.42)

On all 300 sample rows: precision 91.2% [86.8, 95.1], recall 90.1% [85.4, 94.3], F1 90.7% [87.1, 93.8]. That meets
both proposed targets. Paired with flash-lite v2: F1 +7.7 pt [+3.6, +11.8], precision +13.4 pt [+8.3, +18.9], recall
+1.2 pt [−3.9, +6.5].

Two caveats raised by the user (2026-11-11):

- v2 and v3 were written from flash-lite's errors, so they may not be the best prompts for gemini-3.8-flash. On its
  first 200 rows, gemini-3.8-flash v1 disagreed with the reference on relevance in 23 rows. These were mostly rows the
  reference labeller itself marked low confidence: 12 of 38 low, 10 of 110 medium, 1 of 52 high.
- The reference (Opus 5.5 at effort medium) may itself be wrong. That is tested by a check round below.

## Check round check_xhigh (written before any of its labels)

The same blind setup (same guideline, instructions and inputs, new ids) is used with Opus 5.5 at effort xhigh, the
user's choice, on 151 dev rows:

- 100 random rows of the sample;
- the 71 sample rows where flash-lite v2 or gemini-3.8-flash v1 disagrees with the reference on relevance.

20 rows are in both groups. The check labels are kept apart from the reference (`labels/check/`). A trial batch of 26
measures their quota cost first.

`layer3-eval check-report` reports:

- the agreement of the two labellers on the random rows;
- on the disagreement rows, which side the xhigh labeller takes;
- each variant's precision and recall on the random rows against either labeller.

### Check round results (151 rows, Opus 5.5 at xhigh, 0.56M tokens)

**The two labellers on the 100 random rows:**

- same class 91.0% (kappa 0.87); same relevant decision 93.0% (kappa 0.86);
- relevant share 60% (medium) and 57% (xhigh): xhigh is a little stricter;
- no row swaps policy and disruption; the differences are relevant against borderline (5 one way, 2 the other) and
  borderline against none.

**On the rows where a variant disagrees with the reference, xhigh mostly sides with the reference (medium):**

| Variant | Rows it disagrees on | xhigh sides with the variant | with the reference |
|---|---|---|---|
| flash-lite v2 | 59 | 8 | 51 |
| flash-lite v3 | 44 | 7 | 37 |
| gemini-3.8-flash v1 | 30 | 7 | 23 |

**Against either labeller on the random rows, the ranking does not change:**

| Variant | Precision vs medium | vs xhigh | Recall vs medium | vs xhigh |
|---|---|---|---|---|
| flash-lite v2 | 82.8% | 76.6% | 88.3% | 86.0% |
| flash-lite v3 | 89.7% | 84.5% | 86.7% | 86.0% |
| gemini-3.8-flash v1 | 91.8% | 85.2% | 93.3% | 91.2% |

These are 100 rows, so the intervals are about ±8 pt.

**Conclusion:** the medium reference is reliable for this purpose. Most of the disagreements are Gemini's errors.

**gemini-3.8-flash v1's 23 errors that both labellers confirm:**

- 11 are analysis, commentary or previews whose subject is a specific named measure (a diesel export ban, rare-earth
  export controls, the Russia sanctions act, chip controls, a summit where tariff cuts are on the table): the labels
  say policy, and the model says borderline;
- 8 are statements, condemnations, opinion and military news about an ongoing disruption with no new event: the labels
  say borderline or none, and the model says disruption;
- 3 are production or supply losses (a heatwave and milk, a drought and beef, an EU fuel shortage) that the model calls
  borderline or none.

v3's "new concrete step" wording works against the first group, which explains why v3 lowered gemini-3.8-flash's
recall.

## v4 (written 2026-11-11, before any v4 result)

The user chose gemini-3.8-flash for the next try and the xhigh labeller for the test week. v4 is written for
gemini-3.8-flash. It is v1 plus three short rules taken from its confirmed errors:

- an article whose main subject is a specific named measure is policy even with no new step: analysis, an explainer,
  opinion, or a summit or talks where the measure is on the table;
- statements, condemnations, speeches, opinion and military news about an ongoing disruption that report no new event
  and no change in it are borderline; threats against military targets are none;
- a heatwave, drought, storm, plant halt or shortage that cuts the output or supply of a traded good is disruption
  even in a story about one country.

None of v2's or v3's flash-lite rules are included. This is the fourth and last version under rule 4; a validation set
will be added if more versions are needed.

**Rule:** v4 replaces v1 on gemini-3.8-flash if its relevant F1 on the 300 dev sample rows is higher (the paired point
estimate) and its relevant recall is at most 2 pt lower. The check round's xhigh labels are reported alongside, as a
second view.

## v4 on gemini-3.8-flash (dev, 330 calls, $1.10)

Paired with gemini-3.8-flash v1 on the 300 sample rows: precision, recall and F1 all +0.0 pt. Policy recall is +8.4 pt
[+3.2, +14.3]: the named-measure rule works. Disruption recall is −10.4 pt [−20.0, 0.0]: the statements rule reaches too
far. Against the xhigh labels on the 100 random rows, v4 has precision 86.4% and recall 89.5%; v1 has 85.2% and 91.2%.

**Rule:** F1 is not higher, so **v1 stays** for gemini-3.8-flash. On this model the prompt now moves errors between
categories, and F1 sits at about 90-91%. That is close to the reference's own noise: the medium and xhigh labellers
agree on relevance on 93% of rows.

Prompt design is closed (four versions). **Candidate: gemini-3.8-flash with v1.** The test week is labelled by Opus 5.5
at effort xhigh (the user's choice), on 300 sample rows plus the audited rows, with 10% repeats.

## Test-week rules (confirmed by the user on 2026-11-11, before any Gemini call on the test week)

- **Week.** 20260928, sealed until now: its texts were frozen on 2026-11-11, and no Gemini answer on it has been read.
- **Reference.** Opus 5.5 at effort xhigh (round `test_r1`), on 300 sample rows: the first 300 of the week's frozen
  order. The 17 audited rows outside the sample are reported against the human labels only. A share of the rows is
  labelled twice to measure consistency.
- **Variants.** Two of the `FINAL_MAX` = 2 slots are used:
  - **gemini-3.8-flash v1** (thinking LOW) is the candidate, and the acceptance test applies to it;
  - **flash-lite v2** is a comparison: its rates and its paired difference from the candidate are reported, but not
    tested.
- **Acceptance.** Relevant recall ≥ 0.85 **and** relevant precision ≥ 0.80, as point estimates on the 300 sample rows
  against the xhigh reference.
  - Reported with them: 95% intervals, policy and disruption separately (not tested), fields, cost.
  - Basis: on dev, against the xhigh labels on 100 random rows, the candidate had precision 85.2% and recall 91.2%.
    The thresholds leave about 5 pt for sampling.
- **Outcome.** If the candidate passes, production layer 3 becomes gemini-3.8-flash with v1 (step 8). If it fails,
  there is no production change, and the decision goes back to the user.

## Test-week result (2026-11-11)

**Reference labels.** Opus 5.5 at xhigh, round `test_r1`: 317 rows, 1.29M tokens. The 32 rows labelled twice gave the
same label 93.8% of the time (kappa 0.90) and the same relevant decision 96.9% of the time. The reference classes on
the 300 sample rows are 105 policy, 68 disruption, 78 borderline and 49 none.

**The runs.** Both variants answered all 317 rows (`final_runs.jsonl`, 2 of 2 slots): gemini-3.8-flash v1 for $1.01,
flash-lite v2 for $0.50. Every answer was valid and stopped normally.

| Against xhigh, 300 sample rows | gemini-3.8-flash v1 (candidate) | flash-lite v2 (comparison) | candidate − comparison |
|---|---|---|---|
| relevant precision | **88.4%** [83.7, 93.1] | 79.7% [74.2, 85.4] | +8.7 pt [+3.5, +13.7] |
| relevant recall | **88.4%** [83.9, 93.0] | 90.8% [86.2, 94.8] | −2.3 pt [−6.6, +2.3] |
| relevant F1 | 88.4% [84.9, 91.8] | 84.9% [80.9, 88.5] | +3.6 pt [+0.2, +7.5] |
| reference none marked relevant | 4.1% | 24.5% | −20.4 pt |
| reference borderline marked relevant | 23.1% | 35.9% | −12.8 pt |

**Acceptance:** recall 88.4% ≥ 0.85 and precision 88.4% ≥ 0.80. **gemini-3.8-flash v1 passes.** The comparison would
have missed the precision threshold by 0.3 pt.

The rest of the candidate's result, reported but not tested:

- **Policy:** precision 90.0%, recall 85.7%.
- **Disruption:** precision 69.9%, recall 75.0%. The weak spot is the line between policy and disruption (10 reference
  policy rows called disruption) and between borderline and disruption (11 rows).
- **Fields**, on the 90 rows both call relevant policy:
  - implementers 93% the same; direction 92%; stage 92%; effective date 89%; instrument 82%; affected 78%; evidence
    70%;
  - HS codes: where both give codes, the 4-digit sets match in 89%.
- **Disruption fields:** type 78%, chokepoint 96%, status 88%.
- **By input:** with the full text, recall is 90.3%; with only the card (37 rows), 72.2%.
- **Human audit**, 18 rows labelled from titles only: layer 3 agrees with the human 88.9% of the time, and the
  reference 94.4%.
- **Cost:** 3,441 input and 164 output tokens per call, no thought tokens: $0.0032 per call, about $22 for 7,000
  articles a week. Prices double from 2027-01-01; explicit caching is not yet measured.

**Decision (rule set of 2026-11-11):** production layer 3 becomes **gemini-3.8-flash with prompt v1, thinking LOW**
(step 8).

## A post-hoc run: gemini-3.8-flash v4 on the test week (requested by the user, 2026-11-11)

This run was requested after the test results above had been seen, so it is recorded as **post hoc**: logged with
`post_hoc: true` in `final_runs.jsonl`, outside the two planned slots. Under the rules its result is for information
only. It cannot replace v1 in production. That would need a held-out set: the dev rows 300-599 of the order, or a new
week.

**Result (post hoc, 317 calls, $1.04).**

- **v4 alone:** precision 88.2% [83.1, 92.9], recall 86.7% [81.6, 91.5], F1 87.5%.
- **v4 − v1, paired on the 300 sample rows:** precision −0.2 pt [−4.4, +3.5], recall −1.7 pt [−5.2, +1.2], F1 −1.0 pt
  [−4.0, +1.5]. Policy recall and disruption recall are both +0.0 pt: v4's dev-week gain in policy recall did not
  replicate, and neither did its dev-week loss in disruption recall.
- **Agreement:** the two prompts make the same relevant decision on 92.3% of rows.
- **Fields:** mixed. Effective date 93% against 89%, instrument 79% against 82%, stage 89% against 92%.

This confirms the dev-week reading: on gemini-3.8-flash, v1 and v4 are not distinguishable. **Production stays on v1.**

## Production profiles and explicit caching (2026-11-11)

**Profiles.** Production layer 3 runs one of two evaluated profiles, chosen with `LAYER3_PROFILE`:

- **quality** (the default): gemini-3.8-flash, prompt v1, thinking LOW; fingerprint `32016019b11d`;
- **economy**: gemini-3.5-flash-lite, prompt v2, thinking MINIMAL; fingerprint `a00e2202a943`. It is kept so that the
  cost can be halved later. On the test week it reached precision 79.7% and recall 90.8%.

Both fingerprints are pinned, and each equals the identity that was evaluated.

**Explicit caching.** Measured with 50 calls of gemini-3.8-flash v1 on dev rows ($0.16):

- **The global location is refused.** Creating a cache there fails with `400 FAILED_PRECONDITION`: an org policy
  (`constraints/gcp.resourceLocations`) blocks the resource. The fallback worked, and all 50 calls sent the instruction
  and answered normally.
- **No regional alternative.** gemini-3.8-flash is not offered in us-central1 or us-east5 (404).
- **What could be cached anyway** is only the system instruction (v1: 1,667 tokens). The answer schema (about 1,100
  tokens) is sent with every call.

So caching stays off (`LAYER3_EXPLICIT_CACHE=0`), and the quality profile costs about $22 a week until 2026-12-31.

## Batch prediction: probed, not built (2026-11-11)

The user asked for Vertex AI batch prediction (half price), then deferred it after the probe: it only saves cost, and
layer 3 is wrapped up first. This records the probe and what building it would take. The probe cost under $0.01.

**Where a batch job can run.** Each probe job held three real dev-week requests, one JSONL line each with a top-level
`key`. Each request was built with the SDK's own converter (`_GenerateContentParameters_to_vertex`), so it is the body
an online call sends. The files went to `gs://trade-risk-data/layer3-batch/probe/` and were deleted afterwards.

| Location | Result |
|---|---|
| `global` | Refused when the job is created: `400 FAILED_PRECONDITION`, org policy `constraints/gcp.resourceLocations`, as for explicit caching. |
| `us-central1` | Passes the policy, but neither model is served there (404 online and in batch). The other US and EU regions tried also return 404. |
| `us` (multi-region) | Works for both models. |

This corrects the explicit-caching note above: the `us` multi-region endpoint serves gemini-3.8-flash, online too, so
explicit caching could be tried there. It is untested.

**The two jobs on `us`** (gemini-3.8-flash with v1 and LOW; gemini-3.5-flash-lite with v2 and MINIMAL):

- **Time.** About 7 min 20 s from creation to the end: about 4.5 min queued and 3 min running. Creating a job takes
  about a second. How long a day's 1,000-1,300 requests would take is not measured.
- **Output.** Every line comes back with its `key`, the request, an empty `status` and the response. All 6 responses
  pass `gemini.outcome()` as ok.
- **Model and tokens.** `modelVersion` is `gemini-3.8-flash` or `gemini-3.5-flash-lite`, the strings online answers
  record. Prompt tokens equal those of the online answers to the same articles (3,167 / 4,318 / 3,523 on
  gemini-3.8-flash), so the requests are the same. No thought tokens, as online.
- **Answers.** On gemini-3.8-flash one of the three labels differs from the online answer (online borderline, batch
  relevant); on flash-lite one category differs. Three rows cannot show whether batch differs more than online noise.
- **Billing tier.** `usageMetadata.trafficType` is `ON_DEMAND`; the API has no batch value for it, so a response
  cannot show the tier. The billing report by SKU can, about a day later. The probe is too small to show there.

**Price** (the official pricing page, Batch tab, read 2026-11-11). Non-global endpoints cost 10% more than global, so
batch on `us` costs 55% of the online global price, not 50%.

| Per 1M tokens: input / cached input / output | Online, global (now) | Batch, `us` |
|---|---|---|
| gemini-3.8-flash, until 2026-12-31 | $0.75 / $0.075 / $3.75 | $0.4125 / $0.04125 / $2.0625 |
| gemini-3.8-flash, from 2027-01-01 | $1.50 / $0.15 / $7.50 | $0.825 / $0.0825 / $4.125 |
| gemini-3.5-flash-lite | $0.30 / $0.03 / $2.50 | $0.165 / $0.0165 / $1.375 |

For 7,000 articles a week, `quality` would drop from about $22 to about $12 (from 2027, from about $45 to about $25),
and `economy` from about $11 to about $6. If the org policy allowed `global`, batch would cost 50%, and explicit
caching would work there too.

**What building it would take** (the user's plan, 2026-11-11):

1. **Submit and collect, as two steps.**
   - Submit: write the keys missing from the week's cache as JSONL lines `{"key", "request"}`, with each request built
     as in the probe. Upload them to GCS, create the job, and record its state in `processed/layer3/batch/`. A day is
     never submitted twice.
   - Collect: once the job is done, match the results by key and judge each response with `gemini.outcome()`. Write
     ok and blocked answers to the week's cache with `backend` `vertex_batch`. Then `run_day` publishes as usual.
   - Sweep: lines with an error, invalid answers (the online call is their one more ask), and anything not back in time
     go to online calls.
   - Unchanged: the fingerprint, and the rule that a day with an unjudged article is not published.
   - Price: `PRICES` gets the batch tier, and `usd`, `--plan` and the weekly record use the tier of each answer.
   - Tests with a fake batch client: matching back, a partial failure, and a second submit of the same day.
2. **Validate** on the dev week's 300 sample rows, never the test week. Compare batch with the existing online answers:
   agreement, precision and recall. The rule: batch may differ from online by no more than online differs from itself.
   gemini-3.8-flash has no online repeat on the dev week yet, so that run (about 300 calls, about $1) comes first.
3. **Record** the result here. Whether batch becomes the default is the user's decision.

Two more things to weigh at that point:
- **Delay.** Answers come back minutes to hours later, which delays the instant alerts.
- **Two endpoints.** Batch would run on `us` while the online sweep stays on `global`: the same model name and
  fingerprint, but different endpoints. The validation would test whether that matters.

## v5: the announced rate (written 2026-12-01, before any v5 result)

Step 5 of [docs/official-verification/PLAN.md](../../../../docs/official-verification/PLAN.md). The official record
(step 1) reads the rate each signed text sets; the forecast of whether a measure lands at the rate that was announced
also needs the rate the news announced. v5 is v1 plus one policy field, `announced_rate`: the duty, tariff or tax rate
in percent the article states for its main measure (the new rate of a change, the highest of several, null when none
is stated). One bullet after `effective_date` and one schema field in the same place; every other word is v1's, so
the labels should not move. The check is that they do not.

**The noise floor first.** gemini-3.8-flash v1's repeat run on the dev week stopped after 53 rows. It is completed
(277 calls) before v5 runs, so that v5's difference from v1 can be read against v1's difference from itself.

**Rule:** v5 replaces v1 in the quality profile if, on the 300 dev sample rows and paired with v1, relevant precision,
relevant recall and policy recall each move by no more than 2 pt or by no more than v1's repeat moves them, whichever
is larger, and v5 changes the relevant decision on no more rows than the repeat does, plus 2 pt. The rates have no
reference labels: each one must appear in its article's text as a percentage (checked by script), and 20 are read by
hand against the article.

## v5 on the dev week (2026-12-01: 277 + 330 calls, $4.01)

**The noise floor.** gemini-3.8-flash v1's repeat run is now complete (277 calls, $1.79). Paired with v1 on the 300
sample rows it keeps the same class on 95.3% of rows and the same relevant decision on 96.7%; its precision, recall
and policy recall move by +0.0 pt each (intervals about ±2.7 pt). This repeat is also the one the batch validation
above needs.

**v5 against v1** (330 calls, $2.22), paired on the same 300 rows:

| | v1 | v5 | v5 − v1 [95%] |
|---|---|---|---|
| same relevant decision as v1 | | 96.7% | the repeat: 96.7% |
| relevant precision | 91.2% | 93.5% | +2.3 pt [+0.4, +4.8] |
| relevant recall | 90.1% | 88.9% | −1.2 pt [−4.3, +1.8] |
| relevant F1 | 90.7% | 91.1% | +0.5 pt [−1.5, +2.5] |
| policy recall | 84.2% | 86.3% | +2.1 pt [+0.0, +5.6] |
| disruption recall | 92.5% | 88.1% | −4.5 pt [−10.0, +0.0] |
| kept share | 53.3% | 51.3% | −2.0 pt [−4.0, +0.0] |

**Rule, as written:** not met. Relevant precision (+2.3 pt) and policy recall (+2.1 pt) moved by more than 2 pt, both
upward; recall moved within the noise, and v5 changes the relevant decision on as many rows as v1's own repeat. The
rule was two-sided where it should have said "no worse": v5 calls slightly fewer articles relevant (kept share −2 pt),
which raises precision. Disruption recall (−4.5 pt, interval reaching 0) is outside the rule and is noted here.

**The rates.** 11 of the 101 relevant policy rows have a rate (five 100s, three 0s, 500, 12.5, 5). Only 16 of the 101
texts state a duty-like percentage at all; most of the 9 left empty give shares of tariff lines ("duty-free access for
100 per cent of exports"), not rates. All 11 were read against their articles and follow the prompt's rules: the
Graham Act's "up to 100%", its 500% headline rate, the higher of two Indian edible-oil duties (cut to nil and to 5%),
duty-free access under the India-New Zealand agreement (0, kept: `_rate` accepts 0), and the forced-labor Section 301
rates of 10% and 12.5% (12.5), which the official record (measure-registry) also reads from USTR's notice.

**Cost:** 3,653 input tokens a call instead of 3,498 (+4%): about $47 a week instead of $45 at the online price.

**Decision:** v5 is switched in as the quality profile (fingerprint `bab11a8108d2`, `tokens_in` 3,650) in the working
tree, for the user to confirm or revert (one line in `config.LAYER3_PROFILES`). The economy profile (flash-lite, v2)
has no `announced_rate`; a backfill run on economy would need a v2-based version first.

**A results file was overwritten and restored.** `layer3-eval eval v1` wrote `results/v1-20260921.*`, which held
flash-lite's v1 result of 2026-11-11: a variant without `model=` means the profile's model of the day, gemini-3.8-flash
since the quality profile became the default. Restored from git; `report.py` now refuses to replace a results file that
records another identity (or none). The results above are under explicit names
(`v5_model-gemini-3.8-flash_thinking-LOW-20260921`, the two `compare-v1_model-…` files).

## The US-policy prefilter for the 2026 backfill (2026-12-02)

The backfill ([docs/official-verification/PLAN.md](../../../../docs/official-verification/PLAN.md), "Backfill")
sends layer 3 only what step 6 can use: articles layer 2 keeps and calls policy, that mention the US in the title, a
GKG location (FIPS code US) or a GKG organization (`layer3.us_policy`, rule `us_policy-v1`; switched on with
`LAYER3_INPUT=us_policy`, off on the live path). Measured on 2026-09-21, the day processed locally, against the
articles layer 3 (gemini-3.8-flash, v1) judged relevant policy with the US among the implementers (157). No call cost.

| layer 2 | kept by layer 2 | the rule keeps | recall on the 157 | lost because |
|---|---|---|---|---|
| Jev (that day's run) | 1,278 | 336 (26.3%) | 145 (92.4%) | 9 not policy at layer 2, 3 no US mention |
| the student (the backfill's layer 2) | 1,307 | 358 (27.4%) | 143 (91.1%) | 4 not kept, 8 not policy, 2 no US mention |

The parts, with Jev's categories: title alone 81.5%, location alone 80.3%, organization alone 63.1%; title or location
92.4% (332 kept); adding organizations keeps 4 more and finds no more on this day. Without the US condition (policy
only) recall is 94.3% at 527 kept; without the policy condition 98.1% at 756 kept. The rule meets the plan's target
(about 90% or more) at about a quarter of what layer 2 keeps: about $2.40 a day at v5's measured cost per call.

The day also showed a production bug: GKG sometimes holds a press release's whole body as the title, and the student
API refuses titles over 1,000 characters (422), which failed the whole call and so the day. `student.article` now
clips every field to the API's limits; the model reads only its first 64 tokens, so nothing it sees changes.

## gemini-3.7-flash v5 on the dev week (2026-12-02: 400 calls, $2.30)

Why: from 18:04 UTC on 2026-12-02 Vertex refused nearly every gemini-3.8-flash call from this project with 429, after
about 6,700 answered calls in the Pacific day, as on the day before (6,796; that refusal ended at 08:04 UTC, just
after midnight Pacific). No quota in the project's list explains it, and the error names none. gemini-3.7-flash and
gemini-3.5-flash-lite answered at the same time, so a second model could carry the backfill on such days. Asked by the
user; the test week is spent, so this is a dev-week reading only.

gemini-3.7-flash costs the same as gemini-3.8-flash (Cloud Billing Catalog, read 2026-12-02: $1.50 / $0.15 / $7.50 per
1M), and with thinking LOW it thinks a little (35 tokens a call): $0.0070 a call. Pass 1 met 69 429s of its own (and one
504); pass 2 answered them.

Paired with gemini-3.8-flash v5 on the 300 dev sample rows (reference: Opus medium):

| | gemini-3.8-flash v5 | gemini-3.7-flash v5 | 3.7 − 3.8 [95%] |
|---|---|---|---|
| same relevant decision | | 94.7% | (3.8's own repeat: 96.7%) |
| relevant precision | 93.5% | 91.9% | −1.6 pt [−3.6, −0.2] |
| relevant recall | 88.9% | 84.0% | −4.9 pt [−9.3, −0.6] |
| relevant F1 | 91.1% | 87.7% | −3.4 pt [−6.1, −0.9] |
| policy precision | 95.3% | 91.7% | −3.7 pt [−7.8, −0.3] |
| policy recall | 86.3% | 81.0% | −5.3 pt [−10.8, +0.0] |
| disruption recall | 88.1% | 82.1% | −6.0 pt [−13.3, +0.0] |
| relevant lost to borderline | 8.6% | 13.0% | +4.3 pt [+0.0, +8.8] |

Against the xhigh labels on the 100 random rows (`results/check_xhigh-v5_gemini-3.8-flash-vs-3.7-flash.md`):
precision 85.0% (3.8) and 85.7% (3.7), recall 89.5% and 84.2%. Policy fields on the rows both call relevant policy are
close to 3.8's (implementers 92%, stage 90%, effective date 99%, HS4 97%).

Reading: much closer to gemini-3.8-flash than flash-lite (whose precision was 9-14 pt lower), but it misses about one
relevant article in twenty more, mostly by calling it borderline, and policy recall falls the most. No decision yet:
whether the backfill uses it on days gemini-3.8-flash refuses calls is the user's call.

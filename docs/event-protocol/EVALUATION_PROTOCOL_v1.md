# Evaluation protocol v1 (`eval-protocol-v1`)

Compares the **Full-LLM baseline** (extraction → Gemini clustering) with **Alternative A** (extraction → event
encoder → candidate retrieval → selective Gemini clustering). Extraction is shared. This document specifies the
metrics. The scoring engine is **not** implemented yet (Task 7). Data: protocol run
`20261113T161932665333Z-6346d0` (CONTRACTS_v1.md).

## 1. Populations and their status

| Population | Articles | Use |
|---|---|---|
| Development | 43: the 40-article Gemini pilot plus 3 strong-duplicate partners (component closure) | prompt and guideline piloting, thresholds, K, windows, hyperparameters |
| Locked evaluation | 434 | scored once per frozen pipeline configuration (Task 7) |
| Not in cohort | 54: 40 `needs_review`, 13 `no_full_text`, 1 `excluded_partial_text` | not scored. 4 locked articles share a duplicate component with one of them (`dup_component_has_ineligible_member`) |
| Historical training candidates | strict chronological 43, event-disjoint 182 (weak, title-level) | encoder training **signals** only, never supervised gold |

**The locked cohort is article-level and duplicate-component-level locked. It is NOT independent at the event level.**
Development and locked evaluation come from the same day (2026-10-12) and share underlying events (for example the
US–Russia diesel deal). Locked scores can therefore be optimistic for anything tuned on development. A stronger
temporal held-out benchmark needs another, independently collected day. That is out of scope for v1, and no data is
collected or Layer 3 run now.

Known contamination of the locked cohort, which must be reported as sensitivity subsets
(`eval_articles.risk_reasons`):

| Flag | Locked articles | What it means |
|---|---|---|
| `hist_weak_labels_read` | 61 (gold dev 39, teacher_train 9, quarantine 13) | their title-level weak labels were readable. Gold dev and teacher_train were used to choose the Phase 3B article-clustering thresholds. **Do not reuse Phase 3B thresholds without re-selecting them on development** |
| `gold_prompt_pilot` | 5 | in the 44-article gold pilot used while designing extract-v2 |
| `prompt_design_llm_output_read` | 2 | their Gemini output (run `79c477`) was read while designing extract-v2 |
| `hist_unreadable_split` | 21 | in gold heldout_eval / human_annotation (not contamination; listed for completeness) |
| `identical_text_copy` | 12 | another locked article has the same text: report scores with and without collapsing copies |

Rules:
- No locked reference label, cluster label or score may be used for training, prompt work, threshold or K selection.
- Reference labels for locked articles live in their own run folder (CONTRACTS_v1.md, section 5).

## 2. Labels: silver vs human-verified

- Reference annotations (Task 2) are **silver** (`review_status = unreviewed`, cluster `status = silver`).
- Labels a human confirmed, corrected or added (`human_confirmed`, `human_corrected`, `human_added`,
  `human_adjudicated`) are **human-verified**.
- A clustering benchmark subset counts as human-verified only when it is **cluster-complete**: every member's
  assignment has been verified.
- Every metric is reported on (a) the silver locked cohort and (b) the human-verified subset, together with the silver
  error rate estimated from a random audit sample.

## 3. Extraction (mention level)

**Matching (frozen before Task 7).** Matching happens within an article only, between predicted mentions (extract-v2)
and reference mentions.
- Candidate pairs: the two mentions share at least one supporting chunk, or their descriptions have content-word token
  F1 ≥ τ_desc. Numbers and named actors count as content words.
- Score: `0.5 · Jaccard(supporting chunks) + 0.5 · description token F1`. This is deterministic and lexical: no
  embedding model, so the encoder under test cannot bias matching.
- One-to-one assignment that maximises the summed score. An exhaustive search is fine because articles have few
  mentions.
- A pair is a match when score ≥ τ_match. Pairs with τ_low ≤ score < τ_match go to human adjudication.
- τ values are chosen on development only and recorded with the scoring code hash.

**Metrics.**
- Mention precision, recall and F1 over matched pairs. Bootstrap CIs resample articles.
- **Zero-event articles:** an article-level 2×2 table (reference zero / non-zero × predicted zero / non-zero), with
  zero-event precision, recall and accuracy. Mentions predicted in reference-zero articles count as false positives.
- **Primary and secondary recall:** recall of reference mentions with `is_primary = true`, and separately of the
  others.
- **Multi-event coverage:** over articles with ≥ 2 reference mentions, the share of their mentions recovered and the
  share of those articles fully covered.
- Modality agreement and date agreement on matched pairs, reported separately; they do not change the match.
- **Scope variants:** metrics are reported for the full reference scope and for scopes defined by the open decisions
  (filters on `development_type` / `actor_type`, guidelines section 7). Predicted mentions matched to an out-of-scope
  reference mention are excluded under that scope. Unmatched predicted mentions stay false positives.

## 4. Clustering

### 4a. Aligned population (clustering quality alone)

- Population: matched mention pairs whose reference cluster status is not `uncertain` / `unresolved`.
- Both pipelines are scored on the **same** aligned set, which is the intersection when the predicted sets differ;
  its size is reported.
- Metrics:
  - pairwise precision, recall and F1;
  - B³ precision, recall and F1;
  - ARI as a secondary metric.
- Diagnostics:
  - **over-merging:** predicted clusters holding ≥ 2 reference events, the size of the largest impure cluster, and
    the precision of the top-5 largest predicted clusters;
  - **over-splitting:** reference events spread over ≥ 2 predicted clusters, and the mean number of fragments per
    reference event.
- **Singletons:** B³ includes them. Pairwise metrics ignore them by construction. Also report a non-singleton
  variant (reference events with ≥ 2 mentions) and the singleton rates of the predicted and reference clusterings.
- **Uncertain or unresolved mentions** are excluded from the primary score. Their count is reported. Sensitivity
  runs treat them (i) as singletons and (ii) as merged with their best-scoring reference event.

### 4b. End-to-end (different mention populations)

Unmatched predicted mentions (spurious) and unmatched reference mentions (missed) **must not disappear**. Representing
missed mentions as predicted singletons is **not unbiased**: it gives singleton credit (B³ recall 1/|event| per missed
mention, B³ precision 1) and favours pipelines that split. v1 therefore reports three conventions:

| Id | Convention | Note |
|---|---|---|
| E1 | Twinless mentions as singletons in the other clustering (the "system mention" B³ adaptation from coreference) | comparable with the literature; biased toward splitting |
| E2 | Strict B³: a missed reference mention contributes recall 0; a spurious predicted mention contributes precision 0 | penalises extraction errors in full; **proposed default** |
| E3 | Pairwise end-to-end: predicted pairs with an unmatched member are false; reference pairs with an unmatched member are missed | simple; dominated by large events |

**Before Task 7:** validate the conventions on synthetic cases (perfect extraction, all-missed, over-split,
over-merged) and on development, then freeze one as primary. Until then all three are reported, labelled
provisional.

## 5. Retrieval (encoder candidate generation, Task 6)

- **Stream order:** mentions arrive in `crawl_time` order, with ties broken by article_id and then mention index. The
  index for a query mention q holds only mentions with an earlier crawl_time. The same 15-minute batch is excluded; a
  variant includes it.
- **Warm queries:** q has at least one earlier SAME_EVENT mention in the index. Over warm queries only, report:
  - **Recall@5, Recall@10, Recall@20** (at least one positive in the top K) and all-positive Recall@K;
  - **MRR** of the first positive.
- **Cold-start queries** (no earlier same-event mention) are reported separately. For these, report the cold-start
  rate and the rate at which the top-1 candidate passes the selective-LLM threshold (wasted LLM calls).
- **Discrimination:** for warm queries that also have earlier RELATED_EVENT or SAME_TOPIC mentions, report the share
  where the best SAME_EVENT ranks above the best RELATED_EVENT, and above the best SAME_TOPIC, and the hard-negative
  intrusion rate in the top K.
- Also report an offline variant (whole-day index, no time restriction), labelled as such.
- Candidate recall is an upper bound on Alternative A's clustering recall. Report the two together.
- Single-day caveat: early queries see a tiny index. Report results by hour of crawl_time.

## 6. Costs

Each stage writes `COST_LEDGER` rows. Costs come from observed tokens times a verified price (`cost_kind = observed`)
or are explicitly `estimated`; there is never an invented price.

| Stage | Baseline | Alternative A |
|---|---|---|
| Shared extraction | ✓ | ✓ (same run) |
| Full-LLM clustering | ✓ | |
| Encoder training (fixed) | | ✓ |
| Encoder inference | | ✓ |
| Selective LLM clustering | | ✓ |

- **Per 1,000 articles:** a pipeline's summed marginal stage costs on the scored population, divided by the number of
  articles and multiplied by 1,000. Fixed training cost is reported separately and amortised.
- **Break-even volume:** N\* = C_train / (c_full − c_enc − c_sel), with per-article marginal costs measured at
  several population sizes. Full-LLM clustering cost may grow faster than linearly with the number of active clusters,
  so N\* is computed from the measured cost curve, not from a single point.
- **Reference point (measured, not a population rate):** the 40-article stratified pilot (`ffb19d`) used 108,273 input
  and 7,372 output tokens, $0.2177 at the price recorded in its manifest.

## 7. Freezing and reproducibility

1. Development only, until frozen: guideline version, matching τ values, scoring conventions, K list, windows,
   thresholds and model configurations.
2. Freeze: commit the scoring code and record its hash, the protocol run id, the extraction run id, the reference run
   ids, and these settings in a Task 7 manifest.
3. Locked scoring runs once per frozen configuration. Any change after looking at locked results creates v2 and is
   reported.
4. CIs: bootstrap over articles (extraction) and over reference events (clustering), with paired comparisons on the
   same resamples.

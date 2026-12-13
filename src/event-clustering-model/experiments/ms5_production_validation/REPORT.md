# MS5 data preparation and ML validation: 2026-10-12 production snapshots, quality and performance

Date: 2026-12-10 (UTC). Worktree `Trade_Risk-clustering-data`, branch `feat/clustering-integration-data`, based on
`e9cb968`. The production profile is unchanged: `bge-pretrained`, `BAAI/bge-small-en-v1.5@5c38ec7c`, `online_best`,
threshold 0.75, k 10, `same_article=false`, text `desc`. No model was retrained and no parameter was changed. All work
here cost **$0**: cache-only replay, no provider client, containers run with `--network none`.

Labels are LLM silver references (Opus, Grok, and their unified Train labels), not human ground truth. Test was not read.

The paid seven-day production run (B6/B7, 2026-11-30 .. 2026-12-06) is reported separately in
[RESULTS_7DAY.md](RESULTS_7DAY.md); the $0 statement above covers this report only.

## 1. Snapshots delivered (single day, both scopes)

Location (gitignored, read-only, with `SHA256SUMS` and `HANDOFF.md`):
`data/ms5-production/20261012/` in this worktree.

| | Policy | Disruption |
|---|---|---|
| Snapshot run | `20261210T042908756299Z-71139f` | `20261210T042924914451Z-177841` |
| Extraction | cache-only replay of `extract-v2` (475/475 cached) | pinned run `20261203T022749445442Z-4d3715` copied unchanged |
| Article status | ok 395, no_events 67 | ok 289, no_events 65, **invalid_output 1, api_error 1** |
| Mentions / clusters / singletons | 731 / 190 / 128 | 495 / 120 / 86 |
| Largest cluster (mentions / stories) | 233 / 189 | 93 / 76 |
| `complete_window` / `accept_partial` | true / false | false / true |
| Snapshot integrity (`check_snapshot.py`, `io.current`) | pass | pass |
| Story join (`assignments.story_id == story.id`) | 395/395 articles direct | 289/289 articles direct |
| Served-story coverage | 395 / 597 = 66.2% | 289 / 442 = 65.4% |
| Articles spanning more than one cluster | 206 | 114 |

The Policy snapshot reproduces the documented MS4 acceptance result: 731 mentions, 190 clusters, largest cluster 233.
The two Disruption failures are in the pinned run and are carried through as `partial`:

- `dcbaba8d24c77d49` is `invalid_output`. The DeepSeek fallback cited unknown chunk labels C1–C4 for a one-chunk
  article, in both attempts.
- `7fb88c3cea87c1a5` is `api_error`. Gemini never answered (49-chunk article), so it is not cached and needs a live call
  to recover.

Disruption is mixed-model: 286 mentions from Gemini and 209 from DeepSeek.

## 2. Unified volume and quality metrics (2026-10-12)

| Metric | Policy | Disruption |
|---|---|---|
| L3 judged articles (all categories) | 1,410 | 1,410 |
| L3 kept in scope (relevant + borderline), i.e. daily new served stories | 597 | 442 |
| Extractor candidates (tiers A+B / D+E) | 516 | 381 |
| Eligible (text usable) | 462 (89.5%) | 356 (93.4%) |
| Final outcome (ok + no_events) / eligible | 462 / 462 = **100%** | 354 / 356 = **99.4%** |
| Articles with ≥ 1 mention / eligible | 395 = 85.5% | 289 = 81.2% |
| Mentions per article with mentions | 1.85 | 1.71 |
| Served-story coverage | 66.2% | 65.4% |
| Requests / cached on replay | 475 / 475 (**100%**) | 365 / 365 (**100%**) |
| Repeats after an invalid answer | — | 10 |
| Original extraction cost | $2.64 | $2.81 (Gemini + DeepSeek) |
| Peak hour: eligible articles | 33 (13:00Z) | 29 (13:00Z) |

Other local days (L3 kept, Policy / Disruption): 20261026 432 / 289; 20261109 294 / 288; 20261116 581 / 296.
Disruption eligible 229–241 and mentions 264–330 on those days. Policy has no cached extraction for them.

## 3. Over-merging

### 3.1 The 233-mention Policy cluster

**Verdict: not a severe topic-level over-merge.** It is one dominant real event, with moderate absorption of related
sub-events.

- **What it holds.** The cluster is the Trump–Putin diesel deal of 2026-10-12, reported by 189 of the day's 395
  covered Policy stories: Russia to supply 300,000 t of diesel immediately, with US sanctions relief. Top terms:
  trump 201, diesel 195, russian 169, putin 86.
- **Same structure in the silver reference.** The Policy Train reference for this day has one positive component of
  194 mentions, holding 83.9% of all positive pairs (BGE fine-tuning report §1).
- **Judged pairs inside the cluster.**
  - 7,991 SAME_EVENT and 1,740 different (1,545 RELATED_EVENT, 191 SAME_TOPIC, 4 UNRELATED): pair precision **0.82**.
  - Similarity: mean pairwise cosine 0.80, 4.9% of pairs below 0.60, mean cosine to the seed 0.84.
  - The chain is moderate: depth up to 11, every link ≥ 0.757.
- **What it absorbed** (the RELATED_EVENT pairs): the Treasury general licence, the sanctions-waiver mechanics, and
  later tranche details. The reference treats these as related events, not the same event.
- **Correctly split.** The senators' bipartisan objection is a separate 60-mention cluster (pair precision 0.93).
- **One real topic merge at the third rank** (44 mentions, pair precision 0.79): the US Treasury licence is merged with
  Russia's own diesel export-ban changes and a Bulgarian export-ban decision.
- **Whole day (Policy):** pair precision 0.82, pair recall 0.94 over 16,397 judged pairs.

Integration consequence: one storyline would hold about half of the Policy News cards for that day. For comparison,
today's rule grouping on the same 1,039 stories builds a Policy **storyline of 213 stories** (largest rule event 96)
and a Disruption storyline of 248. BGE is therefore not producing larger groups than the current rules. The guard is
a product decision: an oversized flag, or a display cap per card.

### 3.2 Disruption is where chaining over-merge happens

- **Whole day:** pair precision **0.64**, recall 0.66 (10,080 judged Train pairs).
- **Largest cluster (93 mentions):** the Sohar tanker drone attack, merged with other Hormuz incidents (a projectile
  strike, the Musandam transit attack), the background Iranian blockade since March, and a September Saudi pipeline
  attack. Mean pairwise cosine 0.66, 35% of pairs below 0.60, pair precision 0.68 inside.
- **Riyadh airport attacks.** They are split into two clusters, 60 and 36 mentions. The 60 cluster mixes the 10/11
  October King Khalid attacks with the 6–7 October Abha and Riyadh attacks and closure extensions: pair precision
  **0.39**. 575 of its 578 cannot-link pairs are RELATED_EVENT.

`online_best` is single-link: every link is ≥ 0.75, but a chain of 4–9 links connects mentions whose own similarity is
0.40–0.60. This hits Disruption harder because incident reports share places and vocabulary (Hormuz, tanker, drone).

### 3.3 Integration finding (reported by the API integration session, 2026-12-10)

Session A's membership export reproduces the coverage and cluster sizes above. With BGE membership and the unchanged
rule relations (audit 01, option R1), the largest Policy **storyline** grows to about 290–297 stories and 70 events.
The archived rules gave 213 stories and 10 events.

- **Cause.** Thread and cross-stage links come from Layer 3 article fields, which describe the article's main
  development. The primary event comes from BGE `mention_index` 0. On multi-topic articles the two disagree. For
  example, a markets wrap whose BGE primary is the diesel cluster carries EU→CN `import_barrier` Layer 3 fields, so it
  threads the China–EU hybrid-car event into the diesel storyline.
- **Large clusters become link hubs.** Degree 57 for the Policy diesel cluster, 68 for the Disruption Hormuz cluster.
- **Witness gate.** A story creates links for its primary event only when its Layer 3 fields agree with that event's
  representative or majority. With the gate, the largest Policy storyline is 234–240 stories. Disruption is about
  245–250 stories with or without the gate, as with the rules.
- **Shortlist gap.** 73 Policy and 40 Disruption BGE events have only secondary members, so a primary-only shortlist
  never shows them.

The gate is the API session's decision. For ML quality this means cluster size alone underestimates the storyline
effect of large clusters.

## 4. Disruption Validation (pretrained BGE, production profile)

Validation = 20261026 + 20261109, 546 Disruption mentions. Opus eligible 248, Grok 214, both 201. All mentions are
clustered and scored on the masks. "window" clusters both days together (as in the fine-tuning report). "per day"
clusters each day alone (as the `--day` job does).

| Threshold 0.75 | B³ F1 Opus / Grok, both-eligible (201) | B³ F1 own mask | B³ P / R (Opus) | Judged-pair P (Opus / Grok) | Judged-pair R | Pair F1 | Largest cluster |
|---|---|---|---|---|---|---|---|
| Disruption, window | **0.951 / 0.953** | 0.934 / 0.952 | 0.911 / 0.995 | **0.646 / 0.761** | 0.763 / 0.663 | 0.700 / 0.708 | 62 |
| Disruption, per day | 0.956 / 0.957 | 0.937 / 0.956 | 0.927 / 0.987 | 0.677 / 0.804 | 0.740 / 0.639 | 0.707 / 0.712 | 47 |
| Policy, window (reference) | 0.919 / 0.922 | 0.900 / 0.920 | 0.866 / 0.978 | 0.552 / 0.586 | 0.947 / 0.897 | 0.698 / 0.709 | 36 |

- **Independent reproduction.** Window-mode scores equal the BGE fine-tuning report exactly: Disruption 0.951 / 0.953,
  Policy 0.919 / 0.922, pair F1 0.700 / 0.708.
- **B³ on the both-eligible mask looks better than the pairs do.** The mask keeps resolved, mostly small reference
  events: 201 of the 546 Disruption mentions. Judged-pair precision, which weights large clusters quadratically, shows
  over-merging. At 0.75, **35–45% of predicted same-event pairs are labelled different** in Validation Policy and in
  Disruption (Opus).
- **Threshold sweep (diagnostic only; production unchanged).**

| Threshold | Disruption B³ (both mask, O / G) | Disruption pair P / R (Opus) | Policy B³ (O / G) | Policy pair P / R (Opus) |
|---|---|---|---|---|
| 0.75 (production) | 0.951 / 0.953 | 0.646 / 0.763 | 0.919 / 0.922 | 0.552 / 0.947 |
| 0.78 | 0.962 / 0.957 | 0.719 / 0.681 | 0.955 / 0.952 | 0.603 / 0.730 |
| 0.81 | 0.971 / 0.965 | 0.816 / 0.564 | 0.949 / 0.942 | 0.771 / 0.695 |
| 0.83 | 0.947 / 0.940 | 0.834 / 0.449 | 0.947 / 0.941 | 0.853 / 0.581 |

The fine-tuning report found the same calibrated optimum (0.81). It was chosen on Validation, so it is optimistic.
Options for discussion (none applied):

- A higher threshold, 0.78–0.81.
- A per-scope threshold.
- Mean-link (`online_mean`) or average linkage instead of single-link.
- An oversized-cluster flag in the published contract.

Any change needs a Test-set confirmation and a user decision.

## 4a. Disruption threshold comparison (analysis only; production default stays 0.75)

Fixed: `online_best`, k 10, `same_article=false`, `desc`, pretrained weights. "Per day" clusters each Validation day
alone, as the `--day` job does. Pair scores use each annotator's direct judged pairs. Script:
`disruption_thresholds.py`; result: `results/disruption_thresholds.json`.

**Validation (20261026 + 20261109, 546 mentions), per day**

| Threshold | B³ F1 both-mask O / G | B³ F1 own mask O / G | Pair P / R / F1 (Opus) | Pair P / R / F1 (Grok) | Clusters | Singletons | Largest | p90 size | Clusters ≥ 20 |
|---|---|---|---|---|---|---|---|---|---|
| **0.75** | 0.956 / 0.957 | 0.937 / 0.956 | 0.677 / 0.740 / **0.707** | 0.804 / 0.639 / **0.712** | 194 | 135 | 47 | 4 | 5 |
| 0.80 | 0.964 / 0.958 | 0.946 / 0.957 | 0.748 / 0.636 / 0.688 | 0.865 / 0.547 / 0.670 | 264 | 196 | 44 | 3 | 4 |
| 0.81 | **0.967 / 0.961** | **0.948 / 0.957** | 0.804 / 0.565 / 0.664 | 0.886 / 0.458 / 0.604 | 283 | 213 | 33 | 3 | 4 |
| 0.85 | 0.916 / 0.908 | 0.903 / 0.904 | 0.905 / 0.345 / 0.500 | 0.969 / 0.261 / 0.411 | 344 | 278 | 23 | 2 | 1 |

Window mode (both days together) gives the same ordering: B³ both-mask 0.951/0.953, 0.963/0.957, 0.971/0.965 and
0.919/0.911; largest cluster 62, 47, 34 and 23.

**2026-10-12 production day (495 mentions; Train silver pairs, never seen by pretrained BGE)**

| Threshold | Clusters | Singletons | Largest (mentions / stories) | Clusters ≥ 50 | Pair P / R / F1 |
|---|---|---|---|---|---|
| **0.75** | 120 | 86 | 93 / 76 | 2 | 0.643 / 0.660 / 0.652 |
| 0.80 | 184 | 132 | 54 / 44 | 1 | 0.711 / 0.439 / 0.543 |
| 0.81 | 202 | 145 | 47 / 41 | 0 | 0.758 / 0.408 / 0.530 |
| 0.85 | 285 | 227 | 32 / 32 | 0 | 0.926 / 0.272 / 0.421 |

**Typical over-merging cases** (Validation, per day, 0.75):

1. *Saudi Arabia under Houthi attack, 20261026* (47 mentions, 38 articles). The cluster joins airport attacks and
   airport reopening, the East-West pipeline pumping-station strikes and a Shaybah oil-field attack. Opus judged pairs
   inside: 361 same, 342 RELATED_EVENT, pair precision 0.51. It survives at 0.81 as 33 mentions with pair precision
   0.53, so a threshold does not split it.
2. *Strait of Hormuz, 20261109* (45 mentions). The cluster mixes a vessel attack, war background (Iraq output losses,
   Iranian export disruption) and separate tanker incidents. Opus pair precision 0.67, with RELATED_EVENT and
   SAME_TOPIC pairs. It splits at 0.81.
3. *Hormuz tanker fires and mines, 20261109* (27 mentions). Several separate tanker fire and mine incidents are joined.
   Pair precision 0.64; at 0.85 it is still 14 mentions with precision 0.73.
4. On 10-12: the Sohar tanker attack plus other Hormuz incidents (93), and the Riyadh airport attacks of different
   dates (60, pair precision 0.39). Section 3.2.

**Reading.**

- Raising the threshold trades recall for precision almost one for one. Pair F1 is highest at 0.75, B³ at 0.81.
  0.85 is clearly too strict.
- The worst cases are **topic chains**: the same place, actor and vocabulary, but different incidents or dates. A
  higher threshold only partly fixes them. Case 1 keeps its precision near 0.5 at 0.81.
- The B³ masks miss them. The large over-merged clusters consist mostly of mentions outside the both-eligible mask
  (cases 2 and 3 have 0–4 eligible members), so B³ on the mask does not see them. The judged-pair metric does, which is
  why the two metrics disagree.
- No change is recommended from Validation alone. Before changing any default:
  - confirm on the untouched Disruption Test reference;
  - consider structure rather than threshold: mean-link or average linkage, or a date/place-aware representation such
    as `desc_title` with event date.

## 5. Performance benchmarks ($0)

### B1: BGE encode + cluster in the production container (2 CPU, 2 GB, 2 threads)

Real mention descriptions: a pool of 3,262 unique texts, resampled to n. Synthetic ids and crawl times.

| n | Case | Load s | Encode s | Cluster s | Total s | Texts/s | cgroup peak MB | Process peak RSS MB |
|---|---|---|---|---|---|---|---|---|
| 731 | 1 Policy day | 6.1 | 8.6 | 0.16 | 14.9 | 85 | 652 | 796 |
| 3,500 | 7-day Policy, typical | 6.2 | 40.8 | 1.9 | 48.9 | 86 | 683 | 824 |
| 5,100 | 7-day Policy, busy | 6.0 | 57.8 | 4.4 | 68.2 | 88 | 735 | 881 |
| 7,800 | 7-day, both scopes | 6.7 | 90.3 | 10.6 | 107.6 | 86 | 883 | 1,024 |
| 14,000 | 14-day, both scopes | 6.1 | 157.8 | 36.7 | 200.6 | 89 | 1,435 | 1,565 |

At 14k the similarity matrix alone is 748 MB and peak memory reaches 1.4–1.6 GB: about 75% of the 2 GB limit. Larger
windows need a top-k / blockwise similarity before they need more memory.

Real production job (the `event-clustering job --day` wall time, including input loading, verification and
publication):

- Policy, 731 mentions: **25.7 s**, of which encoding 13.9 s (cold, no vector cache). cgroup peak 712 MB.
- Disruption, 495 mentions: **15.8 s**, of which encoding 6.3 s. cgroup peak 710 MB.

Readings:

- Encoding is about 85 texts/s in the 2-CPU container, about 3× slower than the audit's Mac figure (250/s), and it
  dominates. A 7-day window re-encoded from scratch costs about 1–1.5 min. A per-mention vector cache removes most of it.
- The clustering loop grows as expected, n² log n: 0.16 s → 10.6 s from 731 to 7,800.
- Memory stays far below the 2 GB limit up to 7,800 mentions. Gate G1 (< 5 min, < 1.5 GB at 5.1k; < 10 min at 7.8k)
  **passes**.

### B2: hourly cache-only extraction replay (2026-10-12, both scopes)

- 24 hourly runs per scope with no empty hour. Policy runs took 0.14 s on average (max 0.18 s); Disruption 0.19 s
  (max 0.32 s).
- **Cache hit rate 100%** (Policy 475/475, Disruption 365/365). No live request, $0.
- The hourly runs reproduce the full-day counts exactly: Policy 462 articles / 731 mentions; Disruption 356 / 495, with
  the same invalid_output and api_error.
- Peak hour: 33 Policy and 29 Disruption eligible articles, within the extractor's 40-article default guard.

### B4: day input rebuild (event_input, dataset, fulltext; no LLM)

- 0.19 s for event_input plus 2.34 s for dataset and fulltext, **2.5 s per day**.
- The rebuild is identical to the source runs apart from run provenance (`source_file`, `policy_input_run`) and two
  research-only gold columns. Request keys and cache hits are unchanged.
- **Gate G2 (overhead < 5 min, 100% cache hits) passes.**

### B3: current rule regroup (`storylines.build`, API code, read-only)

| Input | Rows | Events | Storylines | First call | Warm calls | Python peak |
|---|---|---|---|---|---|---|
| Committed seed (0926–0927) | 974 | 447 | 319 | 5.8 s | 1.64 s | 73 MB RSS |
| 2026-10-12 export | 1,039 | 508 | 370 | 5.2 s | 1.48 s | — |

### B5: Gemini capacity facts

Not run. It is read-only, but it needs gcloud re-authentication (`ReauthUnattendedError`).

## 6. Reproduction

From the worktree root, with the source data mounted read-only (`<P>` = primary checkout):

```bash
# replay both scopes (extractor image), then the production job per scope (clustering image, 2 CPU / 2 GB)
docker run --rm --network none -v <P>/data/dev:/data:ro -v $W:/scratch \
  -v $PWD/src/event-clustering/experiments/production_smoke:/integration:ro --entrypoint python \
  trade-risk/event-extractor:ms5-data /integration/replay_day.py --source-data /data --scratch /scratch/daily-data \
  --day 20261012 --with-disruption
# ... event-clustering job --method bge-pretrained --day 20261012 --scope {policy|disruption [--accept-partial]}
python experiments/production_smoke/coverage.py <results> --stories <stories.jsonl.gz> --judgments <L3 judgments>
python experiments/ms5_production_validation/ml_quality.py --data /data --snapshots <results> --out results
python experiments/ms5_production_validation/bench_scaling.py --pool ... --n N --out results/b1_scaling.jsonl
python experiments/ms5_production_validation/bench_extractor.py --source /data --scratch <new> --out results/b2_b4_extractor.json
```

Results (numbers only, tracked): `results/ml_quality.json`, `results/b1_scaling.jsonl`, `results/b2_b4_extractor.json`.
Description samples of the largest clusters are written to `results/ml_quality_samples.local.json`, which is not tracked
(article text).

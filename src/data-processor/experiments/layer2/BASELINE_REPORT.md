# Layer 2 baseline: v2_mean

The question set `v2_mean` (jev_lab/questions/v2_mean.py): v2_scope's questions; score = mean(1 - P(none), P(trade_effect)) instead of max. Scored on layer 1's pass set (mine_vocab_x) of the tune weeks. Every row scored here is a design row of the layer-1 evaluation or a row of the frozen full-pass-set run, whose v2_scope answers are frozen; a set with v2_scope's questions needs no Jev call.

- **Recall** is against every article labelled relevant that layer 1 passes, English titles only, weighted by the label design (1 / (design pi × label pi)); intervals are a stratified bootstrap within the label strata (1,000 draws, seed 215).
- **Retention** is the share of the pass set kept, exact when the set was scored on the whole pass set (`full`), else post-stratified from the retention sample.
- **What is kept** is split by label (relevant / borderline / none) at every threshold: weighted counts over both weeks from the labelled pass rows, and shares of the kept English articles. Borderline articles (summits and visits with no measure, fuel prices with no event) are not a target.
- **Recall at retention budgets** reads the curve the other way: the smallest threshold that keeps at most 15% or 20% of the pass set, and the recall there.
- **End-to-end recall** counts relevant articles kept by both layers against every relevant article, including those layer 1 drops.
- Jev is not deterministic: asked twice, its keep decision at one threshold agreed on 97.8-99.2% of 500 articles (experiments/layer1/jev_repeat_*.json). Differences of that size between two sets are noise.
- Scores cluster at a few values, so a threshold's recall and retention move in steps; `threshold_for` treats a tie group as one step.

v2_scope's questions; score = mean(1 - P(none), P(trade_effect)) instead of max.

Weeks 20260921, 20260928; fingerprint 5dcdcfe96ff5, score() 9dc0a629cbcc; inputs title, source, url_words, locations, organizations, date; questions category, trade_effect, sector, affected, instrument, stage, evidence. Retention scope: 20260921 full, 20260928 full.

## Layer 1's pass set and its labels

| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | 58,783 | 3,307 | 159 (89 / 70) | 3,982 | 362 | 7,234 | 94.3% |
| 20260928 | 56,881 | 3,330 | 152 (92 / 60) | 3,434 | 341 | 6,375 | 94.1% |

## Retention at recall targets

Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's pass set kept, with an interval that takes both the label and the retention sampling into account.

| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---|---:|---:|
| 0.9 | 0.745 [0.695, 0.790] | 90.2% [87.0, 93.3] | 93.5% / 85.6% | 20260921 90.6%, 20260928 89.8% | 8.4% [7.3, 9.9] | 5,108 (8.7%), 4,638 (8.2%) | 6,692 (64.4%) / 2,943 (28.3%) / 761 (7.3%) | 85.0% | 72.4% |
| 0.95 | 0.605 [0.589, 0.695] | 96.5% [94.4, 98.3] | 98.0% / 94.4% | 20260921 96.1%, 20260928 97.0% | 12.5% [9.8, 13.1] | 7,751 (13.2%), 6,741 (11.9%) | 7,159 (46.3%) / 5,408 (35.0%) / 2,886 (18.7%) | 90.9% | 78.8% |
| 0.98 | 0.550 [0.380, 0.605] | 98.2% [96.8, 99.3] | 98.7% / 97.4% | 20260921 98.3%, 20260928 97.9% | 14.5% [12.5, 23.4] | 8,963 (15.2%), 7,784 (13.7%) | 7,280 (41.9%) / 6,129 (35.3%) / 3,976 (22.9%) | 92.4% | 80.8% |

## Recall at retention budgets

The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The recall interval takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw.

| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 15.0% | 0.535 [0.535, 0.535] | 14.9% | 98.3% [97.0, 99.4] | 98.9% [97.3, 100.0] / 97.4% [95.0, 99.4] | 20260921 98.7%, 20260928 97.9% | 7,292 (40.8%) / 6,317 (35.3%) / 4,266 (23.9%) | 92.6% | 81.0% |
| 20.0% | 0.430 [0.430, 0.430] | 20.0% | 99.0% [97.9, 99.8] | 99.7% [99.0, 100.0] / 98.0% [95.5, 99.6] | 20260921 99.1%, 20260928 98.9% | 7,343 (32.2%) / 7,977 (35.0%) / 7,451 (32.7%) | 93.2% | 81.9% |

## At fixed thresholds

| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 0.100 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20260921 100.0%, 20260928 100.0% | 61.5% [61.5, 61.5] | 36,805 (62.6%), 34,289 (60.3%) | 7,416 (10.5%) / 12,808 (18.1%) / 50,538 (71.4%) | 94.2% | 90.9% |
| 0.200 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20260921 100.0%, 20260928 100.0% | 42.3% [42.3, 42.3] | 25,823 (43.9%), 23,099 (40.6%) | 7,416 (15.2%) / 11,768 (24.1%) / 29,562 (60.6%) | 94.2% | 86.8% |
| 0.300 | 99.8% [99.5, 100.0] | 100.0% / 99.6% | 20260921 99.7%, 20260928 100.0% | 30.2% [30.2, 30.2] | 18,514 (31.5%), 16,396 (28.8%) | 7,404 (21.3%) / 10,312 (29.6%) / 17,125 (49.2%) | 94.0% | 83.7% |
| 0.400 | 99.0% [97.9, 99.8] | 99.7% / 98.0% | 20260921 99.1%, 20260928 98.9% | 21.9% [21.9, 21.9] | 13,465 (22.9%), 11,824 (20.8%) | 7,343 (29.0%) / 8,640 (34.1%) / 9,323 (36.8%) | 93.2% | 82.0% |
| 0.500 | 98.5% [97.2, 99.6] | 99.1% / 97.7% | 20260921 99.1%, 20260928 97.9% | 16.4% [16.4, 16.4] | 10,154 (17.3%), 8,833 (15.5%) | 7,309 (37.8%) / 6,879 (35.6%) / 5,126 (26.5%) | 92.8% | 81.3% |
| 0.550 | 98.2% [96.8, 99.3] | 98.7% / 97.4% | 20260921 98.3%, 20260928 97.9% | 14.5% [14.5, 14.5] | 8,963 (15.2%), 7,784 (13.7%) | 7,280 (41.9%) / 6,129 (35.3%) / 3,976 (22.9%) | 92.4% | 80.8% |
| 0.600 | 96.9% [94.9, 98.5] | 98.0% / 95.3% | 20260921 96.1%, 20260928 97.7% | 12.7% [12.7, 12.7] | 7,864 (13.4%), 6,831 (12.0%) | 7,184 (45.7%) / 5,467 (34.8%) / 3,057 (19.5%) | 91.2% | 79.2% |
| 0.700 | 91.9% [89.0, 94.9] | 94.6% / 88.0% | 20260921 91.3%, 20260928 92.5% | 9.7% [9.7, 9.7] | 5,930 (10.1%), 5,296 (9.3%) | 6,814 (58.7%) / 3,706 (31.9%) / 1,080 (9.3%) | 86.5% | 74.0% |
| 0.800 | 84.7% [80.8, 88.7] | 87.6% / 80.7% | 20260921 86.3%, 20260928 82.9% | 7.0% [7.0, 7.0] | 4,259 (7.2%), 3,886 (6.8%) | 6,284 (72.8%) / 2,025 (23.5%) / 324 (3.8%) | 79.8% | 67.2% |
| 0.900 | 59.1% [52.9, 64.9] | 64.0% / 52.2% | 20260921 59.4%, 20260928 58.9% | 3.9% [3.9, 3.9] | 2,292 (3.9%), 2,185 (3.8%) | 4,387 (88.4%) / 497 (10.0%) / 80 (1.6%) | 55.7% | 45.5% |

## Jev `category` against the label

Labelled English rows that pass layer 1: weighted articles (sampled rows). The last column is the share of the row's articles in the tag that matches it, where one does.

| label \ category | disruption | none | policy | total |
|---|---:|---:|---:|---:|
| relevant/disruption | 2,954 (124) | 36 (3) | 63 (3) | 3,053 (130) |
| relevant/policy | 187 (8) | 42 (2) | 4,135 (171) | 4,364 (181) |
| borderline/fuel_price_no_event | 780 (31) | 3,360 (199) | 190 (7) | 4,329 (237) |
| borderline/other | 2,102 (100) | 1,041 (61) | 1,558 (63) | 4,701 (224) |
| borderline/summit_visit_investment_no_measure | 168 (6) | 3,134 (186) | 1,278 (50) | 4,579 (242) |
| none | 3,235 (153) | 89,996 (5392) | 1,583 (78) | 94,814 (5623) |
| total | 9,425 (422) | 97,609 (5843) | 8,806 (372) | 115,840 (6637) |

## Cost and checks

- Tokens per article 2,622 (measured on 122,302 calls), $0.00009 per article; at layer 1's volume 20260921 $5.39, 20260928 $5.22 per week.
- End-to-end recall with everything kept 94.2% = layer-1 recall 94.2% (check).
- Scores missing or failed: 0 (never kept).
- The conservative lower bound sets every label stratum's dropped relevant articles to their 97.5% Clopper-Pearson upper limit at once; the label strata follow v2_scope's score bins, so for any set it says how much the low bins (0 relevant among their labels) could hide.

Full curve: `results/v2_mean_curve.csv`.

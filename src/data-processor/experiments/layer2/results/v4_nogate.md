# v4_nogate

v4 answers scored as (P(policy) + P(disruption) + te) / 2 (diagnostic, no goods_flow).

Weeks 20260921, 20260928; fingerprint bb099da511b2, score() d7eeb391531b; inputs title, source, url_words, locations, organizations, date; questions category, trade_effect, sector, affected, instrument, stage, evidence, goods_flow. Retention scope: 20260921 sample, 20260928 sample.

## Layer 1's pass set and its labels

| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | 58,783 | 3,307 | 159 (89 / 70) | 3,982 | 362 | 7,234 | 94.3% |
| 20260928 | 56,881 | 3,330 | 152 (92 / 60) | 3,434 | 341 | 6,375 | 94.1% |

## Retention at recall targets

Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's pass set kept, with an interval that takes both the label and the retention sampling into account.

| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---|---:|---:|
| 0.9 | 0.620 [0.570, 0.700] | 90.1% [86.5, 93.4] | 94.5% / 83.9% | 20260921 89.1%, 20260928 91.3% | 8.1% [6.9, 9.0] | 4,728 (8.0%), 4,601 (8.1%) | 6,685 (69.9%) / 1,907 (19.9%) / 977 (10.2%) | 84.9% | 72.3% |
| 0.95 | 0.510 [0.435, 0.575] | 95.2% [92.7, 97.3] | 95.3% / 95.0% | 20260921 94.3%, 20260928 96.2% | 9.9% [8.6, 11.5] | 5,778 (9.8%), 5,666 (10.0%) | 7,058 (58.9%) / 3,075 (25.7%) / 1,845 (15.4%) | 89.6% | 77.4% |
| 0.98 | 0.395 [0.270, 0.480] | 98.4% [97.0, 99.5] | 98.5% / 98.3% | 20260921 97.9%, 20260928 98.9% | 12.2% [10.4, 16.0] | 7,149 (12.2%), 6,974 (12.3%) | 7,297 (47.7%) / 4,568 (29.9%) / 3,429 (22.4%) | 92.7% | 81.1% |

## Recall at retention budgets

The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The recall interval takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw.

| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 15.0% | 0.300 [0.290, 0.315] | 15.0% | 99.1% [97.9, 100.0] | 98.7% [96.8, 100.0] / 99.6% [98.6, 100.0] | 20260921 99.0%, 20260928 99.3% | 7,349 (39.5%) / 5,781 (31.1%) / 5,474 (29.4%) | 93.3% | 82.0% |
| 20.0% | 0.195 [0.180, 0.200] | 19.7% | 99.4% [98.5, 100.0] | 99.3% [97.9, 100.0] / 99.6% [98.6, 100.0] | 20260921 99.0%, 20260928 100.0% | 7,375 (30.9%) / 7,264 (30.4%) / 9,242 (38.7%) | 93.6% | 82.6% |

## At fixed thresholds

| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 0.100 | 99.8% [99.5, 100.0] | 100.0% / 99.6% | 20260921 99.7%, 20260928 100.0% | 28.7% [28.1, 29.3] | 16,888 (28.7%), 16,296 (28.6%) | 7,404 (21.7%) / 9,590 (28.1%) / 17,185 (50.3%) | 94.0% | 83.4% |
| 0.200 | 99.4% [98.5, 100.0] | 99.3% / 99.6% | 20260921 99.0%, 20260928 100.0% | 19.4% [18.9, 19.9] | 11,281 (19.2%), 11,151 (19.6%) | 7,375 (31.3%) / 7,194 (30.6%) / 8,978 (38.1%) | 93.6% | 82.5% |
| 0.300 | 99.1% [97.9, 100.0] | 98.7% / 99.6% | 20260921 99.0%, 20260928 99.3% | 15.1% [14.6, 15.6] | 8,857 (15.1%), 8,636 (15.2%) | 7,349 (39.3%) / 5,815 (31.1%) / 5,537 (29.6%) | 93.3% | 82.0% |
| 0.400 | 97.9% [96.1, 99.3] | 97.9% / 98.0% | 20260921 97.9%, 20260928 97.9% | 12.1% [11.6, 12.5] | 7,084 (12.1%), 6,876 (12.1%) | 7,263 (47.8%) / 4,513 (29.7%) / 3,429 (22.6%) | 92.2% | 80.5% |
| 0.500 | 95.2% [92.7, 97.3] | 95.3% / 95.0% | 20260921 94.3%, 20260928 96.2% | 10.0% [9.6, 10.4] | 5,879 (10.0%), 5,727 (10.1%) | 7,058 (57.7%) / 3,193 (26.1%) / 1,975 (16.2%) | 89.6% | 77.4% |
| 0.550 | 93.6% [90.7, 96.1] | 95.1% / 91.4% | 20260921 92.6%, 20260928 94.7% | 9.2% [8.8, 9.6] | 5,435 (9.2%), 5,209 (9.2%) | 6,940 (62.5%) / 2,626 (23.7%) / 1,531 (13.8%) | 88.1% | 75.7% |
| 0.600 | 91.0% [87.7, 94.0] | 94.5% / 85.9% | 20260921 89.5%, 20260928 92.8% | 8.4% [8.1, 8.8] | 4,962 (8.4%), 4,783 (8.4%) | 6,748 (67.8%) / 2,158 (21.7%) / 1,040 (10.5%) | 85.7% | 73.1% |
| 0.700 | 86.6% [82.5, 90.4] | 91.2% / 80.0% | 20260921 83.8%, 20260928 89.8% | 6.9% [6.6, 7.2] | 4,015 (6.8%), 3,973 (7.0%) | 6,421 (75.7%) / 1,468 (17.3%) / 599 (7.1%) | 81.5% | 69.0% |
| 0.800 | 76.7% [71.8, 81.7] | 81.3% / 70.1% | 20260921 75.6%, 20260928 77.9% | 5.6% [5.3, 5.9] | 3,227 (5.5%), 3,284 (5.8%) | 5,685 (81.5%) / 1,003 (14.4%) / 290 (4.2%) | 72.2% | 60.1% |
| 0.900 | 60.7% [55.3, 66.7] | 68.6% / 49.4% | 20260921 60.8%, 20260928 60.6% | 4.0% [3.7, 4.3] | 2,242 (3.8%), 2,377 (4.2%) | 4,503 (91.3%) / 304 (6.2%) / 126 (2.6%) | 57.2% | 46.8% |

## Jev `category` against the label

Labelled English rows that pass layer 1: weighted articles (sampled rows). The last column is the share of the row's articles in the tag that matches it, where one does.

| label \ category | background | disruption | none | policy | total |
|---|---:|---:|---:|---:|---:|
| relevant/disruption | 227 (9) | 2,416 (102) | 90 (5) | 320 (14) | 3,053 (130) |
| relevant/policy | 213 (9) | 140 (6) | 46 (3) | 3,965 (163) | 4,364 (181) |
| borderline/fuel_price_no_event | 3,234 (177) | 88 (4) | 739 (45) | 268 (11) | 4,329 (237) |
| borderline/other | 1,233 (55) | 898 (48) | 1,346 (68) | 1,224 (53) | 4,701 (224) |
| borderline/summit_visit_investment_no_measure | 4,035 (213) | 29 (1) | 301 (19) | 214 (9) | 4,579 (242) |
| none | 9,320 (561) | 1,248 (69) | 83,065 (4935) | 1,182 (58) | 94,814 (5623) |
| total | 18,262 (1024) | 4,819 (230) | 85,588 (5075) | 7,172 (308) | 115,840 (6637) |

## Cost and checks

- Tokens per article 4,326 (measured on 27,690 calls), $0.00015 per article; at layer 1's volume 20260921 $8.90, 20260928 $8.61 per week.
- End-to-end recall with everything kept 94.2% = layer-1 recall 94.2% (check).
- Scores missing or failed: 0 (never kept).
- The conservative lower bound sets every label stratum's dropped relevant articles to their 97.5% Clopper-Pearson upper limit at once; the label strata follow v2_scope's score bins, so for any set it says how much the low bins (0 relevant among their labels) could hide.

Full curve: `results/v4_nogate_curve.csv`.

# v2_geo

v2_scope's questions; score = sqrt((1 - P(none)) x P(trade_effect)).

Weeks 20260921, 20260928; fingerprint 5dcdcfe96ff5, score() c29a3ca654c3; inputs title, source, url_words, locations, organizations, date; questions category, trade_effect, sector, affected, instrument, stage, evidence. Retention scope: 20260921 full, 20260928 full.

## Layer 1's pass set and its labels

| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | 58,783 | 3,307 | 159 (89 / 70) | 3,982 | 362 | 7,234 | 94.3% |
| 20260928 | 56,881 | 3,330 | 152 (92 / 60) | 3,434 | 341 | 6,375 | 94.1% |

## Retention at recall targets

Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's pass set kept, with an interval that takes both the label and the retention sampling into account.

| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---|---:|---:|
| 0.9 | 0.736 [0.670, 0.773] | 90.1% [86.9, 93.3] | 93.5% / 85.3% | 20260921 90.6%, 20260928 89.6% | 8.4% [7.5, 10.2] | 5,118 (8.7%), 4,640 (8.2%) | 6,683 (64.1%) / 2,963 (28.4%) / 787 (7.5%) | 84.9% | 72.2% |
| 0.95 | 0.604 [0.539, 0.675] | 95.0% [92.6, 97.2] | 96.7% / 92.6% | 20260921 93.9%, 20260928 96.2% | 12.0% [10.1, 14.0] | 7,473 (12.7%), 6,460 (11.4%) | 7,046 (48.1%) / 5,144 (35.1%) / 2,465 (16.8%) | 89.5% | 77.2% |
| 0.98 | 0.490 [0.361, 0.590] | 98.0% [96.5, 99.3] | 99.1% / 96.5% | 20260921 98.1%, 20260928 97.9% | 15.6% [12.5, 20.7] | 9,698 (16.5%), 8,350 (14.7%) | 7,271 (39.1%) / 6,570 (35.4%) / 4,738 (25.5%) | 92.3% | 80.6% |

## Recall at retention budgets

The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The recall interval takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw.

| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 15.0% | 0.507 [0.507, 0.507] | 15.0% | 97.7% [96.0, 99.1] | 99.1% [97.6, 100.0] / 95.5% [91.8, 98.5] | 20260921 97.4%, 20260928 97.9% | 7,242 (40.4%) / 6,344 (35.4%) / 4,348 (24.2%) | 92.0% | 80.1% |
| 20.0% | 0.377 [0.377, 0.377] | 20.0% | 99.0% [97.9, 99.8] | 99.7% [99.0, 100.0] / 98.0% [95.5, 99.6] | 20260921 99.1%, 20260928 98.9% | 7,343 (31.7%) / 7,961 (34.3%) / 7,892 (34.0%) | 93.2% | 81.9% |

## At fixed thresholds

| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 0.100 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20260921 100.0%, 20260928 100.0% | 43.2% [43.2, 43.2] | 26,232 (44.6%), 23,722 (41.7%) | 7,416 (15.0%) / 12,026 (24.3%) / 30,009 (60.7%) | 94.2% | 84.2% |
| 0.200 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20260921 100.0%, 20260928 100.0% | 30.7% [30.7, 30.7] | 18,952 (32.2%), 16,606 (29.2%) | 7,416 (21.1%) / 10,365 (29.5%) / 17,403 (49.5%) | 94.2% | 83.6% |
| 0.300 | 99.3% [98.4, 100.0] | 99.7% / 98.8% | 20260921 99.4%, 20260928 99.3% | 23.8% [23.8, 23.8] | 14,829 (25.2%), 12,740 (22.4%) | 7,366 (26.8%) / 9,024 (32.8%) / 11,142 (40.5%) | 93.5% | 82.5% |
| 0.400 | 99.0% [97.9, 99.8] | 99.7% / 98.0% | 20260921 99.1%, 20260928 98.9% | 19.0% [19.0, 19.0] | 11,777 (20.0%), 10,146 (17.8%) | 7,343 (33.3%) / 7,597 (34.4%) / 7,117 (32.3%) | 93.2% | 81.9% |
| 0.500 | 97.7% [96.0, 99.1] | 99.1% / 95.5% | 20260921 97.4%, 20260928 97.9% | 15.2% [15.2, 15.2] | 9,471 (16.1%), 8,159 (14.3%) | 7,242 (39.7%) / 6,416 (35.2%) / 4,583 (25.1%) | 92.0% | 80.1% |
| 0.550 | 96.5% [94.5, 98.3] | 98.7% / 93.5% | 20260921 96.1%, 20260928 97.0% | 13.6% [13.6, 13.6] | 8,459 (14.4%), 7,292 (12.8%) | 7,159 (43.2%) / 5,805 (35.1%) / 3,595 (21.7%) | 90.9% | 78.8% |
| 0.600 | 95.0% [92.6, 97.2] | 96.7% / 92.6% | 20260921 93.9%, 20260928 96.2% | 12.2% [12.2, 12.2] | 7,548 (12.8%), 6,526 (11.5%) | 7,046 (47.6%) / 5,173 (35.0%) / 2,577 (17.4%) | 89.5% | 77.2% |
| 0.700 | 91.3% [88.3, 94.4] | 94.0% / 87.4% | 20260921 91.3%, 20260928 91.3% | 9.4% [9.4, 9.4] | 5,746 (9.8%), 5,120 (9.0%) | 6,772 (60.2%) / 3,446 (30.6%) / 1,029 (9.2%) | 86.0% | 73.4% |
| 0.800 | 84.0% [80.0, 88.1] | 87.0% / 79.8% | 20260921 86.3%, 20260928 81.4% | 6.8% [6.8, 6.8] | 4,151 (7.1%), 3,767 (6.6%) | 6,233 (72.8%) / 2,000 (23.4%) / 324 (3.8%) | 79.1% | 66.6% |
| 0.900 | 58.3% [52.2, 64.4] | 62.6% / 52.2% | 20260921 58.4%, 20260928 58.2% | 3.8% [3.8, 3.8] | 2,255 (3.8%), 2,151 (3.8%) | 4,324 (88.8%) / 467 (9.6%) / 80 (1.6%) | 54.9% | 44.8% |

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

Full curve: `results/v2_geo_curve.csv`.

# v3_background.w20261005

category = policy / disruption / background / none with structured criteria; score = mean(P(policy) + P(disruption), P(trade_effect)).

Weeks 20261005; fingerprint 7724903a7117, score() d7eeb391531b; inputs title, source, url_words, locations, organizations, date; questions category, trade_effect, sector, affected, instrument, stage, evidence. Retention scope: 20261005 sample.

## Layer 1's pass set and its labels

| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20261005 | 60,031 | 1,654 | 168 (71 / 97) | 3,849 | 248 | 6,712 | 99.0% |

## Retention at recall targets

Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's pass set kept, with an interval that takes both the label and the retention sampling into account.

| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---|---:|---:|
| 0.9 | 0.555 [0.480, 0.675] | 90.6% [85.4, 95.3] | 93.9% / 86.9% | 20261005 90.6% | 7.7% [5.6, 9.7] | 4,615 (7.7%) | 3,486 (72.4%) / 818 (17.0%) / 513 (10.7%) | 89.7% | 83.1% |
| 0.95 | 0.480 [0.445, 0.555] | 95.1% [90.9, 98.3] | 97.4% / 92.6% | 20261005 95.1% | 9.5% [7.5, 11.4] | 5,716 (9.5%) | 3,659 (59.9%) / 1,602 (26.2%) / 851 (13.9%) | 94.1% | 88.5% |
| 0.98 | 0.410 [0.295, 0.480] | 98.1% [95.5, 99.6] | 97.4% / 98.8% | 20261005 98.1% | 12.8% [9.6, 23.7] | 7,697 (12.8%) | 3,775 (45.9%) / 2,577 (31.4%) / 1,864 (22.7%) | 97.1% | 92.6% |

## Recall at retention budgets

The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The recall interval takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw.

| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 15.0% | 0.385 [0.380, 0.395] | 15.0% | 98.2% [95.6, 99.7] | 97.4% [92.3, 100.0] / 99.1% [97.5, 100.0] | 20261005 98.2% | 3,780 (41.4%) / 2,928 (32.1%) / 2,424 (26.5%) | 97.2% | 92.8% |
| 20.0% | 0.330 [0.325, 0.340] | 20.0% | 98.8% [96.2, 100.0] | 97.7% [92.8, 100.0] / 100.0% [100.0, 100.0] | 20261005 98.8% | 3,803 (31.9%) / 3,525 (29.6%) / 4,596 (38.5%) | 97.8% | 93.6% |

## At fixed thresholds

| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 0.100 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 58.2% [57.3, 59.2] | 34,952 (58.2%) | 3,849 (11.7%) / 6,325 (19.3%) / 22,647 (69.0%) | 99.0% | 95.8% |
| 0.200 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 37.2% [36.3, 38.2] | 22,329 (37.2%) | 3,849 (18.0%) / 5,497 (25.7%) / 12,019 (56.3%) | 99.0% | 95.7% |
| 0.300 | 98.9% [96.4, 100.0] | 97.9% / 100.0% | 20261005 98.9% | 23.0% [22.2, 23.8] | 13,791 (23.0%) | 3,808 (28.2%) / 3,863 (28.6%) / 5,842 (43.2%) | 97.9% | 93.9% |
| 0.400 | 98.1% [95.5, 99.6] | 97.4% / 98.8% | 20261005 98.1% | 13.6% [12.9, 14.2] | 8,149 (13.6%) | 3,775 (43.6%) / 2,706 (31.2%) / 2,179 (25.2%) | 97.1% | 92.6% |
| 0.500 | 93.4% [88.9, 97.2] | 96.8% / 89.8% | 20261005 93.4% | 8.9% [8.4, 9.5] | 5,352 (8.9%) | 3,596 (61.6%) / 1,432 (24.6%) / 805 (13.8%) | 92.5% | 86.5% |
| 0.550 | 90.7% [85.5, 95.4] | 94.2% / 86.9% | 20261005 90.7% | 7.8% [7.3, 8.4] | 4,697 (7.8%) | 3,492 (71.0%) / 900 (18.3%) / 524 (10.7%) | 89.8% | 83.2% |
| 0.600 | 89.1% [83.4, 94.1] | 93.9% / 83.8% | 20261005 89.1% | 7.1% [6.6, 7.6] | 4,251 (7.1%) | 3,428 (77.1%) / 566 (12.7%) / 450 (10.1%) | 88.2% | 81.4% |
| 0.700 | 82.1% [74.5, 88.5] | 89.0% / 74.8% | 20261005 82.1% | 5.6% [5.1, 6.0] | 3,342 (5.6%) | 3,162 (85.9%) / 390 (10.6%) / 129 (3.5%) | 81.3% | 73.8% |
| 0.800 | 66.1% [57.1, 74.7] | 71.4% / 60.4% | 20261005 66.1% | 4.1% [3.7, 4.5] | 2,485 (4.1%) | 2,544 (93.2%) / 146 (5.3%) / 41 (1.5%) | 65.4% | 57.7% |
| 0.900 | 41.3% [31.3, 51.4] | 44.4% / 37.9% | 20261005 41.3% | 2.2% [2.0, 2.5] | 1,332 (2.2%) | 1,588 (97.5%) / 41 (2.5%) / 0 (0.0%) | 40.8% | 34.9% |

## Jev `category` against the label

Labelled English rows that pass layer 1: weighted articles (sampled rows). The last column is the share of the row's articles in the tag that matches it, where one does.

| label \ category | background | disruption | none | policy | total |
|---|---:|---:|---:|---:|---:|
| relevant/disruption | 228 (9) | 1,472 (73) | 102 (12) | 52 (3) | 1,855 (97) |
| relevant/policy | 146 (7) | 123 (3) | 17 (3) | 1,709 (58) | 1,995 (71) |
| borderline/fuel_price_no_event | 1,555 (43) | 41 (1) | 217 (7) | 82 (2) | 1,895 (53) |
| borderline/other | 927 (26) | 250 (13) | 1,965 (104) | 297 (15) | 3,438 (158) |
| borderline/summit_visit_investment_no_measure | 1,009 (28) | 0 (0) | 288 (7) | 82 (2) | 1,379 (37) |
| none | 5,407 (173) | 291 (14) | 38,847 (1039) | 280 (12) | 44,825 (1238) |
| total | 9,271 (286) | 2,178 (104) | 41,435 (1172) | 2,503 (92) | 55,386 (1654) |

## Cost and checks

- Tokens per article 3,079 (measured on 12,258 calls), $0.00011 per article; at layer 1's volume 20261005 $6.47 per week.
- End-to-end recall with everything kept 99.0% = layer-1 recall 99.0% (check).
- Scores missing or failed: 0 (never kept).
- The conservative lower bound sets every label stratum's dropped relevant articles to their 97.5% Clopper-Pearson upper limit at once; the label strata follow v2_scope's score bins, so for any set it says how much the low bins (0 relevant among their labels) could hide.

Full curve: `results/v3_background.w20261005_curve.csv`.

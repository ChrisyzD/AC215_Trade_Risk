# v2_mean (final)

v2_scope's questions; score = mean(1 - P(none), P(trade_effect)) instead of max.

Weeks 20261019; fingerprint 5dcdcfe96ff5, score() 9dc0a629cbcc; inputs title, source, url_words, locations, organizations, date; questions category, trade_effect, sector, affected, instrument, stage, evidence. Retention scope: 20261019 sample.

## Layer 1's pass set and its labels

| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20261019 | 58,955 | 2,726 | 161 (97 / 64) | 3,200 | 294 | 5,888 | 96.0% |

## Retention at recall targets

Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's pass set kept, with an interval that takes both the label and the retention sampling into account.

| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---|---:|---:|
| 0.9 | 0.695 [0.650, 0.750] | 90.4% [85.5, 94.8] | 94.7% / 83.3% | 20261019 90.4% | 8.4% [6.6, 9.8] | 4,942 (8.4%) | 2,892 (60.8%) / 1,264 (26.6%) / 596 (12.5%) | 86.7% | 64.9% |
| 0.95 | 0.615 [0.545, 0.675] | 95.3% [91.8, 98.4] | 97.9% / 91.2% | 20261019 95.3% | 10.7% [8.7, 13.5] | 6,285 (10.7%) | 3,051 (50.4%) / 1,806 (29.9%) / 1,193 (19.7%) | 91.5% | 69.2% |
| 0.98 | 0.460 [0.410, 0.645] | 98.0% [95.6, 100.0] | 98.9% / 96.5% | 20261019 98.0% | 16.2% [10.1, 19.2] | 9,522 (16.2%) | 3,136 (34.7%) / 2,980 (32.9%) / 2,931 (32.4%) | 94.1% | 71.9% |

## Recall at retention budgets

The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The recall interval takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw.

| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 15.0% | 0.485 [0.470, 0.505] | 14.9% | 97.7% [95.1, 99.7] | 98.9% [96.4, 100.0] / 95.6% [89.2, 100.0] | 20261019 97.7% | 3,125 (37.2%) / 2,705 (32.2%) / 2,571 (30.6%) | 93.7% | 71.5% |
| 20.0% | 0.405 [0.395, 0.415] | 19.8% | 100.0% [100.0, 100.0] | 100.0% [100.0, 100.0] / 100.0% [100.0, 100.0] | 20261019 100.0% | 3,200 (29.1%) / 3,616 (32.9%) / 4,164 (37.9%) | 96.0% | 74.1% |

## At fixed thresholds

| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 0.100 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261019 100.0% | 62.6% [61.6, 63.5] | 36,877 (62.6%) | 3,200 (8.8%) / 5,613 (15.4%) / 27,651 (75.8%) | 96.0% | 75.0% |
| 0.200 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261019 100.0% | 41.8% [40.8, 42.8] | 24,642 (41.8%) | 3,200 (13.2%) / 5,159 (21.2%) / 15,950 (65.6%) | 96.0% | 74.6% |
| 0.300 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261019 100.0% | 28.9% [28.0, 29.8] | 17,058 (28.9%) | 3,200 (19.0%) / 4,345 (25.7%) / 9,333 (55.3%) | 96.0% | 74.6% |
| 0.400 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261019 100.0% | 20.1% [19.2, 20.9] | 11,826 (20.1%) | 3,200 (28.8%) / 3,616 (32.5%) / 4,312 (38.7%) | 96.0% | 74.1% |
| 0.500 | 97.7% [95.1, 99.7] | 98.9% / 95.6% | 20261019 97.7% | 14.4% [13.7, 15.2] | 8,508 (14.4%) | 3,125 (38.2%) / 2,641 (32.3%) / 2,422 (29.6%) | 93.7% | 71.5% |
| 0.550 | 97.0% [94.2, 99.4] | 97.9% / 95.6% | 20261019 97.0% | 12.7% [12.0, 13.4] | 7,483 (12.7%) | 3,104 (43.9%) / 2,218 (31.4%) / 1,742 (24.7%) | 93.1% | 70.8% |
| 0.600 | 95.3% [91.8, 98.4] | 97.9% / 91.2% | 20261019 95.3% | 11.1% [10.5, 11.7] | 6,542 (11.1%) | 3,051 (47.8%) / 1,932 (30.3%) / 1,404 (22.0%) | 91.5% | 69.2% |
| 0.700 | 89.7% [84.9, 94.2] | 93.6% / 83.3% | 20261019 89.7% | 8.2% [7.6, 8.7] | 4,809 (8.2%) | 2,871 (60.9%) / 1,243 (26.4%) / 596 (12.7%) | 86.1% | 64.3% |
| 0.800 | 80.1% [73.3, 86.4] | 87.3% / 68.4% | 20261019 80.1% | 5.7% [5.3, 6.1] | 3,373 (5.7%) | 2,564 (73.7%) / 712 (20.5%) / 202 (5.8%) | 76.9% | 56.6% |
| 0.900 | 62.2% [54.8, 69.8] | 68.6% / 51.6% | 20261019 62.2% | 3.2% [2.8, 3.5] | 1,864 (3.2%) | 1,990 (92.1%) / 149 (6.9%) / 21 (1.0%) | 59.7% | 43.0% |

## Jev `category` against the label

Labelled English rows that pass layer 1: weighted articles (sampled rows). The last column is the share of the row's articles in the tag that matches it, where one does.

| label \ category | disruption | none | policy | total |
|---|---:|---:|---:|---:|
| relevant/disruption | 1,159 (61) | 53 (3) | 0 (0) | 1,212 (64) |
| relevant/policy | 106 (5) | 63 (3) | 1,819 (89) | 1,988 (97) |
| borderline/fuel_price_no_event | 233 (12) | 1,341 (64) | 42 (2) | 1,616 (78) |
| borderline/other | 1,065 (57) | 678 (34) | 647 (33) | 2,389 (124) |
| borderline/summit_visit_investment_no_measure | 0 (0) | 1,618 (79) | 264 (13) | 1,882 (92) |
| none | 1,319 (70) | 48,339 (2158) | 799 (43) | 50,457 (2271) |
| total | 3,881 (205) | 52,092 (2341) | 3,571 (180) | 59,544 (2726) |

## Cost and checks

- Tokens per article 2,623 (measured on 13,327 calls), $0.00009 per article; at layer 1's volume 20261019 $5.41 per week.
- End-to-end recall with everything kept 96.0% = layer-1 recall 96.0% (check).
- Scores missing or failed: 0 (never kept).
- The conservative lower bound sets every label stratum's dropped relevant articles to their 97.5% Clopper-Pearson upper limit at once; the label strata follow v2_scope's score bins, so for any set it says how much the low bins (0 relevant among their labels) could hide.

Full curve: `results/v2_mean.final_curve.csv`.

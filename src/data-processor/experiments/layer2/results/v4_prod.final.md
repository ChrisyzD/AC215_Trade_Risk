# v4_prod (final)

v4's questions without goods_flow; score = (P(policy) + P(disruption) + te) / 2 (v4_nogate's).

Weeks 20261019; fingerprint 74baebdd088e, score() d7eeb391531b; inputs title, source, url_words, locations, organizations, date; questions category, trade_effect, sector, affected, instrument, stage, evidence. Retention scope: 20261019 sample.

## Layer 1's pass set and its labels

| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20261019 | 58,955 | 2,726 | 161 (97 / 64) | 3,200 | 294 | 5,888 | 96.0% |

## Retention at recall targets

Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's pass set kept, with an interval that takes both the label and the retention sampling into account.

| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---|---:|---:|
| 0.9 | 0.520 [0.400, 0.660] | 90.4% [86.0, 94.7] | 94.7% / 83.3% | 20261019 90.4% | 8.5% [6.2, 10.4] | 5,005 (8.5%) | 2,892 (57.5%) / 1,253 (24.9%) / 886 (17.6%) | 86.7% | 64.9% |
| 0.95 | 0.335 [0.200, 0.515] | 95.3% [92.0, 98.3] | 98.9% / 89.4% | 20261019 95.3% | 12.5% [8.6, 18.2] | 7,371 (12.5%) | 3,051 (42.8%) / 2,143 (30.1%) / 1,929 (27.1%) | 91.5% | 69.2% |
| 0.98 | 0.200 [0.125, 0.335] | 98.0% [95.6, 100.0] | 98.9% / 96.5% | 20261019 98.0% | 18.0% [12.6, 24.0] | 10,637 (18.0%) | 3,136 (32.0%) / 2,927 (29.9%) / 3,734 (38.1%) | 94.1% | 71.9% |

## Recall at retention budgets

The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The recall interval takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw.

| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 15.0% | 0.270 [0.250, 0.290] | 14.9% | 97.4% [94.5, 100.0] | 98.9% [96.2, 100.0] / 94.8% [88.2, 100.0] | 20261019 97.4% | 3,115 (38.4%) / 2,398 (29.5%) / 2,610 (32.1%) | 93.4% | 71.2% |
| 20.0% | 0.170 [0.155, 0.180] | 19.9% | 98.0% [95.6, 100.0] | 98.9% [96.2, 100.0] / 96.5% [90.9, 100.0] | 20261019 98.0% | 3,136 (29.3%) / 3,139 (29.3%) / 4,444 (41.5%) | 94.1% | 71.9% |

## At fixed thresholds

| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 0.100 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261019 100.0% | 27.2% [26.2, 28.1] | 16,020 (27.2%) | 3,200 (20.3%) / 4,060 (25.8%) / 8,476 (53.9%) | 96.0% | 74.3% |
| 0.200 | 97.4% [94.5, 100.0] | 98.9% / 94.8% | 20261019 97.4% | 18.0% [17.3, 18.8] | 10,616 (18.0%) | 3,115 (31.9%) / 2,927 (30.0%) / 3,713 (38.1%) | 93.4% | 71.2% |
| 0.300 | 97.4% [94.5, 100.0] | 98.9% / 94.8% | 20261019 97.4% | 13.8% [13.1, 14.5] | 8,109 (13.8%) | 3,115 (41.2%) / 2,312 (30.6%) / 2,132 (28.2%) | 93.4% | 71.2% |
| 0.400 | 94.3% [90.6, 97.6] | 98.9% / 86.8% | 20261019 94.3% | 10.9% [10.3, 11.5] | 6,415 (10.9%) | 3,018 (48.8%) / 1,804 (29.1%) / 1,368 (22.1%) | 90.5% | 68.3% |
| 0.500 | 91.0% [86.7, 95.1] | 95.8% / 83.3% | 20261019 91.0% | 8.9% [8.4, 9.4] | 5,242 (8.9%) | 2,913 (55.9%) / 1,295 (24.9%) / 1,004 (19.3%) | 87.4% | 65.4% |
| 0.550 | 88.4% [83.4, 93.1] | 92.6% / 81.6% | 20261019 88.4% | 8.0% [7.5, 8.5] | 4,729 (8.0%) | 2,828 (60.3%) / 1,104 (23.5%) / 759 (16.2%) | 84.8% | 63.2% |
| 0.600 | 86.4% [80.8, 91.4] | 90.4% / 79.8% | 20261019 86.4% | 7.3% [6.8, 7.8] | 4,302 (7.3%) | 2,765 (66.5%) / 871 (20.9%) / 523 (12.6%) | 82.9% | 61.6% |
| 0.700 | 82.8% [76.7, 88.4] | 87.3% / 75.4% | 20261019 82.8% | 5.9% [5.5, 6.4] | 3,504 (5.9%) | 2,648 (75.2%) / 606 (17.2%) / 267 (7.6%) | 79.4% | 58.7% |
| 0.800 | 75.2% [68.4, 81.7] | 78.8% / 69.3% | 20261019 75.2% | 4.8% [4.4, 5.3] | 2,856 (4.8%) | 2,405 (81.9%) / 394 (13.4%) / 139 (4.7%) | 72.1% | 52.7% |
| 0.900 | 61.3% [53.6, 69.0] | 68.2% / 50.0% | 20261019 61.3% | 3.3% [3.0, 3.7] | 1,953 (3.3%) | 1,961 (90.6%) / 160 (7.4%) / 42 (2.0%) | 58.8% | 42.4% |

## Jev `category` against the label

Labelled English rows that pass layer 1: weighted articles (sampled rows). The last column is the share of the row's articles in the tag that matches it, where one does.

| label \ category | background | disruption | none | policy | total |
|---|---:|---:|---:|---:|---:|
| relevant/disruption | 86 (5) | 977 (51) | 128 (7) | 21 (1) | 1,212 (64) |
| relevant/policy | 84 (4) | 63 (3) | 0 (0) | 1,840 (90) | 1,988 (97) |
| borderline/fuel_price_no_event | 1,162 (56) | 42 (2) | 370 (18) | 42 (2) | 1,616 (78) |
| borderline/other | 603 (30) | 532 (28) | 681 (36) | 574 (30) | 2,389 (124) |
| borderline/summit_visit_investment_no_measure | 1,723 (84) | 0 (0) | 96 (5) | 63 (3) | 1,882 (92) |
| none | 4,660 (233) | 427 (24) | 44,613 (1973) | 757 (41) | 50,457 (2271) |
| total | 8,318 (412) | 2,042 (108) | 45,887 (2039) | 3,297 (167) | 59,544 (2726) |

## Cost and checks

- Tokens per article 3,843 (measured on 13,327 calls), $0.00013 per article; at layer 1's volume 20261019 $7.93 per week.
- End-to-end recall with everything kept 96.0% = layer-1 recall 96.0% (check).
- Scores missing or failed: 0 (never kept).
- The conservative lower bound sets every label stratum's dropped relevant articles to their 97.5% Clopper-Pearson upper limit at once; the label strata follow v2_scope's score bins, so for any set it says how much the low bins (0 relevant among their labels) could hide.

Full curve: `results/v4_prod.final_curve.csv`.

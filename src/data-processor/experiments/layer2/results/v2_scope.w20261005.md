# v2_scope.w20261005

Frozen baseline: category (policy/disruption/none) + trade_effect decide; 5 tag questions.

Weeks 20261005; fingerprint 5dcdcfe96ff5, score() d55fcf4d6592; inputs title, source, url_words, locations, organizations, date; questions category, trade_effect, sector, affected, instrument, stage, evidence. Retention scope: 20261005 sample.

## Layer 1's pass set and its labels

| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20261005 | 60,031 | 1,654 | 168 (71 / 97) | 3,849 | 248 | 6,712 | 99.0% |

## Retention at recall targets

Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's pass set kept, with an interval that takes both the label and the retention sampling into account.

| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---|---:|---:|
| 0.9 | 0.860 [0.810, 0.910] | 91.2% [86.4, 95.8] | 93.1% / 89.2% | 20261005 91.2% | 8.5% [6.3, 10.9] | 5,098 (8.5%) | 3,510 (66.1%) / 1,364 (25.7%) / 433 (8.2%) | 90.3% | 83.9% |
| 0.95 | 0.800 [0.650, 0.860] | 96.0% [92.6, 98.5] | 94.5% / 97.6% | 20261005 96.0% | 11.2% [8.3, 19.8] | 6,747 (11.2%) | 3,695 (52.8%) / 2,343 (33.5%) / 958 (13.7%) | 95.0% | 89.8% |
| 0.98 | 0.650 [0.520, 0.800] | 98.2% [95.6, 99.7] | 97.1% / 99.4% | 20261005 98.2% | 19.4% [10.9, 28.6] | 11,634 (19.4%) | 3,780 (34.9%) / 3,778 (34.9%) / 3,279 (30.3%) | 97.2% | 92.8% |

## Recall at retention budgets

The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The recall interval takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw.

| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 15.0% | 0.730 [0.720, 0.750] | 14.9% | 96.3% [93.0, 98.8] | 94.5% [87.9, 99.2] / 98.2% [96.4, 99.5] | 20261005 96.3% | 3,706 (43.3%) / 2,925 (34.2%) / 1,924 (22.5%) | 95.3% | 90.2% |
| 20.0% | 0.640 [0.630, 0.660] | 20.0% | 98.4% [95.4, 99.7] | 97.1% [91.6, 99.7] / 99.7% [98.6, 100.0] | 20261005 98.4% | 3,786 (33.3%) / 3,894 (34.3%) / 3,677 (32.4%) | 97.4% | 93.0% |

## At fixed thresholds

| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 0.100 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 79.2% [78.4, 79.9] | 47,522 (79.2%) | 3,849 (8.7%) / 6,671 (15.1%) / 33,517 (76.1%) | 99.0% | 96.2% |
| 0.200 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 58.6% [57.7, 59.5] | 35,166 (58.6%) | 3,849 (11.6%) / 6,408 (19.3%) / 23,017 (69.2%) | 99.0% | 95.8% |
| 0.300 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 46.4% [45.5, 47.4] | 27,864 (46.4%) | 3,849 (14.4%) / 6,161 (23.1%) / 16,661 (62.5%) | 99.0% | 95.8% |
| 0.400 | 99.9% [99.6, 100.0] | 99.7% / 100.0% | 20261005 99.9% | 37.6% [36.7, 38.5] | 22,546 (37.6%) | 3,844 (18.2%) / 5,686 (26.9%) / 11,643 (55.0%) | 98.9% | 95.5% |
| 0.500 | 99.7% [99.2, 100.0] | 99.7% / 99.7% | 20261005 99.7% | 29.6% [28.7, 30.5] | 17,740 (29.6%) | 3,838 (22.5%) / 5,061 (29.7%) / 8,149 (47.8%) | 98.7% | 95.3% |
| 0.550 | 98.5% [96.0, 99.9] | 97.4% / 99.7% | 20261005 98.5% | 25.8% [25.0, 26.7] | 15,517 (25.8%) | 3,791 (25.9%) / 4,551 (31.1%) / 6,292 (43.0%) | 97.5% | 93.2% |
| 0.600 | 98.4% [95.8, 99.8] | 97.1% / 99.7% | 20261005 98.4% | 22.6% [21.9, 23.4] | 13,584 (22.6%) | 3,786 (30.2%) / 4,149 (33.1%) / 4,607 (36.7%) | 97.4% | 93.0% |
| 0.700 | 97.0% [93.6, 99.4] | 95.0% / 99.1% | 20261005 97.0% | 16.5% [15.8, 17.2] | 9,891 (16.5%) | 3,734 (40.4%) / 3,199 (34.6%) / 2,314 (25.0%) | 96.0% | 91.0% |
| 0.800 | 96.0% [92.6, 98.5] | 94.5% / 97.6% | 20261005 96.0% | 11.2% [10.6, 11.9] | 6,747 (11.2%) | 3,695 (52.8%) / 2,343 (33.5%) / 958 (13.7%) | 95.0% | 89.8% |
| 0.900 | 84.8% [78.6, 90.9] | 84.0% / 85.7% | 20261005 84.8% | 6.6% [6.1, 7.1] | 3,970 (6.6%) | 3,266 (73.6%) / 900 (20.3%) / 269 (6.1%) | 84.0% | 76.7% |

## Jev `category` against the label

Labelled English rows that pass layer 1: weighted articles (sampled rows). The last column is the share of the row's articles in the tag that matches it, where one does.

| label \ category | disruption | none | policy | total |
|---|---:|---:|---:|---:|
| relevant/disruption | 1,849 (96) | 6 (1) | 0 (0) | 1,855 (97) |
| relevant/policy | 134 (5) | 58 (4) | 1,803 (62) | 1,995 (71) |
| borderline/fuel_price_no_event | 463 (13) | 1,308 (37) | 123 (3) | 1,895 (53) |
| borderline/other | 1,850 (77) | 957 (57) | 631 (24) | 3,438 (158) |
| borderline/summit_visit_investment_no_measure | 82 (2) | 1,045 (28) | 252 (7) | 1,379 (37) |
| none | 1,617 (67) | 42,500 (1146) | 708 (25) | 44,825 (1238) |
| total | 5,996 (260) | 45,873 (1273) | 3,517 (121) | 55,386 (1654) |

## Cost and checks

- Tokens per article 2,624 (measured on 12,258 calls), $0.00009 per article; at layer 1's volume 20261005 $5.51 per week.
- End-to-end recall with everything kept 99.0% = layer-1 recall 99.0% (check).
- Scores missing or failed: 0 (never kept).
- The conservative lower bound sets every label stratum's dropped relevant articles to their 97.5% Clopper-Pearson upper limit at once; the label strata follow v2_scope's score bins, so for any set it says how much the low bins (0 relevant among their labels) could hide.

Full curve: `results/v2_scope.w20261005_curve.csv`.

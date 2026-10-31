# v3_gate.w20261005

v2_scope + a 'named goods-flow effect' gate Noul; score = mean(1 - P(none), P(trade_effect), gate).

Weeks 20261005; fingerprint fa76705745fb, score() 38769ffaaa22; inputs title, source, url_words, locations, organizations, date; questions category, trade_effect, sector, affected, instrument, stage, evidence, goods_flow. Retention scope: 20261005 sample.

## Layer 1's pass set and its labels

| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20261005 | 60,031 | 1,654 | 168 (71 / 97) | 3,849 | 248 | 6,712 | 99.0% |

## Retention at recall targets

Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's pass set kept, with an interval that takes both the label and the retention sampling into account.

| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---|---:|---:|
| 0.9 | 0.603 [0.526, 0.637] | 90.0% [84.8, 94.4] | 90.2% / 89.9% | 20261005 90.0% | 6.4% [5.3, 8.8] | 3,821 (6.4%) | 3,466 (76.8%) / 867 (19.2%) / 181 (4.0%) | 89.1% | 82.7% |
| 0.95 | 0.497 [0.477, 0.597] | 95.1% [90.7, 98.2] | 94.5% / 95.7% | 20261005 95.1% | 9.6% [6.4, 10.8] | 5,746 (9.6%) | 3,659 (60.2%) / 1,877 (30.9%) / 541 (8.9%) | 94.1% | 88.5% |
| 0.98 | 0.443 [0.257, 0.497] | 98.1% [95.5, 99.6] | 97.1% / 99.1% | 20261005 98.1% | 11.8% [9.2, 26.1] | 7,107 (11.8%) | 3,775 (51.6%) / 2,445 (33.4%) / 1,101 (15.0%) | 97.1% | 92.6% |

## Recall at retention budgets

The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The recall interval takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw.

| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 15.0% | 0.390 [0.383, 0.400] | 15.0% | 98.6% [96.1, 100.0] | 97.7% [92.8, 100.0] / 99.7% [98.6, 100.0] | 20261005 98.6% | 3,797 (42.2%) / 3,167 (35.2%) / 2,037 (22.6%) | 97.7% | 93.4% |
| 20.0% | 0.317 [0.310, 0.327] | 20.0% | 98.8% [96.2, 100.0] | 97.7% [92.8, 100.0] / 100.0% [100.0, 100.0] | 20261005 98.8% | 3,803 (31.7%) / 4,257 (35.4%) / 3,949 (32.9%) | 97.8% | 93.6% |

## At fixed thresholds

| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 0.100 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 52.5% [51.6, 53.6] | 31,545 (52.5%) | 3,849 (12.9%) / 6,243 (21.0%) / 19,634 (66.0%) | 99.0% | 95.8% |
| 0.200 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 32.2% [31.3, 33.1] | 19,333 (32.2%) | 3,849 (20.2%) / 5,451 (28.6%) / 9,782 (51.3%) | 99.0% | 95.7% |
| 0.300 | 98.8% [96.2, 100.0] | 97.7% / 100.0% | 20261005 98.8% | 21.3% [20.6, 22.2] | 12,807 (21.3%) | 3,803 (29.9%) / 4,315 (33.9%) / 4,611 (36.2%) | 97.8% | 93.6% |
| 0.400 | 98.5% [96.0, 99.9] | 97.7% / 99.4% | 20261005 98.5% | 14.2% [13.6, 14.9] | 8,524 (14.2%) | 3,791 (44.4%) / 2,904 (34.0%) / 1,850 (21.7%) | 97.5% | 93.2% |
| 0.500 | 94.8% [90.5, 97.9] | 94.5% / 95.1% | 20261005 94.8% | 9.5% [9.0, 10.1] | 5,727 (9.5%) | 3,648 (60.2%) / 1,877 (31.0%) / 536 (8.8%) | 93.8% | 88.2% |
| 0.550 | 93.8% [89.5, 97.0] | 93.1% / 94.5% | 20261005 93.8% | 7.7% [7.2, 8.2] | 4,625 (7.7%) | 3,609 (68.6%) / 1,322 (25.1%) / 327 (6.2%) | 92.8% | 87.1% |
| 0.600 | 90.0% [84.8, 94.4] | 90.2% / 89.9% | 20261005 90.0% | 6.5% [6.0, 7.0] | 3,876 (6.5%) | 3,466 (76.0%) / 908 (19.9%) / 187 (4.1%) | 89.1% | 82.7% |
| 0.700 | 62.3% [53.7, 70.4] | 64.1% / 60.4% | 20261005 62.3% | 4.1% [3.7, 4.4] | 2,433 (4.1%) | 2,398 (87.6%) / 258 (9.4%) / 82 (3.0%) | 61.7% | 54.1% |
| 0.800 | 38.5% [29.5, 48.0] | 40.0% / 36.9% | 20261005 38.5% | 2.4% [2.1, 2.7] | 1,451 (2.4%) | 1,481 (97.3%) / 41 (2.7%) / 0 (0.0%) | 38.1% | 32.4% |
| 0.900 | 17.5% [10.1, 25.5] | 18.8% / 16.1% | 20261005 17.5% | 0.9% [0.7, 1.0] | 517 (0.9%) | 675 (100.0%) / 0 (0.0%) / 0 (0.0%) | 17.3% | 14.5% |

## Jev `category` against the label

Labelled English rows that pass layer 1: weighted articles (sampled rows). The last column is the share of the row's articles in the tag that matches it, where one does.

| label \ category | disruption | none | policy | total |
|---|---:|---:|---:|---:|
| relevant/disruption | 1,843 (95) | 6 (1) | 6 (1) | 1,855 (97) |
| relevant/policy | 134 (5) | 58 (4) | 1,803 (62) | 1,995 (71) |
| borderline/fuel_price_no_event | 505 (14) | 1,267 (36) | 123 (3) | 1,895 (53) |
| borderline/other | 1,815 (77) | 951 (56) | 672 (25) | 3,438 (158) |
| borderline/summit_visit_investment_no_measure | 82 (2) | 1,045 (28) | 252 (7) | 1,379 (37) |
| none | 1,675 (71) | 42,360 (1140) | 790 (27) | 44,825 (1238) |
| total | 6,054 (264) | 45,686 (1265) | 3,646 (125) | 55,386 (1654) |

## Cost and checks

- Tokens per article 3,108 (measured on 12,258 calls), $0.00011 per article; at layer 1's volume 20261005 $6.53 per week.
- End-to-end recall with everything kept 99.0% = layer-1 recall 99.0% (check).
- Scores missing or failed: 0 (never kept).
- The conservative lower bound sets every label stratum's dropped relevant articles to their 97.5% Clopper-Pearson upper limit at once; the label strata follow v2_scope's score bins, so for any set it says how much the low bins (0 relevant among their labels) could hide.

Full curve: `results/v3_gate.w20261005_curve.csv`.

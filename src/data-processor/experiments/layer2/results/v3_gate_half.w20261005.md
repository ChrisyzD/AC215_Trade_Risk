# v3_gate_half.w20261005

v3_gate's questions; score = mean(mean(1 - P(none), P(trade_effect)), goods_flow).

Weeks 20261005; fingerprint fa76705745fb, score() 501f252d4505; inputs title, source, url_words, locations, organizations, date; questions category, trade_effect, sector, affected, instrument, stage, evidence, goods_flow. Retention scope: 20261005 sample.

## Layer 1's pass set and its labels

| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20261005 | 60,031 | 1,654 | 168 (71 / 97) | 3,849 | 248 | 6,712 | 99.0% |

## Retention at recall targets

Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's pass set kept, with an interval that takes both the label and the retention sampling into account.

| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---|---:|---:|
| 0.9 | 0.493 [0.443, 0.517] | 90.0% [84.7, 94.3] | 90.2% / 89.9% | 20261005 90.0% | 6.6% [5.8, 8.1] | 3,937 (6.6%) | 3,466 (77.2%) / 743 (16.6%) / 280 (6.2%) | 89.1% | 82.7% |
| 0.95 | 0.440 [0.373, 0.490] | 95.1% [91.6, 97.8] | 95.7% / 94.5% | 20261005 95.1% | 8.2% [6.6, 10.8] | 4,903 (8.2%) | 3,662 (67.5%) / 1,416 (26.1%) / 349 (6.4%) | 94.2% | 88.9% |
| 0.98 | 0.367 [0.218, 0.420] | 98.1% [95.3, 99.6] | 97.1% / 99.1% | 20261005 98.1% | 11.0% [8.9, 24.0] | 6,589 (11.0%) | 3,775 (55.0%) / 2,187 (31.9%) / 903 (13.2%) | 97.1% | 92.6% |

## Recall at retention budgets

The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The recall interval takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw.

| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 15.0% | 0.310 [0.300, 0.315] | 14.9% | 98.8% [96.2, 100.0] | 97.7% [92.8, 100.0] / 100.0% [99.2, 100.0] | 20261005 98.8% | 3,803 (42.6%) / 3,074 (34.5%) / 2,042 (22.9%) | 97.8% | 93.6% |
| 20.0% | 0.253 [0.243, 0.260] | 19.8% | 98.9% [96.4, 100.0] | 97.9% [92.9, 100.0] / 100.0% [100.0, 100.0] | 20261005 98.9% | 3,808 (32.1%) / 4,199 (35.4%) / 3,856 (32.5%) | 97.9% | 93.9% |

## At fixed thresholds

| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 0.100 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 46.5% [45.6, 47.6] | 27,944 (46.5%) | 3,849 (14.6%) / 6,238 (23.6%) / 16,294 (61.8%) | 99.0% | 95.8% |
| 0.200 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 25.9% [25.1, 26.7] | 15,558 (25.9%) | 3,849 (25.4%) / 4,812 (31.7%) / 6,518 (42.9%) | 99.0% | 95.7% |
| 0.300 | 98.8% [96.2, 100.0] | 97.7% / 100.0% | 20261005 98.8% | 15.7% [15.0, 16.4] | 9,406 (15.7%) | 3,803 (41.0%) / 3,283 (35.4%) / 2,182 (23.5%) | 97.8% | 93.6% |
| 0.400 | 95.7% [92.2, 98.3] | 96.3% / 95.1% | 20261005 95.7% | 9.6% [9.1, 10.2] | 5,788 (9.6%) | 3,684 (60.8%) / 1,754 (28.9%) / 623 (10.3%) | 94.7% | 89.5% |
| 0.500 | 87.9% [82.0, 93.1] | 90.2% / 85.4% | 20261005 87.9% | 6.4% [6.0, 6.9] | 3,854 (6.4%) | 3,384 (78.3%) / 661 (15.3%) / 274 (6.4%) | 87.0% | 80.2% |
| 0.550 | 79.1% [71.5, 86.1] | 83.5% / 74.5% | 20261005 79.1% | 5.2% [4.8, 5.7] | 3,143 (5.2%) | 3,046 (82.2%) / 445 (12.0%) / 217 (5.8%) | 78.3% | 70.7% |
| 0.600 | 62.4% [53.3, 71.0] | 63.8% / 61.0% | 20261005 62.4% | 4.4% [4.0, 4.8] | 2,642 (4.4%) | 2,404 (82.2%) / 357 (12.2%) / 164 (5.6%) | 61.8% | 54.2% |
| 0.700 | 44.7% [35.5, 54.8] | 44.4% / 45.0% | 20261005 44.7% | 3.0% [2.7, 3.3] | 1,809 (3.0%) | 1,720 (89.1%) / 129 (6.7%) / 82 (4.3%) | 44.2% | 37.9% |
| 0.800 | 32.4% [24.2, 41.8] | 33.3% / 31.5% | 20261005 32.4% | 1.9% [1.6, 2.1] | 1,137 (1.9%) | 1,248 (96.8%) / 41 (3.2%) / 0 (0.0%) | 32.1% | 27.2% |
| 0.900 | 12.0% [5.7, 19.4] | 16.8% / 7.0% | 20261005 12.0% | 0.7% [0.5, 0.9] | 424 (0.7%) | 463 (100.0%) / 0 (0.0%) / 0 (0.0%) | 11.9% | 9.9% |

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

Full curve: `results/v3_gate_half.w20261005_curve.csv`.

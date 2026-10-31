# v2_mean.w20261005

v2_scope's questions; score = mean(1 - P(none), P(trade_effect)) instead of max.

Weeks 20261005; fingerprint 5dcdcfe96ff5, score() 9dc0a629cbcc; inputs title, source, url_words, locations, organizations, date; questions category, trade_effect, sector, affected, instrument, stage, evidence. Retention scope: 20261005 sample.

## Layer 1's pass set and its labels

| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20261005 | 60,031 | 1,654 | 168 (71 / 97) | 3,849 | 248 | 6,712 | 99.0% |

## Retention at recall targets

Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's pass set kept, with an interval that takes both the label and the retention sampling into account.

| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---|---:|---:|
| 0.9 | 0.750 [0.705, 0.825] | 90.3% [84.8, 95.0] | 91.9% / 88.6% | 20261005 90.3% | 7.6% [5.7, 8.8] | 4,567 (7.6%) | 3,475 (68.4%) / 1,364 (26.9%) / 239 (4.7%) | 89.4% | 82.8% |
| 0.95 | 0.705 [0.615, 0.750] | 95.1% [91.5, 97.8] | 93.9% / 96.4% | 20261005 95.1% | 8.9% [7.7, 12.4] | 5,344 (8.9%) | 3,662 (62.5%) / 1,855 (31.7%) / 343 (5.9%) | 94.2% | 88.9% |
| 0.98 | 0.595 [0.305, 0.695] | 98.1% [95.5, 99.6] | 96.8% / 99.4% | 20261005 98.1% | 12.8% [9.1, 30.6] | 7,707 (12.8%) | 3,775 (46.9%) / 2,835 (35.2%) / 1,441 (17.9%) | 97.1% | 92.6% |

## Recall at retention budgets

The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The recall interval takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw.

| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 15.0% | 0.550 [0.535, 0.565] | 15.0% | 98.5% [95.8, 99.9] | 97.4% [92.3, 100.0] / 99.7% [98.9, 100.0] | 20261005 98.5% | 3,791 (41.2%) / 3,260 (35.4%) / 2,149 (23.4%) | 97.5% | 93.2% |
| 20.0% | 0.445 [0.430, 0.460] | 19.8% | 98.6% [96.2, 100.0] | 97.7% [92.8, 100.0] / 99.7% [99.1, 100.0] | 20261005 98.6% | 3,797 (32.2%) / 4,199 (35.6%) / 3,809 (32.3%) | 97.7% | 93.4% |

## At fixed thresholds

| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 0.100 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 62.1% [61.3, 63.1] | 37,308 (62.1%) | 3,849 (11.0%) / 6,583 (18.9%) / 24,472 (70.1%) | 99.0% | 95.8% |
| 0.200 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 43.1% [42.1, 44.1] | 25,867 (43.1%) | 3,849 (15.8%) / 6,114 (25.0%) / 14,446 (59.2%) | 99.0% | 95.8% |
| 0.300 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 30.5% [29.6, 31.3] | 18,295 (30.5%) | 3,849 (21.7%) / 5,141 (29.0%) / 8,745 (49.3%) | 99.0% | 95.7% |
| 0.400 | 98.8% [96.2, 100.0] | 97.7% / 100.0% | 20261005 98.8% | 22.9% [22.1, 23.7] | 13,749 (22.9%) | 3,803 (28.7%) / 4,461 (33.6%) / 5,006 (37.7%) | 97.8% | 93.6% |
| 0.500 | 98.5% [96.0, 99.9] | 97.4% / 99.7% | 20261005 98.5% | 17.3% [16.6, 18.1] | 10,413 (17.3%) | 3,791 (35.3%) / 3,919 (36.5%) / 3,038 (28.3%) | 97.5% | 93.2% |
| 0.550 | 98.5% [96.0, 99.9] | 97.4% / 99.7% | 20261005 98.5% | 15.0% [14.4, 15.7] | 9,003 (15.0%) | 3,791 (41.2%) / 3,260 (35.4%) / 2,149 (23.4%) | 97.5% | 93.2% |
| 0.600 | 97.9% [95.3, 99.5] | 96.8% / 99.1% | 20261005 97.9% | 12.7% [12.1, 13.3] | 7,603 (12.7%) | 3,769 (48.0%) / 2,736 (34.8%) / 1,353 (17.2%) | 96.9% | 92.5% |
| 0.700 | 95.3% [91.7, 98.0] | 94.2% / 96.4% | 20261005 95.3% | 9.1% [8.6, 9.7] | 5,479 (9.1%) | 3,667 (62.0%) / 1,901 (32.1%) / 349 (5.9%) | 94.3% | 89.0% |
| 0.800 | 85.9% [79.9, 91.5] | 84.8% / 87.1% | 20261005 85.9% | 6.3% [5.8, 6.8] | 3,788 (6.3%) | 3,307 (74.8%) / 925 (20.9%) / 192 (4.3%) | 85.1% | 77.9% |
| 0.900 | 61.0% [51.7, 70.1] | 59.7% / 62.4% | 20261005 61.0% | 3.2% [2.9, 3.6] | 1,948 (3.2%) | 2,348 (91.4%) / 222 (8.6%) / 0 (0.0%) | 60.4% | 52.9% |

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

Full curve: `results/v2_mean.w20261005_curve.csv`.

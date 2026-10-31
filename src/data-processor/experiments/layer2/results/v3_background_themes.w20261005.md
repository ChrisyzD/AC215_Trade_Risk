# v3_background_themes.w20261005

v3_background + the GDELT themes as a structured state field that the category question refers to.

Weeks 20261005; fingerprint f1e205f691fb, score() d7eeb391531b; inputs title, source, url_words, locations, organizations, date, themes; questions category, trade_effect, sector, affected, instrument, stage, evidence. Retention scope: 20261005 sample.

## Layer 1's pass set and its labels

| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20261005 | 60,031 | 1,654 | 168 (71 / 97) | 3,849 | 248 | 6,712 | 99.0% |

## Retention at recall targets

Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's pass set kept, with an interval that takes both the label and the retention sampling into account.

| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---|---:|---:|
| 0.9 | 0.605 [0.510, 0.705] | 90.1% [84.9, 94.8] | 93.7% / 86.3% | 20261005 90.1% | 7.6% [6.0, 9.8] | 4,581 (7.6%) | 3,469 (71.0%) / 725 (14.8%) / 691 (14.1%) | 89.2% | 82.6% |
| 0.95 | 0.475 [0.435, 0.600] | 96.0% [92.4, 98.6] | 97.1% / 94.8% | 20261005 96.0% | 10.6% [7.6, 12.4] | 6,362 (10.6%) | 3,695 (54.0%) / 1,772 (25.9%) / 1,375 (20.1%) | 95.0% | 89.8% |
| 0.98 | 0.425 [0.305, 0.475] | 98.1% [95.4, 99.6] | 97.7% / 98.5% | 20261005 98.1% | 13.0% [10.1, 23.9] | 7,806 (13.0%) | 3,775 (44.8%) / 2,398 (28.5%) / 2,253 (26.7%) | 97.1% | 92.6% |

## Recall at retention budgets

The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The recall interval takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw.

| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 15.0% | 0.395 [0.385, 0.405] | 14.8% | 98.2% [95.5, 99.7] | 97.7% [92.7, 100.0] / 98.8% [97.3, 99.7] | 20261005 98.2% | 3,780 (38.7%) / 2,865 (29.4%) / 3,114 (31.9%) | 97.2% | 92.8% |
| 20.0% | 0.340 [0.330, 0.345] | 19.7% | 98.9% [96.4, 100.0] | 97.9% [93.1, 100.0] / 100.0% [100.0, 100.0] | 20261005 98.9% | 3,808 (31.2%) / 3,692 (30.2%) / 4,711 (38.6%) | 97.9% | 93.9% |

## At fixed thresholds

| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 0.100 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 61.7% [60.8, 62.7] | 37,066 (61.7%) | 3,849 (11.2%) / 6,372 (18.5%) / 24,280 (70.4%) | 99.0% | 95.8% |
| 0.200 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 37.3% [36.4, 38.3] | 22,417 (37.3%) | 3,849 (17.4%) / 5,398 (24.4%) / 12,847 (58.1%) | 99.0% | 95.7% |
| 0.300 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 24.0% [23.1, 24.8] | 14,384 (24.0%) | 3,849 (26.3%) / 4,076 (27.9%) / 6,683 (45.7%) | 99.0% | 95.7% |
| 0.400 | 98.2% [95.5, 99.7] | 97.7% / 98.8% | 20261005 98.2% | 14.5% [13.8, 15.2] | 8,704 (14.5%) | 3,780 (40.1%) / 2,790 (29.6%) / 2,862 (30.3%) | 97.2% | 92.8% |
| 0.500 | 94.6% [90.6, 97.8] | 96.8% / 92.3% | 20261005 94.6% | 9.8% [9.3, 10.4] | 5,910 (9.8%) | 3,643 (58.2%) / 1,591 (25.4%) / 1,023 (16.4%) | 93.7% | 88.1% |
| 0.550 | 93.3% [88.6, 97.0] | 96.3% / 90.1% | 20261005 93.3% | 8.6% [8.1, 9.1] | 5,167 (8.6%) | 3,590 (64.0%) / 1,229 (21.9%) / 790 (14.1%) | 92.3% | 86.3% |
| 0.600 | 91.2% [86.3, 95.7] | 95.7% / 86.3% | 20261005 91.2% | 7.7% [7.2, 8.2] | 4,614 (7.7%) | 3,510 (70.6%) / 766 (15.4%) / 697 (14.0%) | 90.3% | 83.9% |
| 0.700 | 84.4% [77.7, 90.3] | 90.8% / 77.6% | 20261005 84.4% | 6.0% [5.6, 6.5] | 3,620 (6.0%) | 3,249 (81.9%) / 426 (10.7%) / 293 (7.4%) | 83.6% | 76.3% |
| 0.800 | 73.7% [65.5, 81.2] | 77.3% / 69.9% | 20261005 73.7% | 4.4% [4.0, 4.7] | 2,612 (4.4%) | 2,837 (91.3%) / 187 (6.0%) / 82 (2.6%) | 73.0% | 65.2% |
| 0.900 | 46.9% [37.3, 56.8] | 49.1% / 44.5% | 20261005 46.9% | 2.3% [2.0, 2.5] | 1,362 (2.3%) | 1,805 (97.8%) / 41 (2.2%) / 0 (0.0%) | 46.4% | 39.9% |

## Jev `category` against the label

Labelled English rows that pass layer 1: weighted articles (sampled rows). The last column is the share of the row's articles in the tag that matches it, where one does.

| label \ category | background | disruption | none | policy | total |
|---|---:|---:|---:|---:|---:|
| relevant/disruption | 228 (9) | 1,483 (75) | 91 (10) | 52 (3) | 1,855 (97) |
| relevant/policy | 151 (8) | 164 (4) | 17 (3) | 1,662 (56) | 1,995 (71) |
| borderline/fuel_price_no_event | 1,596 (44) | 41 (1) | 134 (5) | 123 (3) | 1,895 (53) |
| borderline/other | 856 (26) | 368 (15) | 1,877 (101) | 338 (16) | 3,438 (158) |
| borderline/summit_visit_investment_no_measure | 1,091 (30) | 0 (0) | 164 (4) | 123 (3) | 1,379 (37) |
| none | 8,252 (237) | 362 (14) | 35,701 (972) | 510 (15) | 44,825 (1238) |
| total | 12,174 (354) | 2,419 (109) | 37,984 (1095) | 2,809 (96) | 55,386 (1654) |

## Cost and checks

- Tokens per article 3,368 (measured on 12,258 calls), $0.00012 per article; at layer 1's volume 20261005 $7.07 per week.
- End-to-end recall with everything kept 99.0% = layer-1 recall 99.0% (check).
- Scores missing or failed: 0 (never kept).
- The conservative lower bound sets every label stratum's dropped relevant articles to their 97.5% Clopper-Pearson upper limit at once; the label strata follow v2_scope's score bins, so for any set it says how much the low bins (0 relevant among their labels) could hide.

Full curve: `results/v3_background_themes.w20261005_curve.csv`.

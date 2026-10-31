# v2_geo.w20261005

v2_scope's questions; score = sqrt((1 - P(none)) x P(trade_effect)).

Weeks 20261005; fingerprint 5dcdcfe96ff5, score() c29a3ca654c3; inputs title, source, url_words, locations, organizations, date; questions category, trade_effect, sector, affected, instrument, stage, evidence. Retention scope: 20261005 sample.

## Layer 1's pass set and its labels

| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20261005 | 60,031 | 1,654 | 168 (71 / 97) | 3,849 | 248 | 6,712 | 99.0% |

## Retention at recall targets

Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's pass set kept, with an interval that takes both the label and the retention sampling into account.

| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---|---:|---:|
| 0.9 | 0.740 [0.689, 0.814] | 90.3% [84.8, 95.0] | 91.9% / 88.6% | 20261005 90.3% | 7.6% [5.6, 9.2] | 4,589 (7.6%) | 3,475 (67.8%) / 1,410 (27.5%) / 239 (4.7%) | 89.4% | 82.8% |
| 0.95 | 0.689 [0.597, 0.740] | 95.1% [91.5, 97.8] | 93.9% / 96.4% | 20261005 95.1% | 9.0% [7.9, 11.9] | 5,410 (9.0%) | 3,662 (62.5%) / 1,849 (31.6%) / 349 (6.0%) | 94.2% | 88.9% |
| 0.98 | 0.555 [0.216, 0.684] | 98.1% [95.5, 99.6] | 97.1% / 99.1% | 20261005 98.1% | 13.3% [9.2, 31.1] | 8,003 (13.3%) | 3,775 (45.3%) / 2,934 (35.2%) / 1,617 (19.4%) | 97.1% | 92.6% |

## Recall at retention budgets

The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The recall interval takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw.

| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 15.0% | 0.516 [0.504, 0.532] | 15.0% | 98.5% [96.0, 99.9] | 97.4% [92.3, 100.0] / 99.7% [98.9, 100.0] | 20261005 98.5% | 3,791 (40.7%) / 3,258 (35.0%) / 2,259 (24.3%) | 97.5% | 93.2% |
| 20.0% | 0.399 [0.383, 0.417] | 20.0% | 98.8% [96.2, 100.0] | 97.7% [92.8, 100.0] / 100.0% [100.0, 100.0] | 20261005 98.8% | 3,803 (30.9%) / 4,274 (34.7%) / 4,224 (34.3%) | 97.8% | 93.6% |

## At fixed thresholds

| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 0.100 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 44.0% [43.0, 45.0] | 26,413 (44.0%) | 3,849 (15.6%) / 6,202 (25.1%) / 14,679 (59.4%) | 99.0% | 95.8% |
| 0.200 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 32.1% [31.2, 33.0] | 19,271 (32.1%) | 3,849 (20.4%) / 5,492 (29.2%) / 9,488 (50.4%) | 99.0% | 95.7% |
| 0.300 | 98.9% [96.4, 100.0] | 97.9% / 100.0% | 20261005 98.9% | 24.9% [24.1, 25.7] | 14,934 (24.9%) | 3,808 (25.2%) / 4,801 (31.8%) / 6,482 (43.0%) | 97.9% | 93.9% |
| 0.400 | 98.8% [96.2, 100.0] | 97.7% / 100.0% | 20261005 98.8% | 19.9% [19.1, 20.7] | 11,948 (19.9%) | 3,803 (31.0%) / 4,268 (34.7%) / 4,213 (34.3%) | 97.8% | 93.6% |
| 0.500 | 98.5% [96.0, 99.9] | 97.4% / 99.7% | 20261005 98.5% | 15.8% [15.2, 16.6] | 9,512 (15.8%) | 3,791 (39.8%) / 3,393 (35.6%) / 2,352 (24.7%) | 97.5% | 93.2% |
| 0.550 | 98.1% [95.5, 99.6] | 97.1% / 99.1% | 20261005 98.1% | 13.5% [12.9, 14.2] | 8,116 (13.5%) | 3,775 (44.6%) / 3,027 (35.8%) / 1,658 (19.6%) | 97.1% | 92.6% |
| 0.600 | 97.6% [94.9, 99.3] | 96.5% / 98.8% | 20261005 97.6% | 11.8% [11.2, 12.5] | 7,091 (11.8%) | 3,758 (50.8%) / 2,467 (33.3%) / 1,172 (15.8%) | 96.7% | 92.1% |
| 0.700 | 91.6% [86.7, 95.8] | 93.9% / 89.2% | 20261005 91.6% | 8.7% [8.2, 9.2] | 5,217 (8.7%) | 3,527 (63.0%) / 1,726 (30.8%) / 349 (6.2%) | 90.7% | 84.4% |
| 0.800 | 85.5% [79.3, 91.0] | 84.8% / 86.2% | 20261005 85.5% | 6.1% [5.7, 6.6] | 3,677 (6.1%) | 3,290 (75.7%) / 872 (20.1%) / 187 (4.3%) | 84.6% | 77.5% |
| 0.900 | 59.9% [50.3, 69.0] | 57.6% / 62.4% | 20261005 59.9% | 3.2% [2.8, 3.5] | 1,904 (3.2%) | 2,307 (91.2%) / 222 (8.8%) / 0 (0.0%) | 59.3% | 51.9% |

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

Full curve: `results/v2_geo.w20261005_curve.csv`.

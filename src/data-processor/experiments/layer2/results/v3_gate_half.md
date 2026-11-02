# v3_gate_half

v3_gate's questions; score = mean(mean(1 - P(none), P(trade_effect)), goods_flow).

Weeks 20260921, 20260928; fingerprint fa76705745fb, score() 501f252d4505; inputs title, source, url_words, locations, organizations, date; questions category, trade_effect, sector, affected, instrument, stage, evidence, goods_flow. Retention scope: 20260921 sample, 20260928 sample.

## Layer 1's pass set and its labels

| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | 58,783 | 3,307 | 159 (89 / 70) | 3,982 | 362 | 7,234 | 94.3% |
| 20260928 | 56,881 | 3,330 | 152 (92 / 60) | 3,434 | 341 | 6,375 | 94.1% |

## Retention at recall targets

Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's pass set kept, with an interval that takes both the label and the retention sampling into account.

| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---|---:|---:|
| 0.9 | 0.460 [0.435, 0.495] | 90.2% [87.0, 93.7] | 92.8% / 86.6% | 20260921 89.4%, 20260928 91.3% | 8.1% [6.9, 9.3] | 4,775 (8.1%), 4,640 (8.2%) | 6,693 (63.9%) / 2,751 (26.3%) / 1,022 (9.8%) | 85.0% | 72.4% |
| 0.95 | 0.393 [0.338, 0.448] | 95.6% [93.2, 97.6] | 97.3% / 93.1% | 20260921 93.9%, 20260928 97.5% | 10.7% [8.6, 13.3] | 6,358 (10.8%), 5,969 (10.5%) | 7,088 (54.3%) / 4,071 (31.2%) / 1,894 (14.5%) | 90.0% | 77.8% |
| 0.98 | 0.318 [0.217, 0.375] | 98.3% [97.0, 99.3] | 98.9% / 97.4% | 20260921 98.9%, 20260928 97.7% | 14.5% [11.2, 22.6] | 8,703 (14.8%), 8,106 (14.3%) | 7,292 (41.0%) / 5,989 (33.6%) / 4,523 (25.4%) | 92.6% | 81.1% |

## Recall at retention budgets

The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The recall interval takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw.

| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 15.0% | 0.310 [0.300, 0.317] | 14.9% | 98.4% [97.1, 99.5] | 98.9% [97.2, 100.0] / 97.7% [95.3, 99.6] | 20260921 98.9%, 20260928 97.9% | 7,301 (39.9%) / 6,198 (33.9%) / 4,793 (26.2%) | 92.7% | 81.2% |
| 20.0% | 0.243 [0.237, 0.248] | 19.9% | 99.0% [97.9, 99.8] | 99.7% [99.0, 100.0] / 98.0% [95.5, 99.6] | 20260921 99.1%, 20260928 98.9% | 7,343 (31.9%) / 7,994 (34.7%) / 7,703 (33.4%) | 93.2% | 82.0% |

## At fixed thresholds

| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 0.100 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20260921 100.0%, 20260928 100.0% | 45.6% [44.9, 46.2] | 28,035 (47.7%), 24,658 (43.3%) | 7,416 (14.0%) / 11,984 (22.6%) / 33,587 (63.4%) | 94.2% | 87.7% |
| 0.200 | 99.7% [99.1, 100.0] | 100.0% / 99.2% | 20260921 99.4%, 20260928 100.0% | 25.0% [24.4, 25.6] | 15,181 (25.8%), 13,711 (24.1%) | 7,392 (25.4%) / 9,294 (32.0%) / 12,397 (42.6%) | 93.9% | 83.0% |
| 0.300 | 98.5% [97.2, 99.6] | 98.9% / 98.0% | 20260921 98.9%, 20260928 98.2% | 15.5% [15.0, 16.0] | 9,299 (15.8%), 8,665 (15.2%) | 7,309 (38.5%) / 6,502 (34.2%) / 5,191 (27.3%) | 92.8% | 81.4% |
| 0.400 | 94.8% [92.2, 96.9] | 97.1% / 91.4% | 20260921 93.7%, 20260928 96.0% | 10.4% [9.9, 10.8] | 6,178 (10.5%), 5,813 (10.2%) | 7,029 (55.3%) / 3,953 (31.1%) / 1,722 (13.6%) | 89.3% | 77.0% |
| 0.500 | 84.5% [80.3, 88.7] | 86.4% / 81.6% | 20260921 84.8%, 20260928 84.1% | 6.9% [6.6, 7.3] | 4,005 (6.8%), 3,998 (7.0%) | 6,263 (72.8%) / 1,665 (19.4%) / 673 (7.8%) | 79.5% | 67.0% |
| 0.550 | 75.8% [70.9, 80.7] | 80.5% / 69.1% | 20260921 77.2%, 20260928 74.2% | 5.6% [5.3, 5.9] | 3,161 (5.4%), 3,313 (5.8%) | 5,624 (79.3%) / 992 (14.0%) / 474 (6.7%) | 71.4% | 59.4% |
| 0.600 | 62.8% [57.1, 68.4] | 67.1% / 56.7% | 20260921 64.1%, 20260928 61.3% | 4.7% [4.4, 5.0] | 2,655 (4.5%), 2,736 (4.8%) | 4,657 (81.9%) / 594 (10.4%) / 432 (7.6%) | 59.1% | 48.5% |
| 0.700 | 42.2% [36.4, 48.0] | 50.0% / 31.2% | 20260921 43.1%, 20260928 41.3% | 3.0% [2.8, 3.3] | 1,681 (2.9%), 1,833 (3.2%) | 3,133 (88.9%) / 227 (6.4%) / 163 (4.6%) | 39.8% | 32.1% |
| 0.800 | 25.0% [20.2, 30.0] | 29.0% / 19.3% | 20260921 22.5%, 20260928 28.0% | 1.7% [1.5, 1.8] | 876 (1.5%), 1,068 (1.9%) | 1,855 (90.2%) / 140 (6.8%) / 63 (3.1%) | 23.6% | 18.8% |
| 0.900 | 14.5% [10.3, 18.5] | 17.9% / 9.7% | 20260921 11.0%, 20260928 18.6% | 0.8% [0.7, 1.0] | 386 (0.7%), 577 (1.0%) | 1,075 (97.4%) / 0 (0.0%) / 29 (2.6%) | 13.6% | 10.8% |

## Jev `category` against the label

Labelled English rows that pass layer 1: weighted articles (sampled rows). The last column is the share of the row's articles in the tag that matches it, where one does.

| label \ category | disruption | none | policy | total |
|---|---:|---:|---:|---:|
| relevant/disruption | 2,933 (124) | 61 (4) | 58 (2) | 3,053 (130) |
| relevant/policy | 187 (8) | 42 (2) | 4,135 (171) | 4,364 (181) |
| borderline/fuel_price_no_event | 822 (32) | 3,306 (197) | 201 (8) | 4,329 (237) |
| borderline/other | 2,177 (102) | 1,038 (61) | 1,486 (61) | 4,701 (224) |
| borderline/summit_visit_investment_no_measure | 168 (6) | 3,146 (187) | 1,266 (49) | 4,579 (242) |
| none | 3,230 (153) | 90,028 (5394) | 1,556 (76) | 94,814 (5623) |
| total | 9,517 (425) | 97,621 (5845) | 8,702 (367) | 115,840 (6637) |

## Cost and checks

- Tokens per article 3,106 (measured on 27,690 calls), $0.00011 per article; at layer 1's volume 20260921 $6.39, 20260928 $6.18 per week.
- End-to-end recall with everything kept 94.2% = layer-1 recall 94.2% (check).
- Scores missing or failed: 0 (never kept).
- The conservative lower bound sets every label stratum's dropped relevant articles to their 97.5% Clopper-Pearson upper limit at once; the label strata follow v2_scope's score bins, so for any set it says how much the low bins (0 relevant among their labels) could hide.

Full curve: `results/v3_gate_half_curve.csv`.

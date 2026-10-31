# v2_scope

Frozen baseline: category (policy/disruption/none) + trade_effect decide; 5 tag questions.

Weeks 20260921, 20260928; fingerprint 5dcdcfe96ff5, score() d55fcf4d6592; inputs title, source, url_words, locations, organizations, date; questions category, trade_effect, sector, affected, instrument, stage, evidence. Retention scope: 20260921 full, 20260928 full.

## Layer 1's pass set and its labels

| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | 58,783 | 3,307 | 159 (89 / 70) | 3,982 | 362 | 7,234 | 94.3% |
| 20260928 | 56,881 | 3,330 | 152 (92 / 60) | 3,434 | 341 | 6,375 | 94.1% |

## Retention at recall targets

Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's pass set kept, with an interval that takes both the label and the retention sampling into account.

| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---|---:|---:|
| 0.9 | 0.830 [0.810, 0.870] | 90.3% [87.0, 93.4] | 90.9% / 89.5% | 20260921 89.7%, 20260928 91.0% | 9.4% [7.7, 10.3] | 5,484 (9.3%), 5,346 (9.4%) | 6,697 (59.8%) / 3,442 (30.7%) / 1,059 (9.5%) | 85.0% | 72.4% |
| 0.95 | 0.780 [0.710, 0.810] | 95.4% [93.0, 97.4] | 95.3% / 95.5% | 20260921 95.9%, 20260928 94.7% | 11.8% [10.3, 15.5] | 6,960 (11.8%), 6,662 (11.7%) | 7,074 (51.4%) / 4,511 (32.8%) / 2,167 (15.8%) | 89.8% | 77.6% |
| 0.98 | 0.630 [0.580, 0.740] | 98.2% [96.8, 99.3] | 98.6% / 97.7% | 20260921 97.8%, 20260928 98.7% | 20.1% [13.9, 22.7] | 12,164 (20.7%), 11,042 (19.4%) | 7,285 (31.4%) / 7,731 (33.3%) / 8,188 (35.3%) | 92.5% | 80.9% |

## Recall at retention budgets

The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The recall interval takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw.

| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 15.0% | 0.720 [0.720, 0.720] | 15.0% | 96.7% [94.6, 98.4] | 96.0% [92.9, 98.5] / 97.7% [95.3, 99.6] | 20260921 96.9%, 20260928 96.5% | 7,171 (41.7%) / 5,801 (33.7%) / 4,240 (24.6%) | 91.1% | 79.0% |
| 20.0% | 0.640 [0.640, 0.640] | 19.4% | 97.8% [96.1, 99.1] | 97.9% [95.7, 99.6] / 97.7% [95.3, 99.6] | 20260921 97.1%, 20260928 98.7% | 7,255 (32.3%) / 7,564 (33.6%) / 7,666 (34.1%) | 92.1% | 80.4% |

## At fixed thresholds

| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 0.100 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20260921 100.0%, 20260928 100.0% | 78.6% [78.6, 78.6] | 46,581 (79.2%), 44,357 (78.0%) | 7,416 (8.2%) / 13,314 (14.6%) / 70,181 (77.2%) | 94.2% | 95.1% |
| 0.200 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20260921 100.0%, 20260928 100.0% | 58.0% [58.0, 58.0] | 34,839 (59.3%), 32,214 (56.6%) | 7,416 (11.1%) / 12,463 (18.6%) / 46,977 (70.3%) | 94.2% | 90.8% |
| 0.300 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20260921 100.0%, 20260928 100.0% | 46.5% [46.5, 46.5] | 28,410 (48.3%), 25,388 (44.6%) | 7,416 (13.8%) / 11,794 (21.9%) / 34,609 (64.3%) | 94.2% | 90.8% |
| 0.400 | 99.8% [99.4, 100.0] | 99.7% / 100.0% | 20260921 99.7%, 20260928 100.0% | 37.3% [37.3, 37.3] | 22,839 (38.9%), 20,311 (35.7%) | 7,404 (17.3%) / 10,917 (25.5%) / 24,418 (57.1%) | 94.0% | 85.8% |
| 0.500 | 99.7% [99.1, 100.0] | 99.7% / 99.6% | 20260921 99.4%, 20260928 100.0% | 29.4% [29.4, 29.4] | 18,078 (30.8%), 15,923 (28.0%) | 7,392 (21.9%) / 9,675 (28.7%) / 16,690 (49.4%) | 93.9% | 85.3% |
| 0.550 | 99.2% [98.4, 99.8] | 99.4% / 98.8% | 20260921 98.8%, 20260928 99.7% | 25.4% [25.4, 25.4] | 15,525 (26.4%), 13,823 (24.3%) | 7,356 (25.1%) / 8,983 (30.6%) / 13,002 (44.3%) | 93.4% | 84.6% |
| 0.600 | 98.8% [97.6, 99.7] | 98.8% / 98.8% | 20260921 98.0%, 20260928 99.7% | 22.0% [22.0, 22.0] | 13,379 (22.8%), 12,022 (21.1%) | 7,327 (28.5%) / 8,155 (31.7%) / 10,264 (39.9%) | 93.0% | 81.7% |
| 0.700 | 97.0% [95.1, 98.6] | 96.5% / 97.7% | 20260921 96.9%, 20260928 97.2% | 16.0% [16.0, 16.0] | 9,595 (16.3%), 8,961 (15.8%) | 7,196 (39.0%) / 6,256 (33.9%) / 5,014 (27.2%) | 91.4% | 79.4% |
| 0.800 | 94.5% [91.9, 96.9] | 94.6% / 94.3% | 20260921 94.3%, 20260928 94.7% | 10.7% [10.7, 10.7] | 6,331 (10.8%), 6,086 (10.7%) | 7,007 (54.9%) / 3,970 (31.1%) / 1,775 (13.9%) | 89.0% | 76.6% |
| 0.900 | 83.4% [79.3, 87.5] | 87.0% / 78.2% | 20260921 83.4%, 20260928 83.4% | 6.6% [6.6, 6.6] | 3,881 (6.6%), 3,734 (6.6%) | 6,184 (76.5%) / 1,648 (20.4%) / 248 (3.1%) | 78.5% | 66.0% |

## Jev `category` against the label

Labelled English rows that pass layer 1: weighted articles (sampled rows). The last column is the share of the row's articles in the tag that matches it, where one does.

| label \ category | disruption | none | policy | total |
|---|---:|---:|---:|---:|
| relevant/disruption | 2,954 (124) | 36 (3) | 63 (3) | 3,053 (130) |
| relevant/policy | 187 (8) | 42 (2) | 4,135 (171) | 4,364 (181) |
| borderline/fuel_price_no_event | 780 (31) | 3,360 (199) | 190 (7) | 4,329 (237) |
| borderline/other | 2,102 (100) | 1,041 (61) | 1,558 (63) | 4,701 (224) |
| borderline/summit_visit_investment_no_measure | 168 (6) | 3,134 (186) | 1,278 (50) | 4,579 (242) |
| none | 3,235 (153) | 89,996 (5392) | 1,583 (78) | 94,814 (5623) |
| total | 9,425 (422) | 97,609 (5843) | 8,806 (372) | 115,840 (6637) |

## Cost and checks

- Tokens per article 2,622 (measured on 122,302 calls), $0.00009 per article; at layer 1's volume 20260921 $5.39, 20260928 $5.22 per week.
- End-to-end recall with everything kept 94.2% = layer-1 recall 94.2% (check).
- Scores missing or failed: 0 (never kept).
- The conservative lower bound sets every label stratum's dropped relevant articles to their 97.5% Clopper-Pearson upper limit at once; the label strata follow v2_scope's score bins, so for any set it says how much the low bins (0 relevant among their labels) could hide.

Full curve: `results/v2_scope_curve.csv`.

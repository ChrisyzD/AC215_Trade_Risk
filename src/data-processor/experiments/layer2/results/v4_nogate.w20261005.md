# v4_nogate.w20261005

v4 answers scored as (P(policy) + P(disruption) + te) / 2 (diagnostic, no goods_flow).

Weeks 20261005; fingerprint bb099da511b2, score() d7eeb391531b; inputs title, source, url_words, locations, organizations, date; questions category, trade_effect, sector, affected, instrument, stage, evidence, goods_flow. Retention scope: 20261005 sample.

## Layer 1's pass set and its labels

| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20261005 | 60,031 | 1,654 | 168 (71 / 97) | 3,849 | 248 | 6,712 | 99.0% |

## Retention at recall targets

Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's pass set kept, with an interval that takes both the label and the retention sampling into account.

| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---|---:|---:|
| 0.9 | 0.675 [0.625, 0.750] | 90.1% [83.7, 95.1] | 94.2% / 85.6% | 20261005 90.1% | 7.0% [5.9, 8.0] | 4,227 (7.0%) | 3,467 (80.0%) / 720 (16.6%) / 146 (3.4%) | 89.2% | 82.4% |
| 0.95 | 0.610 [0.525, 0.675] | 95.1% [90.7, 98.4] | 96.8% / 93.2% | 20261005 95.1% | 7.9% [6.9, 9.1] | 4,734 (7.9%) | 3,659 (74.2%) / 983 (19.9%) / 291 (5.9%) | 94.1% | 88.5% |
| 0.98 | 0.525 [0.235, 0.625] | 98.1% [95.4, 99.6] | 97.4% / 98.8% | 20261005 98.1% | 9.1% [7.7, 18.1] | 5,483 (9.1%) | 3,775 (64.0%) / 1,568 (26.6%) / 552 (9.4%) | 97.1% | 92.6% |

## Recall at retention budgets

The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The recall interval takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw.

| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 15.0% | 0.295 [0.280, 0.315] | 15.0% | 98.6% [96.1, 100.0] | 97.7% [92.7, 100.0] / 99.7% [99.0, 100.0] | 20261005 98.6% | 3,797 (41.5%) / 2,901 (31.7%) / 2,446 (26.7%) | 97.7% | 93.4% |
| 20.0% | 0.200 [0.190, 0.215] | 19.9% | 100.0% [100.0, 100.0] | 100.0% [100.0, 100.0] / 100.0% [100.0, 100.0] | 20261005 100.0% | 3,849 (31.8%) / 3,618 (29.9%) / 4,652 (38.4%) | 99.0% | 95.7% |

## At fixed thresholds

| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |
|---|---|---|---|---|---|---|---:|---:|
| 0.100 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 29.9% [29.0, 30.8] | 17,968 (29.9%) | 3,849 (22.9%) / 4,905 (29.2%) / 8,040 (47.9%) | 99.0% | 95.7% |
| 0.200 | 100.0% [100.0, 100.0] | 100.0% / 100.0% | 20261005 100.0% | 19.9% [19.1, 20.7] | 11,930 (19.9%) | 3,849 (31.8%) / 3,618 (29.9%) / 4,652 (38.4%) | 99.0% | 95.7% |
| 0.300 | 98.6% [96.2, 100.0] | 97.7% / 99.7% | 20261005 98.6% | 14.9% [14.2, 15.6] | 8,935 (14.9%) | 3,797 (42.0%) / 2,896 (32.0%) / 2,358 (26.1%) | 97.7% | 93.4% |
| 0.400 | 98.2% [95.7, 99.7] | 97.4% / 99.1% | 20261005 98.2% | 11.8% [11.2, 12.4] | 7,087 (11.8%) | 3,780 (51.8%) / 2,199 (30.2%) / 1,312 (18.0%) | 97.2% | 92.8% |
| 0.500 | 98.1% [95.4, 99.6] | 97.4% / 98.8% | 20261005 98.1% | 9.5% [9.0, 10.1] | 5,723 (9.5%) | 3,775 (62.5%) / 1,620 (26.8%) / 646 (10.7%) | 97.1% | 92.6% |
| 0.550 | 97.5% [94.7, 99.2] | 97.1% / 97.9% | 20261005 97.5% | 8.8% [8.2, 9.3] | 5,266 (8.8%) | 3,753 (66.7%) / 1,428 (25.4%) / 448 (8.0%) | 96.5% | 91.9% |
| 0.600 | 95.1% [90.7, 98.4] | 96.8% / 93.2% | 20261005 95.1% | 8.1% [7.6, 8.7] | 4,880 (8.1%) | 3,659 (73.1%) / 1,036 (20.7%) / 308 (6.2%) | 94.1% | 88.5% |
| 0.700 | 88.4% [82.1, 93.8] | 93.9% / 82.5% | 20261005 88.4% | 6.7% [6.3, 7.2] | 4,045 (6.7%) | 3,404 (81.7%) / 621 (14.9%) / 140 (3.4%) | 87.5% | 80.6% |
| 0.800 | 80.8% [72.8, 87.7] | 84.0% / 77.3% | 20261005 80.8% | 5.1% [4.7, 5.5] | 3,070 (5.1%) | 3,109 (88.7%) / 390 (11.1%) / 6 (0.2%) | 80.0% | 72.4% |
| 0.900 | 54.0% [44.2, 63.6] | 54.0% / 54.0% | 20261005 54.0% | 3.7% [3.3, 4.0] | 2,216 (3.7%) | 2,080 (89.7%) / 233 (10.1%) / 6 (0.2%) | 53.5% | 46.4% |

## Jev `category` against the label

Labelled English rows that pass layer 1: weighted articles (sampled rows). The last column is the share of the row's articles in the tag that matches it, where one does.

| label \ category | background | disruption | none | policy | total |
|---|---:|---:|---:|---:|---:|
| relevant/disruption | 99 (5) | 1,681 (85) | 22 (4) | 52 (3) | 1,855 (97) |
| relevant/policy | 88 (3) | 82 (2) | 11 (2) | 1,814 (64) | 1,995 (71) |
| borderline/fuel_price_no_event | 1,555 (43) | 41 (1) | 217 (7) | 82 (2) | 1,895 (53) |
| borderline/other | 633 (18) | 813 (44) | 1,601 (77) | 390 (19) | 3,438 (158) |
| borderline/summit_visit_investment_no_measure | 1,009 (28) | 0 (0) | 247 (6) | 123 (3) | 1,379 (37) |
| none | 4,471 (139) | 382 (24) | 39,288 (1048) | 683 (27) | 44,825 (1238) |
| total | 7,855 (236) | 3,000 (156) | 41,386 (1144) | 3,145 (118) | 55,386 (1654) |

## Cost and checks

- Tokens per article 4,327 (measured on 12,258 calls), $0.00015 per article; at layer 1's volume 20261005 $9.09 per week.
- End-to-end recall with everything kept 99.0% = layer-1 recall 99.0% (check).
- Scores missing or failed: 0 (never kept).
- The conservative lower bound sets every label stratum's dropped relevant articles to their 97.5% Clopper-Pearson upper limit at once; the label strata follow v2_scope's score bins, so for any set it says how much the low bins (0 relevant among their labels) could hide.

Full curve: `results/v4_nogate.w20261005_curve.csv`.

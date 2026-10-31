# v2_geo minus v2_mean

Weeks 20261005; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.750 / 0.740 | 7.6% / 7.6% | +0.0 pt [-0.2, +0.7] | 20261005 +22 | 68.4% / 26.9% / 4.7% | 67.8% / 27.5% / 4.7% |
| 0.95 | 0.705 / 0.689 | 8.9% / 9.0% | +0.1 pt [-0.9, +0.8] | 20261005 +66 | 62.5% / 31.7% / 5.9% | 62.5% / 31.6% / 6.0% |
| 0.98 | 0.595 / 0.555 | 12.8% / 13.3% | +0.5 pt [-2.0, +1.4] | 20261005 +295 | 46.9% / 35.2% / 17.9% | 45.3% / 35.2% / 19.4% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.550 / 0.516 | 15.0% / 15.0% | 98.5% / 98.5% | +0.0 pt [+0.0, +0.4] | +0.0 pt [+0.0, +0.8] | +0.0 pt [+0.0, +0.3] | 41.2% / 35.4% / 23.4% | 40.7% / 35.0% / 24.3% |
| 20.0% | 0.445 / 0.399 | 19.8% / 20.0% | 98.6% / 98.8% | +0.1 pt [+0.0, +0.5] | +0.0 pt [+0.0, +0.0] | +0.3 pt [+0.0, +0.9] | 32.2% / 35.6% / 32.3% | 30.9% / 34.7% / 34.3% |

## At fixed thresholds

| threshold | recall a / b | difference [95% CI] | policy | disruption | kept share difference [95% CI] | borderline share difference [95% CI] |
|---|---|---|---|---|---|---|
| 0.55 | 98.5% / 98.1% | -0.4 pt [-1.0, +0.0] | -0.3 pt [-1.0, +0.0] | -0.6 pt [-1.6, +0.0] | -1.5 pt [-1.7, -1.2] | +0.3 pt [-1.5, +2.0] |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.98 gained_in_b 1; recall>=0.98 lost_in_b 1; share<=0.2 gained_in_b 1; t=0.55 lost_in_b 3.

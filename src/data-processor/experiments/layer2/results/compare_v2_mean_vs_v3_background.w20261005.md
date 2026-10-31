# v3_background minus v2_mean

Weeks 20261005; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.750 / 0.555 | 7.6% / 7.7% | +0.1 pt [-2.0, +2.2] | 20261005 +47 | 68.4% / 26.9% / 4.7% | 72.4% / 17.0% / 10.7% |
| 0.95 | 0.705 / 0.480 | 8.9% / 9.5% | +0.6 pt [-2.5, +2.3] | 20261005 +372 | 62.5% / 31.7% / 5.9% | 59.9% / 26.2% / 13.9% |
| 0.98 | 0.595 / 0.410 | 12.8% / 12.8% | -0.0 pt [-7.1, +2.8] | 20261005 -11 | 46.9% / 35.2% / 17.9% | 45.9% / 31.4% / 22.7% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.550 / 0.385 | 15.0% / 15.0% | 98.5% / 98.2% | -0.3 pt [-0.8, +0.3] | +0.0 pt [+0.0, +0.9] | -0.6 pt [-1.9, +0.0] | 41.2% / 35.4% / 23.4% | 41.4% / 32.1% / 26.5% |
| 20.0% | 0.445 / 0.330 | 19.8% / 20.0% | 98.6% / 98.8% | +0.1 pt [+0.0, +0.5] | +0.0 pt [+0.0, +0.0] | +0.3 pt [+0.0, +0.9] | 32.2% / 35.6% / 32.3% | 31.9% / 29.6% / 38.5% |

## At fixed thresholds

| threshold | recall a / b | difference [95% CI] | policy | disruption | kept share difference [95% CI] | borderline share difference [95% CI] |
|---|---|---|---|---|---|---|
| 0.55 | 98.5% / 90.7% | -7.8 pt [-12.8, -3.3] | -3.2 pt [-8.1, -0.3] | -12.8 pt [-21.8, -4.9] | -7.2 pt [-7.7, -6.6] | -17.1 pt [-23.1, -11.7] |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 10; recall>=0.9 lost_in_b 8; recall>=0.95 gained_in_b 10; recall>=0.95 lost_in_b 4; recall>=0.98 gained_in_b 2; recall>=0.98 lost_in_b 2; share<=0.15 lost_in_b 2; share<=0.2 gained_in_b 1; t=0.55 lost_in_b 22.

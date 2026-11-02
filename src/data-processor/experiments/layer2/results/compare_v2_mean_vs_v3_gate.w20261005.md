# v3_gate minus v2_mean

Weeks 20261005; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.750 / 0.603 | 7.6% / 6.4% | -1.2 pt [-2.5, +0.4] | 20261005 -746 | 68.4% / 26.9% / 4.7% | 76.8% / 19.2% / 4.0% |
| 0.95 | 0.705 / 0.497 | 8.9% / 9.6% | +0.7 pt [-2.1, +0.8] | 20261005 +403 | 62.5% / 31.7% / 5.9% | 60.2% / 30.9% / 8.9% |
| 0.98 | 0.595 / 0.443 | 12.8% / 11.8% | -1.0 pt [-4.7, +0.6] | 20261005 -600 | 46.9% / 35.2% / 17.9% | 51.6% / 33.4% / 15.0% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.550 / 0.390 | 15.0% / 15.0% | 98.5% / 98.6% | +0.1 pt [-0.1, +0.7] | +0.3 pt [+0.0, +1.4] | +0.0 pt [-0.7, +0.0] | 41.2% / 35.4% / 23.4% | 42.2% / 35.2% / 22.6% |
| 20.0% | 0.445 / 0.317 | 19.8% / 20.0% | 98.6% / 98.8% | +0.1 pt [+0.0, +0.5] | +0.0 pt [+0.0, +0.0] | +0.3 pt [+0.0, +0.9] | 32.2% / 35.6% / 32.3% | 31.7% / 35.4% / 32.9% |

## At fixed thresholds

| threshold | recall a / b | difference [95% CI] | policy | disruption | kept share difference [95% CI] | borderline share difference [95% CI] |
|---|---|---|---|---|---|---|
| 0.55 | 98.5% / 93.8% | -4.7 pt [-8.4, -2.1] | -4.3 pt [-9.4, -1.3] | -5.2 pt [-10.6, -1.6] | -7.3 pt [-7.8, -6.8] | -10.3 pt [-16.0, -5.2] |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 7; recall>=0.9 lost_in_b 15; recall>=0.95 gained_in_b 7; recall>=0.95 lost_in_b 1; recall>=0.98 gained_in_b 2; recall>=0.98 lost_in_b 2; share<=0.15 gained_in_b 1; share<=0.2 gained_in_b 1; t=0.55 lost_in_b 20.

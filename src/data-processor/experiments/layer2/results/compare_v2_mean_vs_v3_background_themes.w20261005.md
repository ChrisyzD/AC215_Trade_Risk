# v3_background_themes minus v2_mean

Weeks 20261005; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.750 / 0.605 | 7.6% / 7.6% | +0.0 pt [-1.7, +2.0] | 20261005 +14 | 68.4% / 26.9% / 4.7% | 71.0% / 14.8% / 14.1% |
| 0.95 | 0.705 / 0.475 | 8.9% / 10.6% | +1.7 pt [-2.6, +2.6] | 20261005 +1,019 | 62.5% / 31.7% / 5.9% | 54.0% / 25.9% / 20.1% |
| 0.98 | 0.595 / 0.425 | 12.8% / 13.0% | +0.2 pt [-6.9, +3.7] | 20261005 +99 | 46.9% / 35.2% / 17.9% | 44.8% / 28.5% / 26.7% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.550 / 0.395 | 15.0% / 14.8% | 98.5% / 98.2% | -0.3 pt [-1.0, +0.6] | +0.3 pt [-0.6, +1.6] | -0.9 pt [-2.1, +0.0] | 41.2% / 35.4% / 23.4% | 38.7% / 29.4% / 31.9% |
| 20.0% | 0.445 / 0.340 | 19.8% / 19.7% | 98.6% / 98.9% | +0.3 pt [+0.0, +0.7] | +0.3 pt [+0.0, +0.9] | +0.3 pt [+0.0, +0.9] | 32.2% / 35.6% / 32.3% | 31.2% / 30.2% / 38.6% |

## At fixed thresholds

| threshold | recall a / b | difference [95% CI] | policy | disruption | kept share difference [95% CI] | borderline share difference [95% CI] |
|---|---|---|---|---|---|---|
| 0.55 | 98.5% / 93.3% | -5.2 pt [-9.2, -1.9] | -1.1 pt [-2.4, -0.2] | -9.6 pt [-17.8, -2.7] | -6.4 pt [-6.9, -5.9] | -13.5 pt [-18.8, -8.3] |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 11; recall>=0.9 lost_in_b 12; recall>=0.95 gained_in_b 9; recall>=0.95 lost_in_b 3; recall>=0.98 gained_in_b 5; recall>=0.98 lost_in_b 5; share<=0.15 gained_in_b 2; share<=0.15 lost_in_b 4; share<=0.2 gained_in_b 2; t=0.55 lost_in_b 17.

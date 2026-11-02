# v2_mean minus v2_scope

Weeks 20261005; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.860 / 0.750 | 8.5% / 7.6% | -0.9 pt [-2.8, +1.1] | 20261005 -531 | 66.1% / 25.7% / 8.2% | 68.4% / 26.9% / 4.7% |
| 0.95 | 0.800 / 0.705 | 11.2% / 8.9% | -2.3 pt [-7.6, -0.1] | 20261005 -1,404 | 52.8% / 33.5% / 13.7% | 62.5% / 31.7% / 5.9% |
| 0.98 | 0.650 / 0.595 | 19.4% / 12.8% | -6.5 pt [-10.6, +2.3] | 20261005 -3,927 | 34.9% / 34.9% / 30.3% | 46.9% / 35.2% / 17.9% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.730 / 0.550 | 14.9% / 15.0% | 96.3% / 98.5% | +2.2 pt [+0.5, +4.6] | +2.9 pt [+0.0, +7.4] | +1.5 pt [+0.3, +3.1] | 43.3% / 34.2% / 22.5% | 41.2% / 35.4% / 23.4% |
| 20.0% | 0.640 / 0.445 | 20.0% / 19.8% | 98.4% / 98.6% | +0.3 pt [+0.0, +1.2] | +0.6 pt [+0.0, +2.2] | +0.0 pt [+0.0, +1.2] | 33.3% / 34.3% / 32.4% | 32.2% / 35.6% / 32.3% |

## At fixed thresholds

| threshold | recall a / b | difference [95% CI] | policy | disruption | kept share difference [95% CI] | borderline share difference [95% CI] |
|---|---|---|---|---|---|---|
| 0.55 | 98.5% / 98.5% | +0.0 pt [+0.0, +0.0] | +0.0 pt [+0.0, +0.0] | +0.0 pt [+0.0, +0.0] | -10.9 pt [-11.4, -10.2] | +4.3 pt [+0.8, +7.7] |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 7; recall>=0.9 lost_in_b 7; recall>=0.95 lost_in_b 6; recall>=0.98 gained_in_b 1; recall>=0.98 lost_in_b 2; share<=0.15 gained_in_b 9; share<=0.2 gained_in_b 2.

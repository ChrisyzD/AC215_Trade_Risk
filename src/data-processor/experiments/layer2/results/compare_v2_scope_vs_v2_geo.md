# v2_geo minus v2_scope

Weeks 20260921, 20260928; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.830 / 0.736 | 9.4% / 8.4% | -0.9 pt [-1.8, +1.0] | 20260921 -366, 20260928 -706 | 59.8% / 30.7% / 9.5% | 64.1% / 28.4% / 7.5% |
| 0.95 | 0.780 / 0.604 | 11.8% / 12.0% | +0.3 pt [-3.2, +2.5] | 20260921 +513, 20260928 -202 | 51.4% / 32.8% / 15.8% | 48.1% / 35.1% / 16.8% |
| 0.98 | 0.630 / 0.490 | 20.1% / 15.6% | -4.5 pt [-8.0, +1.4] | 20260921 -2,466, 20260928 -2,692 | 31.4% / 33.3% / 35.3% | 39.1% / 35.4% / 25.5% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.720 / 0.507 | 15.0% / 15.0% | 96.7% / 97.7% | +1.0 pt [-0.8, +3.0] | +3.2 pt [+0.9, +6.0] | -2.2 pt [-5.2, +0.0] | 41.7% / 33.7% / 24.6% | 40.4% / 35.4% / 24.2% |
| 20.0% | 0.640 / 0.377 | 19.4% / 20.0% | 97.8% / 99.0% | +1.2 pt [+0.2, +2.5] | +1.8 pt [+0.2, +4.0] | +0.3 pt [+0.0, +0.9] | 32.3% / 33.6% / 34.1% | 31.7% / 34.3% / 34.0% |

## At fixed thresholds

| threshold | recall a / b | difference [95% CI] | policy | disruption | kept share difference [95% CI] | borderline share difference [95% CI] |
|---|---|---|---|---|---|---|
| 0.55 | 99.2% / 96.5% | -2.7 pt [-4.5, -1.1] | -0.8 pt [-2.2, +0.0] | -5.4 pt [-9.5, -1.8] | -11.8 pt [-11.8, -11.8] | +4.4 pt [+2.3, +6.8] |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 7; recall>=0.9 lost_in_b 9; recall>=0.95 gained_in_b 7; recall>=0.95 lost_in_b 7; recall>=0.98 gained_in_b 3; recall>=0.98 lost_in_b 3; share<=0.15 gained_in_b 7; share<=0.15 lost_in_b 3; share<=0.2 gained_in_b 5; t=0.55 lost_in_b 10.

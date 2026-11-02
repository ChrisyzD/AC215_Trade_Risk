# v2_geo minus v2_mean

Weeks 20260921, 20260928; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.745 / 0.736 | 8.4% / 8.4% | +0.0 pt [-0.2, +0.7] | 20260921 +10, 20260928 +2 | 64.4% / 28.3% / 7.3% | 64.1% / 28.4% / 7.5% |
| 0.95 | 0.605 / 0.604 | 12.5% / 12.0% | -0.5 pt [-0.5, +1.4] | 20260921 -278, 20260928 -281 | 46.3% / 35.0% / 18.7% | 48.1% / 35.1% / 16.8% |
| 0.98 | 0.550 / 0.490 | 14.5% / 15.6% | +1.1 pt [-1.7, +1.7] | 20260921 +735, 20260928 +566 | 41.9% / 35.3% / 22.9% | 39.1% / 35.4% / 25.5% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.535 / 0.507 | 14.9% / 15.0% | 98.3% / 97.7% | -0.7 pt [-2.0, +0.2] | +0.2 pt [+0.0, +0.7] | -1.9 pt [-5.0, +0.0] | 40.8% / 35.3% / 23.9% | 40.4% / 35.4% / 24.2% |
| 20.0% | 0.430 / 0.377 | 20.0% / 20.0% | 99.0% / 99.0% | +0.0 pt [+0.0, +0.0] | +0.0 pt [+0.0, +0.0] | +0.0 pt [+0.0, +0.0] | 32.2% / 35.0% / 32.7% | 31.7% / 34.3% / 34.0% |

## At fixed thresholds

| threshold | recall a / b | difference [95% CI] | policy | disruption | kept share difference [95% CI] | borderline share difference [95% CI] |
|---|---|---|---|---|---|---|
| 0.55 | 98.2% / 96.5% | -1.6 pt [-3.3, -0.4] | +0.0 pt [+0.0, +0.0] | -4.0 pt [-7.9, -0.9] | -0.9 pt [-0.9, -0.9] | -0.2 pt [-1.1, +0.6] |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 lost_in_b 1; recall>=0.95 lost_in_b 4; recall>=0.98 gained_in_b 2; recall>=0.98 lost_in_b 1; share<=0.15 gained_in_b 1; share<=0.15 lost_in_b 2; t=0.55 lost_in_b 5.

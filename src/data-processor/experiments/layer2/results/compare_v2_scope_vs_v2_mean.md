# v2_mean minus v2_scope

Weeks 20260921, 20260928; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.830 / 0.745 | 9.4% / 8.4% | -0.9 pt [-1.8, +0.6] | 20260921 -376, 20260928 -708 | 59.8% / 30.7% / 9.5% | 64.4% / 28.3% / 7.3% |
| 0.95 | 0.780 / 0.605 | 11.8% / 12.5% | +0.8 pt [-3.0, +1.8] | 20260921 +791, 20260928 +79 | 51.4% / 32.8% / 15.8% | 46.3% / 35.0% / 18.7% |
| 0.98 | 0.630 / 0.550 | 20.1% / 14.5% | -5.6 pt [-8.2, +1.4] | 20260921 -3,201, 20260928 -3,258 | 31.4% / 33.3% / 35.3% | 41.9% / 35.3% / 22.9% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.720 / 0.535 | 15.0% / 14.9% | 96.7% / 98.3% | +1.6 pt [+0.3, +3.4] | +3.0 pt [+0.8, +6.0] | -0.3 pt [-0.9, +0.0] | 41.7% / 33.7% / 24.6% | 40.8% / 35.3% / 23.9% |
| 20.0% | 0.640 / 0.430 | 19.4% / 20.0% | 97.8% / 99.0% | +1.2 pt [+0.2, +2.5] | +1.8 pt [+0.2, +4.0] | +0.3 pt [+0.0, +0.9] | 32.3% / 33.6% / 34.1% | 32.2% / 35.0% / 32.7% |

## At fixed thresholds

| threshold | recall a / b | difference [95% CI] | policy | disruption | kept share difference [95% CI] | borderline share difference [95% CI] |
|---|---|---|---|---|---|---|
| 0.55 | 99.2% / 98.2% | -1.0 pt [-2.2, -0.1] | -0.8 pt [-2.2, +0.0] | -1.4 pt [-3.5, +0.0] | -10.9 pt [-10.9, -10.9] | +4.6 pt [+2.6, +6.8] |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 7; recall>=0.9 lost_in_b 8; recall>=0.95 gained_in_b 9; recall>=0.95 lost_in_b 5; recall>=0.98 gained_in_b 2; recall>=0.98 lost_in_b 3; share<=0.15 gained_in_b 6; share<=0.15 lost_in_b 1; share<=0.2 gained_in_b 5; t=0.55 lost_in_b 5.

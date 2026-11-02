# v4_nogate minus v2_mean

Weeks 20260921, 20260928; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.745 / 0.620 | 8.4% / 8.1% | -0.4 pt [-2.0, +0.8] | 20260921 -280, 20260928 -143 | 64.4% / 28.3% / 7.3% | 69.9% / 19.9% / 10.2% |
| 0.95 | 0.605 / 0.510 | 12.5% / 9.9% | -2.6 pt [-3.6, +0.4] | 20260921 -1,723, 20260928 -1,259 | 46.3% / 35.0% / 18.7% | 58.9% / 25.7% / 15.4% |
| 0.98 | 0.550 / 0.395 | 14.3% / 12.2% | -2.1 pt [-10.4, -0.4] | 20260921 -1,505, 20260928 -916 | 41.9% / 35.3% / 22.9% | 47.7% / 29.9% / 22.4% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.535 / 0.300 | 14.9% / 15.0% | 98.3% / 99.1% | +0.8 pt [-0.5, +2.0] | -0.2 pt [-1.9, +1.2] | +2.1 pt [+0.4, +4.5] | 40.6% / 35.6% / 23.9% | 39.5% / 31.1% / 29.4% |
| 20.0% | 0.425 / 0.195 | 19.9% / 19.7% | 99.0% / 99.4% | +0.4 pt [-0.7, +1.5] | -0.4 pt [-2.0, +0.8] | +1.6 pt [+0.0, +3.8] | 32.0% / 34.9% / 33.1% | 30.9% / 30.4% / 38.7% |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 15; recall>=0.9 lost_in_b 15; recall>=0.95 gained_in_b 7; recall>=0.95 lost_in_b 10; recall>=0.98 gained_in_b 6; recall>=0.98 lost_in_b 2; share<=0.15 gained_in_b 7; share<=0.15 lost_in_b 1; share<=0.2 gained_in_b 4; share<=0.2 lost_in_b 1.

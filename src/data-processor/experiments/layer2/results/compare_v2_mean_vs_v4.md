# v4 minus v2_mean

Weeks 20260921, 20260928; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.745 / 0.387 | 8.4% / 8.5% | +0.0 pt [-1.9, +1.3] | 20260921 -44, 20260928 +83 | 64.4% / 28.3% / 7.3% | 65.0% / 21.5% / 13.5% |
| 0.95 | 0.605 / 0.305 | 12.5% / 10.6% | -1.9 pt [-3.1, +0.9] | 20260921 -1,279, 20260928 -885 | 46.3% / 35.0% / 18.7% | 55.1% / 26.4% / 18.4% |
| 0.98 | 0.550 / 0.237 | 14.3% / 12.9% | -1.4 pt [-9.3, +0.8] | 20260921 -1,089, 20260928 -526 | 41.9% / 35.3% / 22.9% | 45.2% / 29.5% / 25.3% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.535 / 0.192 | 14.9% / 15.0% | 98.3% / 98.9% | +0.6 pt [-0.6, +1.8] | -0.2 pt [-1.9, +1.2] | +1.8 pt [+0.3, +4.0] | 40.6% / 35.6% / 23.9% | 40.4% / 30.7% / 28.9% |
| 20.0% | 0.425 / 0.125 | 19.9% / 20.0% | 99.0% / 99.4% | +0.4 pt [-0.7, +1.5] | -0.4 pt [-2.0, +0.8] | +1.6 pt [+0.0, +3.8] | 32.0% / 34.9% / 33.1% | 30.6% / 30.1% / 39.3% |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 17; recall>=0.9 lost_in_b 16; recall>=0.95 gained_in_b 8; recall>=0.95 lost_in_b 9; recall>=0.98 gained_in_b 6; recall>=0.98 lost_in_b 3; share<=0.15 gained_in_b 6; share<=0.15 lost_in_b 1; share<=0.2 gained_in_b 4; share<=0.2 lost_in_b 1.

# v4 minus v2_mean

Weeks 20261005; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.750 / 0.423 | 7.6% / 7.3% | -0.3 pt [-2.0, +1.4] | 20261005 -206 | 68.4% / 26.9% / 4.7% | 73.0% / 18.3% / 8.7% |
| 0.95 | 0.705 / 0.385 | 8.9% / 8.0% | -0.9 pt [-4.2, +0.8] | 20261005 -522 | 62.5% / 31.7% / 5.9% | 69.7% / 20.7% / 9.6% |
| 0.98 | 0.595 / 0.292 | 12.8% / 10.1% | -2.8 pt [-14.1, +0.5] | 20261005 -1,673 | 46.9% / 35.2% / 17.9% | 58.4% / 28.2% / 13.3% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.550 / 0.185 | 15.0% / 15.0% | 98.5% / 98.8% | +0.3 pt [-0.4, +0.9] | +0.6 pt [-0.6, +1.4] | +0.0 pt [-0.8, +0.9] | 41.2% / 35.4% / 23.4% | 42.3% / 30.3% / 27.5% |
| 20.0% | 0.445 / 0.128 | 19.8% / 20.0% | 98.6% / 100.0% | +1.4 pt [+0.0, +3.8] | +2.3 pt [+0.0, +7.2] | +0.3 pt [+0.0, +0.9] | 32.2% / 35.6% / 32.3% | 32.0% / 30.0% / 38.0% |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 15; recall>=0.9 lost_in_b 16; recall>=0.95 gained_in_b 12; recall>=0.95 lost_in_b 8; recall>=0.98 gained_in_b 5; recall>=0.98 lost_in_b 4; share<=0.15 gained_in_b 3; share<=0.15 lost_in_b 1; share<=0.2 gained_in_b 3.

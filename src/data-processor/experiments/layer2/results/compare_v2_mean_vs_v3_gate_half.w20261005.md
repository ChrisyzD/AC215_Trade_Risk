# v3_gate_half minus v2_mean

Weeks 20261005; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.750 / 0.493 | 7.6% / 6.6% | -1.0 pt [-1.9, +0.7] | 20261005 -630 | 68.4% / 26.9% / 4.7% | 77.2% / 16.6% / 6.2% |
| 0.95 | 0.705 / 0.440 | 8.9% / 8.2% | -0.7 pt [-3.8, +1.2] | 20261005 -440 | 62.5% / 31.7% / 5.9% | 67.5% / 26.1% / 6.4% |
| 0.98 | 0.595 / 0.367 | 12.8% / 11.0% | -1.9 pt [-6.8, +0.9] | 20261005 -1,118 | 46.9% / 35.2% / 17.9% | 55.0% / 31.9% / 13.2% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.550 / 0.310 | 15.0% / 14.9% | 98.5% / 98.8% | +0.3 pt [+0.0, +0.9] | +0.3 pt [+0.0, +1.4] | +0.3 pt [+0.0, +1.0] | 41.2% / 35.4% / 23.4% | 42.6% / 34.5% / 22.9% |
| 20.0% | 0.445 / 0.253 | 19.8% / 19.8% | 98.6% / 98.9% | +0.3 pt [+0.0, +0.6] | +0.3 pt [+0.0, +0.9] | +0.3 pt [+0.0, +0.9] | 32.2% / 35.6% / 32.3% | 32.1% / 35.4% / 32.5% |

## At fixed thresholds

| threshold | recall a / b | difference [95% CI] | policy | disruption | kept share difference [95% CI] | borderline share difference [95% CI] |
|---|---|---|---|---|---|---|
| 0.55 | 98.5% / 79.1% | -19.4 pt [-27.0, -12.7] | -13.9 pt [-24.3, -5.9] | -25.2 pt [-37.5, -14.7] | -9.8 pt [-10.4, -9.2] | -23.4 pt [-29.6, -16.5] |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 10; recall>=0.9 lost_in_b 18; recall>=0.95 gained_in_b 6; recall>=0.95 lost_in_b 6; recall>=0.98 gained_in_b 3; recall>=0.98 lost_in_b 3; share<=0.15 gained_in_b 2; share<=0.2 gained_in_b 2; t=0.55 lost_in_b 51.

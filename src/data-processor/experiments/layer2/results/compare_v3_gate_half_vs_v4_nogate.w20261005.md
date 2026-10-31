# v4_nogate minus v3_gate_half

Weeks 20261005; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.493 / 0.675 | 6.6% / 7.0% | +0.5 pt [-1.0, +1.3] | 20261005 +290 | 77.2% / 16.6% / 6.2% | 80.0% / 16.6% / 3.4% |
| 0.95 | 0.440 / 0.610 | 8.2% / 7.9% | -0.3 pt [-2.7, +1.4] | 20261005 -170 | 67.5% / 26.1% / 6.4% | 74.2% / 19.9% / 5.9% |
| 0.98 | 0.367 / 0.525 | 11.0% / 9.1% | -1.8 pt [-6.2, +2.7] | 20261005 -1,106 | 55.0% / 31.9% / 13.2% | 64.0% / 26.6% / 9.4% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.310 / 0.295 | 14.9% / 15.0% | 98.8% / 98.6% | -0.1 pt [-0.4, +0.3] | +0.0 pt [-0.4, +0.0] | -0.3 pt [-0.9, +0.7] | 42.6% / 34.5% / 22.9% | 41.5% / 31.7% / 26.7% |
| 20.0% | 0.253 / 0.200 | 19.8% / 19.9% | 98.9% / 100.0% | +1.1 pt [+0.0, +3.6] | +2.1 pt [+0.0, +7.1] | +0.0 pt [+0.0, +0.0] | 32.1% / 35.4% / 32.5% | 31.8% / 29.9% / 38.4% |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 21; recall>=0.9 lost_in_b 8; recall>=0.95 gained_in_b 11; recall>=0.95 lost_in_b 5; recall>=0.98 gained_in_b 3; recall>=0.98 lost_in_b 3; share<=0.15 lost_in_b 1; share<=0.2 gained_in_b 1.

# v4 minus v3_gate_half

Weeks 20260921, 20260928; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.460 / 0.387 | 8.1% / 8.5% | +0.3 pt [-0.7, +1.4] | 20260921 +190, 20260928 +188 | 63.9% / 26.3% / 9.8% | 65.0% / 21.5% / 13.5% |
| 0.95 | 0.393 / 0.305 | 10.7% / 10.6% | -0.1 pt [-2.1, +1.8] | 20260921 -136, 20260928 +71 | 54.3% / 31.2% / 14.5% | 55.1% / 26.4% / 18.4% |
| 0.98 | 0.318 / 0.237 | 14.5% / 12.9% | -1.6 pt [-8.8, +1.4] | 20260921 -1,138, 20260928 -743 | 41.0% / 33.6% / 25.4% | 45.2% / 29.5% / 25.3% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.310 / 0.192 | 14.9% / 15.0% | 98.4% / 98.9% | +0.5 pt [-0.6, +1.6] | -0.2 pt [-1.8, +1.1] | +1.5 pt [+0.0, +3.7] | 39.9% / 33.9% / 26.2% | 40.4% / 30.7% / 28.9% |
| 20.0% | 0.243 / 0.125 | 19.9% / 20.0% | 99.0% / 99.4% | +0.4 pt [-0.7, +1.5] | -0.4 pt [-2.0, +0.8] | +1.6 pt [+0.0, +3.8] | 31.9% / 34.7% / 33.4% | 30.6% / 30.1% / 39.3% |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 10; recall>=0.9 lost_in_b 10; recall>=0.95 gained_in_b 8; recall>=0.95 lost_in_b 6; recall>=0.98 gained_in_b 5; recall>=0.98 lost_in_b 3; share<=0.15 gained_in_b 5; share<=0.15 lost_in_b 1; share<=0.2 gained_in_b 4; share<=0.2 lost_in_b 1.

# v4 minus v3_gate_half

Weeks 20261005; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.493 / 0.423 | 6.6% / 7.3% | +0.7 pt [-0.7, +1.4] | 20261005 +424 | 77.2% / 16.6% / 6.2% | 73.0% / 18.3% / 8.7% |
| 0.95 | 0.440 / 0.385 | 8.2% / 8.0% | -0.1 pt [-2.3, +1.6] | 20261005 -82 | 67.5% / 26.1% / 6.4% | 69.7% / 20.7% / 9.6% |
| 0.98 | 0.367 / 0.292 | 11.0% / 10.1% | -0.9 pt [-7.4, +2.1] | 20261005 -555 | 55.0% / 31.9% / 13.2% | 58.4% / 28.2% / 13.3% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.310 / 0.185 | 14.9% / 15.0% | 98.8% / 98.8% | -0.0 pt [-0.6, +0.4] | +0.3 pt [-0.8, +0.8] | -0.3 pt [-0.9, +0.7] | 42.6% / 34.5% / 22.9% | 42.3% / 30.3% / 27.5% |
| 20.0% | 0.253 / 0.128 | 19.8% / 20.0% | 98.9% / 100.0% | +1.1 pt [+0.0, +3.6] | +2.1 pt [+0.0, +7.1] | +0.0 pt [+0.0, +0.0] | 32.1% / 35.4% / 32.5% | 32.0% / 30.0% / 38.0% |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 12; recall>=0.9 lost_in_b 5; recall>=0.95 gained_in_b 11; recall>=0.95 lost_in_b 7; recall>=0.98 gained_in_b 3; recall>=0.98 lost_in_b 2; share<=0.15 gained_in_b 1; share<=0.15 lost_in_b 1; share<=0.2 gained_in_b 1.

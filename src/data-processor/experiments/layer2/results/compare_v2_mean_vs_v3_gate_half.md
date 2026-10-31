# v3_gate_half minus v2_mean

Weeks 20260921, 20260928; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.745 / 0.460 | 8.4% / 8.1% | -0.3 pt [-1.8, +0.5] | 20260921 -234, 20260928 -105 | 64.4% / 28.3% / 7.3% | 63.9% / 26.3% / 9.8% |
| 0.95 | 0.605 / 0.393 | 12.5% / 10.7% | -1.8 pt [-3.0, +0.7] | 20260921 -1,143, 20260928 -956 | 46.3% / 35.0% / 18.7% | 54.3% / 31.2% / 14.5% |
| 0.98 | 0.550 / 0.318 | 14.3% / 14.5% | +0.2 pt [-2.3, +1.6] | 20260921 +49, 20260928 +216 | 41.9% / 35.3% / 22.9% | 41.0% / 33.6% / 25.4% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.535 / 0.310 | 14.9% / 14.9% | 98.3% / 98.4% | +0.1 pt [-0.3, +0.5] | +0.0 pt [-0.6, +0.6] | +0.3 pt [-0.5, +1.2] | 40.6% / 35.6% / 23.9% | 39.9% / 33.9% / 26.2% |
| 20.0% | 0.425 / 0.243 | 19.9% / 19.9% | 99.0% / 99.0% | +0.0 pt [+0.0, +0.0] | +0.0 pt [+0.0, +0.0] | +0.0 pt [+0.0, +0.0] | 32.0% / 34.9% / 33.1% | 31.9% / 34.7% / 33.4% |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 10; recall>=0.9 lost_in_b 9; recall>=0.95 gained_in_b 1; recall>=0.95 lost_in_b 4; recall>=0.98 gained_in_b 2; recall>=0.98 lost_in_b 1; share<=0.15 gained_in_b 1.

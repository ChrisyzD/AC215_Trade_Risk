# v3_background_themes minus v3_background

Weeks 20261005; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.555 / 0.605 | 7.7% / 7.6% | -0.1 pt [-0.9, +0.9] | 20261005 -34 | 72.4% / 17.0% / 10.7% | 71.0% / 14.8% / 14.1% |
| 0.95 | 0.480 / 0.475 | 9.5% / 10.6% | +1.1 pt [-1.8, +1.5] | 20261005 +646 | 59.9% / 26.2% / 13.9% | 54.0% / 25.9% / 20.1% |
| 0.98 | 0.410 / 0.425 | 12.8% / 13.0% | +0.2 pt [-3.2, +2.7] | 20261005 +109 | 45.9% / 31.4% / 22.7% | 44.8% / 28.5% / 26.7% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.385 / 0.395 | 15.0% / 14.8% | 98.2% / 98.2% | -0.0 pt [-0.5, +0.7] | +0.3 pt [-0.6, +1.3] | -0.3 pt [-1.1, +0.7] | 41.4% / 32.1% / 26.5% | 38.7% / 29.4% / 31.9% |
| 20.0% | 0.330 / 0.340 | 20.0% / 19.7% | 98.8% / 98.9% | +0.1 pt [+0.0, +0.4] | +0.3 pt [+0.0, +0.9] | +0.0 pt [+0.0, +0.0] | 31.9% / 29.6% / 38.5% | 31.2% / 30.2% / 38.6% |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 2; recall>=0.9 lost_in_b 5; recall>=0.95 gained_in_b 2; recall>=0.95 lost_in_b 2; recall>=0.98 gained_in_b 3; recall>=0.98 lost_in_b 3; share<=0.15 gained_in_b 2; share<=0.15 lost_in_b 2; share<=0.2 gained_in_b 1.

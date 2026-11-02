# v2_geo minus v2_scope

Weeks 20261005; same bootstrap draws for both sets.

## At matched recall

| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|
| 0.9 | 0.860 / 0.740 | 8.5% / 7.6% | -0.8 pt [-2.7, +1.4] | 20261005 -509 | 66.1% / 25.7% / 8.2% | 67.8% / 27.5% / 4.7% |
| 0.95 | 0.800 / 0.689 | 11.2% / 9.0% | -2.2 pt [-8.4, +0.4] | 20261005 -1,338 | 52.8% / 33.5% / 13.7% | 62.5% / 31.6% / 6.0% |
| 0.98 | 0.650 / 0.555 | 19.4% / 13.3% | -6.0 pt [-11.6, +3.0] | 20261005 -3,632 | 34.9% / 34.9% / 30.3% | 45.3% / 35.2% / 19.4% |

## At matched retention

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |
|---|---|---|---|---|---|---|---|---|
| 15.0% | 0.730 / 0.516 | 14.9% / 15.0% | 96.3% / 98.5% | +2.2 pt [+0.5, +4.6] | +2.9 pt [+0.2, +7.6] | +1.5 pt [+0.3, +3.2] | 43.3% / 34.2% / 22.5% | 40.7% / 35.0% / 24.3% |
| 20.0% | 0.640 / 0.399 | 20.0% / 20.0% | 98.4% / 98.8% | +0.4 pt [+0.0, +1.5] | +0.6 pt [+0.0, +2.2] | +0.3 pt [+0.0, +1.4] | 33.3% / 34.3% / 32.4% | 30.9% / 34.7% / 34.3% |

## At fixed thresholds

| threshold | recall a / b | difference [95% CI] | policy | disruption | kept share difference [95% CI] | borderline share difference [95% CI] |
|---|---|---|---|---|---|---|
| 0.55 | 98.5% / 98.1% | -0.4 pt [-1.0, +0.0] | -0.3 pt [-1.0, +0.0] | -0.6 pt [-1.6, +0.0] | -12.3 pt [-13.0, -11.7] | +4.7 pt [+0.6, +8.7] |

Relevant rows kept by one set only (`_rows.csv`): recall>=0.9 gained_in_b 7; recall>=0.9 lost_in_b 7; recall>=0.95 lost_in_b 6; recall>=0.98 gained_in_b 2; recall>=0.98 lost_in_b 3; share<=0.15 gained_in_b 9; share<=0.2 gained_in_b 3; t=0.55 lost_in_b 3.

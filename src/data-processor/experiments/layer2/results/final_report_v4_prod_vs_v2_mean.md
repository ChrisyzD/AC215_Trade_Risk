# Test week 20261019: v4_prod against v2_mean

Budget 12.0% of layer 1's pass set (experiments/layer2/QUESTION_SETS.md, step 4). Retention from the test week's retention sample; recall against the relevant English articles layer 1 passes; intervals from the paired bootstrap (seed 215). What is kept is split by label over the labelled English pass rows.

## 1. Fixed threshold: each set's tune-week threshold for the budget

The threshold that kept the budget on the tune weeks, applied to the test week as production would: what it keeps there and the recall. The kept-share interval is the retention sampling only. v4_prod's threshold is v4_nogate's on the tune weeks (it entered the test week through a subset check against v4_nogate's answers).

| set | threshold | kept share [95% CI] | articles | recall [95% CI] | policy [95% CI] | disruption [95% CI] | kept: relevant / borderline / none |
|---|---|---|---:|---|---|---|---|
| v2_mean | 0.620 | 10.4% [9.8, 11.0] | 6,118 | 94.7% [90.9, 98.1] | 97.9% [94.5, 100.0] | 89.4% [81.4, 96.6] | 52.0% / 30.8% / 17.2% |
| v4_prod | 0.405 | 10.8% [10.2, 11.5] | 6,388 | 93.7% [90.0, 97.0] | 98.9% [96.2, 100.0] | 85.0% [75.4, 93.2] | 49.1% / 28.9% / 22.0% |
| v4_prod − v2_mean | | +0.5 pt [+0.0, +0.9] | | -1.0 pt [-4.9, +3.0] | +1.1 pt [-2.3, +5.0] | -4.4 pt [-13.0, +3.9] | |

## 2. Fixed budget: each set's threshold that keeps the budget on the test week (the acceptance test)

Each set's smallest threshold that keeps at most the budget share of the test week's pass set. The recall intervals take the retention and the label sampling into account. Acceptance: the paired 95% interval of recall(v4_prod) − recall(v2_mean) has an upper bound ≥ 0.

| set | threshold | kept share [95% CI] | articles | recall [95% CI] | policy [95% CI] | disruption [95% CI] | kept: relevant / borderline / none |
|---|---|---|---:|---|---|---|---|
| v2_mean | 0.565 [0.555, 0.590] | 12.0% | 7,075 | 96.7% [93.7, 99.3] | 97.9% [94.5, 100.0] | 94.7% [88.7, 99.2] | 45.2% / 31.5% / 23.3% |
| v4_prod | 0.360 [0.330, 0.380] | 11.8% | 6,982 | 94.3% [90.7, 97.7] | 98.9% [96.2, 100.0] | 86.8% [78.3, 94.9] | 43.9% / 29.9% / 26.2% |

**Acceptance: recall v4_prod − v2_mean = -2.3 pt [-6.1, +1.6]; the upper bound is ≥ 0: passed.**

The other budgets of the working-point table, reported, not part of the test:

| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption |
|---|---|---|---|---|---|---|
| 8.0% | 0.705 / 0.555 | 8.0% / 8.0% | 89.7% / 88.4% | -1.3 pt [-6.0, +2.8] | -1.1 pt [-6.8, +4.6] | -1.7 pt [-9.8, +5.3] |
| 10.0% | 0.640 / 0.445 | 9.9% / 10.0% | 94.7% / 93.0% | -1.7 pt [-5.3, +2.9] | +0.0 pt [-3.4, +4.7] | -4.4 pt [-12.8, +4.5] |
| 12.0% | 0.565 / 0.360 | 12.0% / 11.8% | 96.7% / 94.3% | -2.3 pt [-6.1, +1.6] | +1.1 pt [-2.3, +5.0] | -7.9 pt [-15.9, +0.0] |
| 15.0% | 0.485 / 0.270 | 14.9% / 14.9% | 97.7% / 97.4% | -0.3 pt [-3.3, +2.6] | +0.0 pt [-3.2, +2.9] | -0.8 pt [-7.1, +5.2] |
| 20.0% | 0.405 / 0.170 | 19.8% / 19.9% | 100.0% / 98.0% | -2.0 pt [-4.3, +0.0] | -1.1 pt [-3.8, +0.0] | -3.5 pt [-9.1, +0.0] |

# Working points: v4_nogate

Weeks 20260921, 20260928 pooled; fingerprint bb099da511b2, score() d7eeb391531b; retention scope 20260921 sample, 20260928 sample; layer 1 passes 20260921 58,783, 20260928 56,881 articles.

At each budget: the smallest threshold that keeps at most that share of layer 1's pass set, and what it keeps. Recall is against the relevant English articles layer 1 passes; its interval takes the retention and the label sampling into account. What is kept is split by label over the labelled English pass rows (shares of the kept articles). Articles per week are the mean of the weeks. The last column is recall minus v2_mean's at the same budget, paired, both sets read on the same retention rows.

| budget | threshold [95% CI] | kept share | articles / week | recall [95% CI] | policy [95% CI] | disruption [95% CI] | kept: relevant / borderline / none | Jev $ / week | recall − v2_mean [95% CI] |
|---|---|---|---:|---|---|---|---|---:|---|
| 8.0% | 0.620 [0.605, 0.650] | 8.0% | 4,616 | 89.8% [85.8, 93.2] | 94.5% [90.0, 97.3] | 83.0% [76.2, 90.6] | 70.2% / 19.8% / 9.9% | 8.76 | +0.9 pt [-2.9, +5.2] |
| 10.0% | 0.505 [0.480, 0.530] | 10.0% | 5,764 | 95.2% [92.2, 97.6] | 95.3% [91.9, 98.3] | 95.0% [89.4, 98.6] | 58.4% / 26.1% / 15.4% | 8.76 | +2.4 pt [-1.1, +5.6] |
| 12.0% | 0.405 [0.390, 0.425] | 12.0% | 6,927 | 97.9% [96.0, 99.5] | 97.9% [95.1, 99.7] | 98.0% [95.6, 100.0] | 48.0% / 29.7% / 22.3% | 8.76 | +3.4 pt [+0.8, +6.0] |
| 15.0% | 0.300 [0.290, 0.315] | 15.0% | 8,646 | 99.1% [97.9, 100.0] | 98.7% [96.8, 100.0] | 99.6% [98.6, 100.0] | 39.5% / 31.1% / 29.4% | 8.76 | +0.8 pt [-0.5, +2.0] |
| 20.0% | 0.195 [0.180, 0.200] | 19.7% | 11,392 | 99.4% [98.5, 100.0] | 99.3% [97.9, 100.0] | 99.6% [98.6, 100.0] | 30.9% / 30.4% / 38.7% | 8.76 | +0.4 pt [-0.7, +1.5] |

Jev's cost is the same at every budget: it answers every article layer 1 passes before the threshold is applied. 4,326 tokens per article (measured on 27,690 calls), 20260921 $8.90, 20260928 $8.61 per week.

| budget | kept per week | recall 20260921 | recall 20260928 | kept relevant / borderline / none (weighted, both weeks) |
|---|---|---|---|---|
| 8.0% | 20260921 4,693, 20260928 4,538 | 89.1% | 90.5% | 6,659 / 1,882 / 940 |
| 10.0% | 20260921 5,827, 20260928 5,700 | 94.3% | 96.2% | 7,058 / 3,159 / 1,866 |
| 12.0% | 20260921 7,027, 20260928 6,828 | 97.9% | 97.9% | 7,263 / 4,487 / 3,375 |
| 15.0% | 20260921 8,768, 20260928 8,525 | 99.0% | 99.3% | 7,349 / 5,781 / 5,474 |
| 20.0% | 20260921 11,483, 20260928 11,300 | 99.0% | 100.0% | 7,375 / 7,264 / 9,242 |

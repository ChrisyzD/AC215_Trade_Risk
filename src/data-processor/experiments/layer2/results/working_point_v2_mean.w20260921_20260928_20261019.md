# Working points: v2_mean

Weeks 20260921, 20260928, 20261019 pooled; fingerprint 5dcdcfe96ff5, score() 9dc0a629cbcc; retention scope 20260921 full, 20260928 full, 20261019 sample; layer 1 passes 20260921 58,783, 20260928 56,881, 20261019 58,955 articles.

At each budget: the smallest threshold that keeps at most that share of layer 1's pass set, and what it keeps. Recall is against the relevant English articles layer 1 passes; its interval takes the retention and the label sampling into account. What is kept is split by label over the labelled English pass rows (shares of the kept articles). Articles per week are the mean of the weeks.

| budget | threshold [95% CI] | kept share | articles / week | recall [95% CI] | policy [95% CI] | disruption [95% CI] | kept: relevant / borderline / none | Jev $ / week |
|---|---|---|---:|---|---|---|---|---:|
| 8.0% | 0.745 [0.735, 0.745] | 7.9% | 4,618 | 89.5% [86.0, 92.0] | 92.8% [89.5, 95.7] | 84.5% [78.2, 89.1] | 64.6% / 26.8% / 8.6% | 5.34 |
| 10.0% | 0.670 [0.670, 0.680] | 10.0% | 5,807 | 92.9% [90.3, 95.1] | 95.3% [92.2, 97.5] | 89.3% [84.8, 93.4] | 55.7% / 32.0% / 12.3% | 5.34 |
| 12.0% | 0.605 [0.600, 0.610] | 12.0% | 6,982 | 96.2% [93.2, 97.6] | 98.0% [94.6, 99.2] | 93.5% [89.0, 96.2] | 47.1% / 33.5% / 19.5% | 5.34 |
| 15.0% | 0.520 [0.515, 0.525] | 14.9% | 8,693 | 98.2% [97.0, 99.2] | 99.1% [97.7, 100.0] | 96.9% [94.7, 98.9] | 40.0% / 34.2% / 25.8% | 5.34 |
| 20.0% | 0.420 [0.415, 0.425] | 20.0% | 11,634 | 99.1% [98.3, 99.8] | 99.8% [99.4, 100.0] | 98.1% [96.1, 99.7] | 30.8% / 34.5% / 34.8% | 5.34 |

Jev's cost is the same at every budget: it answers every article layer 1 passes before the threshold is applied. 2,622 tokens per article (measured on 135,629 calls), 20260921 $5.39, 20260928 $5.22, 20261019 $5.41 per week.

| budget | kept per week | recall 20260921 | recall 20260928 | recall 20261019 | kept relevant / borderline / none (weighted, all weeks) |
|---|---|---|---|---|---|
| 8.0% | 20260921 5,113 (8.7%), 20260928 4,641 (8.2%), 20261019 4,101 (7.0%) | 90.6% | 89.8% | 87.7% | 9,499 / 3,941 / 1,262 |
| 10.0% | 20260921 6,435 (10.9%), 20260928 5,712 (10.0%), 20261019 5,274 (8.9%) | 92.3% | 94.7% | 91.7% | 9,862 / 5,667 / 2,168 |
| 12.0% | 20260921 7,751 (13.2%), 20260928 6,741 (11.9%), 20261019 6,453 (10.9%) | 96.1% | 97.0% | 95.3% | 10,209 / 7,256 / 4,226 |
| 15.0% | 20260921 9,638 (16.4%), 20260928 8,392 (14.8%), 20261019 8,048 (13.7%) | 98.9% | 97.9% | 97.7% | 10,426 / 8,917 / 6,712 |
| 20.0% | 20260921 12,713 (21.6%), 20260928 11,148 (19.6%), 20261019 11,042 (18.7%) | 99.1% | 98.9% | 99.3% | 10,521 / 11,771 / 11,873 |

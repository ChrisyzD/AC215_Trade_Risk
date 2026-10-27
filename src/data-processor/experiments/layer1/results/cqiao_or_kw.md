# cqiao_or_kw

cqiao OR disruption_kw.

Weeks 20260921, 20260928; DERIVED_FROM ['20260921']; fingerprint 8e0befbb617f.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 16.2 s | 16.8 s | yes |
| 1. main recall >= 0.97 (point) | 83.3% (in-sample) | 85.6% (out-of-sample) | **no** |
| 1. holds on an out-of-sample week |  |  | **no** |
| 2. recall minus coarse, 95% lower bound >= 0 | -4.3 pt [-6.6, -2.1] (weeks pooled) | | **no** |
| **eligible** | | | **no** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (in-sample) | 83.3% [78.2, 87.9] | 68.5% | 182 | 4,225 | 708 |
| 20260928 (out-of-sample) | 85.6% [81.0, 89.5] | 67.7% | 178 | 3,651 | 526 |
| weeks pooled | 84.3% [81.0, 87.6] | 68.2% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 97 / 1,075 | 0 | 0 [0-40] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 41 / 893 | 0 | 0 [0-77] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 41 / 428 | 0 | 0 [0-37] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 24 / 580 | 8 | 233 [91-321] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,991 / 201,860 | 0 | 0 [0-149] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,979 / 90,523 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 449 / 27,301 | 1 | 61 [2-337] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 1,243 / 10,283 | 50 | 414 [308-542] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 68 / 1,048 | 0 | 0 [0-55] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 47 / 1,035 | 0 | 0 [0-78] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 40 / 423 | 0 | 0 [0-37] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 17 / 552 | 4 | 102 [38-275] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,994 / 201,711 | 0 | 0 [0-149] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,979 / 91,993 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 450 / 27,594 | 0 | 0 [0-225] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 1,244 / 10,342 | 51 | 424 [317-554] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 73.5% [70.4, 76.2] | 58,213 | 14.8% | 13,990 |
| 20260928 | 78.1% [75.2, 80.9] | 56,753 | 14.5% | 12,208 |

## Dropped relevant or borderline articles (any Jev score, any language)

599 sampled, ~8,343 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 7,101 | 85.1% | 484 |
| relevant | 1,242 | 14.9% | 115 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 6,383 | 76.5% | 414 |
| disruption | 1,960 | 23.5% | 185 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 4,624 | 55.4% | 255 |
| other | 2,129 | 25.5% | 209 |
| n/a (relevant) | 1,242 | 14.9% | 115 |
| fuel_price_no_event | 348 | 4.2% | 20 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| other | 3,342 | 40.1% | 155 |
| energy_fuel | 1,483 | 17.8% | 137 |
| electronics_semis | 837 | 10.0% | 59 |
| agri_food | 698 | 8.4% | 73 |
| all_goods | 568 | 6.8% | 47 |
| vehicles_parts | 269 | 3.2% | 24 |
| critical_minerals | 261 | 3.1% | 21 |
| machinery | 230 | 2.8% | 25 |
| metals | 197 | 2.4% | 17 |
| textiles_apparel | 124 | 1.5% | 6 |
| pharma_medical | 122 | 1.5% | 12 |
| chemicals_plastics | 120 | 1.4% | 14 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 3,923 | 47.0% | 269 |
| China | 2,208 | 26.5% | 156 |
| Iran | 1,123 | 13.5% | 82 |
| Russia | 1,066 | 12.8% | 76 |
| India | 1,022 | 12.3% | 76 |
| Ukraine | 988 | 11.8% | 66 |
| United Kingdom | 883 | 10.6% | 52 |
| (none named) | 826 | 9.9% | 55 |
| Israel | 424 | 5.1% | 35 |
| Canada | 398 | 4.8% | 35 |
| France | 366 | 4.4% | 31 |
| Australia | 357 | 4.3% | 24 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 8,335 | 99.9% | 598 |
| False | 8 | 0.1% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 84.3% [79.4, 88.7] | 177 | 4,114 |
| 20260928 | 85.5% [81.1, 89.6] | 177 | 3,640 |

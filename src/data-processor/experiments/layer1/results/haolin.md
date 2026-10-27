# haolin

Old strict rule, for reference: STRONG theme or STRICT_KW, and a US/UK/JP/AU/EU location.

Weeks 20260921, 20260928; DERIVED_FROM none; fingerprint 58ee8c9070e7.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 16.2 s | 16.8 s | yes |
| 1. main recall >= 0.97 (point) | 17.9% (out-of-sample) | 28.0% (out-of-sample) | **no** |
| 1. holds on an out-of-sample week |  |  | **no** |
| 2. recall minus coarse, 95% lower bound >= 0 | -66.0 pt [-71.0, -60.8] (weeks pooled) | | **no** |
| **eligible** | | | **no** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (out-of-sample) | 17.9% [12.3, 24.0] | 13.5% | 182 | 4,225 | 3,467 |
| 20260928 (out-of-sample) | 28.0% [21.0, 35.3] | 20.5% | 178 | 3,651 | 2,630 |
| weeks pooled | 22.6% [18.2, 27.4] | 16.8% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 974 / 12,833 | 0 | 0 [0-48] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 964 / 20,096 | 0 | 0 [0-77] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 944 / 11,465 | 4 | 50 [13-124] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 438 / 12,772 | 101 | 2,943 [2,451-3,486] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,991 / 201,860 | 0 | 0 [0-149] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,979 / 90,523 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 449 / 27,301 | 1 | 61 [2-337] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 1,243 / 10,283 | 50 | 414 [308-542] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 970 / 13,471 | 0 | 0 [0-51] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 953 / 21,177 | 0 | 0 [0-82] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 923 / 10,285 | 1 | 11 [0-62] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 415 / 10,869 | 86 | 2,195 [1,839-2,711] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,994 / 201,711 | 0 | 0 [0-149] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,979 / 91,993 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 450 / 27,594 | 0 | 0 [0-225] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 1,244 / 10,342 | 51 | 424 [317-554] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 12.8% [9.6, 16.1] | 3,990 | 1.0% | 1,792 |
| 20260928 | 17.2% [13.3, 21.1] | 3,953 | 1.0% | 1,880 |

## Dropped relevant or borderline articles (any Jev score, any language)

1343 sampled, ~24,553 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 18,448 | 75.1% | 1048 |
| relevant | 6,105 | 24.9% | 295 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 13,365 | 54.4% | 737 |
| disruption | 11,188 | 45.6% | 606 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 8,152 | 33.2% | 442 |
| n/a (relevant) | 6,105 | 24.9% | 295 |
| other | 5,675 | 23.1% | 354 |
| fuel_price_no_event | 4,620 | 18.8% | 252 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| energy_fuel | 9,825 | 40.0% | 527 |
| other | 6,102 | 24.9% | 304 |
| all_goods | 2,166 | 8.8% | 107 |
| agri_food | 2,000 | 8.1% | 129 |
| electronics_semis | 1,469 | 6.0% | 86 |
| critical_minerals | 641 | 2.6% | 35 |
| machinery | 503 | 2.0% | 37 |
| vehicles_parts | 502 | 2.0% | 33 |
| metals | 490 | 2.0% | 29 |
| chemicals_plastics | 346 | 1.4% | 22 |
| pharma_medical | 240 | 1.0% | 17 |
| textiles_apparel | 204 | 0.8% | 9 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 11,596 | 47.2% | 615 |
| Iran | 6,552 | 26.7% | 318 |
| China | 5,932 | 24.2% | 316 |
| Russia | 3,559 | 14.5% | 186 |
| India | 3,447 | 14.0% | 187 |
| Ukraine | 2,890 | 11.8% | 150 |
| United Kingdom | 2,748 | 11.2% | 140 |
| Saudi Arabia | 2,206 | 9.0% | 101 |
| Israel | 1,748 | 7.1% | 88 |
| Canada | 1,649 | 6.7% | 89 |
| (none named) | 1,625 | 6.6% | 91 |
| France | 1,518 | 6.2% | 83 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 24,545 | 100.0% | 1342 |
| False | 8 | 0.0% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 18.4% [12.4, 25.1] | 177 | 4,114 |
| 20260928 | 28.0% [21.0, 35.7] | 177 | 3,640 |

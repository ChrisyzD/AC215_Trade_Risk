# mine_rules_x

coarse OR the 20261005 positive rules, minus the exclusions.

Weeks 20260921, 20260928; DERIVED_FROM ['20260921', '20261005', '20261012']; fingerprint 9d1d494581fd.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 61.6 s | 70.1 s | yes |
| 1. main recall >= 0.94 (point) | 92.7% (in-sample) | 94.1% (out-of-sample) | **no** |
| 1. holds on an out-of-sample week |  |  | **no** |
| 2. recall minus coarse, 95% lower bound >= 0 | +4.7 pt [3.5, 6.3] (weeks pooled) | | yes |
| **eligible** | | | **no** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (in-sample) | 92.7% [89.0, 95.5] | 76.4% | 182 | 4,225 | 309 |
| 20260928 (out-of-sample) | 94.1% [91.7, 96.2] | 76.5% | 178 | 3,651 | 216 |
| weeks pooled | 93.3% [91.1, 95.3] | 76.5% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 170 / 2,142 | 0 | 0 [0-46] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 206 / 4,182 | 0 | 0 [0-74] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 19 / 327 | 0 | 0 [0-58] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 2 / 98 | 0 | 0 [0-82] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,941 / 200,321 | 0 | 0 [0-150] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,947 / 89,290 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 442 / 26,647 | 1 | 61 [2-334] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 1,151 / 9,522 | 30 | 248 [168-352] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 164 / 2,388 | 0 | 0 [0-53] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 182 / 4,449 | 0 | 0 [0-89] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 32 / 327 | 0 | 0 [0-36] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 1 / 74 | 0 | 0 [0-72] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,963 / 200,480 | 0 | 0 [0-149] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,947 / 90,837 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 429 / 26,463 | 0 | 0 [0-227] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 1,121 / 9,320 | 26 | 216 [142-315] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 81.3% [79.2, 83.2] | 58,497 | 14.9% | 15,231 |
| 20260928 | 85.3% [83.3, 87.3] | 56,989 | 14.5% | 13,709 |

## Dropped relevant or borderline articles (any Jev score, any language)

475 sampled, ~6,794 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 6,261 | 92.1% | 417 |
| relevant | 533 | 7.9% | 58 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 5,429 | 79.9% | 353 |
| disruption | 1,365 | 20.1% | 122 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 4,433 | 65.3% | 242 |
| other | 1,522 | 22.4% | 159 |
| n/a (relevant) | 533 | 7.9% | 58 |
| fuel_price_no_event | 305 | 4.5% | 16 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| other | 3,113 | 45.8% | 137 |
| energy_fuel | 1,192 | 17.6% | 106 |
| electronics_semis | 687 | 10.1% | 51 |
| agri_food | 440 | 6.5% | 53 |
| all_goods | 280 | 4.1% | 31 |
| machinery | 213 | 3.1% | 23 |
| vehicles_parts | 194 | 2.9% | 17 |
| metals | 178 | 2.6% | 15 |
| critical_minerals | 152 | 2.2% | 12 |
| textiles_apparel | 108 | 1.6% | 4 |
| pharma_medical | 88 | 1.3% | 8 |
| chemicals_plastics | 83 | 1.2% | 10 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 3,219 | 47.4% | 222 |
| China | 1,891 | 27.8% | 136 |
| Iran | 953 | 14.0% | 69 |
| Russia | 824 | 12.1% | 56 |
| Ukraine | 813 | 12.0% | 52 |
| India | 783 | 11.5% | 58 |
| (none named) | 678 | 10.0% | 43 |
| United Kingdom | 644 | 9.5% | 38 |
| Israel | 329 | 4.8% | 27 |
| Australia | 324 | 4.8% | 20 |
| Pakistan | 313 | 4.6% | 16 |
| United Arab Emirates | 296 | 4.4% | 14 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 6,786 | 99.9% | 474 |
| False | 8 | 0.1% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 94.0% [91.8, 96.0] | 177 | 4,114 |
| 20260928 | 94.1% [91.7, 96.3] | 177 | 3,640 |

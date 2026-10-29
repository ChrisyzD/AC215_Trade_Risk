# mine_vocab_lean_x

mine_vocab_x without the three pairs that found no relevant title of their own on 20261005 (assets x gov, nation x goods, nation x gov).

Weeks 20260921, 20260928; DERIVED_FROM ['20260921', '20261005', '20261012']; fingerprint 40284a051052.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 96.7 s | 95.2 s | yes |
| 1. main recall >= 0.94 (point) | 93.3% (in-sample) | 92.5% (out-of-sample) | **no** |
| 1. holds on an out-of-sample week |  |  | **no** |
| 2. recall minus coarse, 95% lower bound >= 0 | +4.3 pt [3.1, 5.8] (weeks pooled) | | yes |
| **eligible** | | | **no** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (in-sample) | 93.3% [89.6, 96.1] | 76.9% | 182 | 4,225 | 284 |
| 20260928 (out-of-sample) | 92.5% [89.7, 95.0] | 75.1% | 178 | 3,651 | 274 |
| weeks pooled | 92.9% [90.6, 95.0] | 76.1% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 170 / 2,142 | 0 | 0 [0-46] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 206 / 4,182 | 0 | 0 [0-74] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 19 / 327 | 0 | 0 [0-58] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 2 / 98 | 0 | 0 [0-82] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,964 / 200,917 | 0 | 0 [0-149] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,958 / 89,546 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 441 / 26,738 | 1 | 61 [2-336] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 1,158 / 9,580 | 27 | 223 [148-323] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 164 / 2,388 | 0 | 0 [0-53] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 182 / 4,449 | 0 | 0 [0-89] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 32 / 327 | 0 | 0 [0-36] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 1 / 74 | 0 | 0 [0-72] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,970 / 200,804 | 0 | 0 [0-149] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,950 / 91,020 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 438 / 26,945 | 0 | 0 [0-226] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 1,145 / 9,519 | 33 | 274 [190-383] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 81.2% [79.1, 83.2] | 57,675 | 14.7% | 15,173 |
| 20260928 | 84.5% [82.5, 86.6] | 55,876 | 14.2% | 13,509 |

## Dropped relevant or borderline articles (any Jev score, any language)

484 sampled, ~6,869 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 6,302 | 91.7% | 422 |
| relevant | 567 | 8.3% | 62 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 5,454 | 79.4% | 356 |
| disruption | 1,415 | 20.6% | 128 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 4,450 | 64.8% | 244 |
| other | 1,539 | 22.4% | 161 |
| n/a (relevant) | 567 | 8.3% | 62 |
| fuel_price_no_event | 313 | 4.6% | 17 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| other | 3,130 | 45.6% | 139 |
| energy_fuel | 1,242 | 18.1% | 112 |
| electronics_semis | 687 | 10.0% | 51 |
| agri_food | 432 | 6.3% | 52 |
| all_goods | 288 | 4.2% | 32 |
| machinery | 213 | 3.1% | 23 |
| vehicles_parts | 211 | 3.1% | 19 |
| critical_minerals | 168 | 2.5% | 14 |
| metals | 161 | 2.3% | 13 |
| textiles_apparel | 108 | 1.6% | 4 |
| pharma_medical | 88 | 1.3% | 8 |
| chemicals_plastics | 83 | 1.2% | 10 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 3,252 | 47.4% | 226 |
| China | 1,891 | 27.5% | 136 |
| Iran | 978 | 14.2% | 72 |
| Russia | 840 | 12.2% | 58 |
| Ukraine | 813 | 11.8% | 52 |
| India | 750 | 10.9% | 54 |
| (none named) | 686 | 10.0% | 44 |
| United Kingdom | 603 | 8.8% | 33 |
| Australia | 340 | 5.0% | 22 |
| Israel | 337 | 4.9% | 28 |
| United Arab Emirates | 313 | 4.6% | 16 |
| France | 312 | 4.5% | 25 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 6,860 | 99.9% | 483 |
| False | 8 | 0.1% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 94.6% [92.5, 96.5] | 177 | 4,114 |
| 20260928 | 92.5% [89.8, 94.9] | 177 | 3,640 |

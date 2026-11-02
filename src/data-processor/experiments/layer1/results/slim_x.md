# slim_x

Slim coarse (one merged theme table, LOOSE_KW, DISRUPTION_KW; EXTRA_KW dropped) OR the vocabulary rules, minus the exclusions.

Weeks 20260921, 20260928; DERIVED_FROM ['20260921', '20261005', '20261012']; fingerprint b1b55e7835d0.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 134.3 s | 131.0 s | yes |
| 1. main recall >= 0.94 (point) | 93.6% (in-sample) | 94.1% (out-of-sample) | **no** |
| 1. holds on an out-of-sample week |  |  | **no** |
| 2. recall minus coarse, 95% lower bound >= 0 | +5.2 pt [3.7, 6.9] (weeks pooled) | | yes |
| **eligible** | | | **no** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (in-sample) | 93.6% [89.8, 96.5] | 77.5% | 182 | 4,225 | 272 |
| 20260928 (out-of-sample) | 94.1% [91.7, 96.3] | 76.2% | 178 | 3,651 | 216 |
| weeks pooled | 93.8% [91.5, 95.8] | 76.9% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 177 / 2,186 | 0 | 0 [0-45] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 206 / 4,189 | 0 | 0 [0-74] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 19 / 332 | 0 | 0 [0-59] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 4 / 123 | 1 | 29 [1-99] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,959 / 200,735 | 0 | 0 [0-149] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,940 / 89,075 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 437 / 26,457 | 1 | 61 [2-336] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 1,120 / 9,266 | 22 | 182 [114-274] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 166 / 2,417 | 0 | 0 [0-53] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 182 / 4,456 | 0 | 0 [0-89] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 32 / 335 | 0 | 0 [0-36] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 2 / 106 | 0 | 0 [0-89] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,967 / 200,705 | 0 | 0 [0-149] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,943 / 90,663 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 435 / 26,762 | 0 | 0 [0-226] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 1,111 / 9,237 | 26 | 216 [142-315] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 82.5% [80.3, 84.6] | 58,702 | 15.0% | 15,463 |
| 20260928 | 85.4% [83.2, 87.4] | 56,805 | 14.5% | 13,760 |

## Dropped relevant or borderline articles (any Jev score, any language)

454 sampled, ~6,658 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 6,162 | 92.5% | 403 |
| relevant | 496 | 7.5% | 51 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 5,276 | 79.2% | 330 |
| disruption | 1,382 | 20.8% | 124 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 4,401 | 66.1% | 236 |
| other | 1,448 | 21.7% | 150 |
| n/a (relevant) | 496 | 7.5% | 51 |
| fuel_price_no_event | 313 | 4.7% | 17 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| other | 3,134 | 47.1% | 137 |
| energy_fuel | 1,209 | 18.2% | 108 |
| electronics_semis | 654 | 9.8% | 47 |
| agri_food | 390 | 5.9% | 47 |
| all_goods | 263 | 4.0% | 29 |
| machinery | 205 | 3.1% | 22 |
| critical_minerals | 186 | 2.8% | 14 |
| vehicles_parts | 169 | 2.5% | 14 |
| metals | 136 | 2.0% | 10 |
| textiles_apparel | 108 | 1.6% | 4 |
| chemicals_plastics | 75 | 1.1% | 9 |
| pharma_medical | 72 | 1.1% | 6 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 3,178 | 47.7% | 215 |
| China | 1,791 | 26.9% | 124 |
| Iran | 961 | 14.4% | 70 |
| Russia | 857 | 12.9% | 58 |
| Ukraine | 831 | 12.5% | 52 |
| India | 733 | 11.0% | 52 |
| (none named) | 678 | 10.2% | 43 |
| United Kingdom | 603 | 9.1% | 33 |
| Australia | 315 | 4.7% | 19 |
| Israel | 312 | 4.7% | 25 |
| France | 304 | 4.6% | 24 |
| Pakistan | 297 | 4.5% | 14 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 6,650 | 99.9% | 453 |
| False | 8 | 0.1% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 94.9% [92.4, 97.0] | 177 | 4,114 |
| 20260928 | 94.1% [91.6, 96.2] | 177 | 3,640 |

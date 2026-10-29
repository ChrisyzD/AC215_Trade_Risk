# mine_vocab_x

coarse OR every vocabulary pair rule and the instrument terms (mine_vocab), minus the exclusions.

Weeks 20260921, 20260928; DERIVED_FROM ['20260921', '20261005', '20261012']; fingerprint 2885a6a8f5df.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 138.3 s | 137.7 s | yes |
| 1. main recall >= 0.94 (point) | 94.3% (in-sample) | 94.1% (out-of-sample) | yes |
| 1. holds on an out-of-sample week |  |  | yes |
| 2. recall minus coarse, 95% lower bound >= 0 | +5.6 pt [4.2, 7.2] (weeks pooled) | | yes |
| **eligible** | | | **yes** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (in-sample) | 94.3% [90.7, 97.0] | 77.9% | 182 | 4,225 | 243 |
| 20260928 (out-of-sample) | 94.1% [91.7, 96.3] | 76.5% | 178 | 3,651 | 216 |
| weeks pooled | 94.2% [92.1, 96.1] | 77.2% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 170 / 2,142 | 0 | 0 [0-46] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 206 / 4,182 | 0 | 0 [0-74] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 19 / 327 | 0 | 0 [0-58] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 2 / 98 | 0 | 0 [0-82] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,959 / 200,735 | 0 | 0 [0-149] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,940 / 89,075 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 437 / 26,457 | 1 | 61 [2-336] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 1,120 / 9,266 | 22 | 182 [114-274] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 164 / 2,388 | 0 | 0 [0-53] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 182 / 4,449 | 0 | 0 [0-89] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 32 / 327 | 0 | 0 [0-36] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 1 / 74 | 0 | 0 [0-72] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,967 / 200,705 | 0 | 0 [0-149] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,943 / 90,663 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 435 / 26,762 | 0 | 0 [0-226] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 1,111 / 9,237 | 26 | 216 [142-315] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 82.8% [80.6, 84.7] | 58,780 | 15.0% | 15,488 |
| 20260928 | 85.7% [83.6, 87.7] | 56,875 | 14.5% | 13,792 |

## Dropped relevant or borderline articles (any Jev score, any language)

452 sampled, ~6,604 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 6,136 | 92.9% | 402 |
| relevant | 467 | 7.1% | 50 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 5,222 | 79.1% | 328 |
| disruption | 1,382 | 20.9% | 124 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 4,375 | 66.3% | 235 |
| other | 1,448 | 21.9% | 150 |
| n/a (relevant) | 467 | 7.1% | 50 |
| fuel_price_no_event | 313 | 4.7% | 17 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| other | 3,105 | 47.0% | 136 |
| energy_fuel | 1,209 | 18.3% | 108 |
| electronics_semis | 654 | 9.9% | 47 |
| agri_food | 390 | 5.9% | 47 |
| all_goods | 263 | 4.0% | 29 |
| machinery | 205 | 3.1% | 22 |
| vehicles_parts | 169 | 2.6% | 14 |
| critical_minerals | 160 | 2.4% | 13 |
| metals | 136 | 2.1% | 10 |
| textiles_apparel | 108 | 1.6% | 4 |
| chemicals_plastics | 75 | 1.1% | 9 |
| pharma_medical | 72 | 1.1% | 6 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 3,153 | 47.7% | 214 |
| China | 1,791 | 27.1% | 124 |
| Iran | 961 | 14.6% | 70 |
| Russia | 832 | 12.6% | 57 |
| Ukraine | 805 | 12.2% | 51 |
| India | 733 | 11.1% | 52 |
| (none named) | 678 | 10.3% | 43 |
| United Kingdom | 603 | 9.1% | 33 |
| Australia | 315 | 4.8% | 19 |
| Israel | 312 | 4.7% | 25 |
| France | 304 | 4.6% | 24 |
| Pakistan | 297 | 4.5% | 14 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 6,595 | 99.9% | 451 |
| False | 8 | 0.1% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 95.6% [93.6, 97.3] | 177 | 4,114 |
| 20260928 | 94.1% [91.6, 96.2] | 177 | 3,640 |

# ours_or_kw

ours_rule OR disruption_kw.

Weeks 20260921, 20260928; DERIVED_FROM ['20260921', '20261012']; fingerprint 4c363e4b70c4.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 16.2 s | 16.8 s | yes |
| 1. main recall >= 0.94 (point) | 88.1% (in-sample) | 84.9% (out-of-sample) | **no** |
| 1. holds on an out-of-sample week |  |  | **no** |
| 2. recall minus coarse, 95% lower bound >= 0 | -2.0 pt [-3.7, -0.6] (weeks pooled) | | **no** |
| **eligible** | | | **no** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (in-sample) | 88.1% [83.6, 91.7] | 71.3% | 182 | 4,225 | 504 |
| 20260928 (out-of-sample) | 84.9% [80.3, 89.0] | 68.0% | 178 | 3,651 | 552 |
| weeks pooled | 86.6% [83.5, 89.2] | 69.8% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 82 / 1,056 | 0 | 0 [0-46] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 64 / 1,287 | 0 | 0 [0-72] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 59 / 722 | 0 | 0 [0-44] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 15 / 602 | 1 | 29 [1-192] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,991 / 201,860 | 0 | 0 [0-149] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,979 / 90,523 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 449 / 27,301 | 1 | 61 [2-337] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 1,243 / 10,283 | 50 | 414 [308-542] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 79 / 1,072 | 0 | 0 [0-49] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 68 / 1,321 | 0 | 0 [0-70] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 61 / 649 | 0 | 0 [0-38] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 21 / 546 | 5 | 128 [45-258] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,994 / 201,711 | 0 | 0 [0-149] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,979 / 91,993 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 450 / 27,594 | 0 | 0 [0-225] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 1,244 / 10,342 | 51 | 424 [317-554] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 77.4% [74.9, 79.6] | 57,491 | 14.7% | 13,965 |
| 20260928 | 77.8% [74.8, 80.5] | 56,177 | 14.3% | 12,204 |

## Dropped relevant or borderline articles (any Jev score, any language)

582 sampled, ~7,946 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 6,882 | 86.6% | 473 |
| relevant | 1,063 | 13.4% | 109 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 5,839 | 73.5% | 391 |
| disruption | 2,106 | 26.5% | 191 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 4,620 | 58.1% | 255 |
| other | 1,889 | 23.8% | 197 |
| n/a (relevant) | 1,063 | 13.4% | 109 |
| fuel_price_no_event | 374 | 4.7% | 21 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| other | 3,282 | 41.3% | 153 |
| energy_fuel | 1,557 | 19.6% | 140 |
| electronics_semis | 746 | 9.4% | 56 |
| agri_food | 565 | 7.1% | 66 |
| all_goods | 506 | 6.4% | 45 |
| vehicles_parts | 244 | 3.1% | 23 |
| machinery | 230 | 2.9% | 25 |
| critical_minerals | 210 | 2.6% | 19 |
| metals | 186 | 2.3% | 16 |
| textiles_apparel | 124 | 1.6% | 6 |
| pharma_medical | 122 | 1.5% | 12 |
| chemicals_plastics | 108 | 1.4% | 13 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 3,485 | 43.9% | 252 |
| China | 2,025 | 25.5% | 149 |
| Iran | 1,087 | 13.7% | 81 |
| Russia | 1,058 | 13.3% | 76 |
| Ukraine | 1,007 | 12.7% | 67 |
| India | 932 | 11.7% | 72 |
| United Kingdom | 782 | 9.8% | 48 |
| (none named) | 731 | 9.2% | 51 |
| France | 436 | 5.5% | 34 |
| Israel | 396 | 5.0% | 33 |
| Canada | 370 | 4.7% | 34 |
| Australia | 357 | 4.5% | 24 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 7,937 | 99.9% | 581 |
| False | 8 | 0.1% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 89.2% [85.8, 92.2] | 177 | 4,114 |
| 20260928 | 84.8% [80.6, 89.1] | 177 | 3,640 |

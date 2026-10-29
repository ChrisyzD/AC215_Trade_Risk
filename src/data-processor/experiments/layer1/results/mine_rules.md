# mine_rules

coarse OR the 20261005 positive rules (title + URL words), no exclusions.

Weeks 20260921, 20260928; DERIVED_FROM ['20260921', '20261005', '20261012']; fingerprint e8c12842133b.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 58.2 s | 56.6 s | yes |
| 1. main recall >= 0.94 (point) | 92.7% (in-sample) | 94.1% (out-of-sample) | **no** |
| 1. holds on an out-of-sample week |  |  | **no** |
| 2. recall minus coarse, 95% lower bound >= 0 | +4.7 pt [3.5, 6.3] (weeks pooled) | | yes |
| **eligible** | | | **no** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (in-sample) | 92.7% [89.0, 95.5] | 80.5% | 182 | 4,225 | 309 |
| 20260928 (out-of-sample) | 94.1% [91.7, 96.2] | 81.0% | 178 | 3,651 | 216 |
| weeks pooled | 93.3% [91.1, 95.3] | 80.7% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 0 / 0 | 0 | 0 [0-0] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 0 / 0 | 0 | 0 [0-0] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 0 / 0 | 0 | 0 [0-0] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 0 / 0 | 0 | 0 [0-0] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,941 / 200,255 | 0 | 0 [0-150] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,945 / 89,249 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 441 / 26,639 | 1 | 61 [2-335] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 1,150 / 9,514 | 30 | 248 [168-352] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 0 / 0 | 0 | 0 [0-0] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 0 / 0 | 0 | 0 [0-0] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 0 / 0 | 0 | 0 [0-0] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 0 / 0 | 0 | 0 [0-0] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,962 / 200,397 | 0 | 0 [0-149] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,942 / 90,737 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 429 / 26,446 | 0 | 0 [0-226] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 1,121 / 9,320 | 26 | 216 [142-315] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 81.3% [79.2, 83.2] | 65,390 | 16.7% | 15,339 |
| 20260928 | 85.3% [83.3, 87.3] | 64,406 | 16.4% | 13,783 |

## Dropped relevant or borderline articles (any Jev score, any language)

472 sampled, ~6,748 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 6,215 | 92.1% | 414 |
| relevant | 533 | 7.9% | 58 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 5,404 | 80.1% | 351 |
| disruption | 1,344 | 19.9% | 121 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 4,408 | 65.3% | 240 |
| other | 1,522 | 22.6% | 159 |
| n/a (relevant) | 533 | 7.9% | 58 |
| fuel_price_no_event | 284 | 4.2% | 15 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| other | 3,088 | 45.8% | 135 |
| energy_fuel | 1,171 | 17.4% | 105 |
| electronics_semis | 687 | 10.2% | 51 |
| agri_food | 440 | 6.5% | 53 |
| all_goods | 280 | 4.1% | 31 |
| machinery | 213 | 3.2% | 23 |
| vehicles_parts | 194 | 2.9% | 17 |
| metals | 178 | 2.6% | 15 |
| critical_minerals | 152 | 2.3% | 12 |
| textiles_apparel | 108 | 1.6% | 4 |
| pharma_medical | 88 | 1.3% | 8 |
| chemicals_plastics | 83 | 1.2% | 10 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 3,207 | 47.5% | 221 |
| China | 1,866 | 27.7% | 134 |
| Iran | 953 | 14.1% | 69 |
| Russia | 824 | 12.2% | 56 |
| Ukraine | 813 | 12.1% | 52 |
| India | 783 | 11.6% | 58 |
| (none named) | 656 | 9.7% | 42 |
| United Kingdom | 644 | 9.5% | 38 |
| Israel | 329 | 4.9% | 27 |
| Australia | 324 | 4.8% | 20 |
| Pakistan | 313 | 4.6% | 16 |
| United Arab Emirates | 296 | 4.4% | 14 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 6,740 | 99.9% | 471 |
| False | 8 | 0.1% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 94.0% [91.8, 96.0] | 177 | 4,114 |
| 20260928 | 94.1% [91.7, 96.3] | 177 | 3,640 |

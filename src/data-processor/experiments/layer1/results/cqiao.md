# cqiao

GDELT V2Themes filter (CQIAO_THEMES), the data-processor pipeline's filter.

Weeks 20260921, 20260928; DERIVED_FROM none; fingerprint b93d765ed56d.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 16.2 s | 16.8 s | yes |
| 1. main recall >= 0.94 (point) | 64.0% (out-of-sample) | 61.5% (out-of-sample) | **no** |
| 1. holds on an out-of-sample week |  |  | **no** |
| 2. recall minus coarse, 95% lower bound >= 0 | -25.7 pt [-30.7, -20.7] (weeks pooled) | | **no** |
| **eligible** | | | **no** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (out-of-sample) | 64.0% [56.9, 71.0] | 49.1% | 182 | 4,225 | 1,519 |
| 20260928 (out-of-sample) | 61.5% [54.1, 69.0] | 46.9% | 178 | 3,651 | 1,405 |
| weeks pooled | 62.9% [57.5, 68.2] | 48.0% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 354 / 4,343 | 0 | 0 [0-45] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 220 / 4,275 | 0 | 0 [0-71] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 236 / 2,860 | 2 | 25 [3-87] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 132 / 4,203 | 35 | 1,020 [808-1,467] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,991 / 201,860 | 0 | 0 [0-149] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,979 / 90,523 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 449 / 27,301 | 1 | 61 [2-337] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 1,243 / 10,283 | 50 | 414 [308-542] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 330 / 4,603 | 0 | 0 [0-51] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 195 / 4,493 | 0 | 0 [0-84] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 240 / 2,652 | 1 | 11 [0-61] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 150 / 3,950 | 38 | 970 [734-1,306] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,994 / 201,711 | 0 | 0 [0-149] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,979 / 91,993 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 450 / 27,594 | 0 | 0 [0-225] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 1,244 / 10,342 | 51 | 424 [317-554] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 56.6% [52.3, 60.9] | 45,501 | 11.6% | 10,365 |
| 20260928 | 54.0% [48.9, 58.8] | 44,104 | 11.2% | 8,810 |

## Dropped relevant or borderline articles (any Jev score, any language)

896 sampled, ~14,545 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 11,613 | 79.8% | 717 |
| relevant | 2,932 | 20.2% | 179 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 7,813 | 53.7% | 475 |
| disruption | 6,732 | 46.3% | 421 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 5,029 | 34.6% | 274 |
| other | 3,714 | 25.5% | 276 |
| n/a (relevant) | 2,932 | 20.2% | 179 |
| fuel_price_no_event | 2,870 | 19.7% | 167 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| energy_fuel | 5,825 | 40.0% | 356 |
| other | 3,682 | 25.3% | 169 |
| agri_food | 1,380 | 9.5% | 103 |
| electronics_semis | 962 | 6.6% | 66 |
| all_goods | 810 | 5.6% | 56 |
| vehicles_parts | 418 | 2.9% | 30 |
| critical_minerals | 378 | 2.6% | 25 |
| metals | 248 | 1.7% | 19 |
| machinery | 230 | 1.6% | 25 |
| chemicals_plastics | 208 | 1.4% | 17 |
| pharma_medical | 189 | 1.3% | 15 |
| textiles_apparel | 124 | 0.9% | 6 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 6,516 | 44.8% | 389 |
| China | 2,787 | 19.2% | 178 |
| Iran | 2,777 | 19.1% | 160 |
| Russia | 1,933 | 13.3% | 116 |
| India | 1,624 | 11.2% | 106 |
| United Kingdom | 1,574 | 10.8% | 87 |
| Ukraine | 1,560 | 10.7% | 93 |
| (none named) | 1,338 | 9.2% | 80 |
| France | 819 | 5.6% | 51 |
| Saudi Arabia | 718 | 4.9% | 42 |
| Canada | 691 | 4.8% | 48 |
| Germany | 636 | 4.4% | 45 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 14,537 | 99.9% | 895 |
| False | 8 | 0.1% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 65.2% [57.7, 72.0] | 177 | 4,114 |
| 20260928 | 61.7% [54.7, 69.3] | 177 | 3,640 |

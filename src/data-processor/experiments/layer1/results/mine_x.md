# mine_x

coarse minus the 20261005 exclusions (stock notes, sports, lifestyle, junk): same recall, lower pass.

Weeks 20260921, 20260928; DERIVED_FROM ['20260921', '20261005', '20261012']; fingerprint 1d68a1e10ed1.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 21.7 s | 22.3 s | yes |
| 1. main recall >= 0.94 (point) | 88.8% (in-sample) | 88.4% (out-of-sample) | **no** |
| 1. holds on an out-of-sample week |  |  | **no** |
| 2. recall minus coarse, 95% lower bound >= 0 | +0.0 pt [0.0, 0.0] (weeks pooled) | | yes |
| **eligible** | | | **no** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (in-sample) | 88.8% [84.6, 92.1] | 72.8% | 182 | 4,225 | 474 |
| 20260928 (out-of-sample) | 88.4% [85.0, 91.4] | 71.4% | 178 | 3,651 | 424 |
| weeks pooled | 88.6% [86.0, 90.9] | 72.2% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 170 / 2,142 | 0 | 0 [0-46] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 206 / 4,182 | 0 | 0 [0-74] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 19 / 327 | 0 | 0 [0-58] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 2 / 98 | 0 | 0 [0-82] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,991 / 201,860 | 0 | 0 [0-149] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,979 / 90,523 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 449 / 27,301 | 1 | 61 [2-337] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 1,243 / 10,283 | 50 | 414 [308-542] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 164 / 2,388 | 0 | 0 [0-53] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 182 / 4,449 | 0 | 0 [0-89] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 32 / 327 | 0 | 0 [0-36] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 1 / 74 | 0 | 0 [0-72] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,994 / 201,711 | 0 | 0 [0-149] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,979 / 91,993 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 450 / 27,594 | 0 | 0 [0-225] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 1,244 / 10,342 | 51 | 424 [317-554] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 77.9% [75.7, 80.0] | 54,428 | 13.9% | 14,470 |
| 20260928 | 80.6% [78.3, 82.8] | 52,563 | 13.4% | 12,686 |

## Dropped relevant or borderline articles (any Jev score, any language)

568 sampled, ~7,588 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 6,681 | 88.1% | 465 |
| relevant | 907 | 11.9% | 103 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 5,694 | 75.0% | 385 |
| disruption | 1,894 | 25.0% | 183 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 4,500 | 59.3% | 250 |
| other | 1,812 | 23.9% | 194 |
| n/a (relevant) | 907 | 11.9% | 103 |
| fuel_price_no_event | 369 | 4.9% | 21 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| other | 3,229 | 42.6% | 151 |
| energy_fuel | 1,464 | 19.3% | 136 |
| electronics_semis | 720 | 9.5% | 55 |
| agri_food | 539 | 7.1% | 65 |
| all_goods | 346 | 4.6% | 39 |
| vehicles_parts | 244 | 3.2% | 23 |
| machinery | 230 | 3.0% | 25 |
| critical_minerals | 210 | 2.8% | 19 |
| metals | 186 | 2.4% | 16 |
| textiles_apparel | 124 | 1.6% | 6 |
| pharma_medical | 122 | 1.6% | 12 |
| chemicals_plastics | 108 | 1.4% | 13 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 3,460 | 45.6% | 251 |
| China | 1,999 | 26.3% | 149 |
| Iran | 1,036 | 13.7% | 79 |
| Russia | 956 | 12.6% | 72 |
| Ukraine | 905 | 11.9% | 63 |
| India | 882 | 11.6% | 70 |
| (none named) | 752 | 9.9% | 52 |
| United Kingdom | 725 | 9.6% | 45 |
| Israel | 370 | 4.9% | 32 |
| Australia | 357 | 4.7% | 24 |
| France | 354 | 4.7% | 30 |
| Canada | 332 | 4.4% | 32 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 7,580 | 99.9% | 567 |
| False | 8 | 0.1% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 89.9% [87.1, 92.7] | 177 | 4,114 |
| 20260928 | 88.3% [84.9, 91.6] | 177 | 3,640 |

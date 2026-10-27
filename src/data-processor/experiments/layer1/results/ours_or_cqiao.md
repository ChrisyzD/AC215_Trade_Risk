# ours_or_cqiao

ours_rule OR cqiao.

Weeks 20260921, 20260928; DERIVED_FROM ['20261012']; fingerprint 10fdfca80f87.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 16.2 s | 16.8 s | yes |
| 1. main recall >= 0.97 (point) | 75.1% (out-of-sample) | 73.4% (out-of-sample) | **no** |
| 1. holds on an out-of-sample week |  |  | **no** |
| 2. recall minus coarse, 95% lower bound >= 0 | -14.3 pt [-18.1, -10.1] (weeks pooled) | | **no** |
| **eligible** | | | **no** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (out-of-sample) | 75.1% [68.9, 81.3] | 58.0% | 182 | 4,225 | 1,053 |
| 20260928 (out-of-sample) | 73.4% [66.8, 79.8] | 56.8% | 178 | 3,651 | 971 |
| weeks pooled | 74.3% [69.9, 78.7] | 57.4% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 253 / 3,239 | 0 | 0 [0-47] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 176 / 3,306 | 0 | 0 [0-69] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 186 / 2,348 | 2 | 25 [3-90] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 95 / 3,242 | 19 | 554 [405-955] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,991 / 201,860 | 0 | 0 [0-149] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,979 / 90,523 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 449 / 27,301 | 1 | 61 [2-337] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 1,243 / 10,283 | 50 | 414 [308-542] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 260 / 3,519 | 0 | 0 [0-50] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 147 / 3,396 | 0 | 0 [0-84] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 185 / 2,127 | 1 | 11 [0-63] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 115 / 3,012 | 21 | 536 [352-800] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,994 / 201,711 | 0 | 0 [0-149] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,979 / 91,993 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 450 / 27,594 | 0 | 0 [0-225] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 1,244 / 10,342 | 51 | 424 [317-554] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 63.8% [59.7, 67.7] | 49,047 | 12.5% | 11,326 |
| 20260928 | 60.9% [56.4, 65.3] | 47,748 | 12.2% | 9,748 |

## Dropped relevant or borderline articles (any Jev score, any language)

827 sampled, ~12,944 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 10,912 | 84.3% | 681 |
| relevant | 2,032 | 15.7% | 146 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 6,535 | 50.5% | 422 |
| disruption | 6,409 | 49.5% | 405 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 4,881 | 37.7% | 267 |
| other | 3,355 | 25.9% | 259 |
| fuel_price_no_event | 2,676 | 20.7% | 155 |
| n/a (relevant) | 2,032 | 15.7% | 146 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| energy_fuel | 5,148 | 39.8% | 325 |
| other | 3,544 | 27.4% | 163 |
| agri_food | 1,171 | 9.0% | 93 |
| electronics_semis | 846 | 6.5% | 62 |
| all_goods | 588 | 4.5% | 48 |
| vehicles_parts | 367 | 2.8% | 28 |
| critical_minerals | 268 | 2.1% | 21 |
| metals | 237 | 1.8% | 18 |
| machinery | 230 | 1.8% | 25 |
| pharma_medical | 189 | 1.5% | 15 |
| chemicals_plastics | 166 | 1.3% | 15 |
| textiles_apparel | 124 | 1.0% | 6 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 5,730 | 44.3% | 358 |
| Iran | 2,494 | 19.3% | 149 |
| China | 2,443 | 18.9% | 165 |
| Russia | 1,630 | 12.6% | 105 |
| India | 1,444 | 11.2% | 98 |
| United Kingdom | 1,365 | 10.5% | 78 |
| Ukraine | 1,309 | 10.1% | 84 |
| (none named) | 1,192 | 9.2% | 74 |
| France | 726 | 5.6% | 47 |
| Saudi Arabia | 631 | 4.9% | 39 |
| Canada | 574 | 4.4% | 43 |
| Germany | 556 | 4.3% | 42 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 12,936 | 99.9% | 826 |
| False | 8 | 0.1% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 76.5% [70.5, 82.5] | 177 | 4,114 |
| 20260928 | 73.6% [67.5, 79.8] | 177 | 3,640 |

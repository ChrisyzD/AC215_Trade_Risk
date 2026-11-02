# slim_nothemes_x

Reference, not adoptable: slim coarse without any theme (LOOSE_KW, DISRUPTION_KW, vocabulary rules, minus the exclusions), to measure what the theme table is worth.

Weeks 20260921, 20260928; DERIVED_FROM ['20260921', '20261005', '20261012']; fingerprint d9731be777d8.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 128.7 s | 128.8 s | yes |
| 1. main recall >= 0.94 (point) | 84.7% (in-sample) | 87.8% (out-of-sample) | **no** |
| 1. holds on an out-of-sample week |  |  | **no** |
| 2. recall minus coarse, 95% lower bound >= 0 | -2.5 pt [-5.9, 1.0] (weeks pooled) | | **no** |
| **eligible** | | | **no** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (in-sample) | 84.7% [79.0, 89.9] | 67.3% | 182 | 4,225 | 646 |
| 20260928 (out-of-sample) | 87.8% [83.2, 92.1] | 69.3% | 178 | 3,651 | 446 |
| weeks pooled | 86.1% [82.5, 89.8] | 68.2% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 696 / 9,303 | 0 | 0 [0-49] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 782 / 16,671 | 0 | 0 [0-78] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 694 / 8,569 | 2 | 25 [3-89] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 190 / 5,691 | 13 | 379 [210-650] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,959 / 200,735 | 0 | 0 [0-149] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,940 / 89,075 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 437 / 26,457 | 1 | 61 [2-336] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 1,120 / 9,266 | 22 | 182 [114-274] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 701 / 9,720 | 0 | 0 [0-51] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 807 / 17,658 | 0 | 0 [0-80] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 688 / 7,551 | 0 | 0 [0-40] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 170 / 4,543 | 9 | 230 [111-446] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,967 / 200,705 | 0 | 0 [0-149] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,943 / 90,663 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 435 / 26,762 | 0 | 0 [0-226] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 1,111 / 9,237 | 26 | 216 [142-315] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 63.6% [59.3, 67.9] | 25,274 | 6.5% | 9,894 |
| 20260928 | 70.2% [66.2, 74.2] | 24,604 | 6.3% | 9,313 |

## Dropped relevant or borderline articles (any Jev score, any language)

707 sampled, ~11,704 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 10,603 | 90.6% | 633 |
| relevant | 1,100 | 9.4% | 74 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 9,760 | 83.4% | 557 |
| disruption | 1,944 | 16.6% | 150 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 7,538 | 64.4% | 409 |
| other | 2,380 | 20.3% | 189 |
| n/a (relevant) | 1,100 | 9.4% | 74 |
| fuel_price_no_event | 686 | 5.9% | 35 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| other | 5,676 | 48.5% | 280 |
| energy_fuel | 2,150 | 18.4% | 152 |
| electronics_semis | 1,051 | 9.0% | 63 |
| all_goods | 806 | 6.9% | 49 |
| agri_food | 474 | 4.0% | 53 |
| machinery | 390 | 3.3% | 31 |
| vehicles_parts | 304 | 2.6% | 19 |
| critical_minerals | 249 | 2.1% | 17 |
| metals | 187 | 1.6% | 12 |
| chemicals_plastics | 142 | 1.2% | 12 |
| textiles_apparel | 119 | 1.0% | 5 |
| pharma_medical | 97 | 0.8% | 7 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 6,203 | 53.0% | 363 |
| China | 3,936 | 33.6% | 224 |
| Iran | 2,280 | 19.5% | 132 |
| India | 1,741 | 14.9% | 103 |
| Russia | 1,564 | 13.4% | 92 |
| Ukraine | 1,384 | 11.8% | 79 |
| United Kingdom | 1,014 | 8.7% | 53 |
| Taiwan | 910 | 7.8% | 52 |
| (none named) | 790 | 6.8% | 47 |
| Canada | 777 | 6.6% | 42 |
| Israel | 754 | 6.4% | 44 |
| France | 727 | 6.2% | 45 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 11,696 | 99.9% | 706 |
| False | 8 | 0.1% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 86.4% [81.3, 91.2] | 177 | 4,114 |
| 20260928 | 87.8% [82.7, 92.2] | 177 | 3,640 |

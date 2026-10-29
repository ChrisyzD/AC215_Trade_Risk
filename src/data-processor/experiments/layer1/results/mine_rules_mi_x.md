# mine_rules_mi_x

mine_rules_x plus the MARITIME_INCIDENT theme (one mention), minus the exclusions.

Weeks 20260921, 20260928; DERIVED_FROM ['20260921', '20261005', '20261012']; fingerprint 6f197d7f0daa.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 72.0 s | 64.7 s | yes |
| 1. main recall >= 0.94 (point) | 92.9% (in-sample) | 94.1% (out-of-sample) | **no** |
| 1. holds on an out-of-sample week |  |  | **no** |
| 2. recall minus coarse, 95% lower bound >= 0 | +4.8 pt [3.5, 6.5] (weeks pooled) | | yes |
| **eligible** | | | **no** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (in-sample) | 92.9% [89.3, 95.7] | 76.6% | 182 | 4,225 | 301 |
| 20260928 (out-of-sample) | 94.1% [91.7, 96.2] | 76.5% | 178 | 3,651 | 216 |
| weeks pooled | 93.4% [91.2, 95.4] | 76.5% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 170 / 2,142 | 0 | 0 [0-46] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 206 / 4,182 | 0 | 0 [0-74] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 19 / 327 | 0 | 0 [0-58] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 2 / 98 | 0 | 0 [0-82] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,871 / 197,095 | 0 | 0 [0-149] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,884 / 87,387 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 424 / 25,870 | 1 | 61 [2-338] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 1,116 / 9,233 | 29 | 240 [161-343] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 164 / 2,388 | 0 | 0 [0-53] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 182 / 4,449 | 0 | 0 [0-89] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 32 / 327 | 0 | 0 [0-36] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 1 / 74 | 0 | 0 [0-72] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,880 / 197,387 | 0 | 0 [0-149] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,878 / 88,875 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 413 / 25,706 | 0 | 0 [0-229] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 1,082 / 8,996 | 26 | 216 [142-315] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 81.7% [79.7, 83.6] | 64,511 | 16.4% | 15,521 |
| 20260928 | 85.7% [83.7, 87.7] | 62,883 | 16.0% | 14,033 |

## Dropped relevant or borderline articles (any Jev score, any language)

463 sampled, ~6,619 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 6,094 | 92.1% | 406 |
| relevant | 525 | 7.9% | 57 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 5,326 | 80.5% | 347 |
| disruption | 1,293 | 19.5% | 116 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 4,364 | 65.9% | 240 |
| other | 1,433 | 21.7% | 151 |
| n/a (relevant) | 525 | 7.9% | 57 |
| fuel_price_no_event | 297 | 4.5% | 15 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| other | 3,004 | 45.4% | 133 |
| energy_fuel | 1,168 | 17.6% | 103 |
| electronics_semis | 687 | 10.4% | 51 |
| agri_food | 415 | 6.3% | 50 |
| all_goods | 280 | 4.2% | 31 |
| machinery | 205 | 3.1% | 22 |
| vehicles_parts | 194 | 2.9% | 17 |
| metals | 178 | 2.7% | 15 |
| critical_minerals | 144 | 2.2% | 11 |
| textiles_apparel | 108 | 1.6% | 4 |
| pharma_medical | 88 | 1.3% | 8 |
| chemicals_plastics | 83 | 1.3% | 10 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 3,186 | 48.1% | 218 |
| China | 1,858 | 28.1% | 132 |
| Iran | 928 | 14.0% | 66 |
| Russia | 799 | 12.1% | 53 |
| Ukraine | 797 | 12.0% | 50 |
| India | 758 | 11.4% | 55 |
| (none named) | 678 | 10.2% | 43 |
| United Kingdom | 620 | 9.4% | 35 |
| Australia | 315 | 4.8% | 19 |
| Israel | 304 | 4.6% | 24 |
| Taiwan | 287 | 4.3% | 23 |
| United Arab Emirates | 280 | 4.2% | 12 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 6,611 | 99.9% | 462 |
| False | 8 | 0.1% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 94.2% [92.0, 96.1] | 177 | 4,114 |
| 20260928 | 94.1% [91.7, 96.3] | 177 | 3,640 |

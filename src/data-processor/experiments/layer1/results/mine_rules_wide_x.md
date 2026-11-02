# mine_rules_wide_x

mine_rules_x plus four themes (MARITIME_INCIDENT, MARITIME, WB_1804_AIRPORTS, WB_2298_REFINERIES), minus the exclusions: the recall ceiling probe.

Weeks 20260921, 20260928; DERIVED_FROM ['20260921', '20261005', '20261012']; fingerprint c7f6cce69cf7.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 71.7 s | 72.3 s | yes |
| 1. main recall >= 0.94 (point) | 93.3% (in-sample) | 94.1% (out-of-sample) | **no** |
| 1. holds on an out-of-sample week |  |  | **no** |
| 2. recall minus coarse, 95% lower bound >= 0 | +5.1 pt [3.7, 6.7] (weeks pooled) | | yes |
| **eligible** | | | **no** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (in-sample) | 93.3% [89.6, 96.1] | 76.9% | 182 | 4,225 | 284 |
| 20260928 (out-of-sample) | 94.1% [91.7, 96.2] | 76.4% | 178 | 3,651 | 216 |
| weeks pooled | 93.6% [91.4, 95.6] | 76.7% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 170 / 2,142 | 0 | 0 [0-46] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 206 / 4,182 | 0 | 0 [0-74] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 19 / 327 | 0 | 0 [0-58] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 2 / 98 | 0 | 0 [0-82] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,747 / 192,222 | 0 | 0 [0-149] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,728 / 83,201 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 392 / 23,992 | 1 | 61 [2-339] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 986 / 8,157 | 27 | 223 [148-323] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 164 / 2,388 | 0 | 0 [0-53] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 182 / 4,449 | 0 | 0 [0-89] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 32 / 327 | 0 | 0 [0-36] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 1 / 74 | 0 | 0 [0-72] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,753 / 192,773 | 0 | 0 [0-150] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,735 / 84,951 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 373 / 23,379 | 0 | 0 [0-230] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 983 / 8,173 | 26 | 216 [142-315] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 83.2% [81.2, 85.1] | 76,293 | 19.5% | 16,596 |
| 20260928 | 86.3% [84.3, 88.3] | 74,568 | 19.0% | 14,856 |

## Dropped relevant or borderline articles (any Jev score, any language)

431 sampled, ~6,160 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 5,651 | 91.7% | 376 |
| relevant | 509 | 8.3% | 55 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 5,013 | 81.4% | 330 |
| disruption | 1,146 | 18.6% | 101 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 4,076 | 66.2% | 226 |
| other | 1,317 | 21.4% | 137 |
| n/a (relevant) | 509 | 8.3% | 55 |
| fuel_price_no_event | 258 | 4.2% | 13 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| other | 2,716 | 44.1% | 119 |
| energy_fuel | 1,071 | 17.4% | 94 |
| electronics_semis | 679 | 11.0% | 50 |
| agri_food | 407 | 6.6% | 49 |
| all_goods | 246 | 4.0% | 27 |
| machinery | 197 | 3.2% | 21 |
| vehicles_parts | 186 | 3.0% | 16 |
| metals | 169 | 2.7% | 14 |
| critical_minerals | 144 | 2.3% | 11 |
| textiles_apparel | 108 | 1.7% | 4 |
| pharma_medical | 88 | 1.4% | 8 |
| chemicals_plastics | 83 | 1.3% | 10 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 2,912 | 47.3% | 203 |
| China | 1,794 | 29.1% | 127 |
| Iran | 804 | 13.0% | 60 |
| India | 716 | 11.6% | 50 |
| Ukraine | 689 | 11.2% | 46 |
| Russia | 682 | 11.1% | 48 |
| (none named) | 678 | 11.0% | 43 |
| United Kingdom | 603 | 9.8% | 33 |
| Australia | 299 | 4.9% | 17 |
| United Arab Emirates | 263 | 4.3% | 10 |
| Pakistan | 258 | 4.2% | 12 |
| Taiwan | 248 | 4.0% | 21 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 6,151 | 99.9% | 430 |
| False | 8 | 0.1% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 94.6% [92.3, 96.5] | 177 | 4,114 |
| 20260928 | 94.1% [91.7, 96.3] | 177 | 3,640 |

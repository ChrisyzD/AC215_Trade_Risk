# ours_rule

Loose trade rule: English title and a STRONG/WEAK GDELT theme, LOOSE_KW or EXTRA_KW in the title.

Weeks 20260921, 20260928; DERIVED_FROM ['20261012']; fingerprint 63bb9223e2a2.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 16.2 s | 16.8 s | yes |
| 1. main recall >= 0.97 (point) | 67.5% (out-of-sample) | 66.4% (out-of-sample) | **no** |
| 1. holds on an out-of-sample week |  |  | **no** |
| 2. recall minus coarse, 95% lower bound >= 0 | -21.6 pt [-26.4, -16.9] (weeks pooled) | | **no** |
| **eligible** | | | **no** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (out-of-sample) | 67.5% [60.6, 74.9] | 51.4% | 182 | 4,225 | 1,373 |
| 20260928 (out-of-sample) | 66.4% [58.4, 73.5] | 50.9% | 178 | 3,651 | 1,226 |
| weeks pooled | 67.0% [61.9, 71.9] | 51.2% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 346 / 4,450 | 0 | 0 [0-47] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 244 / 4,744 | 0 | 0 [0-71] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 259 / 3,230 | 2 | 25 [3-89] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 137 / 4,526 | 30 | 874 [692-1,347] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,991 / 201,860 | 0 | 0 [0-149] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,979 / 90,523 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 449 / 27,301 | 1 | 61 [2-337] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 1,243 / 10,283 | 50 | 414 [308-542] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 348 / 4,725 | 0 | 0 [0-50] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 222 / 4,869 | 0 | 0 [0-80] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 262 / 2,930 | 1 | 11 [0-62] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 158 / 4,145 | 31 | 791 [569-1,106] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,994 / 201,711 | 0 | 0 [0-149] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,979 / 91,993 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 450 / 27,594 | 0 | 0 [0-225] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 1,244 / 10,342 | 51 | 424 [317-554] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 58.0% [53.5, 62.0] | 44,199 | 11.3% | 10,038 |
| 20260928 | 54.6% [49.9, 59.3] | 43,086 | 11.0% | 8,604 |

## Dropped relevant or borderline articles (any Jev score, any language)

877 sampled, ~14,240 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 11,632 | 81.7% | 710 |
| relevant | 2,608 | 18.3% | 167 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| disruption | 7,454 | 52.3% | 444 |
| policy | 6,786 | 47.7% | 433 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 5,135 | 36.1% | 278 |
| other | 3,705 | 26.0% | 272 |
| fuel_price_no_event | 2,792 | 19.6% | 160 |
| n/a (relevant) | 2,608 | 18.3% | 167 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| energy_fuel | 5,827 | 40.9% | 351 |
| other | 3,706 | 26.0% | 170 |
| agri_food | 1,247 | 8.8% | 96 |
| all_goods | 941 | 6.6% | 61 |
| electronics_semis | 872 | 6.1% | 63 |
| vehicles_parts | 367 | 2.6% | 28 |
| critical_minerals | 268 | 1.9% | 21 |
| metals | 237 | 1.7% | 18 |
| machinery | 230 | 1.6% | 25 |
| pharma_medical | 189 | 1.3% | 15 |
| chemicals_plastics | 166 | 1.2% | 15 |
| textiles_apparel | 124 | 0.9% | 6 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 6,202 | 43.6% | 376 |
| Iran | 2,996 | 21.0% | 167 |
| China | 2,611 | 18.3% | 171 |
| Russia | 1,791 | 12.6% | 111 |
| India | 1,632 | 11.5% | 105 |
| United Kingdom | 1,472 | 10.3% | 83 |
| Ukraine | 1,469 | 10.3% | 90 |
| (none named) | 1,192 | 8.4% | 74 |
| Saudi Arabia | 976 | 6.9% | 52 |
| France | 834 | 5.9% | 52 |
| Djibouti | 645 | 4.5% | 32 |
| Pakistan | 627 | 4.4% | 31 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 14,231 | 99.9% | 876 |
| False | 8 | 0.1% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 68.7% [62.0, 75.5] | 177 | 4,114 |
| 20260928 | 66.6% [59.7, 73.6] | 177 | 3,640 |

# disruption_kw

Supply-chain disruption words in the title or URL words (DISRUPTION_KW).

Weeks 20260921, 20260928; DERIVED_FROM ['20260921']; fingerprint 03cb1e2fb8bd.

## Selection checklist

| check | 20260921 | 20260928 | met |
|---|---|---|:-:|
| layer1 runtime <= 10 min per week | 16.2 s | 16.8 s | yes |
| 1. main recall >= 0.94 (point) | 52.3% (in-sample) | 46.4% (out-of-sample) | **no** |
| 1. holds on an out-of-sample week |  |  | **no** |
| 2. recall minus coarse, 95% lower bound >= 0 | -39.0 pt [-44.7, -33.4] (weeks pooled) | | **no** |
| **eligible** | | | **no** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20260921 (in-sample) | 52.3% [43.4, 60.3] | 40.3% | 182 | 4,225 | 2,014 |
| 20260928 (out-of-sample) | 46.4% [38.5, 54.3] | 35.2% | 178 | 3,651 | 1,955 |
| weeks pooled | 49.6% [43.6, 55.2] | 37.9% | 360 | 7,875 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20260921: 0.0% (1 in sample); 20260928: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | coarse-hit, Jev <0.1 | 1,000 | 13,213 | 0 | [0.0, 0.4] | 0 [0-49] | 725 / 9,699 | 0 | 0 [0-49] |
| 20260921 | coarse-hit, Jev 0.1-0.3 | 1,000 | 21,019 | 0 | [0.0, 0.4] | 0 [0-77] | 801 / 17,037 | 0 | 0 [0-78] |
| 20260921 | coarse-hit, Jev 0.3-0.55 | 999 | 12,375 | 4 | [0.1, 1.0] | 50 [14-126] | 741 / 9,141 | 2 | 25 [3-89] |
| 20260921 | coarse-hit, Jev >=0.55 | 499 | 14,541 | 127 | [21.7, 29.5] | 3,701 [3,153-4,291] | 275 / 7,965 | 52 | 1,515 [1,152-1,915] |
| 20260921 | coarse-miss, Jev <0.1 | 4,991 | 201,810 | 0 | [0.0, 0.1] | 0 [0-149] | 4,991 / 201,860 | 0 | 0 [0-149] |
| 20260921 | coarse-miss, Jev 0.1-0.3 | 2,979 | 90,456 | 0 | [0.0, 0.1] | 0 [0-112] | 2,979 / 90,523 | 0 | 0 [0-112] |
| 20260921 | coarse-miss, Jev 0.3-0.55 | 449 | 27,290 | 1 | [0.0, 1.2] | 61 [2-337] | 449 / 27,301 | 1 | 61 [2-337] |
| 20260921 | coarse-miss, Jev >=0.55 | 1,243 | 10,283 | 50 | [3.0, 5.3] | 414 [308-542] | 1,243 / 10,283 | 50 | 414 [308-542] |
| 20260928 | coarse-hit, Jev <0.1 | 1,000 | 13,848 | 0 | [0.0, 0.4] | 0 [0-51] | 724 / 10,041 | 0 | 0 [0-51] |
| 20260928 | coarse-hit, Jev 0.1-0.3 | 1,000 | 22,137 | 0 | [0.0, 0.4] | 0 [0-82] | 824 / 18,078 | 0 | 0 [0-81] |
| 20260928 | coarse-hit, Jev 0.3-0.55 | 998 | 11,044 | 1 | [0.0, 0.6] | 11 [0-62] | 731 / 8,113 | 0 | 0 [0-41] |
| 20260928 | coarse-hit, Jev >=0.55 | 500 | 12,760 | 126 | [21.5, 29.2] | 3,216 [2,737-3,732] | 266 / 6,789 | 60 | 1,531 [1,200-1,905] |
| 20260928 | coarse-miss, Jev <0.1 | 4,994 | 201,801 | 0 | [0.0, 0.1] | 0 [0-149] | 4,994 / 201,711 | 0 | 0 [0-149] |
| 20260928 | coarse-miss, Jev 0.1-0.3 | 2,979 | 91,869 | 0 | [0.0, 0.1] | 0 [0-114] | 2,979 / 91,993 | 0 | 0 [0-114] |
| 20260928 | coarse-miss, Jev 0.3-0.55 | 450 | 27,635 | 0 | [0.0, 0.8] | 0 [0-226] | 450 / 27,594 | 0 | 0 [0-225] |
| 20260928 | coarse-miss, Jev >=0.55 | 1,244 | 10,342 | 51 | [3.1, 5.4] | 424 [317-554] | 1,244 / 10,342 | 51 | 424 [317-554] |

## Secondary metrics (reported only)

| week | recall vs relevant+borderline & Jev >= 0.55 (English) | pass | pass share | kept after Jev >= 0.55 (est.) |
|---|---:|---:|---:|---:|
| 20260921 | 41.9% [37.1, 46.5] | 17,316 | 4.4% | 6,602 |
| 20260928 | 44.0% [39.4, 48.7] | 16,744 | 4.3% | 5,961 |

## Dropped relevant or borderline articles (any Jev score, any language)

972 sampled, ~16,527 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 12,549 | 75.9% | 755 |
| relevant | 3,978 | 24.1% | 217 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 13,477 | 81.5% | 739 |
| disruption | 3,050 | 18.5% | 233 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 8,035 | 48.6% | 439 |
| n/a (relevant) | 3,978 | 24.1% | 217 |
| other | 3,693 | 22.3% | 273 |
| fuel_price_no_event | 821 | 5.0% | 43 |

| sector (Jev tag) | weighted | share | sampled |
|---|---:|---:|---:|
| other | 6,384 | 38.6% | 319 |
| energy_fuel | 2,856 | 17.3% | 198 |
| all_goods | 2,187 | 13.2% | 108 |
| electronics_semis | 1,292 | 7.8% | 77 |
| agri_food | 1,229 | 7.4% | 95 |
| vehicles_parts | 535 | 3.2% | 34 |
| machinery | 503 | 3.0% | 37 |
| metals | 445 | 2.7% | 27 |
| critical_minerals | 412 | 2.5% | 27 |
| chemicals_plastics | 230 | 1.4% | 18 |
| textiles_apparel | 216 | 1.3% | 10 |
| pharma_medical | 147 | 0.9% | 13 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 8,636 | 52.3% | 482 |
| China | 5,522 | 33.4% | 300 |
| Iran | 3,063 | 18.5% | 167 |
| India | 2,885 | 17.5% | 158 |
| Russia | 2,304 | 13.9% | 130 |
| Ukraine | 1,943 | 11.8% | 108 |
| Canada | 1,825 | 11.0% | 92 |
| United Kingdom | 1,620 | 9.8% | 86 |
| Taiwan | 1,112 | 6.7% | 60 |
| Israel | 1,091 | 6.6% | 62 |
| France | 1,011 | 6.1% | 61 |
| (none named) | 987 | 6.0% | 61 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 16,518 | 99.9% | 971 |
| False | 8 | 0.1% | 1 |


## Appendix: recall vs relevant & Jev >= 0.55, English titles (the earlier main metric)

| week | recall [95% CI] | relevant in sample | est. relevant articles |
|---|---:|---:|---:|
| 20260921 | 53.1% [45.2, 60.2] | 177 | 4,114 |
| 20260928 | 46.3% [38.7, 54.0] | 177 | 3,640 |

# mine_vocab_x (final)

coarse (one theme table, DISRUPTION_KW, LOOSE_KW and EXTRA_KW in the instrument list) OR every vocabulary pair rule and the instrument terms (mine_vocab), minus the exclusions.

Weeks 20261019; DERIVED_FROM ['20260921', '20261005', '20261012']; fingerprint abb84651834f.

## Selection checklist

| check | 20261019 | met |
|---|---|:-:|
| layer1 runtime <= 10 min per week | 139.1 s | yes |
| 1. main recall >= 0.94 (point) | 96.0% (out-of-sample) | yes |
| 1. holds on an out-of-sample week |  | yes |
| 2. recall minus coarse, 95% lower bound >= 0 | +6.7 pt [4.0, 9.8] (weeks pooled) | yes |
| **eligible** | | **yes** |

## Main metric: recall vs every relevant article, English titles

| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | est. dropped |
|---|---:|---:|---:|---:|---:|
| 20261019 (out-of-sample) | 96.0% [93.3, 98.0] | 68.4% | 173 | 3,334 | 135 |
| weeks pooled | 96.0% [93.3, 98.0] | 68.4% | 173 | 3,334 | |

Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant articles the method drops there, all at once (table below). Where no sampled relevant article was dropped the limit reflects sample size alone.

Non-English titles, same reference, no target: 20261019: - (0 in sample).

### Per label stratum

| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | est. relevant articles dropped [CP 95%] |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20261019 | coarse-hit | 2,999 | 63,280 | 141 | [4.0, 5.5] | 2,975 [2,513-3,494] | 438 / 9,242 | 0 | 0 [0-78] |
| 20261019 | coarse-miss, screen yes | 1,866 | 20,957 | 32 | [1.2, 2.4] | 359 [246-506] | 1,713 / 19,238 | 12 | 135 [70-235] |
| 20261019 | coarse-miss, screen no | 997 | 314,739 | 0 | [0.0, 0.4] | 0 [0-1,162] | 985 / 311,935 | 0 | 0 [0-1,166] |

## Secondary metrics (reported only)

| week | pass | pass share |
|---|---:|---:|
| 20261019 | 58,955 | 14.7% |

These weeks have no Jev answers (Jev-free design), so the metrics that need Jev are not computed.

## Dropped relevant or borderline articles (any Jev score, any language)

246 sampled, ~2,792 articles over the weeks. Shares are of that weighted total; an article can mention several countries, so country shares add up to more than 100%.

| label | weighted | share | sampled |
|---|---:|---:|---:|
| borderline | 2,658 | 95.2% | 234 |
| relevant | 135 | 4.8% | 12 |

| category | weighted | share | sampled |
|---|---:|---:|---:|
| policy | 1,839 | 65.9% | 162 |
| disruption | 953 | 34.1% | 84 |

| borderline type | weighted | share | sampled |
|---|---:|---:|---:|
| summit_visit_investment_no_measure | 1,379 | 49.4% | 121 |
| other | 1,067 | 38.2% | 95 |
| fuel_price_no_event | 212 | 7.6% | 18 |
| n/a (relevant) | 135 | 4.8% | 12 |

| countries mentioned | weighted | share | sampled |
|---|---:|---:|---:|
| United States | 862 | 30.9% | 75 |
| China | 449 | 16.1% | 40 |
| India | 369 | 13.2% | 32 |
| Russia | 326 | 11.7% | 29 |
| Iran | 314 | 11.3% | 28 |
| United Kingdom | 312 | 11.2% | 26 |
| (none named) | 225 | 8.0% | 20 |
| Saudi Arabia | 201 | 7.2% | 17 |
| Canada | 168 | 6.0% | 15 |
| Ukraine | 168 | 6.0% | 15 |
| France | 156 | 5.6% | 13 |
| Israel | 146 | 5.2% | 13 |

| English title | weighted | share | sampled |
|---|---:|---:|---:|
| True | 2,792 | 100.0% | 246 |


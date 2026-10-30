# Layer-1 methods written from the mining week

Design notes and results for the `mine_*` methods (`layer1_eval/mine_rules.py`, `layer1_eval/methods/mine_*.py`), the first
methods written under the mining-week rule of [README.md](README.md): every pattern, list and threshold comes from week
20261005 ([MINING_WEEKS.md](MINING_WEEKS.md)); the tune weeks were only scored by `layer1-eval eval`, and no tune-week
miss list was read. Goal: meet the selection conditions (main recall >= 0.97 on both tune weeks, not below `coarse`),
then the lowest pass rate. The threshold moved to 0.94 on 2026-10-28 (see [Threshold moved to 0.94](#threshold-moved-to-094-2026-10-28));
the sections before it keep the eligibility of their time.

## What week 20261005 says about coarse

| | Articles | Labelled | Relevant | Weighted relevant |
|---|---:|---:|---:|---:|
| coarse-hit | 61,681 | 1,500 | 82 | 3,372 |
| coarse-miss, screen yes | 3,789 of 60,000 screened | 3,789 | 94 | 522 |

Coarse's in-sample recall is 86.6%; 84.5% of what it passes is labelled `none`. To reach 97% a method has to find
about three quarters of the relevant articles coarse misses while cutting what coarse passes for nothing.

The 94 missed relevant titles fall into a few general kinds: attacks on ships (drones, missiles, piracy), attacks on
airports and on energy or production infrastructure, labour strikes at plants, mines and ports, producers halting
output, supply tightening or emergency stock releases, animal and crop disease or weather, border crossings closed,
bans on goods, and policy words the old keyword lists lack (levy, curbs, certification, local content, trade bloc,
critical raw materials, import or export rules). No place, event, company or person name of the week went into a rule.

## Three directions, measured on 20261005

Numbers from a scratch lab on the week's frame: *extra* = rows the rule passes outside coarse (exact over the frame);
*screened yes* = of those rows that the blind screen saw, the share it called yes (every relevant title screens yes, so
this is the purity of the extra pass); *relevant* = of the 94 relevant coarse-miss titles, those the rule finds
(each stands for 5.55 articles).

### 1. Positive rules (title + URL words)

| Rule | What it catches | Extra | Screened yes | Relevant found | Borderline | None | Only this rule finds |
|---|---|---:|---:|---:|---:|---:|---:|
| ship_attack | ship / crew / seafarer word with attack, drone, missile, hijack, sank, seized ... | 404 | 31% | 16 | 1 | 5 | 14 |
| piracy | hijack, piracy, pirates | 268 | 17% | 2 | 3 | 4 | 0 |
| sea_lane | safe passage, shipping lanes, chokepoints | 7 | 50% | 1 | 0 | 0 | 1 |
| airport_attack | airport with attack, missile, closed, suspended ... | 530 | 89% | 4 | 49 | 35 | 1 |
| infra_attack | strike, attack, drone, blaze ... with oil, energy, plant, pipeline, port, rail, mill ... | 512 | 40% | 12 | 16 | 11 | 7 |
| labour_strike | strike, industrial action, walkout, lockout with union, workers, plant, port, ballot ... | 276 | 40% | 9 | 6 | 4 | 7 |
| plant_halt | plant, mill, smelter, production ... with shutting, mothball, idle, halt, suspend, blaze ... | 265 | 40% | 7 | 5 | 7 | 2 |
| supply_tight | supply, stocks, reserves, inventories with tight, shortfall, squeeze, depleted, release ... | 255 | 33% | 9 | 2 | 3 | 4 |
| supply_phr | supply cut/shock, key input, top supplier, energy purchases, importing/exporting, harvests, output falls ... | 388 | 46% | 10 | 6 | 24 | 6 |
| agri_disease | foot-and-mouth, bird flu, swine fever, bluetongue, disease-free, quarantine, cull ... | 346 | 38% | 4 | 5 | 18 | 3 |
| crop_weather | acreage, paddy, yields, cattle, growers ... with dips, toll, deficient rains, frost ... | 146 | 39% | 1 | 4 | 8 | 1 |
| border_cross | checkpoint, border crossing, trade route with suspended, closed, reopened ... | 39 | 29% | 1 | 1 | 0 | 1 |
| ban_goods | ban, barred, prohibit with a goods word (imports, chips, beef, drones, chemicals ...) | 303 | 43% | 6 | 4 | 15 | 4 |
| policy_words | countervailing, safeguard, CBAM, entity list, levy, curbs, certification, halal, export/import rules, trade bloc, trade chief ... | 1,007 | 20% | 14 | 5 | 17 | 13 |
| crit_minerals | critical raw materials, tungsten, gallium, rare earths, uranium, cobalt ... | 207 | 52% | 4 | 5 | 13 | 3 |
| iea_reserves | IEA, strategic reserves, emergency stock release | 33 | 50% | 2 | 1 | 1 | 0 |
| flights_halt | flights suspended / cancelled, airspace closed | 71 | 47% | 1 | 5 | 1 | 0 |
| quake_storm | tsunami, quake, typhoon, hurricane ... with port, refinery, crops, exports ... | 34 | 100% | 0 | 3 | 3 | 0 |
| river_low | river / Danube / Rhine ... with low, levels, barges | 24 | 25% | 1 | 0 | 0 | 1 |
| logistics | derailment, congestion, freight rates, port closure, shut down for N months | 145 | 25% | 1 | 0 | 6 | 1 |
| **all rules** | | **4,974** | **38%** | **86 of 94** | 99 | 167 | |

The union adds 1.3% of the week's articles and finds 91% of the relevant coarse-miss titles (477 of 522 weighted),
taking in-sample recall from 86.6% to 98.9%. The rules kept with no relevant find of their own (piracy, iea_reserves,
flights_halt, quake_storm) cover kinds of event the guideline names and the week had few of.

### 2. V2Themes (body-text signal)

Themes are much more expensive per relevant title found, because a theme fires on anything the body mentions.
Marginal on top of the rules:

| Theme | Extra | Relevant found | Borderline |
|---|---:|---:|---:|
| MARITIME_INCIDENT, 2+ mentions | 1,641 | +2 | +7 |
| MARITIME_INCIDENT | 5,748 | +4 | +12 |
| WB_2298_REFINERIES | 534 | +1 | +12 |
| WB_1804_AIRPORTS | 5,509 | +2 | +22 |
| MARITIME | 11,959 | +3 | +26 |

Themes also tried and dropped (0 relevant gained for thousands of rows): DISASTER_FIRE, BORDER, ECON_UNIONS,
WB_1174_WAREHOUSING_AND_STORAGE, WB_2299_PIPELINES, WB_177_ANIMAL_PRODUCTION, TAX_DISEASE_DISEASE, CLOSURE, BAN,
WB_135_TRANSPORT (32,845 rows).

### 3. Distilling the screen into a scorer

Logistic regression on hashed title and URL n-grams, source, themes and countries, trained on the 60,000 screened
rows (3,789 yes), 5-fold out-of-fold scores; also a variant trained on relevant + borderline against the rest, and one
with the article's named entities removed from the title. All were dominated by the rules on the same week:

| Target | OOF AUC | To keep 90% of the relevant coarse-miss titles (9 missed), share of coarse-miss passed | Extra rows per week |
|---|---:|---:|---:|
| screen yes / no | 0.907 | 14% | ~45,000 (11% of the frame) |
| screen yes / no, entities removed | 0.893 | 19% | ~60,000 |
| relevant + borderline / rest | 0.946 | 14% | ~46,000 |

For the same 90% the rules add about 5,000 rows. "Could this be about trade" is too diffuse for a bag of words, and the
scorer learns the week's names. No scorer went to the tune weeks.

### 4. Exclusions (what coarse passes for nothing)

Applied to the final keep decision, matched on the title or the source. Each loses no relevant title on 20261005, in
coarse (1,500 labels) or among the rows the rules add:

| Exclusion | What | Rows cut in coarse | Relevant lost | Borderline lost |
|---|---|---:|---:|---:|
| ticker | `(NYSE:ABC)`-style ticker in the title (the auto-generated note's format; a news site's `(ABC:NYSE)` is kept) | 4,028 | 0 | 0 |
| stock_note | Shares Bought by, Short Interest, Price Target, Moving Average, Form 8.3, Should You Buy ... | 3,448 | 0 | 0 |
| sources | the MarketBeat network (themarketsdaily.com, tickerreport.com, dailypolitical.com, ...) | 5,322 | 0 | 0 |
| sports | leagues, positions, transfer windows, "traded to" | 138 | 0 | 0 |
| lifestyle | recipes, horoscopes, reviews, films, celebrities ... | 482 | 0 | 0 |
| junk_title | "Page A1 \|", "Tag:", "Terms & Conditions", file names | 115 | 0 | 0 |
| **all** | | **6,670 (10.8% of coarse)** | **0** | **1** |

Not used: a source list that also held seekingalpha.com, fool.com, insidermonkey.com, prnewswire.com and the like cut
7,544 rows but lost 4 relevant titles (real news with a ticker in the title).

## Candidate methods

A ladder from "exclusions only" to "every theme", so the tune weeks can say how much recall the themes buy
out of sample. `DERIVED_FROM` is the union of coarse's weeks (20260921 through DISRUPTION_KW, 20261012 through
EXTRA_KW) and 20261005, as the README asks of a combination; 20260928 is the out-of-sample tune week for all of them.

| Method | Keep | Pass on 20261005 | vs coarse | In-sample recall | Coarse-miss relevant found |
|---|---|---:|---:|---:|---:|
| coarse | current layer 1 | 61,681 (15.6%) | | 86.6% | 0 / 94 |
| mine_x | coarse − exclusions | 55,011 (13.9%) | −6,670 | 86.6% | 0 / 94 |
| mine_rules | coarse ∪ rules | 66,655 (16.9%) | +4,974 | 98.9% | 86 / 94 |
| mine_rules_x | coarse ∪ rules − exclusions | 59,842 (15.2%) | −1,839 | 98.9% | 86 / 94 |
| mine_rules_mi2_x | + MARITIME_INCIDENT (2+ mentions) | 61,443 (15.6%) | −238 | 99.1% | 88 / 94 |
| mine_rules_mi_x | + MARITIME_INCIDENT | 65,384 (16.6%) | +3,703 | 99.4% | 90 / 94 |
| mine_rules_wide_x | + MARITIME_INCIDENT, MARITIME, WB_1804_AIRPORTS, WB_2298_REFINERIES | 76,941 (19.5%) | +15,260 | 99.6% | 91 / 94 |

No method loses a coarse-hit relevant title on 20261005. Runtime of `layer1` on the 20261005 frame (394,728 rows):
coarse 18 s, mine_rules_x 65 s, mine_rules_wide_x 73 s; the limit is 600 s.

## Out of sample: the tune weeks

`layer1-eval eval` on 20260921 (in-sample through coarse's DISRUPTION_KW; none of the new rules saw it) and
20260928 (out-of-sample). Full reports: `results/mine_*.md`; ranking: [LEADERBOARD.md](LEADERBOARD.md).

| Method | Main recall 20260921 | 20260928 | Cond. 1 (>= 0.97) | Recall minus coarse [95% CI] | Cond. 2 | Pass share | Kept after Jev / week | Eligible |
|---|---:|---:|:-:|---:|:-:|---:|---:|:-:|
| coarse | 88.8% | 88.4% | no | | yes | 15.4% | 14,570 / 12,760 | no |
| mine_x | 88.8% | 88.4% | no | +0.0 pt [0.0, 0.0] | yes | 13.6% | 14,470 / 12,686 | no |
| mine_rules | 92.7% | 94.1% | no | +4.7 pt [3.5, 6.3] | yes | 16.5% | 15,339 / 13,783 | no |
| **mine_rules_x** | 92.7% | 94.1% | no | +4.7 pt [3.5, 6.3] | yes | **14.7%** | 15,231 / 13,709 | no |
| mine_rules_mi2_x | 92.7% | 94.1% | no | +4.7 pt [3.5, 6.3] | yes | 15.2% | 15,363 / 13,808 | no |
| mine_rules_mi_x | 92.9% | 94.1% | no | +4.8 pt [3.5, 6.5] | yes | 16.2% | 15,521 / 14,033 | no |
| mine_rules_wide_x | 93.3% | 94.1% | no | +5.1 pt [3.7, 6.7] | yes | 19.2% | 16,596 / 14,856 | no |

**No method is eligible.** The closest is `mine_rules_x`: recall 92.7% / 94.1% (coarse 88.8% / 88.4%), a paired gain
of +4.7 pt whose interval excludes zero, at a pass share below coarse's (14.7% against 15.4%), and it sends Jev more
of what Jev keeps (15,231 / 13,709 articles a week against 14,570 / 12,760). Conservative lower bounds stay at
~76.5% because they are set by the unlabelled mass of the low-Jev strata, as for coarse.

What the tune weeks add to the in-sample picture:

- **The rules generalise about half as well as they fit.** On 20261005 they find 91% of the relevant titles coarse
  misses; on the tune weeks 45 of the 102 sampled relevant coarse-miss titles (weighted: 374 of 907 articles, 41%).
  One mining week has one week's mix of events; the rules describe the kinds of event it had, in general words, but
  the kinds a single week shows are not all the kinds there are.
- **The exclusions hold.** `mine_x` has exactly coarse's recall on both weeks (not one labelled relevant title lost)
  and cuts the pass share from 15.4% to 13.6%, so every method that carries them is 1.8 points cheaper for free.
- **Themes buy nothing out of sample.** MARITIME_INCIDENT, MARITIME, WB_1804_AIRPORTS and WB_2298_REFINERIES add
  0.0 pt on 20260928 and 0.2-0.6 pt on 20260921, for 0.5-4.5 points of pass share.
- **Condition 2 is met by every rule method**; condition 1 is the open one, by 3-4 points on each week.

### Miss diagnostics of mine_rules_x

Dropped relevant or borderline articles on the tune weeks (any Jev score): 475 sampled, ~6,794 articles (coarse: 565,
~7,542). 92% of that weight is borderline, two thirds of it `summit_visit_investment_no_measure`, which the main
metric does not count. The relevant part alone, aggregated from `results/mine_rules_x_missed.csv` without reading
titles:

| | coarse | mine_rules_x |
|---|---:|---:|
| dropped relevant, sampled / weighted | 103 / 907 | 58 / 533 |
| of which policy / disruption (weighted) | 456 / 450 | 298 / 235 |
| by week, 20260921 / 20260928 (weighted) | 482 / 424 | 317 / 216 |
| top Jev sectors (weighted) | electronics_semis 193, energy_fuel 191, agri_food 149 | electronics_semis 169, agri_food 108, energy_fuel 58 |
| countries most mentioned | United States, China, India, Russia, Ukraine | United States, China, Russia, India, Ukraine |

All but one of the dropped relevant titles sit in the coarse-miss, Jev >= 0.55 stratum (weight ~8.3 each). The rules
took most of the energy and disruption misses; what remains is more policy than disruption and more electronics and
agri-food than energy, the opposite of the 20261005 mix (63 of its 94 coarse-miss relevant titles were disruption, 38
of them attacks on ships and airports).

### Runtime

`layer1` per tune week: coarse 22 s, mine_x 22 s, mine_rules_x 62-70 s, mine_rules_mi_x 65-72 s, mine_rules_wide_x
72 s (limit 600 s); one `eval` run takes 80-180 s and ~5 GB.

## Vocabulary rules (second round)

The second round rewrote the positive rules as pairs of general vocabularies (`layer1_eval/mine_vocab.py`), so that an
event kind the mining week did not show is still caught when its title holds an object word and an action word:

| List | Words | Examples |
|---|---:|---|
| GOODS | 213 | oil, wheat, beef, steel, tungsten, chips, batteries, textiles, imports, cargo |
| ASSETS | 82 | ships, seafarers, ports, canals, airports, railways, checkpoints, pipelines, refineries, plants, mines, farms |
| GOV | 60 | ban, restrict, curb, quota, tariff, levy, sanction, licence, certification, suspend, seize, anti-dumping, subsidy |
| SHOCK | 129 | attack, strike, drone, blaze, hijack, sank, shut, halt, idle, shortage, outage, flood, drought, bird flu, quarantine |
| NATION | 107 | nationality adjectives of countries, plus foreign and overseas; no regions, no bare US / UK / EU |
| LABOUR, LABOUR_ACTION | 22, 11 | unions, workers, bargaining, job cuts x strike, walkout, lockout, deadlock |
| INSTRUMENTS | 77 | single terms: countervailing, CBAM, export licence, trade bloc, critical raw materials, IEA, disease-free, importing |

Rules: goods x gov, goods x shock, assets x shock, assets x gov, assets x casualty (injured, killed), nation x goods,
nation x gov, labour x action, river x levels, instruments. The first cut with full lists and every pair (including
nation x shock) added 22,626 rows on 20261005 for 71 of 94: words that are goods in a trade title and something else
elsewhere brought hundreds of car crashes, drug seizures, house fires and sports titles each (cars, vehicles, phones,
drugs, gold, food, planes, weapons; court, deal, investigation, war, crash). They were taken out, goods were paired
only with supply shocks (not fires or accidents), and nation x shock was dropped (military news). 20261012's frame,
frozen but unlabelled, gives each rule's pass count on a second week; its finds wait for its labels.

| Rule | 20261005 extra | screened yes | relevant found (of 94) | borderline | only this rule finds | 20261012 extra |
|---|---:|---:|---:|---:|---:|---:|
| assets x shock | 1,240 | 59% | 37 | 58 | 19 | 1,213 |
| instruments | 1,286 | 36% | 34 | 18 | 19 | 1,267 |
| goods x shock | 949 | 33% | 16 | 14 | 2 | 955 |
| nation x goods | 714 | 40% | 12 | 10 | 0 | 647 |
| goods x gov | 449 | 49% | 10 | 8 | 2 | 391 |
| nation x gov | 501 | 24% | 10 | 6 | 0 | 539 |
| assets x casualty | 301 | 89% | 9 | 29 | 1 | 159 |
| labour x action | 233 | 34% | 8 | 3 | 7 | 275 |
| assets x gov | 181 | 47% | 4 | 7 | 0 | 249 |
| river x levels | 24 | 25% | 1 | 0 | 1 | 13 |
| **all** | **5,080** | **37%** | **87** | 101 | | **4,998** |

The pass cost is the same on both mining weeks, rule by rule, which is what general vocabularies should give. Three
pairs find nothing of their own on 20261005 (every title they find, another rule finds too); they stay in the full
method for the event kinds a single week cannot show and come out in the lean one.

| Method | Keep | Pass 20261005 | vs coarse | Pass 20261012 | vs coarse | In-sample recall | Coarse-miss relevant found | layer1 per week |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| mine_vocab_x | coarse ∪ all ten rules − exclusions | 60,027 (15.2%) | −1,654 | 59,920 (15.1%) | −3,870 | 99.0% | 87 / 94 | 142 s |
| mine_vocab_lean_x | without assets x gov, nation x goods, nation x gov | 58,932 (14.9%) | −2,749 | 58,880 (14.9%) | −4,910 | 99.0% | 87 / 94 | 98 s |

`DERIVED_FROM` adds 20261012 to coarse's weeks and 20261005, because its frame set the pass-cost column.

### Out of sample

| Method | Main recall 20260921 | 20260928 | Recall minus coarse [95% CI] | Pass share | Kept after Jev / week | Eligible |
|---|---:|---:|---:|---:|---:|:-:|
| coarse | 88.8% | 88.4% | | 15.4% | 14,570 / 12,760 | no |
| mine_rules_x (round 1) | 92.7% | 94.1% | +4.7 pt [3.5, 6.3] | 14.7% | 15,231 / 13,709 | no |
| **mine_vocab_x** | **94.3%** | **94.1%** | **+5.6 pt [4.2, 7.2]** | **14.7%** | 15,488 / 13,792 | no |
| mine_vocab_lean_x | 93.3% | 92.5% | +4.3 pt [3.1, 5.8] | 14.5% | 15,173 / 13,509 | no |

`mine_vocab_x` is now the closest method: the same pass share as `mine_rules_x` with 1.6 points more recall on
20260921 and the same on 20260928, and the largest paired gain over coarse. It drops 50 of the 103 sampled relevant
coarse-miss titles coarse drops (weighted 467 of 907; coarse-miss recovery 49%, against 41% for the round-1 rules);
what it still drops is 224 policy and 243 disruption articles by weight, led by the electronics_semis, energy_fuel
and agri_food sectors. Runtime 138 s per week (limit 600 s); eval 230-310 s.

The lean method answers the question the pairs were built for: the three pairs that found nothing of their own on
20261005 (assets x gov, nation x goods, nation x gov) are worth 1.0 point on 20260921 and 1.6 on 20260928 out of
sample, for 0.2 points of pass share. A pair that fits a mining week no better than its neighbours can still cover
the event kinds that week did not have, so coverage pairs stay in.

Condition 1 is still 3 points short on each week. Of the ten evaluation slots, eight are used.

## Second mining week (20261012)

Labelled with a smaller design (README, Label designs): 25,000 of its 60,000 frozen coarse-miss rows screened, every
yes fully labelled, no coarse-hit labels, Opus 5.5 at effort high for both. 1,421 screened yes (5.7%, 20261005: 6.3%);
27 relevant (18 disruption, 9 policy), 217 borderline, 1,177 none. Each title stands for 13.3 articles, so the week
has about 359 relevant coarse-miss articles in the screened-yes stratum (20261005: 522). Repeat-batch agreement 91%,
kappa 0.75.

**How much of 20261012's coarse-miss relevant mine_vocab_x finds: 14 of 27, 52% (95% CI 32-71%), about 186 of 359
articles.** The round-1 rules (`mine_rules`) find 12 (44%). On 20261005, the week both were written from, they find
87 and 86 of 94. Only 27 titles stand behind each 20261012 number, so one title moves it by 3.7 points.

### Rule by rule, both weeks

Finds = relevant coarse-miss titles the rule passes; own = those no other rule passes; expected = the 20261005 share
applied to 27. Extra = rows the rule adds outside coarse over the whole frame (exact; 20261012 counts were known
before its labels).

| Rule | Finds 10/05 (of 94) | Own | Finds 10/12 (of 27) | Own | Expected 10/12 | Fisher p | Extra 10/05 | Extra 10/12 | Flag |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| assets_x_shock | 37 | 19 | 5 | 3 | 10.6 | 0.07 | 1,240 | 1,213 | |
| instruments | 34 | 19 | 4 | 2 | 9.8 | 0.04 | 1,286 | 1,267 | share differs |
| goods_x_shock | 16 | 2 | 0 | 0 | 4.6 | 0.02 | 949 | 955 | **>= 3 on 10/05, <= 1 on 10/12** |
| nation_x_goods | 12 | 0 | 5 | 1 | 3.4 | 0.53 | 714 | 647 | |
| goods_x_gov | 10 | 2 | 2 | 0 | 2.9 | 1.00 | 449 | 391 | |
| nation_x_gov | 10 | 0 | 3 | 0 | 2.9 | 1.00 | 501 | 539 | |
| assets_x_casualty | 9 | 1 | 1 | 0 | 2.6 | 0.46 | 301 | 159 | **>= 3 on 10/05, <= 1 on 10/12** |
| labour_x_action | 8 | 7 | 1 | 1 | 2.3 | 0.68 | 233 | 275 | **>= 3 on 10/05, <= 1 on 10/12** |
| assets_x_gov | 4 | 0 | 2 | 0 | 1.1 | 0.61 | 181 | 249 | |
| river_x_levels | 1 | 1 | 0 | 0 | 0.3 | 1.00 | 24 | 13 | |

**Noise.** With 27 titles a rule that found k of 94 is expected to find k x 0.29 here, so most rules are expected to
find 1-3 and finding 0 or 1 is unremarkable (labour_x_action, assets_x_casualty: p 0.5-0.7). Ten rules are tested, so
one p below 0.05 is expected by chance; goods_x_shock (16 -> 0, p = 0.02) and instruments (34 -> 4, p = 0.04) are the
only ones that differ, and neither survives a correction for ten tests (0.2, 0.4). Both are what one week's events
would produce: 20261005's 16 goods-and-shock titles were strikes on oil sites and plants (5), shortages of memory,
coal, fruit and seafood (5), plants halted or burnt, animal disease and failed rains, a mix 20261012 did not repeat; its
34 instrument titles were spread over many measures, three of them the same critical raw materials selection. The
pass cost of every rule is the same on both weeks. Nothing is dropped on this evidence; the pairs that found nothing
of their own on 20261005 earned 1-1.6 points out of sample on the tune weeks.

### Event kinds 20261012 has that the rules missed

The 13 relevant titles no rule finds (9 disruption, 4 policy) fall into these kinds:

| Kind | Titles | Why no rule fired |
|---|---:|---|
| accident at a freight link (rail tunnel crash) | 3, one event | no tunnel, crash or hurt in the lists |
| attacks named by an energy ministry or company (and a market move on one) | 2 | the asset is named only by the company |
| commodity price move explained by an event (oil after an energy ceasefire, memory chip costs) | 2 | no price verb in the lists (removed with the noisy goods words) |
| transport strike ended | 1 | "train" not in LABOUR; "strike finally over" |
| weak catch of a traded fish | 1 | no catch / weak pair |
| goods deliveries halted | 1 | "goods" left out of GOODS as too ambiguous |
| cross-border power sales resumed | 1 | "power sales" not in the energy-flow phrase |
| border to open | 1 | "border" alone not in ASSETS |
| rules tightened on a traded substance | 1 | no tighten / substances |

### Round 3: mine_vocab2_x

`layer1_eval/mine_vocab2.py` adds one rule per kind (mine_vocab itself unchanged). Each is cheap, and none finds a
20261005 title: their benefit is measured only on the week they were written from (in-sample), and the tune weeks are
the first out-of-sample test. One candidate was left out: "energy ceasefire / truce" (82 and 111 rows) names that
week's event.

| Addition | Extra 10/05 | Extra 10/12 | Finds 10/12 |
|---|---:|---:|---:|
| link_accident (tunnel, rail line, port, bridge x crash, collide, derail, hurt, injured) | 62 | 84 | 3 |
| commodity_price (oil, wheat, copper, chips ... x soar, plunge, falls, record high ...) | 110 | 103 | 2 |
| transport_strike (rail / port / truckers strike; strike over, called off) | 43 | 47 | 1 |
| output_weak (catch, harvest, output, supply x weak, poor, low, decline) | 96 | 74 | 1 |
| goods_flow (goods delivery, cargo flows, fuel entry ...) | 61 | 60 | 1 |
| energy_trade (power / gas / LNG sales, purchases, deals) | 19 | 16 | 1 |
| border_open_close (border(s) open / reopen / closed / shut) | 24 | 33 | 1 |
| rules_tightened (tighten / ease / lift ... rules / restrictions on) | 52 | 27 | 1 |
| energy_actor_attack (energy ministry / oil company x attack, drone, missile) | 1 | 1 | 1 |
| **all nine** | **466** | **445** | **12** |

`mine_vocab2_x` = coarse ∪ mine_vocab rules ∪ the nine − exclusions: pass 60,483 (15.3%) on 20261005 and 60,355
(15.2%) on 20261012, both below coarse; 87 of 94 and 26 of 27 coarse-miss relevant titles found (the second
in-sample); no relevant title lost to the exclusions on either week. layer1 150 s per week.

### Out of sample

| Method | Main recall 20260921 | 20260928 | Recall minus coarse [95% CI] | Pass share | Kept after Jev / week | Eligible |
|---|---:|---:|---:|---:|---:|:-:|
| coarse | 88.8% | 88.4% | | 15.4% | 14,570 / 12,760 | no |
| mine_vocab_x | 94.3% | 94.1% | +5.6 pt [4.2, 7.2] | 14.7% | 15,488 / 13,792 | no |
| **mine_vocab2_x** | **94.3%** | **94.1%** | **+5.6 pt [4.2, 7.2]** | **14.9%** | 15,512 / 13,858 | no |

**The nine additions find nothing on the tune weeks.** mine_vocab2_x drops exactly the same 50 sampled relevant
coarse-miss titles as mine_vocab_x (weighted 467) and passes 0.2 points more. Written from 13 titles that were mostly
one event each (three reports of one tunnel crash, two of one attack), they described those events more than kinds
of event, and the tune weeks did not have them.

What the second week does show is that a mining week predicts the tune weeks. mine_vocab's rules, written from
20261005 and never fitted to 20261012's labels, find 52% of 20261012's coarse-miss relevant titles; on the tune
weeks they find 49% (weighted, 440 of 907). Both are far below the 93% they reach on 20261005 itself.

Runtime 150 s per week; eval 333 s. Nine of the ten evaluation slots are used.

## Threshold moved to 0.94 (2026-10-28)

After the second mining week, condition 1 was set to a main recall >= 0.94 on both tune weeks (0.97 before) and the
working limit of ten evaluations was dropped; every other rule stands (README, Selection). `leaderboard` re-checks
every stored result against the current threshold and rewrites the ones it moves. Under it `mine_vocab_x` (94.3% /
94.1%, +5.6 pt over coarse, pass share 14.7%) is eligible and the winner; `mine_vocab2_x` is eligible too, at 14.9%.
The tables above keep the eligibility of their time.

## Slimming coarse

With the vocabulary rules and the exclusions in place, which parts of coarse still earn their pass? Coarse is
`ours_rule` (English titles with a STRONG or WEAK theme in `Themes`, or a LOOSE_KW or EXTRA_KW word in the title) OR
`cqiao` (a CQIAO theme in `V2Themes`, any language) OR `disruption_kw` (DISRUPTION_KW on the title plus URL words).
On 20261005 each component was scored on what it passes alone: the rows no other component, no vocabulary rule and
no exclusion touches ("own rows"), and the labelled coarse-hit titles among them ("own finds"; 1,500 coarse-hit
titles labelled, 82 relevant and 150 borderline, weight 41.1 each). STRICT_KW belongs to `haolin`, not to coarse,
and is listed for reference. The decision rule was written into the README before any slim method was evaluated: a
keyword list with no own find is dropped; the theme lists are merged into one table, never dropped; a slim method
replaces `mine_vocab_x` only when its main recall on each tune week is within 0.5 points of `mine_vocab_x`'s and it
is eligible.

| Component | Pass after exclusions, 20261005 / 20261012 | Own rows, 20261005 / 20261012 | Of its rows, also passed by a vocabulary rule | Finds of 82 | Own finds (weighted) | Own borderline |
|---|---:|---:|---:|---:|---:|---:|
| STRONG themes | 5,269 / 5,167 | 189 / 216 | 12% | 17 | 0 | 0 |
| WEAK themes | 34,375 / 36,090 | 1,634 / 1,631 | 8% | 54 | 0 | 1 |
| CQIAO themes | 37,672 / 39,556 | 3,437 / 3,541 | 8% | 57 | 0 | 5 |
| LOOSE_KW | 2,930 / 3,316 | 800 / 783 | 38% | 25 | 1 (41) | 1 |
| EXTRA_KW | 427 / 678 | 66 / 54 | 42% | 7 | 0 | 0 |
| DISRUPTION_KW | 18,764 / 16,746 | 10,959 / 9,374 | 24% | 55 | 5 (206) | 46 |
| STRICT_KW (not in coarse) | 504 / 611 | 1 / 0 | 46% | 4 | 0 | 0 |

- One own find is one coarse-hit relevant title: 41 articles, 1.06 points of the week's 3,894 weighted relevant
  articles. Zero own finds of 82 leaves room for up to 3.6% of the coarse-hit relevant articles (one-sided 95%), so
  a zero here means "no evidence of", not "none".
- **EXTRA_KW** is the only keyword list with no own find: 66 own rows a week; 42% of its rows also pass a
  vocabulary rule, the rest a theme or LOOSE_KW. It is dropped.
- **LOOSE_KW** keeps one title of its own ("GST reforms: 38,700 exporters to get faster refunds, wider access to
  input tax credits", a policy headline whose only trade word is "exporters"). It stays.
- **DISRUPTION_KW** is where coarse's pass is: 10,959 own rows a week, 18% of coarse, holding 5 relevant and 46
  borderline titles among 233 labelled (2% and 20%; the borderline ones are fuel-price and hurricane news). The five
  relevant titles each come from a different term (strait and Houthis, crude, El Niño and coffee, shipping, diesel).
  Term by term, its 75 terms share the 233 labelled own rows, about three each: no term can be judged on its own
  finds, and trimming the list to the terms that found the five would be fitting to five titles. The list stays whole.
- The **three theme lists** have no own find each. As a group they pass 32,274 rows a week that nothing else passes
  (half of coarse's pass), holding 4 relevant and 46 borderline titles among 781 labelled (0.5% and 6%). Under the
  rule they are merged, not dropped: the one table holds their 24 distinct themes and reads `Themes` for any
  language. On the mining weeks it covers the same rows as the three lists did (+6 non-English titles a week).
  `V2Themes` holds the same theme names on about 185 fewer rows a week, so `Themes` is the column; the slim rule
  reads neither `V2Themes` nor `Locations`.

Variants on the mining weeks, all minus the exclusions. Every variant finds the same 87 of 94 coarse-miss relevant
titles, since only the vocabulary rules reach coarse-miss; what differs is the coarse-hit side.

| Variant | Parts | Pass 20261005 | Pass 20261012 | Coarse-hit relevant kept of 82 | Borderline kept of 150 |
|---|---|---:|---:|---:|---:|
| mine_vocab_x | coarse ∪ vocab | 60,027 (15.2%) | 59,920 (15.1%) | 82 | 150 |
| **slim_x** | themes ∪ LOOSE_KW ∪ DISRUPTION_KW ∪ vocab (EXTRA_KW dropped, themes merged) | 59,965 (15.2%) | 59,875 (15.1%) | 82 | 150 |
| without LOOSE_KW | themes ∪ DISRUPTION_KW ∪ vocab | 59,026 (15.0%) | 58,904 (14.9%) | 81 | 149 |
| without DISRUPTION_KW | themes ∪ LOOSE_KW ∪ vocab | 48,803 (12.4%) | 50,203 (12.7%) | 77 | 104 |
| themes only | themes ∪ vocab | 47,961 (12.2%) | 49,359 (12.5%) | 75 | 103 |
| slim_nothemes_x (reference) | LOOSE_KW ∪ DISRUPTION_KW ∪ vocab | 27,670 (7.0%) | 26,154 (6.6%) | 78 | 103 |
| vocab only | the vocabulary rules alone | 11,845 (3.0%) | 11,753 (3.0%) | 55 | 33 |

Dropping LOOSE_KW would cost its one own find (1.1 points on 20261005) for 1,000 rows; dropping DISRUPTION_KW five
titles (5.3 points) for 11,000 rows; dropping the themes four titles (4.2 points) for 32,000 rows. None of these is
within the 0.5-point rule, and the second and third are not allowed by it anyway. What is left to slim is EXTRA_KW
and the merge: `slim_x` (`layer1_eval/slim.py`, `methods/slim_x.py`) passes 62 rows fewer than `mine_vocab_x` on
20261005 and 45 fewer on 20261012, with the same labelled titles. Parts: before, three theme lists (31 entries, 24
distinct themes, two columns, an English condition on two of them), three keyword lists and the ten vocabulary rules;
after, one theme table (24), two keyword lists and the ten rules, reading five frame columns instead of seven.
`DERIVED_FROM` does not change (20260921 for DISRUPTION_KW, 20261005 for the analysis and the rules, 20261012 for
the vocabularies; EXTRA_KW's 20261012 was already there). `slim_nothemes_x` (`methods/slim_nothemes_x.py`) is a
reference run only, to put an out-of-sample number on the theme table: it cannot be adopted under the rule.

### Out of sample

| Method | Main recall 20260921 | 20260928 | Recall minus coarse [95% CI] | Pass share | Kept after Jev / week | Eligible (>= 0.94) |
|---|---:|---:|---:|---:|---:|:-:|
| coarse | 88.8% | 88.4% | | 15.4% | 14,570 / 12,760 | no |
| **mine_vocab_x** | **94.3%** | **94.1%** | **+5.6 pt [4.2, 7.2]** | **14.7%** | 15,488 / 13,792 | **yes** |
| slim_x | 93.6% | 94.1% | +5.2 pt [3.7, 6.9] | 14.7% | 15,463 / 13,760 | no |
| slim_nothemes_x (reference) | 84.7% | 87.8% | −2.5 pt [−5.9, 1.0] | 6.4% | 9,894 / 9,313 | no |

**mine_vocab_x stays.** slim_x drops every relevant title mine_vocab_x drops plus one coarse-hit title on 20260921
(sampled weight 29, 0.7 points) that only EXTRA_KW passes, the one list the slim rule removed on the strength of
zero own finds among 82 titles; the 3.6% the bound allowed showed up out of sample as 0.7 points. That is outside
the 0.5-point rule and takes 20260921 below 0.94, while the 62 rows a week it saves are 0.02 points of pass share
and round to the same 14.7%. The reference run prices the theme table: without it recall falls 8.9 points on
20260921 and 6.3 on 20260928 for 8.3 points of pass share, more than the 4.2 points the 20261005 labels showed
(4 own titles of 82). Runtime 131-134 s per week for slim_x, 129 s for the reference; eval about 5 minutes each.

Two things this round settled. Coarse cannot be made much cheaper without paying in recall: its pass sits in the
theme table (32,000 own rows a week, worth 6-9 points out of sample) and in DISRUPTION_KW (11,000, five own finds
of 82), and the redundant part (EXTRA_KW, 66 rows) still held a relevant title a week. And the coarse-hit side of a
mining week (1,500 labels, 82 relevant) is too thin to prune by: a component with no own find there can still cost
0.7 points on a tune week.

## Restructuring mine_vocab_x (2026-10-28)

Before the test week, mine_vocab_x was restructured without changing what it passes, so the method that goes there
is simpler to read but is the one the tune weeks scored:

- **One theme table.** STRONG and WEAK (read from `Themes`, English titles only) and CQIAO_THEMES (read from
  `V2Themes`, any language) are one table of 24 themes (`mine_vocab.THEMES`), read from `Themes` for any language.
  On every frozen week, no row holds a table theme in `V2Themes` that `Themes` lacks; the reverse happens on 182-267
  English rows a week, and all of them hold a STRONG or WEAK theme too, so the merged table passes the same English
  titles.
- **LOOSE_KW and EXTRA_KW in the instrument list.** Both lists are now terms of `mine_vocab.INSTRUMENTS` (the union
  of the three lists, no term dropped; a test checks the terms rebuild each pattern exactly). They are matched on the
  title only, as coarse matched them; the instrument list's own terms still read the URL words too. Matched on the
  URL words as well, they would have passed 39-53 more English titles a week, which a restructuring must not do.
- What is left of coarse is `mine_vocab.base()`: the theme table OR DISRUPTION_KW. mine_vocab_x = base OR the ten
  vocabulary rules, minus the exclusions; it reads four frame columns (title, URL, Themes, source) instead of seven.

Check on the four frozen weeks before the test week, the real `layer1` before and after
([refactor_mine_vocab_x.json](refactor_mine_vocab_x.json)):

| Week | Pass before | Pass after | English gained / lost | Non-English gained / lost | layer1 after |
|---|---:|---:|---:|---:|---:|
| 20260921 | 58,780 | 58,783 | 0 / 0 | 3 / 0 | 131 s |
| 20260928 | 56,875 | 56,881 | 0 / 0 | 6 / 0 | 129 s |
| 20261005 | 60,027 | 60,031 | 0 / 0 | 4 / 0 | 132 s |
| 20261012 | 59,920 | 59,929 | 0 / 0 | 9 / 0 | 158 s |

The 22 non-English rows are all titles with a STRONG or WEAK theme, which coarse read on English titles only; 18 of
them are English headlines from one Greek site whose title suffix ("The Press Project - Ειδήσεις, ...") fails the
English test; none names a trade measure or a supply disruption (the full list is in the JSON). The main metric counts English titles only,
so the tune-week result stands and was not run again. Fingerprint 2885a6a8f5df (tune weeks) became abb84651834f.

mine_vocab_lean_x and mine_vocab2_x use the same `base()`; row by row, on English titles, the theme table plus the
title-matched LOOSE_KW and EXTRA_KW pass exactly what coarse's theme and keyword parts passed on all four weeks, so
their English pass sets do not change either. slim_x keeps the instrument list as it was when it was evaluated
(without LOOSE_KW and EXTRA_KW), so it still drops EXTRA_KW. Their stored results carry the fingerprints from
before the restructuring.

## Test week (20261019)

Run once, 2026-10-29, under the acceptance rule written into README (Final) before the week was sampled. Jev-free
design: 3,000 of 63,301 coarse-hit articles, 30,000 of 336,923 coarse-miss articles screened blind (1,891 yes,
6.3%), every yes and 1,000 of the 28,109 no's fully labelled (2,000 no's in the original design). Screen and labels
by Claude Opus 5.5 subagents at **effort high, not the tune weeks' xhigh**, in batches of 200 and 50. Labels: 5,891
titles, 173 relevant, 529 borderline; 100 titles labelled twice agree 97% (kappa 0.89).

| | mine_vocab_x (abb84651834f) | coarse |
|---|---:|---:|
| Main recall [95% CI] | **96.0%** [93.3, 98.0] | 89.2% |
| Recall minus coarse, paired [95% CI] | **+6.7 pt** [4.0, 9.8] | |
| Pass | 58,955 (14.7%) | 63,301 (15.8%) |
| layer1 runtime | 139 s | |

Both acceptance conditions hold: the paired difference's lower end (4.0 points) is above 0, and the point estimate
(96.0%) is above 0.94. mine_vocab_x drops 12 of the 173 sampled relevant titles (~135 of ~3,334 relevant articles),
all of them in the screened-yes part of coarse-miss; none of the 141 coarse-hit relevant titles is lost to the
exclusions. The conservative lower bound (68.4%) is set almost entirely by the screen-no stratum: 0 relevant in 997
labelled no's still allows up to ~1,166 relevant articles among its 311,935 dropped articles, a bound that 1,000
labels cannot tighten. Run record: [final_runs.jsonl](final_runs.jsonl); full output:
`results/mine_vocab_x.final.md`.

## What next

mine_vocab_x is the winner under the 0.94 threshold: the largest paired gain over coarse (+5.6 pt) at a lower pass
share (14.7% against 15.4%), eligible on both tune weeks, and its slim version was not worth 0.7 points. Title rules
have levelled off at about half of what coarse misses: the round-2 vocabulary pairs reach 94% on both tune weeks,
and a week's own rules add nothing the next week. What is left (50 sampled titles, ~467 articles over the two tune
weeks) is half policy and half disruption, led by electronics_semis, energy_fuel and agri_food, each kind seen once
or twice a week. Closing more from title words alone would take many single-event rules, each paying its pass cost
every week. The mining data holds 121 coarse-miss relevant titles over two weeks, plus 85,000 screened titles; the
35,000 unscreened 20261012 rows and its 3,000 coarse-hit rows are still frozen and unlabelled. mine_vocab_x went to
the sealed test week and met the acceptance rule (above); the summary, its limits and the next step are in
[FINAL.md](FINAL.md).

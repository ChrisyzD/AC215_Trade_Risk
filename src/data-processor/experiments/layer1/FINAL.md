# Layer 1: the final method

`mine_vocab_x` is the layer-1 filter chosen to replace `coarse`, the cheap first step in front of Jev (CLAUDE.md,
main system, step 1). It passed the sealed test week on 2026-10-29 under the acceptance rule written before that week
was sampled ([README.md](README.md), Final). This page covers what it keeps, what it scored, where it falls short,
what to try next, and what production has to preserve. The design history is in [MINE_RULES.md](MINE_RULES.md) and
the evaluation rules in [README.md](README.md).

## What it keeps

```
keep = (theme table  OR  DISRUPTION_KW  OR  any of the ten vocabulary rules)  AND NOT  exclusions
```

It runs on a deduplicated week (see [Going live](#going-live-deduplicate-the-week-then-judge-the-earliest-copy)) and
reads four columns:

- `title`;
- `DocumentIdentifier`, the URL, cut to its last words by `slug`;
- `Themes`, GKG's V1 themes;
- `SourceCommonName`.

No part of the rule requires an English title. How the parts add up on the test week (400,224 articles):

| Step | Articles passed | Running total |
|---|---:|---:|
| Theme table | 50,467 | 50,467 |
| OR DISRUPTION_KW | 15,854 | 62,092 (+11,625) |
| OR the ten vocabulary rules | 12,778 | 68,157 (+6,065) |
| minus the exclusions | −9,202 | **58,955 (14.7%)** |

### Theme table

`mine_vocab.THEMES` is one table of 24 GKG themes. It merges the three lists the old rule used: `STRONG` (13 themes),
`WEAK` (9) and `CQIAO_THEMES` (9). An article passes if its `Themes` field holds any of the 24, whatever the
language. Examples: WB_698_TRADE, SANCTIONS, ECON_TRADE_DISPUTE, WB_167_PORTS, WB_2290_OIL_AND_GAS_EXPORT.

The table is the most expensive part: 32,000-34,600 articles a week pass on it alone. It also earns its place.
Without it (`slim_nothemes_x` compared with `slim_x`), recall falls by 8.9 points on 20260921 and 6.3 points on
20260928.

### DISRUPTION_KW (legacy disruption keyword list)

DISRUPTION_KW comes from the old coarse rule (`jev_lab/inputs.py`). Its 75 terms were written from 20260921 titles,
before the rule that new rules may be written only from the mining weeks. Each term fires on its own anywhere in the
title or URL words, with no second word required:

- chokepoints: Hormuz, Red Sea, Suez, strait, Houthis;
- transport: shipping, freight, tankers, ports, containers;
- fuels: crude, diesel, LNG, gas prices;
- weather: drought, El Niño, hurricanes, floods;
- shock words: shortages, outages, shut, halts, explosion;
- commodities: wheat, coffee, copper, lithium.

It passes 9,000-11,000 articles a week that no other part passes. On 20261005, 233 of those had been labelled: 5 were
relevant and 46 borderline, the borderline ones mostly fuel prices and hurricanes (see
[Next step](#next-step-rewrite-disruption_kw-as-shock--object-pairs)).

### Ten vocabulary rules and five word lists

The rules are in `layer1_eval/mine_vocab.py` and were written from the mining weeks 20261005 and 20261012. They match
case-insensitive whole words in `title || URL words`. A pair rule fires when the text holds an entry from each of its
two lists, in either order. An entry is one regex alternative: `soy(?:a|beans?)?` is one entry.

| List | Entries | Examples |
|---|---:|---|
| GOODS | 178 | oil, wheat, beef, steel, tungsten, chips, batteries, textiles, imports, cargo |
| ASSETS | 73 | ships, seafarers, ports, canals, airports, railways, checkpoints, pipelines, refineries, plants, mines, farms |
| GOV | 57 | ban, restrict, curb, quota, tariff, levy, sanction, licence, certification, suspend, seize, anti-dumping, subsidy |
| SHOCK | 130 | attack, strike, drone, blaze, hijack, sank, shut, halt, idle, shortage, outage, flood, drought, bird flu, quarantine |
| NATION | 105 | nationality adjectives of countries, plus foreign and overseas |

There are also small helper lists:

- LABOUR (22) and LABOUR_ACTION (11);
- RIVER (8) and LEVELS (9);
- CASUALTY (3);
- INSTRUMENTS, 101 single terms that need no pair: 79 written from the mining weeks, plus the old coarse rule's
  LOOSE_KW (14) and EXTRA_KW (8), term by term.

In the table below, "passes" and "beyond" are articles on the test week before the exclusions; "beyond" counts those
the theme table and DISRUPTION_KW do not pass. "Finds" are the relevant coarse-miss titles of 20261005 that the rule
passes, out of 94.

| Rule | Fires on | Passes | Beyond | Finds |
|---|---|---:|---:|---:|
| goods_x_gov | GOODS × GOV | 1,275 | 493 | 10 |
| goods_x_shock | GOODS × SHOCK, without fire, accident, collapse, evacuate | 2,489 | 1,001 | 16 |
| assets_x_shock | ASSETS × SHOCK | 2,251 | 1,072 | 37 |
| assets_x_gov | ASSETS × GOV | 463 | 230 | 4 |
| assets_x_casualty | ASSETS × injured, wounded, killed | 281 | 190 | 9 |
| nation_x_goods | NATION × GOODS | 1,880 | 736 | 12 |
| nation_x_gov | NATION × GOV | 1,161 | 572 | 10 |
| labour_x_action | LABOUR × LABOUR_ACTION | 401 | 294 | 8 |
| river_x_levels | RIVER × LEVELS | 46 | 23 | 1 |
| instruments | any INSTRUMENTS term; the mining-week terms also on URL words, LOOSE_KW and EXTRA_KW on the title only | 6,083 | 2,485 | 34 |
| **all ten** | | **12,778** | **6,065** | **87** |

Two design choices limit noise:

- **Ambiguous goods are left out.** Words that are goods in a trade headline and something else elsewhere (cars,
  phones, drugs, gold, food, planes, weapons) pulled in hundreds of crashes, seizures and sports titles each.
- **No names.** The rules use no event, place, company or person name.

Three pairs (assets_x_gov, nation_x_goods, nation_x_gov) found nothing of their own on 20261005. They stay because
out of sample they add 1.0 point of recall on 20260921 and 1.6 on 20260928.

### Exclusions

The exclusions are subtracted last: five title patterns (`mine_rules.EXCLUDE`) and one list of 14 sources
(`EXCLUDE_SOURCES`).

| Exclusion | What it removes |
|---|---|
| ticker | `(NYSE:ABC)`-style tickers in the title, the format of auto-generated stock notes (a news site's `(ABC:NYSE)` is kept) |
| stock_note | "Shares Bought by", "Short Interest", "Price Target", "Form 8.3", ... |
| sports | leagues, player positions, transfer windows, "traded to" |
| lifestyle | recipes, horoscopes, reviews, films, celebrities |
| junk_title | "Page A1 \|", "Tag:", "Terms & Conditions", file names |
| sources | the MarketBeat network (themarketsdaily.com, tickerreport.com, ...) |

They remove 9,202 articles on the test week and have never removed a labelled relevant title:

- `mine_x` (coarse minus the exclusions) has exactly coarse's recall on both tune weeks;
- none of the test week's 141 coarse-hit relevant titles is excluded.

### Code and versions

- **Method:** `layer1_eval/methods/mine_vocab_x.py`, which calls `mine_vocab.keep(frame, exclude=True)`.
- **Shared code:**
  - `mine_vocab.py`: the lists, the rules, the theme table, `base`, `keep`;
  - `mine_rules.py`: the exclusions and `text`;
  - `rules.py`: the old theme lists, `has_theme`, title cleaning, the dedupe key;
  - `jev_lab/inputs.py`: `DISRUPTION_KW` and `slug`.
- **Fingerprint:** `abb84651834f` on the test week. The tune-week result carries `2885a6a8f5df`, the same rule
  before the restructuring of 2026-10-28. The two versions pass the same English titles on four frozen weeks, plus
  3-9 more non-English titles a week after the restructuring.
- **`DERIVED_FROM`:** 20260921 (through DISRUPTION_KW), 20261005 and 20261012.

## Results

The main metric is recall against every article labelled `relevant` (a trade measure or a supply disruption),
counting English titles only, weighted by the sampling design ([README.md](README.md), Metrics). "coarse" is the old
rule. The paired difference compares the two methods on the same bootstrap draws.

| Week | Role | Recall [95% CI] | coarse | Paired difference [95% CI] | Conservative lower bound | Pass (share) | coarse pass | layer1 runtime |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 20260921 | tune; in-sample through DISRUPTION_KW | 94.3% [90.7, 97.0] | 88.8% | +5.6 pt [4.2, 7.2], both tune weeks pooled | 77.9% | 58,780 (15.0%) | 61,148 (15.6%) | 138 s |
| 20260928 | tune; out of sample | 94.1% [91.7, 96.3] | 88.4% | (pooled with 20260921) | 76.5% | 56,875 (14.5%) | 59,789 (15.2%) | 138 s |
| 20261019 | test; out of sample | **96.0%** [93.3, 98.0] | 89.2% | **+6.7 pt** [4.0, 9.8] | 68.4% | 58,955 (14.7%) | 63,301 (15.8%) | 139 s |

- **Acceptance:** both conditions hold on the test week. The paired difference has a lower end of 4.0 points
  (needed: ≥ 0), and the recall point estimate is 96.0% (needed: ≥ 0.94). The run is recorded in
  [final_runs.jsonl](final_runs.jsonl); one of the three final slots is used. Full output:
  `results/mine_vocab_x.final.md`.
- **Runtime:** the `layer1` call on a whole week in one process, not counting frame loading. The limit is 600 s;
  coarse takes 16-22 s.
- **What reaches Jev's fine layer** (tune weeks only, articles with Jev ≥ 0.55, estimated): 15,488 and 13,792 a week,
  against coarse's 14,570 and 12,760. It sends more of what Jev keeps while passing less overall.

## Known limitations

### Title rules level off at about 94-96%

Every rule reads only the title and the URL words. The theme table reads GKG's themes, which GDELT derives from the
body, but layer 1 fetches no article text.

Each round of title rules gained less out of sample than in sample:

- the vocabulary rules find 87 of the 94 relevant coarse-miss titles on 20261005, the week they were written from,
  but only about half on the following weeks (52% on 20261012, 49% on the tune weeks);
- nine extra rules written for 20261012's misses (`mine_vocab2_x`) found nothing on the tune weeks.

What remains is spread over many kinds of event, each seen once or twice a week. Closing that gap with title words
would take one rule per event, and each rule pays its pass cost every week.

### What is still missed

- **Tune weeks.** 50 sampled relevant titles, about 467 articles over the two weeks, nearly all in coarse-miss with
  Jev ≥ 0.55. By weight, 224 are policy and 243 disruption. The leading sectors are electronics_semis, energy_fuel
  and agri_food. These figures were aggregated without reading the titles.
- **20261012, a mining week.** 13 relevant coarse-miss titles that no rule finds:
  - an accident at a freight link (a rail tunnel crash);
  - attacks named only by an energy company or ministry;
  - commodity price moves explained by an event;
  - a transport strike ending;
  - a weak catch of a traded fish;
  - goods deliveries halted;
  - cross-border power sales resumed;
  - a border about to open;
  - rules tightened on a traded substance.
- **Test week.** 12 sampled relevant titles, about 135 articles (each title stands for 11.2). All are in the
  coarse-miss stratum that the screen called yes; 8 are disruption and 4 policy.

| Kind | Titles | Why no rule fired |
|---|---:|---|
| A supply or price move of a good the lists lack, or told with a verb they lack: fishmeal prices rising as inventories fall, a maple syrup reserve running dry, haze cutting vegetable supply, coal production slumping | 4 | fishmeal, maple syrup and vegetables are not in GOODS; decline, slump, haze and running dry are not in SHOCK |
| An airport reopening with limited capacity (one event, two titles) | 2 | airport is in ASSETS, but reopen and limited capacity are not shocks |
| Border crossings or border traffic closed or suspended, without the words "border crossing" | 2 | "crossings" alone and "border traffic" are not in ASSETS |
| A truckers' protest emptying shop shelves | 1 | protest is in neither SHOCK nor LABOUR_ACTION |
| A measure named only indirectly: a federal rule on importing prescription drugs, threats against a named aircraft maker dropped, imports failing safety tests at a border | 3 | drugs was left out of GOODS (because of drug seizures); threats, a company name and safety tests are not measure words |

The test week matches the tune weeks: no kind dominates, and most kinds are a single event. These titles were read
for this report on 2026-10-29, after the week's only final run. A method written from now on should be tested on a
new sealed week rather than on 20261019's two unused final slots.

### Only one tune week is out of sample

20260921 is in `DERIVED_FROM` because DISRUPTION_KW, inherited from coarse, was written from its titles. That leaves
20260928 as the only out-of-sample tune week, and the test week as the second out-of-sample week overall.

- The two tune weeks agree within 0.2 points, so the in-sample part does not appear to inflate 20260921.
- All the evidence comes from five consecutive weeks (20260921 to 20261025). Seasonal news has not been tested:
  harvests, the hurricane season, year-end trade deals.

### Labels came from different effort settings

All labels are blind, title-only labels from Claude Opus 5.5 subagents, but the reasoning effort differs between
rounds:

| Round | Weeks | Screen | Full labels | Same title labelled twice: agreement (κ) |
|---|---|---|---|---|
| Tune, rounds 1-3 | 20260921, 20260928 | none | xhigh, batches of 50 | 99% (0.95), 100% (1.00), 95% (0.78) |
| Mining | 20261005 | xhigh | high, batches of 100 | 92% (0.70) |
| Mining | 20261012 | high | high, batches of 100 | 91% (0.75) |
| Test | 20261019 | high | high, batches of 50 | 97% (0.89) |

Tune-week recall was measured against xhigh labels and test-week recall against high labels. What this does and does
not affect:

- The paired difference against coarse uses one week and one label set for both methods, so the effort setting does
  not bias it.
- The test week's repeat agreement is not lower than the tune rounds'.
- The screen was not re-checked at high. The screen check on the tune weeks, where all 361 relevant titles were
  screened yes, predates the effort record.

### The conservative lower bound is low

The bound is 68.4% on the test week and 76.5-77.9% on the tune weeks. It sets every label stratum, at once, to the
97.5% Clopper-Pearson upper limit of the relevant articles the method drops there.

It is driven by large strata with few labels, not by observed misses:

- **Test week.** The coarse-miss screen-no stratum has 311,935 dropped articles. 997 of them were labelled and none
  was relevant, which still allows up to about 1,166 relevant articles: a third of the week's estimated 3,334.
- **Fewer labels than planned.** That stratum got 1,000 labels instead of the planned 2,000, a cut made before
  sampling to save labelling. At 2,000 its limit would have been about half as large.
- **Tune weeks.** The low-Jev coarse-miss strata (5,000 and 3,000 labels for about 200,000 and 90,000 articles) allow
  about 150 and 110 a week.

The acceptance rule uses the point estimate and the paired interval, not this bound. Tightening it needs more labels
in the screen-no stratum: 0 relevant in 5,000 would allow about 230 articles.

### English titles marked as non-English

`looks_english` (at least 90% of letters ASCII) runs on the whole title, site name included. An English headline that
ends in a non-Latin site name fails it:

- "... - The Press Project - Ειδήσεις, Αναλύσεις, ..." (thepressproject.gr);
- "... – الشروق أونلاين" (echoroukonline.com);
- "... – MACAU DAILY TIMES 澳門每日時報" (macaudailytimes.com.mo);
- cyprusnews.eu job ads ending in a Greek place name.

69-116 titles a week (out of 870-980 non-English ones, 0.02-0.03% of the frame) are English once the suffix is
removed. This has two effects:

- The main metric counts English titles only, so these titles are outside the recall reference.
- The old coarse rule read STRONG, WEAK, LOOSE_KW and EXTRA_KW on English titles only, so it missed them.
  `mine_vocab_x` has no English test. Most of the 22 non-English titles the restructuring added over four weeks are of
  this kind, 18 of them from thepressproject.gr.

Fix: run the test on the title with `SUFFIX` and `PREFIX` stripped, as `dedupe_key` already does. Only new frames
would change; the frozen ones stay as they are.

### The reference counts disruption

The `relevant` label covers supply disruptions as well as trade measures: port strikes, attacks on ships, failed
harvests. On 20261005, 63 of the 94 relevant titles that coarse missed were disruption, and the vocabulary rules were
written to find them. Whether disruption belongs in the product is still open (CLAUDE.md). If it is dropped, layer 1
could drop DISRUPTION_KW and the shock pairs, and it would have to be scored again against a policy-only reference.

## Next step: rewrite DISRUPTION_KW as shock × object pairs

DISRUPTION_KW is the only part of the method that still fires on a single generic word. Most of its terms name either
an object (shipping, ports, tankers, crude, diesel, wheat, copper, semiconductors) or a shock (shortages, outages,
shut, halts, explosion, floods), each with nothing else required. So it passes any title about fuel prices, a port
operator's earnings or a hurricane forecast. It passes 9,000-11,000 articles a week that nothing else does (2.3-2.8%
of the frame), and on 20261005 only 5 relevant and 46 borderline titles were among the 233 labelled.

The rewrite would put it in the vocabulary rules' form:

- **Objects and shocks go into the lists.** Its objects join GOODS and ASSETS (most are there already) and its shocks
  join SHOCK, so the existing goods × shock and assets × shock pairs cover them.
- **Single terms only where the term is a disruption by itself.** Examples: blockade, supply shock, chips shortage.
  The chokepoint names (Hormuz, Red Sea, Bab al-Mandab, Suez, Panama Canal) are paired with SHOCK or GOV instead of
  firing alone.
- **DISRUPTION_KW leaves `base()`.**

Evaluate it the way the slimming of coarse was evaluated:

1. On the mining weeks first. The five relevant titles that only DISRUPTION_KW passes came from strait and Houthis,
   crude, El Niño and coffee, shipping, and diesel; the rewrite must keep them.
2. Then on both tune weeks. Adopt it only if its recall on each week is at most 0.5 points below mine_vocab_x's.

The potential saving is up to about 11,000 articles a week, roughly 2.5 points of pass share. Because the test week's
misses have now been read, confirm the rewrite on a new sealed week.

## Going live: deduplicate the week, then judge the earliest copy

Every number on this page is measured on a frame built as follows (`layer1_eval/frame.py`, the same procedure as
`dev/week2_sample.py`):

1. **Clean the titles.** Unescape HTML entities and drop rows with an empty title.
2. **Key each article** by `dedupe_key(title)`: the site suffix (" - Site Name") and tag prefix ("UPDATE:") are
   stripped, the text lower-cased, and punctuation collapsed.
3. **Keep the earliest copy.** Across the whole calendar week (Monday 00:00 to Sunday 23:45 UTC), sort by
   `crawl_time` (stable sort) and keep the first article of each key, with its own fields. Other copies' Themes, URLs
   or sources are not merged into it.
4. **Judge only those first copies** with the rule.

Production has to keep this order, for two reasons:

- **Judging every copy passes more.** If the rule ran on every copy and kept a story whenever any copy passed, one
  syndicated copy carrying a table theme would be enough. That passes more stories than were measured.
- **A shorter window passes stories twice.** Deduplicating within a window shorter than the week would pass the same
  story again each time it reappears. The 14.7% pass share counts each story once a week.

A daily job gives the same result under one condition. Each run deduplicates the week to date (Monday 00:00 UTC to
the end of its own window) and judges only stories whose first copy falls inside its window. A story first seen on an
earlier day was already judged that day, on the same copy.

- **Point-in-time:** each run uses only data available at its time.
- **Same pass set:** together, the daily outputs equal the whole-week frame, as long as the 15-minute batches arrive
  in order. A late backfill of an earlier batch can change which copy is first; reprocess the week when that happens.

The processor runs it this way (`processor layer1`, [src/data-processor/README.md](../../README.md)). Its daily outputs
for 20261019 and 20260928 match `mine_vocab_x` on the frozen frames article for article (58,955 and 56,881).

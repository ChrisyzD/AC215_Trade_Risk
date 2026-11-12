# Question sets under evaluation

Each set is a module in `src/trade_risk_processor/jev_lab/questions/`. Sets that share `QUESTIONS` and `INPUTS` share
a fingerprint and every cached answer, so a new `score()` is free. Results: `results/<set>.md` (tune weeks),
`results/<set>.w20261005.md` (design week).

| Set | Fingerprint | What changes | Targets | Status |
|---|---|---|---|---|
| `v2_scope` | `5dcdcfe96ff5` | The frozen baseline: category (policy / disruption / none) + trade_effect, score = max(1 − P(none), P(trade_effect)); 5 tag questions. | — | first baseline |
| `v2_mean` | `5dcdcfe96ff5` | Same questions; score = mean of the two parts. | Articles kept on trade_effect alone while category says none: market and exchange-rate moves, trade statistics, company deals, enforcement, war news with no goods named (65% of the none v2_scope kept at 0.55 on 10/05). | zero calls; baseline from step 1; **the production set** (step 5) |
| `v2_geo` | `5dcdcfe96ff5` | Same questions; score = geometric mean. | As v2_mean, harder on a near-zero part. | zero calls; not different from v2_mean |
| `v3_gate` | `fa76705745fb` | v2_scope's questions + `goods_flow`, a Noul with structured true / false criteria: does the article name a current effect on cross-border goods (instrument + goods or partner, a government's or major buyer's purchase or import halt, or asset + goods)? Score = mean(1 − P(none), P(trade_effect), gate). | What v2's disruption and policy options let through with no goods flow: storm forecasts and tracking, strikes on military targets, passenger airports and grids, domestic-only rules, company news, enforcement; the same kinds among borderline. | run on 10/05: no gain over v2_mean at the working points; the gate says no to half of the relevant |
| `v3_background` | `7724903a7117` | category rewritten with four options (policy / disruption / **background** / none), each a dict {what, not_for, examples}; `background` takes the label guide's borderline kinds. Other questions verbatim. Score = mean(P(policy) + P(disruption), P(trade_effect)). | Borderline as a whole (a third of what v2_scope keeps at recall 0.95): summits and visits with no measure, price moves with no event, opinion, intentions, bare statistics. | run on 10/05: catches 82% of fuel-price and 73% of summit borderline, but moves 13% of relevant to background / none; no gain at the working points |
| `v3_background_themes` | `f1e205f691fb` | v3_background + the GDELT GKG themes in the state (`themes`, up to 20 codes), and the category question pointing at them. | The same as v3_background; the paired difference between the two is what the themes add when the headline is unclear. | run on 10/05: worse; themes make Jev call 18% of the none `background` and keep more none at the 15% budget |
| `v3_gate_half` | `fa76705745fb` | v3_gate's questions (no calls); score = mean(mean(1 − P(none), P(trade_effect)), goods_flow): the gate weighs as much as the whole v2 part. | As v3_gate, as a re-ordering of the kept set rather than a gate. | best of round 2 on 10/05; on the tune weeks beats v2_mean (rule 2, weak), loses to v4 |
| `v4` | `bb099da511b2` | Four-way category whose `background` holds analysis, statistics and forecasts only when no named measure or current event is behind them; `trade_effect` with structured true / false criteria; `goods_flow` from v3_gate verbatim; tag questions verbatim. Score = mean((P(policy) + P(disruption) + P(trade_effect)) / 2, goods_flow). | The none that trade_effect let in on 10/05 (market and company news, bare statistics, attacks on cities and airports told through casualties, enforcement, domestic rules, disease and weather) and the relevant that v3_background put in `background`. | passed rule 1 on 10/05; chosen by rule 2 on the tune weeks (weak preference); question set of step 4, not adopted for production (step 5); its trade_effect criteria and `background` option are the starting point for later work |
| `v4_nogate` | `bb099da511b2` | v4's answers scored without goods_flow: (P(policy) + P(disruption) + P(trade_effect)) / 2. | What the new criteria do alone. | declared a diagnostic before any result; better than v4 on the tune weeks; chosen by the user after the tune-week results (step 4); not adopted (step 5) |
| `v4_prod` | `74baebdd088e` | v4's questions without goods_flow (inputs and every other question verbatim); score and tags as v4_nogate's. | Production: no call pays for a question the score ignores. | subset check passed (step 4); passed the test-week acceptance but not adopted for production (step 5) |

## Step 1: v2_mean and v2_geo on the tune weeks (zero calls, full retention)

| Set | recall 0.95: threshold, kept share | recall 0.98: kept share | 15% budget: recall | 20% budget: recall |
|---|---|---|---|---|
| v2_scope | 0.780, 11.8% | 20.1% | 96.7% | 97.8% |
| v2_mean | 0.605, 12.5% (recall 96.5%; the next step falls below 0.95) | 14.5% | 98.3% | 99.0% |
| v2_geo | 0.604, 12.0% | 15.6% | 97.7% | 99.0% |

Paired (same draws): v2_mean − v2_scope recall at the 15% budget +1.6 pt [+0.3, +3.4], at 20% +1.2 pt [+0.2, +2.5];
retention at recall 0.98 −5.6 pt [−8.2, +1.4]. v2_geo − v2_mean at 15% −0.7 pt [−2.0, +0.2], at 20% 0.0; retention at
recall 0.95 −0.5 pt [−0.5, +1.4]. On the design week v2_mean keeps 8.9% at recall 0.95 against v2_scope's 11.2%
(−2.3 pt [−7.6, −0.1]) and reaches 98.5% recall under the 15% budget against 96.3% (+2.2 pt [+0.5, +4.6]). The two
means do not differ; the mean is the simpler rule.

## Step 2: the new sets on the design week 20261005 (sample retention)

Baseline v2_mean: kept 8.9% at recall 0.95 (kept relevant / borderline / none 62 / 32 / 6%), recall 98.5% under the 15%
budget (41 / 35 / 23), 98.6% under 20%, kept 12.8% at recall 0.98.

| Set | kept at recall 0.95 | recall at 15% | recall at 20% | kept at 0.98 | kept r / b / n at 15% | vs v2_mean (paired) |
|---|---|---|---|---|---|---|
| v3_gate | 9.6% (60 / 31 / 9) | 98.6% | 98.8% | 11.8% | 42 / 35 / 23 | recall at 15% +0.1 pt [−0.1, +0.7]; retention at 0.95 +0.7 pt [−2.1, +0.8] |
| **v3_gate_half** | **8.2%** (67 / 26 / 6) | **98.8%** | **98.9%** | **11.0%** | 43 / 34 / 23 | recall at 15% +0.3 pt [0.0, +0.9], at 20% +0.3 pt [0.0, +0.6]; retention at 0.95 −0.7 pt [−3.8, +1.2], at 0.98 −1.9 pt [−6.8, +0.9] |
| v3_background | 9.5% (60 / 26 / 14) | 98.2% | 98.8% | 12.8% | 41 / 32 / 27 | recall at 15% −0.3 pt [−0.8, +0.3] |
| v3_background_themes | 10.6% (54 / 26 / 20) | 98.2% | 98.9% | 13.0% | 39 / 29 / 32 | recall at 15% −0.3 pt; vs v3_background 0.0 pt [−0.5, +0.7], none kept at 15% 32% vs 27% |

What the answers show (titles read: design week):

- **goods_flow is too strict to gate.** It is below 0.5 on 103 of 168 relevant rows (53% weighted): threats
  (a strait to be closed), trade talks at an impasse, strike authorisation votes, a new sanctions round, reserve
  releases, analysis of a current disruption. It is below 0.5 on 95-100% of the borderline and none rows, so as half
  of the score it moves borderline out of the kept set at matched recall (26% vs 32% at recall 0.95) without a
  recall cost. Rows it drops at the 15% budget that v2_mean keeps: none.
- **The four-way category does what it was written to do on borderline** (fuel_price 82% and summit 73% tagged
  `background`, `other` 27%) **but also on relevant**: 31 rows, 13% weighted, go to `background` (effect reports and
  statistics of a current event: oil exports back above pre-war levels, a memory shortage to last years, the lowest
  wheat harvest in decades, imports doubling after a measure; project lists under a raw-materials act) or `none`
  (attacks on passenger airports, which the labels themselves split between relevant and borderline). The trade_effect
  term rescues their recall at the 15% budget and at the same time admits the none it always admitted (domestic
  traveller and licensing rules, customs seizures, local plant and farm events, strikes on cities and grids, company
  news, investment screening: trade_effect 0.55-0.85 on all of them). `P(policy) + P(disruption)` alone: recall 95.2%
  at the 15% budget.
- **Themes hurt:** with the GKG codes in the state Jev tags 18% of the none `background` (12% without), and more none
  survives at the 15% budget. Trade and policy codes sit on half of the none that layer 1 passes.
- **Where the leak is:** at the 15% budget every set keeps about 41% relevant, 33% borderline, 25% none, and the
  relevant ceiling there is about 45%. What the sets differ on is the order inside the kept set, visible at recall
  0.95 and 0.98. The none that survives is let in by `trade_effect`, not by `category`.

## Step 3: decision rules, fixed before any step-3 result (2026-10-30)

Written after v3_gate_half was run on the tune weeks and v4's questions were frozen, before either result was looked
at. The user's primary numbers are three: the kept share at recall 0.95 (lower is better), and recall under the 15%
and the 20% retention budgets (higher is better). Recall 0.98 is reported for reference only. Differences are point
estimates of a paired comparison (same bootstrap draws, same retention rows); a number is "worse" only when it is
worse by more than 0.2 pt.

1. **v4 goes to the tune weeks** if, on 20261005 against v3_gate_half, it is better on at least two of the three
   numbers and worse on none. Only v4's own score counts; v4_nogate is a diagnostic.
2. **One set is chosen on the tune weeks** (pooled, sample retention for every set). A candidate (v3_gate_half; v4 if
   rule 1 sent it) replaces v2_mean if it is better than v2_mean on at least two of the three numbers and worse on
   none. If two candidates qualify, the same test decides between them; if neither wins that test, the one with fewer
   tokens per call. If no candidate qualifies, v2_mean stays: it has fewer questions and costs less. The paired 95%
   intervals are reported with the choice; a choice whose intervals all include zero is called a weak preference.
   The user confirms the choice; question-set design closes with it, and the next step is the working point.

## Step 3 results

Calls: v3_gate_half on the tune weeks 26,109 (3,108 tokens each, $2.84); v4 on 10/05 11,995 (4,327 each, $1.82) and on
the tune weeks 26,109 ($3.95). 0 errors left (one 429 rate-limit error, retried). Total $8.61.

**Rule 1, design week 20261005, v4 − v3_gate_half (paired):** kept at recall 0.95 8.0% vs 8.2% (−0.1 pt
[−2.3, +1.6]); recall under the 15% budget 98.8% vs 98.8% (−0.0 pt); under 20% 100.0% vs 98.9% (+1.1 pt [0.0, +3.6]).
Better on two, worse on none: v4 went to the tune weeks. Reference: kept at recall 0.98 10.1% vs 11.0%.

What v4's answers changed on 10/05 (titles read, design week): trade_effect ≥ 0.5 on 1.4% of the none (v3: 15.8%), on
31% of the borderline (64%) and on 98.1% of the relevant (99.0%). Relevant rows tagged `background` or `none` fell from
31 (492 weighted) to 14 (220). goods_flow agrees with v3_gate's on 99.7% of rows. The none v4 still keeps at recall
0.95 come through `category` = disruption: local plant closures, blocked mine expansions, a grain-facility fire.

**Rule 2, tune weeks pooled, sample retention for every set (paired):**

| b − a | kept at recall 0.95 | recall at 15% | recall at 20% | kept at 0.98 (ref.) | rule 2 |
|---|---|---|---|---|---|
| v3_gate_half − v2_mean | 10.7% vs 12.5%: −1.8 pt [−3.0, +0.7] | 98.4% vs 98.3%: +0.1 pt [−0.3, +0.5] | 99.0% vs 99.0%: 0.0 | +0.2 pt [−2.3, +1.6] | better on 2, worse on none: qualifies |
| v4 − v2_mean | 10.6% vs 12.5%: −1.9 pt [−3.1, +0.9] | 98.9% vs 98.3%: +0.6 pt [−0.6, +1.8] | 99.4% vs 99.0%: +0.4 pt [−0.7, +1.5] | −1.4 pt [−9.3, +0.8] | better on 3: qualifies |
| v4 − v3_gate_half | −0.1 pt [−2.1, +1.8] | +0.5 pt [−0.6, +1.6] | +0.4 pt [−0.7, +1.5] | −1.6 pt [−8.8, +1.4] | v4 better on 3 |

**Choice by rule 2: v4** (fingerprint `bb099da511b2`, score as frozen in `v4.py`). Every primary interval includes zero:
a weak preference. v2_mean's kept share at recall 0.95 sits on a step (its threshold reaches 96.5%); v4 reaches 95.5%.

Read with it:

- **Across budgets** v4's recall is above v2_mean's everywhere from 9% to 20% of the pass set (+2.1 pt at 11%, +2.5 pt
  at 12%; intervals include zero). Against v3_gate_half it is lower below 12% (−0.5 to −0.8 pt) and higher above.
- **Composition:** at the same volume v4 keeps less borderline and more none than v2_mean (15% budget: relevant /
  borderline / none 40 / 31 / 29% vs 41 / 36 / 24%). Disruption recall gains most: +1.8 pt [+0.3, +4.0] at 15%.
- **Cost:** 4,327 tokens per call against 2,622 (v2_mean) and 3,108 (v3_gate_half). On a week's ~58,000 layer-1
  passes: about $8.8 against $5.3 and $6.3.
- **v4_nogate** (v4's answers without goods_flow; declared a diagnostic before any result) is better than v4 on the
  tune weeks at every budget (+0.9 pt [0.0, +2.3] at 12%, +1.4 pt [+0.1, +2.5] at 12.5%, +0.1 pt [0.0, +0.5] at 15%)
  and keeps less at recall 0.95 (9.9% vs 10.6%, −0.7 pt [−1.4, +0.3]); on 10/05 it was better at recall 0.95 and
  0.98 and 0.2 pt lower at the 15% budget. Choosing it now would be a choice made on the tune weeks, so its tune-week
  numbers would be optimistic; the sealed test week is where such a choice can be checked. Not adopted by the rule.

## Step 4: the choice, the test-week acceptance, the production set (2026-10-30)

**Question set: v4** (fingerprint `bb099da511b2`), confirmed by the user. Question-set design is closed.

**Scoring: v4_nogate**, (P(policy) + P(disruption) + P(trade_effect)) / 2 on v4's answers, chosen by the user. What
was pre-registered is v4's own score (step 3, rule 2), which includes goods_flow. v4_nogate was declared a diagnostic
before any result and was chosen after the tune-week results had been seen. The prior reason for it: goods_flow was
added in v3 to hold back the none that trade_effect let through, and v4's structured trade_effect removes most of
those (on 10/05 trade_effect ≥ 0.5 on 1.4% of the none, against 15.8% under v3), so once trade_effect was fixed the
gate lost that role; it still holds back relevant articles whose goods_flow is low (v3_gate on 10/05: below 0.5 on
53% of the relevant). Because the choice was made on the tune weeks, v4_nogate's tune-week numbers may be
optimistic. The test week decides.

### Test-week acceptance

Written before the working point is chosen and before the test week is opened.

**At the chosen budget, v4_nogate's recall is not lower than v2_mean's: the paired 95% interval of recall(v4_nogate)
− recall(v2_mean) has an upper bound ≥ 0.**

- Week 20261019, sealed, through `--final`. Since the subset check passed, v4_nogate's score is read on v4_prod's
  answers: the set run there is `v4_prod`, and v4_prod and v2_mean take two of its three slots.
- Entry (user, 2026-11-01): v4_prod has no tune-week result of its own. The test-week gate now also admits a set whose
  passed subset check shows that its answers match those of an evaluated set with the same `score()` (its stand-in,
  here v4_nogate), as long as its questions and inputs are unchanged since the check.
- Budget: **12%** of the test week's pass set (user, 2026-10-31; tune-week threshold about 0.405). Provisional: it may
  change once layer 3's cost is known, and only before the test week is opened.
- Each set's threshold is the smallest that keeps at most the budget share of the test week's pass set (recall at a
  retention budget, as on the tune weeks), on a retention sample of the test week drawn and frozen as the tune weeks'
  were, before either set is run there.
- Recall is against the relevant English articles layer 1 passes on the test week. The interval is `compare`'s paired
  bootstrap (1,000 draws, seed 215), which takes the retention and the label sampling into account.
- Passes: v4_nogate stays the scoring. Fails: v4_nogate is not adopted, and the choice goes back to the user.
- The report gives two views (user, 2026-11-01; `layer2-eval final-report v4_prod --vs v2_mean`):
  1. **Fixed threshold**: each set's tune-week threshold for 12%, applied to the test week as production would: the
     kept share and articles it actually keeps, and the recall. Fixed now, before the test week is opened: v4_prod
     **0.405** (v4_nogate's on the tune weeks, which kept 11.98% at recall 97.9%) and v2_mean **0.620** (its own,
     full retention: kept 11.96% at recall 94.5%).
  2. **Fixed budget**: each set's threshold that keeps 12% on the test week; recall compared, paired. This is the
     acceptance test. The same difference at the other budgets of the working-point table is reported, not tested.
- Which questions answer the test week (user, 2026-10-31): v4_prod's if the subset check below passes, else v4's, and
  production keeps goods_flow too. The calls and their cost are shown to the user before the test week is run.
- Frozen for the test week before any set is run there (2026-11-01): layer 1's pass set, 58,955 articles (54,166
  coarse-hit, 4,789 coarse-miss), and the retention sample, 10,600 rows (an SRS of 10,000 coarse-hit and 600
  coarse-miss rows, seed 215; standard error 0.38 pt at a 25% share). The week has no Jev design, so nothing is
  cached: each set is asked on 12,822 rows (the labelled layer-1-pass rows and the sample), v2_mean about $1.18 and
  v4_prod about $1.72.

### Test-week result (2026-11-01)

Run with the user's go-ahead at the 12% budget: v2_mean and v4_prod, 12,822 calls each, 0 errors, 82.9M tokens,
$2.90. `results/final_report_v4_prod_vs_v2_mean.md`; `results/<set>.final.md`. The test week's labels: 2,726 labelled
English layer-1-pass rows, 161 relevant (97 policy, 64 disruption).

**Acceptance (fixed 12% budget): recall v4_prod − v2_mean = −2.3 pt [−6.1, +1.6] (94.3% vs 96.7%). The upper bound is
≥ 0: passed. By the rule, v4_nogate's scoring (as v4_prod) stays.**

| view | v2_mean | v4_prod | v4_prod − v2_mean |
|---|---|---|---|
| fixed threshold (tune: 0.620 / 0.405): kept share | 10.4% [9.8, 11.0], 6,118 articles | 10.8% [10.2, 11.5], 6,388 | +0.5 pt [0.0, +0.9] |
| fixed threshold: recall (policy / disruption) | 94.7% (97.9 / 89.4) | 93.7% (98.9 / 85.0) | −1.0 pt [−4.9, +3.0] |
| fixed budget 12% (test thresholds 0.565 / 0.360): recall (policy / disruption) | 96.7% (97.9 / 94.7) | 94.3% (98.9 / 86.8) | −2.3 pt [−6.1, +1.6]; disruption −7.9 pt [−15.9, 0.0] |
| kept share at recall 0.95 | 10.7% | 12.5% | (tune weeks: 12.5% vs 9.9%) |

What the test week says beyond the pass:

- **The tune-week gain did not hold.** On the tune weeks v4_nogate beat v2_mean by +3.4 pt [+0.8, +6.0] at 12%. On the
  test week the point estimate is below v2_mean at every budget of the table (−0.3 to −2.3 pt; intervals include zero),
  and at recall 0.95 v4_prod keeps more, not less. The rule tests only that v4_prod is not clearly worse; it is not
  evidence that v4_prod is better.
- **The loss is in disruption.** At 12% v4_prod drops 6 relevant disruption rows that v2_mean keeps (117 weighted) and
  keeps 1 that v2_mean drops (21); policy is level or slightly ahead (+1.1 pt). With 64 disruption rows the interval is
  wide.
- **Thresholds carry over with less volume.** At the tune-week thresholds both sets keep 10.4-10.8% of the test week,
  not 12%, and recall is 94-95%; the budget-matched test-week thresholds are lower (0.565, 0.360).
- **Cost:** v4_prod 3,843 tokens per call, $7.93 for the test week's volume; v2_mean 2,623, $5.41.

### Production set: v4_prod and the subset check

v4_prod asks v4's questions without goods_flow, so production does not pay for a question the score ignores. Its
answers stand in for v4's only if dropping goods_flow leaves the other answers as they were. Jev answers all questions
of a set in one call, so that is not given.

The check (`layer2-eval subset-check v4_prod --ref v4 --thresholds 0.62 0.505 0.405 0.30 0.195`), fixed before it
runs:

- 300 rows of the tune weeks, 150 per week: 50 labelled relevant English layer-1-pass rows, 50 retention-sample rows
  whose v4_nogate score lies in [0.18, 0.65] (between the thresholds of the 20% and the 8% budget), 50 random
  retention-sample rows; seed 219.
- Each row is asked twice: v4_prod, and v4 again. Jev is not deterministic, so v4 asked again is the yardstick. Both
  are compared with v4's cached answers.
- **Consistent** if all three hold: (1) no shift: the 95% interval of the mean score difference, v4_prod minus cache,
  lies within ±0.02; (2) the share of rows whose keep decision flips at one or more of the five working-point
  thresholds is at most v4-again's plus 3 pt; (3) `category` (the choice) and `trade_effect` (the side of 0.5) agree
  with the cache at least as often as v4-again does, less 3 pt. The tag questions (sector, affected, instrument,
  stage, evidence) are reported against the same yardstick; one that agrees more than 5 pt less often than v4-again
  is flagged to the user.
- Consistent: v4_prod is the production set, and its cost per week is measured from these calls. Not consistent:
  production asks v4's questions and scores them as v4_nogate.

**Result (2026-10-31): consistent; v4_prod is the production set and answers the test week.** 600 calls, 0 errors,
$0.086 (`subset_check_v4_prod_vs_v4_s219.json`; answers in `layer2/jev/check/`). All 300 rows:

| | v4_prod vs cache | v4 again vs cache (yardstick) | rule |
|---|---|---|---|
| mean score difference [95% CI] | +0.0004 [−0.0018, +0.0027] | +0.0022 [+0.0003, +0.0041] | (1) within ±0.02: holds |
| \|difference\|: median / p90 / p95 / max | 0.005 / 0.035 / 0.045 / 0.115 | 0.005 / 0.030 / 0.040 / 0.060 | |
| rows by difference: < −0.1 / −0.1 to −0.03 / −0.03 to −0.01 / ±0.01 / 0.01 to 0.03 / 0.03 to 0.1 / ≥ 0.1 | 1 / 17 / 45 / 171 / 49 / 17 / 0 | 0 / 11 / 42 / 173 / 49 / 25 / 0 | |
| keep decision flips at one or more of the five thresholds | 9.3% (28 rows) | 8.7% (26) | (2) at most +3 pt: +0.7, holds |
| flips at 0.405 (the 12% budget) | 4 | 6 | |
| category, same choice | 97.3% | 97.7% | (3) at least −3 pt: −0.3, holds |
| trade_effect, same side of 0.5 | 96.3% | 98.0% | (3) at least −3 pt: −1.7, holds |
| sector / affected / instrument / stage / evidence | 97.7 / 96.7 / 98.7 / 97.3 / 97.7% | 97.7 / 96.7 / 99.3 / 97.3 / 98.7% | none 5 pt below: no flag |

By group: the band rows carry most of the movement for both (flips 19% vs 18%; trade_effect agreement 91% vs 94%);
relevant rows flip 6% vs 4%, almost all at 0.62; random rows 3% vs 4%. One band row moved by −0.115 under v4_prod, more
than any v4-again row (0.060).

**Cost:** v4_prod 3,840 tokens per call (measured on the 300 calls) against v4's 4,324: on the tune weeks' layer-1
volume $7.90 and $7.64 a week, about $7.8 against $8.8 (−11%).

### Working points of v4_nogate (tune weeks)

`layer2-eval working-point v4_nogate --vs v2_mean`, in `results/working_point_v4_nogate.md`. Tune weeks pooled,
retention from the sample. Kept composition is over the labelled English pass rows. Articles per week are the mean of
the two weeks (58,783 and 56,881 layer-1 passes).

| budget | threshold [95% CI] | articles / week | recall [95% CI] | policy | disruption | kept: relevant / borderline / none | recall − v2_mean [95% CI] |
|---|---|---:|---|---|---|---|---|
| 8% | 0.620 [0.605, 0.650] | 4,616 | 89.8% [85.8, 93.2] | 94.5% | 83.0% | 70 / 20 / 10% | +0.9 pt [−2.9, +5.2] |
| 10% | 0.505 [0.480, 0.530] | 5,764 | 95.2% [92.2, 97.6] | 95.3% | 95.0% | 58 / 26 / 15% | +2.4 pt [−1.1, +5.6] |
| 12% | 0.405 [0.390, 0.425] | 6,927 | 97.9% [96.0, 99.5] | 97.9% | 98.0% | 48 / 30 / 22% | +3.4 pt [+0.8, +6.0] |
| 15% | 0.300 [0.290, 0.315] | 8,646 | 99.1% [97.9, 100.0] | 98.7% | 99.6% | 40 / 31 / 29% | +0.8 pt [−0.5, +2.0] |
| 20% | 0.195 [0.180, 0.200] | 11,392 | 99.4% [98.5, 100.0] | 99.3% | 99.6% | 31 / 30 / 39% | +0.4 pt [−0.7, +1.5] |

Jev's cost does not depend on the budget, because it answers every article layer 1 passes before the threshold is
applied: 4,326 tokens per article with v4's questions, about $8.8 a week ($8.90 and $8.61); with v4_prod's, about $7.8.
The provisional working point is the 12% budget (threshold about 0.405 on the tune weeks).

## Step 5: production set and threshold (user, 2026-11-01)

**Layer 2 in production is v2_mean**: v2_scope's questions and inputs, the ones layer 2 had before this work
(fingerprint `5dcdcfe96ff5`), scored as the mean of 1 − P(none) and P(trade_effect) instead of their maximum. The
choices of steps 3 and 4 (v4's questions, v4_nogate's scoring, v4_prod) are not adopted. Reasons:

- v4_prod passed the test-week acceptance, but the test week did not show it better than v2_mean, the set in place:
  at the 12% budget its recall was 2.3 pt lower [−6.1, +1.6], it was lower at every budget of the table, and at
  recall 0.95 it kept more (12.5% vs 10.7%).
- v2_mean is cheaper: 2,622 tokens per call against 3,843, about $5.4 a week against $7.9 at layer 1's volume.
- v2_mean is simpler: the questions layer 2 already had, with one change to the score.
- v2_mean's disruption recall is higher on the test week: 94.7% against 86.8% at 12%.

Kept for later work, in `jev_lab/questions/v4.py` and the results above:

- v4's structured `trade_effect` criteria (true / false kinds of story). On 10/05 they cut trade_effect ≥ 0.5 among the
  none from 15.8% to 1.4%.
- The `background` option of v4's four-way `category`: analysis, statistics and forecasts with no named measure or
  current event behind them.

Both are starting points for a later iteration. Such an iteration needs a new labelled week to be tested on, because
20261019 has been used.

**Disruption and borderline** (working decision, 2026-11-10, [docs/policy-and-disruption.md](../../../../docs/policy-and-disruption.md)):

- Relevant stays policy + disruption, and these evaluations and the production set do not change.
- Metrics stay split by category.
- Production uses one threshold for both kinds. Thresholds by category are kept open as a configuration change; they
  would leave the question set unchanged.
- Borderline stays outside relevant and is reported on its own. At 0.605 it is 34% of what is kept.

### Production threshold

`layer2-eval working-point v2_mean --include-test`, in
`results/working_point_v2_mean.w20260921_20260928_20261019.md`. The 12% budget is computed on the three labelled
weeks pooled: the tune weeks (full retention) and the test week (retention sample), now that v2_mean's test-week
result is in.

**Threshold 0.605** [0.600, 0.610]. At this threshold:

- **Pooled over the three weeks:** kept share 12.0%, 6,982 articles a week. Recall 96.2% [93.2, 97.6]: policy 98.0%
  [94.6, 99.2], disruption 93.5% [89.0, 96.2]. Kept articles are relevant / borderline / none 47 / 34 / 20%.
- **Per week:**

| week | kept | recall |
|---|---|---|
| 20260921 | 13.2% (7,751) | 96.1% |
| 20260928 | 11.9% (6,741) | 97.0% |
| 20261019 | 10.9% (6,453) | 95.3% |

**A fixed threshold does not keep a fixed share.** The test week showed the retention a threshold gives moving by
about 1.5 pt between weeks: the tune weeks' 12% threshold (0.620) kept 10.4% of the test week. At 0.605 the three
weeks keep 10.9% to 13.2%. Production should therefore expect 12% ± about 1.5 pt, roughly ±900 articles a week. The
threshold now rests on every labelled week, so no held-out week is left to check it. From here the check is the
weekly record of what production actually keeps.

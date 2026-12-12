# Matching: from a user's words to the storylines that move their business

Status: agreed direction (2026-11-15), built step by step on `feat/user-matching`. One page on what is matched to
what, and why; the code follows it. What the card says will happen next is no longer the probability below: since
step 3 of [PLAN.md](../official-verification/PLAN.md) the official record settles it, and the one-week odds were removed
in that plan's step 7 (2026-12-09). The Probability section and the odds' results are kept as the record of the first
design.

## What the user is shown

One card per **storyline** (a cluster of reports on one development, across its stages), not per article:

> **US plans duties on plywood from China** · latest: Commerce preliminary determination, 15 min ago
> **Why you:** you buy plywood (HS 4412) from China as an input for the furniture you sell in the US. Cost goes up.
> **What could happen next:** in force within your 10-week lead time: 62% (was 35% yesterday). *(First design. The
> card now gives the official record's stage and next date, and the questions of PLAN.md's step 3.)*
> **What a trader would look at:** goods already shipped vs not; the price clause with the supplier; other origins
> for plywood; whether the rate applies to goods on the water.

The 15-minute pipeline is the edge: the card exists minutes after the first report, and its probability moves with
each new one, like a prediction market. It can jump to 0 (talks succeed, measure dropped) or to 100 (signed).

## The two sides

### What we have (supply)

| Source | Unit | Fields used for matching | Coverage (9/26–27 export, 974 stories) |
|---|---|---|---|
| GDELT → layer 3 | story (one per dedupe key) | `implementers`, `affected`, `instrument`, `direction`, `stage`, `hs_codes`, `products`, `sectors`; disruptions: `disruption_type`, `disruption_countries`, `place`, `chokepoint`, `disruption_status` | HS codes 15%; sectors ~all but 72% only `all_goods`/`energy_fuel`; no country 24%; chokepoint 37% (Hormuz, a geopolitical spike) |
| Storylines (Cindy's clusters, interim ours) | cluster of mentions + RELATED links between stages | union of member fields; stage ladder over time | n/a yet |
| US AD/CVD cases (measure registry + forecaster) | case | product words, HS, origin countries, weekly P(effective) | 142 cases; US importers only |

Vocabulary: `src/data-processor/.../layer3_vocab.py` (milestone3). Sectors are layer 2's 14; `api-service/hs.py`
`sector_of` maps an HS heading to them.

### What we read from the user (demand)

| Field | Meaning | Used for |
|---|---|---|
| `text` | their own words | given verbatim to the relevance model |
| `home` | the country they operate from (their own, never the counterpart's) | which governments' measures bind them |
| `role` | importer / exporter / both | |
| `buys[]` | goods they buy from abroad: label, HS-4 headings (all), sector, `from[]` countries, `use`: resale or input | import lanes |
| `sells[]` | goods they sell: label, HS-4 headings, sector, `to[]` markets (their home included when they sell at home) | export lanes; competing imports |
| `horizon` | the decision window: next order date, lead time, contract end; default 8 weeks | the probability's "by when" |

Each field keeps the words it came from (`from_text`) or is marked assumed. **Inputs** are `buys` with
`use: input`: a duty on them raises the user's cost; a duty on imports of what they `sell` at home protects them.

## The link: lanes and direction

A user is a set of **lanes**: `(goods, origin → destination, side)`. An importer in the US buying plywood from China
has the lane `(4412, CN → US, buy)`; selling furniture at home adds `(9403, * → US, compete)`.

A story touches a lane when **goods** and **direction** both hold.

**Goods**, strongest first: shared HS-4 → shared HS-2 chapter → product words → shared sector (not `all_goods`)
→ `all_goods` measure. Goods alone are not enough, and neither are countries alone (the old "two shared countries"
rule is gone).

**Direction** (policy stories; I = implementers, A = affected, ALL = every partner):

| Lane | Story | Relevance | Channel | Sign |
|---|---|---|---|---|
| buy G from S into H | I = H, A ∋ S or ALL, import barrier / trade defence / SPS-TBT | direct | landed cost | restrictive: cost up |
| buy G from S | I = S, export barrier | direct | supply | supply cut |
| buy G from S into H | trade agreement or liberalising between H and S | direct | landed cost | cost down |
| buy G from S into H | I = H, A = T ≠ S (other origins) | indirect | substitution | S relatively cheaper; H may extend to S |
| buy G from S | I = X ≠ H, A ∋ S | indirect | diversion | S's goods diverted, prices soften; H may follow |
| sell G to M | I = M, A ∋ H or ALL, import barrier | direct | market access | restrictive: harder to sell |
| sell G to M | I = M, A = T ≠ H (rival suppliers) | indirect | competitor | favourable |
| sell G at home H | I = H, import barrier on G | direct | protection | favourable |
| sell G from H | I = H, export barrier / subsidy / export promotion | direct | own government | per direction |
| any lane with S, H or M | sanctions naming them | direct | compliance | screening |

Disruptions: `disruption_countries` or `place` on a lane's origin or destination, with goods or sector match →
direct (supply / delay); without a goods match → indirect. Chokepoints are kept as a tag, not a matching
dimension (decided: route exposure is derived later, if at all).

The table is the cheap recall step (no model call) and the reason shown to the user. The tuned relevance model then
judges each recalled (user, storyline): direct / indirect / none, urgency, what it touches, why.

The model sees at most 24 storylines per user, one report each, strongest match first. Route news gets at most 3 of
those places and local disruptions 2. Without the cap, a war near a chokepoint fills the list with route storylines the
model calls none (a live check: 13 of 24 places, all none). The trader checks on a card follow the storyline's highest
stage, and say nothing about the stage when it is unknown.

## Probability

Superseded. The official record now gives a storyline's stage and what happens next, and the questions of step 3 of
[PLAN.md](../official-verification/PLAN.md) are settled by official documents
([PLAN_V2.md](../official-verification/PLAN_V2.md) says which of them a card shows). The first design, which follows,
was built as the one-week odds and removed in that plan's step 7.

Per storyline, the next step on its ladder within the user's horizon: rumor/threatened → proposal → passed →
in_force, or → suspended_or_lifted / resolved. First attempt (deliberately light): base rates of stage transitions
by instrument × current stage, measured on storylines built from ~1 month of 2024 H2 GDELT (2025 is the team's
sealed period, PLAN §3.6), updated by news signals (report volume, an official source, a date stated). It is
calibrated, not certain: the card shows the change, not just the level.

## Evaluation

- Parsing: a fixed set of user sentences with expected fields (`api-service/tests/eval/profiles_eval.jsonl`).
- Recall: the tuner's held-out teacher-labelled (user, story) pairs; share of teacher direct/indirect pairs that pass
  recall, and how many pairs pass in total. Measured before and after each change.
- Probability: Brier and calibration on held-out storylines, against the base-rate-only baseline. (The questions that
  replaced it are scored the same way, against their base rates, in step 6 of PLAN.md.)

## Results so far (2026-11-15, `feat/user-matching`)

| Step | Measure | Before | Now |
|---|---|---|---|
| Reading the user (`profile.read`) | `scripts/parse_eval.py`, 20 sentences | 0.744 | 0.993 (Gemini); 0.635 rules fallback |
| Recall (`matching`) | teacher-relevant pairs recalled, unbiased random pairs, dev days | 24.5% | 91.2% (precision 15% -> 37%) |
| Storylines (interim) | teacher agrees with itself, same user, story pairs in one event vs across | - | 83% vs 73% |
| Odds (`odds`, C=0.15; removed 2026-12-09) | Brier skill vs stage base rate, held-out 2024-10-01..10 | - | daily 4.5%, 7-day 8% |
| | same, 2026-09-21..27 (out of time) | - | daily 16% |

The odds were fitted on 2024-09-10..10-10 (20,618 stories; layers 2 and 3 cost about $123). Advances are rare
(about 0.3% of storyline-days), so held-out numbers rest on a few dozen advances: the model beats the base rate but
is overconfident above 50%. The interim storylines chain different measures between the same two countries (US-China
in Sept 2024), which adds noise to the advance labels; the event-clustering task's output should replace them.

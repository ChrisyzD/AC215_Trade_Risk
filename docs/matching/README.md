# Personalised news: from a user's words to the storylines that move their business

A user describes their business in one sentence. The app returns the few trade news storylines that affect it. Each
storyline comes as a card that says what happened and why it matters to them, how likely the next stage is within
their planning window, and what an experienced trader would check.

This page is the entry point. The design and every rule are in [SPEC.md](SPEC.md). How the relevance model was
trained is in [src/relevance-tuner](../../src/relevance-tuner/README.md).

## How one request works

Example user: *"We import plywood and hardware from China and Vietnam and sell sofas to retailers in the US and
Canada. Next big order ships in about 6 weeks."*

| Step | What happens | Code | Example |
|---|---|---|---|
| 1. Read | Gemini turns the sentence into a profile: home country, goods bought (origin; input or resale), goods sold (markets), horizon. A rule-based reader is the fallback | `v2/profile.py` (`read`) | home US; buys plywood, hardware from CN, VN (inputs); sells sofas to US, CA; 6 weeks |
| 2. Lanes | The profile becomes **lanes**: one good, one route, the user's role (buy / sell / compete) | `v2/matching.py` (`Profile`, `Lane`) | 6 lanes, e.g. plywood CN→US (buy), sofas US→CA (sell) |
| 3. Recall | Fixed rules, no model call: does a story hit a lane, and in which direction? | `v2/matching.py` (`recall`) | 974 stories → 139 |
| 4. Storylines | Reports of one event are merged; events of one development are linked (another stage, or the same chokepoint or country pair as layer 3 read it) | `v2/storylines.py` | 139 → 46 storylines; 24 go on |
| 5. Judge | The fine-tuned model reads (user card, story card) and answers relevance, urgency, what it touches, why | `v2/stories.py` (`for_user`, `judge`) | 24 → 4 shown |
| 6. How likely | Whether the storyline is more or less likely than usual to reach its next stage within a week, what that rating went on to do, and why | `v2/odds.py`, `seed/odds.json` | "Much more likely than usual to go from adopted to in force within a week" |
| 7. Checks | 2–4 trader checks, picked by the lane, the direction and the stage | `v2/playbook.py` | "Map open orders by customs-entry date" |

**What a lane is.** It is one good flowing from one country to another, with the user at one end of it. News matters
only if it lands on one of the user's lanes, and which end the user is at decides whether it is good or bad for them:

| News | Lane | Effect |
|---|---|---|
| US duty on plywood from China | plywood CN→US, user buys | cost up |
| Canada duty on furniture from the US | sofas US→CA, user sells | harder to sell |
| US duty on sofas from Vietnam | sofas in the US, user competes | rivals hit |
| US duty on chips from China | none | not shown (countries match, goods do not) |

The full direction table, including the indirect cases (substitution, diversion, compliance) and disruptions on a
lane's route, is in [SPEC.md](SPEC.md#the-link-lanes-and-direction).

## Where the code is

```
src/api-service/
  src/trade_risk_api/v2/
    profile.py       step 1: read the user (Gemini on Vertex AI; rules as fallback)
    matching.py      steps 2-3: lanes, direction rules, recall
    storylines.py    step 4: interim clustering, in the event-clustering contract (STUDENT_ASSIGNMENTS / RELATED_EVENT)
    stories.py       step 5: shortlist (one story per storyline, route news capped), the tuned model, the card
    odds.py          step 6: next-stage odds (daily hazard, logistic regression)
    playbook.py      step 7: trader checks
    routes.py        the endpoints below
  seed/odds.json     the fitted odds model
  scripts/           recall_eval.py, parse_eval.py, odds_train.py, hist2024.sh
  tests/             test_matching.py, test_read.py, test_stories.py, test_odds.py; eval/profiles_eval.jsonl
src/relevance-tuner/ the fine-tuned judge: data, teacher labels, Vertex AI tuning, evaluation
src/frontend-app/    News page (cards) and How-it-works page (one request taken apart)
```

The other files in `v2/` (`data.py`, `onboard.py`, `process.py`, `views.py`) are the measure app, not this feature.

## Run it

```bash
cd src/api-service
uv sync
uv run api                 # http://localhost:8000, docs at /docs
uv run pytest -q
```

Or `docker compose --profile app up api-service frontend-app` from the repo root, then open the News and How-it-works
pages.

Calls to Gemini and to the tuned endpoint use Vertex AI with your gcloud credentials
(`gcloud auth application-default login`). Compose sets `GOOGLE_CLOUD_PROJECT` and `RELEVANCE_ENDPOINT`. Without
them, the API falls back to the rule-based reader and returns the matched stories without the model's judgment.

| Endpoint | What it returns |
|---|---|
| `POST /v2/profile/read` `{"text": "..."}` | the parsed profile (step 1) |
| `POST /v2/stories` | the cards for a profile (steps 2–7) |
| `POST /v2/explain` `{"text": "..."}` | every step of one request: the parse, lanes, matches by channel, each model call with its input and answer, the cards |

```bash
curl -s localhost:8000/v2/explain -H 'content-type: application/json' \
  -d '{"text": "We import steel pipes from Mexico into Texas; next order in about two months."}' | jq '.result.items[0]'
```

## Evaluate and retrain

| What | Command (from `src/api-service`) | Data |
|---|---|---|
| Reading the user | `uv run python scripts/parse_eval.py` | `tests/eval/profiles_eval.jsonl` (20 sentences) |
| Recall | `uv run python scripts/recall_eval.py` | the relevance tuner's teacher labels |
| Odds | `uv run --with scikit-learn python scripts/odds_train.py --train <stories.jsonl> --C 0.15 --out seed/odds.json` | stories built by `scripts/hist2024.sh` |
| The judge | see [src/relevance-tuner](../../src/relevance-tuner/README.md) | one week of layer 3, 300 synthetic users |

`scripts/hist2024.sh` rebuilds the odds' training data: one month of 2024 GDELT (2024-09-10 to 10-10) through layers
1–3. Run each step with `plan` first. It cost about $123 (layer 2 ≈ $29, layer 3 ≈ $94). The data is not committed.
2025 is the team's sealed test period and is not used.

## Results

| | Before | Now |
|---|---|---|
| Reading the user (field score, 20 sentences) | 0.744 | 0.993 |
| Recall of teacher-relevant news (random pairs) | 24.5% | 91.2% (precision 15% → 37%) |
| Judge: agreement with the teacher (unseen days and users) | 0.894 (untuned, full guideline) | 0.946 |
| Judge: false alarms (of 872 "none") | 72 | 14 |
| How likely: 7-day Brier skill vs the stage's usual rate (last 10 days held out) | — | +16% |
| How likely: storylines rated "much more likely than usual" that moved within a week (rated by a model that had not seen them) | — | 66 of 543 (1 in 8); all ratings: 127 of 8,652 (1 in 68) |

## How good is the storyline grouping

`src/api-service/scripts/storylines_eval.py` scores `storylines.py` against labels: for every story, which event it
reports and which storyline it belongs to.

```bash
cd src/api-service
uv run python scripts/storylines_eval.py            # the scores
uv run python scripts/storylines_eval.py --errors   # every pair wrongly merged or wrongly split
```

There are two labelled sets, every story labelled with its event and its storyline under the team's event-identity
guidelines (the same event: same actor, action and stage, object and occurrence; related: another stage, a response
or a reaction on the same concrete thread). The labels were made by an LLM (Claude, not the Gemini that wrote the
stories' fields) reading every story. They are not human-verified.

| Set | Stories | From | Labels | Role |
|---|---|---|---|---|
| First | 81 (9 uncertain) | 1 September 2026, 00:00 to 01:45 UTC | 32 storylines, 40 events | the rules were written looking at it |
| Held out | 87 (29 uncertain) | 26 September 06:00 to 08:00 and 27 September 12:00 to 14:00 UTC | 36 storylines, 55 events | labelled by an annotator that never saw the rules |

Run the held-out set with `--stories tests/eval/storylines/stories_20260926_0600_20260927_1400.jsonl --gold
tests/eval/storylines/gold_20260926_0600_20260927_1400.jsonl`.

### Storylines: what the user follows

| Set | Rules | Groups, rules / labels | Pair precision | Pair recall | Pair F1 | B³ F1 |
|---|---|---|---|---|---|---|
| First | v1: shared words only | 56 / 32 | 1.00 | 0.14 | 0.25 | 0.68 |
| First | v2: threads | 41 / 32 | 0.99 | 0.65 | 0.79 | 0.87 |
| Held out | v1: shared words only | 62 / 36 | 1.00 | 0.11 | 0.19 | 0.71 |
| Held out | v2: threads | 44 / 36 | 0.99 | 0.85 | 0.92 | 0.91 |

The problem v1 had: two reports joined only when their titles or summaries shared enough words, and two stages were
linked only when their stage differed. Reports of one crisis are worded differently ("tanker struck", "oil prices
rise", "Trump vows retaliation"), and a disruption's stage is always "ongoing", so 19 Hormuz reports became 11
storylines and the user's page showed four Hormuz cards. Of the 315 pairs v1 wrongly split in the first set, 247 were
compatible on every extracted field and failed only on shared words.

What v2 does (`thread_keys`, `thread` in `storylines.py`): the event rule is unchanged, and events are also linked
into one storyline on what layer 3 extracted from the full article, within three days of the thread's last report:

- a disruption: the same chokepoint. For a report layer 3 extracted no fields from (it does so only for the stories
  it calls relevant), the one chokepoint its title or summary names.
- a policy: the same pair of countries, either way round, under the same instrument, with goods that agree. A report
  on several pairs (a summit, a round-up) starts no thread, or it would bridge them.

How it was checked: the rule was written on the first set, the held-out set was then labelled and scored (pair F1
0.89). Reading the largest storylines of the full two-day seed (974 stories) then showed two things the small sets
could not: reports on several country pairs bridging unrelated agreements (fixed, above), and 54 borderline disruption
reports without fields left alone (the chokepoint-name fallback, above). The held-out set was scored a second time
after that: 0.92. On the seed, 435 storylines became 319, and the Hormuz crisis is one storyline of 338 reports and
77 events instead of dozens.

### Events: the same happening

| Set | Groups, rules / labels | Pair precision | Pair recall | Pair F1 | B³ F1 |
|---|---|---|---|---|---|
| First | 56 / 40 | 0.98 | 0.26 | 0.41 | 0.80 |
| Held out | 62 / 55 | 0.63 | 0.42 | 0.51 | 0.86 |

The event rule was not changed. It still splits (recall 0.26 and 0.42). On the held-out set its precision is 0.63:
the annotator separated "Iran proposes" from "Trump rejects" where the rule, on shared words, put them together.
Events matter less to the user than storylines (a card is a storyline), but the stage ladder and the odds read them.

### Limits

- One annotator per set, an LLM. A third of the held-out set is marked uncertain; without those stories the
  storyline pair F1 is 0.95.
- Both sets are a few hours; one crisis (Hormuz: 19 and 32 stories) carries most of the pairs. B³, which counts every
  story, moves less: 0.71 to 0.91.
- Known wrong joins on the full seed that neither set contains: a US bill on Chinese data-centre equipment inside the
  US–China summit storyline (same pair, same instrument, overlapping goods); India's trade talks with the US, the EU
  and the Gulf states in one storyline (v1's stage link, on a shared measure name).
- What is still split needs meaning, not fields: a policy report whose instrument layer 3 read differently, or a
  report that names no chokepoint and no pair. The embedding clustering in `src/data-processor` (BGE-small) is the
  next thing to try there.

`tests/test_storylines_eval.py` holds today's scores on both sets as a floor.

## How likely is the next stage

A policy storyline climbs a ladder: rumoured, proposed, adopted, in force. The card says how likely the next step is
within a week. It does not print a percentage.

Why not. In the month of 2024 the model is fitted on, about 1 storyline in 68 moves up within a week. The first
version printed the model's probability for the user's own horizon ("68% within 8 weeks"). Checked on days the model
had not seen, the storylines it gave about 26% for a week moved 11% of the time (9 cases), each higher bin held one
or two cases, and nothing in a month of data can check eight weeks. The number looked exact and was not.

What the data does support is an ordering. So the card gives three things, each of which can be traced:

1. **A band**, from the model's probability over the stage's usual rate (`odds.BANDS`: much more likely than usual at
   3 times or more, more likely at 1.5, about as likely, less likely below two thirds). The cuts are round numbers,
   fixed before the record below was computed.
2. **What that rating went on to do.** Every storyline is rated by a model fitted without it (five folds, by
   storyline), on each day whose following week is inside the month:

   | Rating | Times given | Moved within the week | |
   |---|---|---|---|
   | Much more likely than usual | 543 | 66 | 1 in 8 |
   | More likely than usual | 656 | 21 | 1 in 31 |
   | About as likely as usual | 1,375 | 17 | 1 in 81 |
   | Less likely than usual | 6,078 | 23 | 1 in 264 |
   | All | 8,652 | 127 | 1 in 68 |

   The card quotes its band's row, and says how many times as often as usual that is. That multiple comes from this
   table, not from the model.
3. **Why**, as the signals that set this storyline apart from a typical one at its stage, each with the fact behind
   it: reports in the last 24 hours against the day before, reports and sources so far, a stated effective date, a
   report that already says the next stage (quoted), and how long it has sat at this stage. A signal is named when
   it multiplies the model's daily odds by 1.25 or more either way (`odds.FACTORS`); the card shows the direction and
   the fact, not the multiple.

Out of time (fitted on the first 21 days, scored on the last 10): 7-day Brier skill against the stage's usual rate
+16%, and the same rising order across the bands (0.4%, 2.3%, 7.5%, 14%; 16 moves in 1,797 ratings).

The model was refitted because the storyline grouping changed: a storyline now holds more reports, and the first
model had learnt its report counts on the old, smaller ones. "What a trader would look at" reads the band: only "much
more likely than usual" turns the advice from "no need to move orders yet" to "map your open orders".

A storyline with no ladder (a disruption, or a measure already in force) gets no likelihood: nothing in the data says
how a disruption ends. Its card says whether it is being written about more or less than yesterday, with both counts.

## Known limits

- **How likely.** One month of 2024 and 127 moves. The bands are checked; a percentage is not, and no horizon beyond
  a week is. Ratings are per storyline per day, so one storyline counts several times. A storyline the grouping got
  wrong is rated on reports that are not all its own.
- **Storylines.** Scored on 81 labelled stories (below), the grouping rules almost never put different events
  together, and they split one development into many storylines: 19 reports of one day's fighting around the Strait
  of Hormuz became 11 storylines. On the two-day export they were also seen to chain different measures between the
  same two countries (US–China); that set has no labels yet. The team's clustering methods (PR #24) write the same
  contract and can be scored with the same script.
- **Indirect cases.** The judge gets 8 of 49 indirect cases right. Users' thumbs up and down
  (`/v2/stories/feedback`) are kept as labels for the next round.
- **Parse eval.** The 20 sentences were written by us, so the score guards against regressions; it does not measure
  real-world accuracy.

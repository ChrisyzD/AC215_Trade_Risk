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
| 4. Storylines | Reports of one event are merged; different stages of a development are linked | `v2/storylines.py` | 139 → 46 storylines; 24 go on |
| 5. Judge | The fine-tuned model reads (user card, story card) and answers relevance, urgency, what it touches, why | `v2/stories.py` (`for_user`, `judge`) | 24 → 4 shown |
| 6. Odds | P(the storyline reaches its next stage within the user's horizon), vs the stage base rate | `v2/odds.py`, `seed/odds.json` | "23% passed within your 61 days (base 10%)" |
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
| Odds: 7-day Brier skill vs stage base rate (held-out month) | — | +8% |

## How good is the storyline grouping

`src/api-service/scripts/storylines_eval.py` scores `storylines.py` against labels: for every story, which event it
reports and which storyline it belongs to.

```bash
cd src/api-service
uv run python scripts/storylines_eval.py            # the scores
uv run python scripts/storylines_eval.py --errors   # every pair wrongly merged or wrongly split
```

The labelled set is 81 stories from eight consecutive GDELT batches (1 September 2026, 00:00 to 01:45 UTC), every
story labelled, 32 storylines and 40 events. The labels follow the team's event-identity guidelines (the same event:
same actor, action and stage, object and occurrence; related: another stage, a response or a reaction on the same
concrete thread). They were made by an LLM (Claude, not the Gemini that wrote the stories' fields) reading every
story, before the grouping's output was looked at. They are not human-verified; 9 stories are marked uncertain.

| Level | Groups, rules / labels | Pair precision | Pair recall | Pair F1 | B³ F1 |
|---|---|---|---|---|---|
| Event (the same event) | 56 / 40 | 0.98 | 0.26 | 0.41 | 0.80 |
| Storyline (the same or a related event) | 56 / 32 | 1.00 | 0.14 | 0.25 | 0.68 |

Without the 9 uncertain stories: event pair F1 0.55 and B³ F1 0.86; storyline pair F1 0.31 and B³ F1 0.72.

What the numbers say:

- **Precision is high.** Of 52 pairs the rules put in one event, 51 are right. No two stories of different
  storylines were joined.
- **Recall is low.** The rules found 52 of the 367 pairs that belong to one storyline. The three large developments
  of those two hours were each split: Hormuz, 19 stories into 11 storylines; the US–Venezuela oil deal, 17 into 8;
  the US–Canada tariffs, 11 into 6.
- **No stage was linked.** The rules made 56 events and 56 storylines: not one `RELATED_EVENT` link in this set.
- Why: two reports join only when their titles or summaries share enough words. Reports of one disruption at one
  chokepoint on one day are worded differently ("tanker struck", "oil prices rise", "Trump vows retaliation").
- What it costs the user: the shortlist takes one story per storyline, so a split development takes several places
  (the cap on route news in `stories.py` exists because of this); a storyline's report count, sources and stage
  history, which the odds read, are each a fraction of the real ones.

Limits of this measurement: one annotator, an LLM; two hours of one day, dominated by three developments; B³ is
flattered by the 24 stories that are alone in both the labels and the rules. Any change to the rules made with this
set in view has to be scored on another labelled set before it is believed. `tests/test_storylines_eval.py` holds
today's scores as a floor.

## Known limits

- **Odds.** A month has few stage changes (about 1 in 300 storyline-days), so the model is weakly identified and
  overconfident above 50%.
- **Storylines.** Scored on 81 labelled stories (below), the grouping rules almost never put different events
  together, and they split one development into many storylines: 19 reports of one day's fighting around the Strait
  of Hormuz became 11 storylines. On the two-day export they were also seen to chain different measures between the
  same two countries (US–China); that set has no labels yet. The team's clustering methods (PR #24) write the same
  contract and can be scored with the same script.
- **Indirect cases.** The judge gets 8 of 49 indirect cases right. Users' thumbs up and down
  (`/v2/stories/feedback`) are kept as labels for the next round.
- **Parse eval.** The 20 sentences were written by us, so the score guards against regressions; it does not measure
  real-world accuracy.

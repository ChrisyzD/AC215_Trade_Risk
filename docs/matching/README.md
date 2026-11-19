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

## Known limits

- **Odds.** A month has few stage changes (about 1 in 300 storyline-days), so the model is weakly identified and
  overconfident above 50%.
- **Storylines.** The interim clustering sometimes chains different measures between the same two countries
  (US–China). The team's clustering model (PR #24) should replace `storylines.py`. Its output contract is the same.
- **Indirect cases.** The judge gets 8 of 49 indirect cases right. Users' thumbs up and down
  (`/v2/stories/feedback`) are kept as labels for the next round.
- **Parse eval.** The 20 sentences were written by us, so the score guards against regressions; it does not measure
  real-world accuracy.

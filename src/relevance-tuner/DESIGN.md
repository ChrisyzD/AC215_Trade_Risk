# Relevance tuner: design

## The question and where it sits

```
GDELT (15 min) → layer 1 (rules) → layer 2 (Jev) → layer 3 (Gemini, full text) ─┬→ clustering and forecasts (teammate)
                                                                                 └→ relevance: this event × this user (here)
```

Layers 1 to 3 judge a story once, for everyone: is it trade news, and what measure or disruption is it? This service
judges a story for one user: does it touch their goods and routes, directly or through an input or a neighbouring
origin, how urgent is it, and how do we say so in their terms? That is the step a user feels. A shared headline only
becomes an alert once it says why it matters to them.

## Decisions

| Decision | Why | Alternative not taken |
|---|---|---|
| Teacher → student distillation | Volume: ~1,700 stories a day × every user. The guideline is ~1,600 tokens, so sending it on every call is too costly and slow | Prompting the large model per pair, or keyword matching (misses indirect effects, which are the point) |
| Input is layer 3's card, not the full text | Layer 3 already read the text: its summary and tags are short and checked, which keeps the student's calls small | Full text: about 2,000 more tokens per call, and the work layer 3 did would be done twice |
| Synthetic users drawn here, worded by a model | Who the user is (role, market, sector, partners) is controlled and recorded, so the label's inputs are known; the wording varies as real sign-ups do | Users written freely by a model: their distribution would be unknown and skewed |
| Pairs by overlap, near miss and random | Random pairs are nearly all none; the near misses are the cases a keyword matcher gets wrong | Only overlapping pairs: the student would never learn to say none |
| Split by day and by user | The product meets new stories and new users. Splitting by pair would leak one story or one user into both train and test | Random split |
| "When unsure, none" | A false alarm costs trust with every user it reaches; the guideline makes the asymmetry explicit | Symmetric labels |
| Student: gemini-3.1-flash-lite | The model the course tutorial tunes and serves on Vertex AI (tuning in us-central1, serving on the `us` endpoint) | A larger student: costlier per call, and the gap to the teacher is what we measure |

## Point in time

Events carry layer 3's `crawl_time`. The test days come after every training day, so the student is evaluated on
stories it could not have seen. The teacher and the student read only the card: the guideline forbids facts from
outside it, which also limits what a model's own knowledge of later events can add.

## Risks and checks

- **The teacher is not ground truth.** `review` exports a sample for people to label. The teacher's agreement with them
  is reported before its labels are trusted at scale.
- **Synthetic users may be easier than real ones.** Held-out users are reported separately. Real feedback from the app
  ("useful", "not relevant", "already knew") becomes labels later, and replaces synthetic users step by step.
- **Model versions drift.** Every cached answer records the served `model_version`.

# Relevance tuner

Fine-tunes Gemini to answer one question for every event the news pipeline keeps: **does this matter to this user,
and why?** The answer is `relevance` (direct, indirect or none), `urgency` (high, medium or low), `touches` (what of
theirs it touches) and `why` (one or two sentences to the user).

The pipeline decides whether a story is trade news and what measure it describes (layers 1 to 3). This service decides
what it means for one user. It runs after layer 3: its input is layer 3's labelled stories and a user's profile.

**Status: offline.** A training tool, run by hand in Docker; it is not deployed itself. Production uses its result:
the tuned rel-v1 endpoint, which the API on GKE calls for `/v2/stories` (`RELEVANCE_ENDPOINT` in
[src/deployment/k8s/base/api.yaml](../deployment/k8s/base/api.yaml)).

## Why fine-tune

Every 15 minutes about 18 stories pass layer 2, and each must be judged for every user. A large model with the whole
guideline in every call is too slow and costly at that volume. So a large model (the teacher) labels pairs once, and
a small model (the student) is tuned to give the same answers from a short instruction. The steps follow the course
tutorial (`llm-finetuning`: dataset-creator, then gemini-finetuner).

| Role | Model | Instruction |
|---|---|---|
| Teacher | `gemini-3.8-flash`, thinking LOW: layer 3's quality model | [GUIDELINE.md](GUIDELINE.md), in full |
| Student | `gemini-3.1-flash-lite`, tuned on Vertex AI | 3 lines (`prompts.STUDENT_SYSTEM`) |
| Profile writer | `gemini-3.5-flash-lite` | `profiles.WRITER_SYSTEM` |

## Steps

Run in Docker from the repo root. Each step reads the previous step's files under `src/relevance-tuner/work/` and
writes its own. Every model call is cached in `work/cache/`, so rerunning a step costs nothing.

```bash
T="docker compose --profile tuning run --rm relevance-tuner"
$T events 20260921 20260927        # layer 3's relevant and borderline stories, one per dedupe key -> events.jsonl
$T profiles --n 300                # synthetic users grounded in those stories -> profiles.jsonl
$T pairs --max-events 1500         # (user, event) pairs: overlap, near miss, random -> pairs.jsonl
$T label --plan                    # pairs to label and the estimated cost; calls nothing
$T label                           # the teacher's judgment of every pair -> labels.jsonl
$T review --n 100                  # a sample as CSV, for people to check the teacher -> review.csv
$T dataset --id rel-v1 --upload    # train / val / test JSONL, uploaded to gs://trade-risk-ml/tuning/relevance/rel-v1/
$T train --dataset rel-v1          # a supervised tuning job on Vertex AI (us-central1)
$T status                          # jobs, states and the tuned model's endpoint
TUNER_ENDPOINT=<endpoint> $T evaluate --dataset rel-v1 --model tuned
$T evaluate --dataset rel-v1 --model base             # the untuned student, same short instruction
$T evaluate --dataset rel-v1 --model base_guideline   # the untuned student given the whole guideline
# round 2: more indirect cases, same test
$T chains --like rel-v1 --events 800   # users one step away from training-day events -> profiles_chain, pairs_chain
$T label                               # labels only the new pairs (the rest are cached)
$T dataset --id rel-v2 --like rel-v1 --repeat-indirect 2 --upload   # rel-v1's test and held-out users, unchanged
$T train --dataset rel-v2
$T export --days 2 --out /work/stories.jsonl.gz   # the last days' stories as cards; then copy
                                       # src/relevance-tuner/work/stories.jsonl.gz to src/api-service/seed/
docker compose --profile dev run --rm dev-tuner       # tests
```

**Input**: the processor's output under `src/data-collector/data/processed/` (layer 3's selected run of each day, and
the layer-1 run its manifest names; `TUNER_PROCESSED_DIR` outside Docker). Run layers 1 to 3 for the days first (`make run`,
or `processor layer1|2|3`): they write `data/processed/` at the repository root, so link or copy it there first.

**Credentials**: Vertex AI with the host's gcloud ADC (`gcloud auth application-default login`), mounted read-only.
`GOOGLE_CLOUD_PROJECT` defaults to the team project.

**Configuration** (`src/trade_risk_tuning/config.py`). Paths are relative to the repository root:

| Variable | Default | What it sets |
|---|---|---|
| `TUNER_PROCESSED_DIR` | `src/data-collector/data/processed` (`/data/processed` in Docker) | The processor's output that `events` reads |
| `TUNER_WORK_DIR` | `src/relevance-tuner/work` (`/work` in Docker) | Everything the steps write, and the answer cache |
| `TUNER_TEACHER_MODEL` | `gemini-3.8-flash` | The teacher (thinking: `TUNER_TEACHER_THINKING`, `LOW`) |
| `TUNER_WRITER_MODEL` | `gemini-3.5-flash-lite` | The profile writer |
| `TUNER_STUDENT_BASE` | `gemini-3.1-flash-lite` | The model tuned |
| `TUNER_TUNING_LOCATION` | `us-central1` | Region of the tuning job |
| `TUNER_ENDPOINT` | none | The tuned endpoint, for `evaluate --model tuned` |
| `TUNER_GCS_BUCKET`, `TUNER_GCS_PREFIX` | `trade-risk-ml`, `tuning/relevance` | Where `dataset --upload` puts the JSONL |
| `TUNER_CONCURRENCY` | `8` | Concurrent model calls |
| `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` | none (compose: the team project), `global` | Vertex AI; a model call refuses to start without a project |

**Tests** on the host, offline: `cd src/relevance-tuner && uv run pytest -q` (also in `make test` and CI).

## How the data is made

- **Events**: every story layer 3 labelled relevant or borderline (policy or disruption), the earliest article of each
  dedupe key. The model sees the title, source, time, layer 3's summary and its tags (countries, instrument, stage,
  products, HS codes, effective date; or the disruption's type, place, chokepoint and status).
- **Users**: drawn so that most have something in the week's stream and some have nothing. Role, home market, sector
  and partner countries are drawn here (weights in `profiles.py`); the writer adds 1 to 3 goods with HS headings and the
  user's own words in one of six styles (terse, chatty, non-native English, ...).
- **Pairs**: each event is paired with the users it most plausibly concerns, one near miss (same countries but not the
  goods, or the goods but not the countries) and one random user.
- **Chain users (round 2)**: round 1's student rarely said indirect (4% of the labels). For 800 events of training
  days, the writer invents users one step away: an input of their goods, the same goods from a neighbouring origin,
  retaliation or a deal in their sector, a general measure on their route, and some third-country cases (the guideline
  says none). The teacher labels them like any pair, so many come back direct or none, which teaches the boundary
  too. Indirect train examples are also written twice. Test pairs and held-out users are rel-v1's, so the rounds
  compare like for like (`chains.py`).
- **Splits**: the last 2 days are test only; 15% of users are held out and appear in test only; validation is 10% of
  the remaining stories. One story's pairs are never on both sides of a split.

## Evaluation

`evaluate` compares a model's answers with the teacher's on the test pairs. It reports the results for all test pairs
and for held-out users alone:
- relevance accuracy and macro F1;
- alert precision, recall and F1 (matters vs none);
- direct recall;
- urgency agreement;
- the share of valid answers;
- latency and tokens per call.

The teacher is a reference, not ground truth: `review` exports a sample for people to check it.

## Results

Test: the last 2 days, 1,101 pairs (teacher: 872 none, 180 direct, 49 indirect); 179 of them are held-out users.
All three are `gemini-3.1-flash-lite`.

| | base, short prompt | base + whole guideline | **tuned, short prompt (rel-v1)** |
|---|---|---|---|
| Relevance accuracy | 0.444 | 0.894 | **0.946** |
| Macro F1 | 0.441 | 0.682 | **0.711** |
| Alert precision / recall | 0.291 / 1.000 | 0.754 / 0.965 | **0.939 / 0.939** |
| Alert F1 (all / held-out users) | 0.450 / 0.479 | 0.847 / 0.837 | **0.939 / 0.946** |
| Direct recall | 1.000 | 0.989 | 0.983 |
| Urgency agreement | 0.559 | 0.679 | **0.716** |
| Input tokens per call | 493 | 2,185 | **493** |
| Latency p50 / p90 | 0.93 / 2.04 s | 0.86 / 1.96 s | **0.78 / 1.64 s** |

Tuning cut false alarms (teacher none, model direct or indirect) from 72 to 14 at a quarter of the input. Its weak
class is indirect: 8 of 49 right, 30 called direct, 11 none.

**Round 2 (rel-v2) did not beat round 1, so the app keeps rel-v1's endpoint.** Same test pairs, same hyperparameters;
1,697 chain users added and indirect examples written twice:

| | rel-v1 | rel-v2 |
|---|---|---|
| Alert F1 (all / held-out users) | **0.939 / 0.946** | 0.920 / 0.875 |
| Alert precision / recall | **0.939** / 0.939 | 0.871 / **0.974** |
| False alarms (of 872 none) | **14** | 33 |
| Indirect right (of 49) | 8 | 10 |
| Indirect said when the teacher said none | 3 | 21 |

More indirect examples taught the student to say indirect more often, mostly where the teacher said none, which the
guideline counts as the costlier error. The indirect class stays hard to learn from 49 test cases whose boundary the
teacher itself draws loosely (a trade truce for an exporter to China: direct or indirect?). Next: real feedback from
`/v2/stories/feedback` as labels, rather than more synthetic users.

Cost of round 1: teacher labels about $13.6 (6,995 pairs and two 200-pair trials), users $0.36, the tuning job
(4,479 examples, 3 epochs, about 4.1M training tokens) as billed by Vertex AI. Layers 2 and 3 for the week cost $5.39
and $24.89.

## Serving

The API's `/v2/stories` calls the tuned endpoint for each story it shortlists for a user and shows direct and
indirect ones with `why`; users' reactions are kept as labels for the next round
([api-service README](../api-service/README.md#news-for-you-the-fine-tuned-relevance-model-v2stories)).

## Layout

| File | What it does |
|---|---|
| `GUIDELINE.md` | The labelling rules: direct, indirect or none; urgency; how to write `touches` and `why` |
| `src/trade_risk_tuning/events.py` | Layer 3's output to event cards, and how a card is shown to the models |
| `profiles.py`, `pairs.py` | Synthetic users and the pairs to label |
| `chains.py` | Users one step away from an event (round 2's indirect cases) |
| `prompts.py` | The teacher's and the student's instructions; how a pair is shown |
| `llm.py` | Concurrent Gemini calls with JSON schemas and an append-only cache |
| `dataset.py` | Splits and the tuning JSONL |
| `tune.py` | Upload, tuning job, status |
| `evaluate.py` | Metrics |
| `cli.py` | The `tuner` command |

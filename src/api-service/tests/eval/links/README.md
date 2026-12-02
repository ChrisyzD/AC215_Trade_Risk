# Storyline linker: evaluation set

The frozen set `scripts/links_eval.py` scores the linker (`trade_risk_api.v2.official.link`) on. Step 2 of
`docs/official-verification/PLAN.md`.

| File | What |
|---|---|
| `storylines.jsonl` | 147 storylines, each with every report in it (layer 3's fields, no full text) |
| `measures.json.gz` | the official record the labellers saw: `registry official-build` as of 2026-12-02 02:49 UTC, 359 measures |
| `GUIDELINE.md` | the labelling guideline, version 2 |
| `labels.jsonl` | per storyline, per report, the measure ids it is about (blind Claude Code subagents), under version 2 |
| `labels_v1.jsonl` | the first 87 storylines' labels under version 1 of the guideline, kept for the record |

## The storylines

Storylines holding at least one policy report with the US among its implementers, whatever the linker says about
them. They are grouped by `storylines.build` over each stretch on its own; the grouping is taken as given.

| Stretch | Source | Storylines | Set |
|---|---|---|---|
| 2026-09-26 and 27 | `seed/stories.jsonl.gz` | 30 (all) | tune |
| 2026-09-21 | the processor's layer 3 run of that day (prompt v1) | 47 (all) | dev |
| 2026-09-01 00:00-01:45 | `tests/eval/storylines/stories_20260901_0000_0145.jsonl` | 10 (all) | dev |
| 2026-09-02 to 06 | the backfill's layer 3 runs (prompt v5, US-policy prefilter), built as one stretch | 60, drawn at random from the 95 of at most 100 reports (seed 20261202) | test |

Tune and dev are for developing the linker. Dev was the first round's test set: it was scored once on 2026-12-02
and its errors were read, so it is development data since. Test was labelled after that and scored once, with the
linker fixed. It is read now too: the next change to the rules needs new storylines (more backfilled weeks), labelled
the same way and added as a new test set.

## The labels

`scripts/links_eval.py prepare WORKDIR` writes what a labeller sees: the labellers' part of `GUIDELINE.md`, the
instructions, the record as text (`measures.txt`) and the storylines not yet labelled, in batches of about 90
reports. Each batch is labelled by one Claude Code subagent (Opus 5.5) in a clean context that sees only those files:
no linker output, no code. `scripts/links_eval.py ingest WORKDIR` checks every answer (each report listed, each
measure id in the record, a reason when a storyline is about none) and writes `labels.jsonl`.

Two rounds, both on 2026-12-02:

1. **Version 1 of the guideline**, 87 storylines (a pilot batch first, whose four judgment calls were written into
   the guideline before the other six batches). About 970,000 subagent tokens.
2. **Version 2**, after the team's decision that a link rests only on evidence in the report itself, never on timing
   or context, and that a bill links to the action carrying it out only by a shared name. `prepare --revise` gave the
   50 storylines whose label could change (a link, an unsure mark, or "no specific measure") back to labellers with
   their previous labels shown; the 60 test storylines were labelled fresh. One reading differed between batches
   (does "the Russia sanctions bill", without "Graham", name the law?); it was settled in the guideline (it does,
   beside a word for a bill or a law) and each labeller re-checked the reports it touches. About 810,000 tokens.
   Under version 2 the first 87 storylines hold 111 report links, against 191 under version 1.

The labels are one annotator's reading, not human-verified. The user waived the hand check of 20 labels on
2026-12-02 (`scripts/links_eval.py check` still writes the sheet for one).

## Results (2026-12-02, guideline version 2)

`official.link` with its defaults, over (storyline, measure) pairs. "Later": as of the storyline's last report plus
90 days, capped at the record's build. "Then": as of its last report. "Verdict right": the storyline is correctly
news-only or correctly linked.

| Set | Reading | Labelled pairs | Linked pairs | Precision | Recall | F1 | Verdict right |
|---|---|---|---|---|---|---|---|
| tune + dev (87) | later | 49 | 40 | 0.88 | 0.71 | 0.79 | 93% |
| tune + dev (87) | then | 39 | 30 | 0.83 | 0.64 | 0.73 | 93% |
| **test (60)** | **later** | 35 | 35 | **0.69** | **0.69** | 0.69 | 83% |
| **test (60)** | **then** | 32 | 33 | **0.70** | **0.72** | 0.71 | 85% |

Over (report, measure) links on the test set: precision 0.82, recall 0.73. The linker as it was before this round
(threshold and timing evidence as first tuned) gets, on the same test set and labels: storyline pairs precision
0.22, recall 0.57; report links 0.27 and 0.49.

## What was tried (`scripts/links_explore.py`)

Each change on top of the one before, on tune + dev, as of 90 days after the last report:

| Change | Report links P / R / F1 | Storyline pairs P / R / F1 |
|---|---|---|
| the linker as first tuned | 0.51 / 0.50 / 0.50 | 0.55 / 0.67 / 0.61 |
| no timing evidence (a document near the report no longer counts) | 0.51 / 0.41 / 0.46 | 0.54 / 0.51 / 0.53 |
| a report on dumping links the AD case only, on subsidies the CVD case | 0.54 / 0.41 / 0.47 | 0.61 / 0.51 / 0.56 |
| of one legal basis, only the measures whose own name the report uses best | 0.70 / 0.39 / 0.50 | 0.74 / 0.47 / 0.58 |
| naming the law a measure carries out links it ("the Russia sanctions bill") | 0.81 / 0.71 / 0.76 | 0.78 / 0.59 / 0.67 |
| a report on a bill or a law links to nothing else | 0.82 / 0.71 / 0.76 | 0.81 / 0.59 / 0.68 |
| a duty rate the report states and the measure's documents set | 0.81 / 0.77 / 0.79 | 0.81 / 0.61 / 0.70 |
| more for a report naming no country and a measure on every partner | 0.82 / 0.80 / 0.81 | 0.82 / 0.67 / 0.74 |
| a rate or a date alone links only when it singles out one measure | 0.86 / 0.80 / 0.83 | 0.82 / 0.63 / 0.71 |
| a rate counts by how few measures set it | 0.87 / 0.81 / 0.84 | 0.82 / 0.65 / 0.73 |
| an HS heading counts by how few headings the measure lists | 0.89 / 0.80 / 0.84 | 0.89 / 0.63 / 0.74 |
| an export-control rule or an AD/CVD case needs more than basis and country | 0.90 / 0.80 / 0.85 | 0.91 / 0.63 / 0.75 |
| a word only one measure uses counts in full | 0.89 / 0.84 / 0.86 | 0.83 / 0.71 / 0.77 |
| words only another document of the timeline uses count half; rate weight 2 | 0.90 / 0.84 / 0.87 | 0.88 / 0.71 / 0.79 |

Also tried, and not kept:

- **Timing as supporting evidence** (a document within weeks of the report, on top of evidence in the report): no
  better once the other rules are in (storyline F1 0.75 against 0.77), and against the rule.
- **A law only by a word of its own name** ("Graham"): report recall falls from 0.84 to 0.47; most reports call it
  the Russia sanctions bill or law.
- **Weights fitted by logistic regression** on the evidence values, 5-fold by storyline: F1 0.74 without the timing
  feature, the same as the hand-set weights in the same simplified comparison (0.74 to 0.76). Worth trying again with
  more labelled weeks; 106 positive pairs, half of them one law, are few to fit on.
- **Dropping the sibling rule** raises storyline recall to 0.80 and lowers precision to 0.78 (same F1); it is kept
  for precision, since a wrong link puts a wrong official stage on a card.

What the development errors that remain are: bans and duties on the same goods under one legal basis (the six
Section 338 measures on Canada); goods named with nothing else, just under the threshold (beef, steel in a general
trade-war report); retrospective reports on measures that have ended; and digests that touch many measures.

# Layer-1 evaluation

Layer 1 is the cheap filter in front of Jev ([docs/archive/jev-preprocessing](../../../../docs/archive/jev-preprocessing/README.md)). It is judged on the relevant articles it drops. The reference is a relevance label per article, given blind from the title, on a stratified sample of frozen rows; on the tune weeks Jev's answers only set the strata, and new weeks need no Jev at all. This folder scores any layer-1 method against that frozen data. It is not part of the pipeline. Results for the existing rules: [BASELINE_REPORT.md](BASELINE_REPORT.md). The method selected and accepted on the test week, with its limits and what production must keep: [FINAL.md](FINAL.md).

Every design splits a week into two regions by the current coarse rule: **coarse-hit** (the articles it keeps) and **coarse-miss** (the ones it drops). In the frozen files and the code the two keep their first names, `coarse` and `dropped`.

## What is frozen

Frozen files live outside the repo, in `LAYER1_DATA_DIR` (default `$COLLECTOR_DATA_DIR/layer1`). [manifest.json](manifest.json) records the sha256 of each one, and no command ever rewrites a file listed there. Run `uv run layer1-eval verify` to check them.

| File | What it is |
|---|---|
| `frames/week_<d>.parquet` | One week's articles, deduplicated, with every GKG field. Dedupe is as in `dev/week2_sample.py`: key = `dedupe_key(title)`; across the whole week, the copy with the earliest `crawl_time` is kept with its own fields, and `n_copies` counts the copies. `row_id` numbers the rows. |
| `design/week_<d>.parquet` | Tune weeks: which rows Jev answered. Every coarse-hit row (`pi = 1`), plus a simple random sample of 40,000 coarse-miss rows (`pi ≈ 0.12`). `weight = 1/pi`. |
| `jev/scores_<d>.parquet`, `jev/*.jsonl` | Frozen `v2_scope` answers for every design row (Jev sees title, source, URL words, locations, organizations, date), and the raw cache. |
| `gold_map/week_<d>.parquet` | Links each article in the two AI-labelled gold weeks to its frame `row_id`. |
| `labels/sample_v4.parquet` | Tune weeks: the 26,391 design rows chosen for relevance labels (see [Label designs](#label-designs)), with `final_weight` = 1 / (design pi x label pi). `sample.parquet` (v1, 3,460), `sample_v2.parquet` (4,960) and `sample_v3.parquet` (18,460) are the earlier versions; each version contains the one before. |
| `labels/labels_v4.parquet` | One label per row of sample v4: relevant / borderline / none, category, borderline type, whether the headline is usable, confidence, a one-sentence reason, labeller model and batch. The evaluation reads this file. `labels.parquet` (sample v2) and `labels_v3.parquet` hold the earlier rounds; each round carries the earlier labels over unchanged. |
| `labels/batch_map*.parquet`, `labels/batches*/` | Per labelling round (`batch_map.parquet` and `batches/` for the first, `_v3` and `_v4` for the next two): the blind batches the labeller saw (random ids + titles, guideline, instructions), its raw answers, and the private map back to rows. |
| `labels/screen_check/` | The screen's check on the tune weeks: `map.parquet` (every relevant title of labels v4 and 3,000 random none, blind ids, batches), `batches/` and `screen.parquet` (the answers). Summary in [screen_check.json](screen_check.json). |
| `labels/week_<d>/` | A week with the Jev-free design (the test week, the mining weeks): `phase1.parquet` (the random samples), `screen_map.parquet`, `screen_batches/` and `screen.parquet` (the loose screen), `sample.parquet`, `batch_map.parquet`, `batches/` and `labels.parquet` (the full labels; `_v2` names for a week drawn again, see below). Mining weeks also have `mining_table.parquet`: every labelled row with all of its frame fields (title, URL, source, Themes, V2Themes, Locations, ...) and its weights. |

| Weeks | Use |
|---|---|
| 20261005, 20261012 | Mining weeks: the raw material for designing methods (writing rules, mining keywords, training models). Never used to estimate recall or to select a method. Jev-free design with a larger coarse-miss sample; see [MINING_WEEKS.md](MINING_WEEKS.md). The first methods written from 20261005 (`mine_*`, `layer1_eval/mine_rules.py`) and their results: [MINE_RULES.md](MINE_RULES.md). |
| 20260921, 20260928 | Tune weeks: evaluate and compare methods here. Since the mining weeks exist (2026-10-27), no rule is written from them. |
| 20261019 | Test week, sealed, with the Jev-free design (no Jev answers). It is read only by `--final`, and every final run is appended to [final_runs.jsonl](final_runs.jsonl). |

## Evaluation rules

These rules decide which layer-1 method replaces the current one. `layer1-eval eval` applies them to every method and
[LEADERBOARD.md](LEADERBOARD.md) ranks the results.

### Metrics

- **Main metric:** absolute recall, against every article labelled `relevant`, counting English titles only. Recall
  is the weighted share of those articles the method passes (weight = 1 / the product of the inclusion probabilities
  of every sampling step), with a bootstrap 95% interval within the label strata. It is reported per tune week and
  pooled, together with a conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of
  the relevant articles the method drops there, all at once. The bound is reported only; the conditions below use the
  point estimate and the paired interval.
- **Non-English titles:** reported separately on the same reference, with no target.
- **Secondary metrics,** reported only, with no requirement attached:
  - recall against `relevant` + `borderline` with Jev score >= 0.55 (English titles, like the main metric);
  - pass rate: the share of all articles the method keeps, counted exactly over the frame;
  - articles per week left after Jev >= 0.55, i.e. what layer 3 would receive. This is exact for coarse-hit rows (all
    of them have a Jev answer) and estimated with the design weights for the rest.

  The two that need Jev are not available on a week with the Jev-free design.
- **Appendix:** recall against `relevant` *and* Jev score >= 0.55 (English titles), the main metric before absolute
  recall replaced it.

### Selection

- **Eligibility.** A method is eligible when both conditions hold, both on the main metric (absolute recall):
  1. on each of the two tune weeks, the main-metric point estimate is >= 0.94 (0.97 until 2026-10-28; lowered after
     title rules levelled off at about 94% on both tune weeks, see [MINE_RULES.md](MINE_RULES.md); `leaderboard`
     re-checks every stored result against the current value and rewrites the ones the change moves);
  2. the paired recall difference against `coarse` (method minus coarse, both weeks pooled, on the same bootstrap
     draws) has a 95% interval whose lower end is >= 0.
- **Winner.** Among eligible methods, the one with the lowest pass rate (both tune weeks pooled) wins. Nothing else is
  required.
- **Candidates.** There is no limit on how many methods are evaluated on the tune weeks (a working limit of ten
  applied during the first design rounds and was dropped on 2026-10-28).
- **Output.** `eval` prints a checklist that shows, per method and condition, whether it is met; `LEADERBOARD.md`
  shows the same for every evaluated method and names the winner.

### Slimming coarse

Rule written 2026-10-28, before any slim method was evaluated. A slim method keeps the vocabulary rules
(`mine_vocab`) and the exclusions and replaces coarse by less of it: one merged theme table (every theme of `STRONG`,
`WEAK` and `CQIAO_THEMES`; theme components are merged, never dropped) plus only those keyword components of coarse
(`LOOSE_KW`, `EXTRA_KW`, `DISRUPTION_KW`) that find a relevant article of their own on 20261005, one that no other
component and no vocabulary rule finds. Decision: a slim method replaces `mine_vocab_x` when its main recall on each
tune week is at most 0.5 points below `mine_vocab_x`'s on that week and it meets the eligibility conditions above;
otherwise `mine_vocab_x` stays. When several slim variants pass, the one with the lowest pass share is taken. The
component analysis and the results: [MINE_RULES.md](MINE_RULES.md), "Slimming coarse".

### Method constraints

- Rule-based and learned methods are both allowed.
- CPU only, no API calls, and `layer1` must process a whole week (~390,000 rows) in at most 10 minutes. `eval`
  measures the `layer1` call on each week (frame loading excluded); a method over the limit is not eligible.

### Standard output of every method

- **Miss diagnostics.** The articles the method drops that are labelled `relevant` or `borderline`, at any Jev score
  like the main metric (any language), broken down by category, borderline type, sector (Jev's sector tag) and countries
  mentioned (from GKG V2Locations, one name per country code). Each value is shown with its weighted share of the
  dropped total; an article can mention several countries, so country shares add up to more than 100%. The rows
  themselves are in `results/<name>_missed.csv`. On a week with the Jev-free design there is no sector.

### Guarding against overfitting the tune weeks

- Rules, keywords and training data come from the mining weeks only; the tune weeks are only for evaluating and
  selecting methods (from 2026-10-27; the baselines predate this rule, see their `DERIVED_FROM`).
- Every method module declares `DERIVED_FROM`: the weeks whose data or misses its rules were written from, or, for a
  learned method, the weeks it was trained on (the role `TRAINED_ON` used to have). A method written from the mining
  weeks lists them.
- Results on a week listed in `DERIVED_FROM` are marked in-sample.
- Condition 1 has to hold on at least one out-of-sample week.
- Reports always show the two tune weeks separately.
- The test week can never appear in `DERIVED_FROM`; `methods.load` refuses such a module.
- The tune weeks' label sample is fixed. Every top-up of it (the four sample versions in
  [Label designs](#label-designs)) was carried out before the design of any new method began; no further top-up is
  planned.

### Final

- **Acceptance on the test week** (written 2026-10-29, before the test week was sampled). `mine_vocab_x` meets the
  target when both hold on the test week's main metric:
  1. the paired recall difference against `coarse` (method minus coarse, same bootstrap draws) has a 95% interval
     whose lower end is >= 0;
  2. the recall point estimate is >= 0.94. A point estimate below 0.94 whose 95% interval contains 0.94 counts as
     consistent with the target.
- `mine_vocab_x` goes to the test week in its restructured form (2026-10-28: one theme table, LOOSE_KW and EXTRA_KW
  in the instrument list; fingerprint abb84651834f). Its tune-week result (2885a6a8f5df) was measured before the
  restructuring and not run again: on the four frozen weeks before the test week the two versions pass the same
  English titles, and differ on 3-9 non-English titles a week ([refactor_mine_vocab_x.json](refactor_mine_vocab_x.json),
  [MINE_RULES.md](MINE_RULES.md), "Restructuring mine_vocab_x").
- At most 3 methods ever go to the test week, and each runs there once. `eval --final` refuses a fourth method, a
  second run of the same method, and a method that has not been evaluated on the tune weeks. Every final run is
  appended to [final_runs.jsonl](final_runs.jsonl).
- The test week uses the Jev-free design (below); Jev is not run on it. It is screened and labelled blind once, before
  any final run.

### Human check

A human read every title in the coarse-miss region that the labeller called `relevant` in the first labelling round
and found the labels essentially right (2026-10-26). All 159 coarse-miss titles of that round labelled `relevant` or
`borderline` are in `review/human_review_159.csv`.

## Label designs

**Tune weeks (Jev design).** The frozen design rows are split into 8 strata per week, {coarse-hit, coarse-miss} x Jev
score {<0.1, 0.1-0.3, 0.3-0.55, >=0.55}, and each stratum is a simple random sample of its design rows. Per week:

| Stratum | Labelled | Of design rows |
|---|---:|---:|
| coarse-hit, Jev < 0.1 / 0.1-0.3 / 0.3-0.55 | 1,000 each | 11,000-22,000 each |
| coarse-hit, Jev >= 0.55 | 500 | ~13,600 |
| coarse-miss, Jev >= 0.55 | all | ~1,245 |
| coarse-miss, Jev 0.3-0.55 | 450 | ~3,300 |
| coarse-miss, Jev 0.1-0.3 | 3,000 | ~11,000 |
| coarse-miss, Jev < 0.1 | 5,000 | ~24,400 |

The sample grew over three labelling rounds (sample versions 1-2, 3 and 4), each drawing only from rows the one
before had not taken, all before the design of any new method began. Weight = 1 / (design pi x label pi). Reasons for
each number: `layer1_eval/label.py`.

**New weeks (Jev-free design: the test week and later ones).** No Jev answers are needed (`layer1_eval/screen.py`):

1. Coarse-hit: a simple random sample of 3,000, all fully labelled.
2. Coarse-miss: a simple random sample of 30,000, screened blind by subagents in batches of ~200 with one loose
   question, "could this be about trade: yes / no", erring on the side of yes. Every yes is fully labelled, and a
   simple random sample of 1,000 of the no's (2,000 until 2026-10-29; lowered before the test week was sampled).
3. Each step's inclusion probability is recorded (`pi1` for step 1 or the first half of step 2, `pi2` for the second
   half), and weight = 1 / (pi1 x pi2). Label strata: coarse-hit, coarse-miss screen yes, coarse-miss screen no.

The mining weeks use the same steps with a larger coarse-miss sample, to find more of what coarse misses: 60,000
coarse-miss screened and every yes fully labelled; the no's are not labelled. Of the 3,000 coarse-hit phase-1 rows a
simple random sample of 1,500 is labelled (`label_pi` = 0.5; together a simple random sample of 1,500 from coarse-hit).
Their labels come from Claude Code subagents at reasoning effort high in batches of 100 (`llm_effort` column); the
tune weeks' labels use effort xhigh in batches of 50. The test week (2026-10-29) is screened and labelled at effort
high in batches of 200 and 50, so its effort differs from the tune weeks'. With the weights, a rule's extra
pass count and the relevant articles among them can be estimated from the mining table; relevant articles among the
screen no's are not counted (in the screen check every one of 361 relevant titles was screened yes).

Week 20261005 was first drawn with 3,000 coarse-hit and 1,000 screen no's (`sample.parquet`, `batch_map.parquet`,
still frozen) but never labelled to the end; its labels come from the second draw, under the files' `_v2` names
(`config.WEEK_LABEL_ROUND`).

Week 20261012 is smaller. Its first screen of all 60,000 coarse-miss rows was lost before it was ingested; the second
screens a random 125 of the frozen map's 300 batches (`screen-subsample`, `config.WEEK_SCREEN_ROUND`): 25,000 rows,
a simple random sample of the phase-1 sample because the map shuffled the rows before cutting batches, so their `pi1`
is the phase-1 `pi1` x 25,000 / 60,000. Every yes is labelled; no coarse-hit row is (it adds the second set of
coarse-miss relevant titles, which is what the mining needs). Screen and labels at effort high, recorded in the
`screen_effort` and `llm_effort` columns; 20261005's screen ran at xhigh. The full draw stays frozen under the plain
names, the subset and everything screened from it under `_v2` (`phase1_v2.parquet`, `screen_map_v2.parquet`,
`screen_v2.parquet`, `screen_batches_v2/`).

Before any new week used it, the screen was checked on the tune weeks' labels (`screen-check-batches`,
`screen-check-ingest`): every title labelled relevant in v4 and a simple random sample of 3,000 labelled none, shuffled
and screened blind the same way. [screen_check.json](screen_check.json) has the share screened yes among the relevant
titles and among all checked titles, and the yes rate to expect on a week's coarse-miss sample (weighted; a range,
because borderline titles were not checked).

Full labels use the same blind batches, guideline and instructions in both designs.

## Add a method

Create `src/trade_risk_processor/layer1_eval/methods/<name>.py`:

```python
NAME = "<name>"                      # same as the file name
DESCRIPTION = "one line: what it tries"
COLUMNS = ("title", "english", "DocumentIdentifier", "V2Themes")   # frame columns it reads
DERIVED_FROM = ("20260921",)         # weeks the rules were written from / the model was trained on; () if none

def layer1(frame):                   # frame: those columns, indexed by row_id
    return frame["title"].str.contains("tariff", case=False)       # bool: keep; or float: higher = keep first

THRESHOLD = None                     # score methods only: keep when score >= THRESHOLD (needed to be selectable)
SOURCES = ()                         # optional: shared modules whose text is part of the method's fingerprint
```

- `layer1` must return one value per row, on the frame's index. It sees every frame row, including rows Jev never answered.
- Any GKG column can be used: `Themes`, `V2Themes`, `Locations`, `V2Locations`, `Organizations`, `Persons`, `GCAM`, `V2Tone`, `Extras`, `SourceCommonName`, `DocumentIdentifier`, `crawl_time`, `n_copies`, ... Run `uv run python -c "from trade_risk_processor.layer1_eval import frame; print(frame.columns('20260921'))"` for the full list.
- Load only the columns you need: a whole week holds about 390,000 rows.
- The existing rules (`rules.components`, the baselines in `methods/`) can be imported and reused. A combination's `DERIVED_FROM` is the union of its parts'. Rules written from the mining weeks live in `layer1_eval/mine_rules.py` (`keep(frame, themes=..., exclude=...)`), `mine_vocab.py` (the vocabulary pair rules), `mine_vocab2.py` and `slim.py` (coarse with its redundant parts taken out); a method that imports a shared module like these lists it in `SOURCES`, so the fingerprint changes when the shared text does.

## Evaluate it

```bash
cd src/data-processor && uv sync --group jev
uv run layer1-eval list
uv run layer1-eval eval <name>                 # both tune weeks: metrics, selection checklist, diagnostics
uv run layer1-eval compare coarse <name>       # <name> minus coarse on the main metric, same bootstrap draws
uv run layer1-eval leaderboard                 # rebuild LEADERBOARD.md from results/
uv run layer1-eval eval <name> --final         # the sealed test week: at most 3 methods, once each
```

Output goes to `results/<name>.json` and `.md`, plus `<name>_missed.csv` (the dropped relevant and borderline articles behind the diagnostics, with weight, label, reason, Jev score, countries, title and source). A score method also gets `<name>_curve.csv`, the pass count at every threshold on the main reference.

## More on the numbers

- **Relevance labels.** Each sampled title was labelled by Claude Opus 5.5 in a clean subagent context, in blind batches of ~50: it saw only the guideline, the instructions and random ids with titles (no source, URL, Jev score, rule or stratum). Fuel or gas price news with no named supply event, and summits, visits or investments with no named measure, are always `borderline`. In each labelling round 100 titles were labelled twice in separate batches; the agreement is in `label_consistency.json` (first round), `label_consistency_v3.json` (second), `label_consistency_v4.json` (third) and the report.
- **Conservative bound on the main metric.** Every label stratum's dropped relevant articles go to their 97.5% Clopper-Pearson upper limit at once, based on the rows the method rejects. Where a method drops rows but no sampled relevant article was dropped, the limit reflects sample size alone: with 0 relevant in 5,000 labelled titles a week, coarse-miss Jev < 0.1 (~202,000 articles) allows up to ~149 dropped relevant articles a week, and coarse-miss Jev 0.1-0.3 (3,000 of ~92,000) up to ~113. A method that rejects coarse-hit rows is bounded there by 1,000 labels per stratum (0 of 1,000 allows up to 0.37% of the stratum, ~50-80 articles) and 500 at Jev >= 0.55.
- **Jev as reference** (appendix B of the baseline report, the earlier reference). An article is a Jev positive if its v2_scope score, max(1 − P(none), P(trade_effect)), is at least `t_ref` (0.3, and 0.55). Most Jev positives outside the coarse rule are positive only because P(trade_effect) ≥ 0.3 while Jev's own category for them is `none`, which is why labels replaced it.
- **Gold recall** (appendix B): recall against all AI-labelled gold-relevant articles of the gold weeks; noisy, since one gold `N_rest` article carries a weight of about 1,370.
- **Jev noise.** Jev is not deterministic. Asked twice, its positive call agreed on 97.8–99.2% of 500 articles per week (`jev_repeat_*.json`).

## Rebuild the frozen data

Teammates without the files can rebuild them. The frames come out row for row the same from the same GDELT batches; the Jev answers will differ slightly, because Jev is not deterministic.

```bash
cd src/data-collector && COLLECTOR_DATA_DIR=... COLLECTOR_RUN_BUDGET_S=36000 uv run collect --backfill 20260921000000 20261004234500
cd ../data-processor
uv run layer1-eval build-frame --week 20260921 && uv run layer1-eval design --week 20260921 && uv run layer1-eval gold-map --week 20260921
uv run layer1-eval jev --pilot 2000            # check cost first: ~2,600 tokens per call
uv run layer1-eval jev --week 20260921 && uv run layer1-eval jev-repeat --week 20260921
```

The same steps apply to 20260928. Building the two tune weeks cost about $18 in Jev calls and took about 10 minutes.

Relevance labels on the tune weeks, one labelling round per sample version (the first round labelled v1 and v2 together):

```bash
uv run layer1-eval label-sample --version 1 && uv run layer1-eval label-sample --version 2
uv run layer1-eval label-batches --version 2 --workdir <dir>   # blind batch files; give each in/<batch>.json to a clean labeller
# each labeller reads guideline.md + instructions.md + its batch and writes out/<batch>.jsonl; record the model per
# batch in <dir>/models.json ({"m001": "claude-opus-5-5", ...})
uv run layer1-eval label-ingest --version 2 --workdir <dir>    # checks every batch, freezes labels.parquet and the batches
uv run layer1-eval label-sample --version 3                    # then the same three steps with --version 3 and a new <dir>,
                                                               # and again with --version 4
uv run layer1-eval review-export                               # every coarse-miss relevant/borderline title, for a human check
```

A new week with the Jev-free design (the test week 20261019, after its GKG batches are collected):

```bash
uv run layer1-eval screen-check-batches --workdir <dir0>      # once: the screen on tune-week relevant + 3,000 none
uv run layer1-eval screen-check-ingest --workdir <dir0>       # -> screen_check.json
uv run layer1-eval build-frame --week 20261019
uv run layer1-eval screen-sample --week 20261019               # 3,000 coarse-hit + 30,000 coarse-miss
uv run layer1-eval screen-batches --week 20261019 --workdir <dir>   # blind screen batches of ~200, one yes/no each
# each screener reads guideline.md + instructions.md + its batch and writes out/<batch>.jsonl; models.json as above
uv run layer1-eval screen-ingest --week 20261019 --workdir <dir> --effort high
uv run layer1-eval label-sample --week 20261019                # every yes, 1,000 of the no's, the coarse-hit sample
uv run layer1-eval label-batches --week 20261019 --workdir <dir2> && uv run layer1-eval label-ingest --week 20261019 --workdir <dir2> --effort high
```

The mining weeks run the same steps (`build-frame` through `label-ingest`, with `--week 20261005` or
`--week 20261012`; the sizes follow from the week; `label-batches --batch-size 100`, `label-ingest --effort high`;
for 20261012 `screen-subsample` replaces `screen-batches` and `screen-ingest --effort high` follows it), then:

```bash
uv run layer1-eval mine-table --week 20261005                  # labelled rows + every frame field, frozen
uv run layer1-eval mine-summary                                # MINING_WEEKS.md
```

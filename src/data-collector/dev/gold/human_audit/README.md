# Human audit of the AI gold labels

The v2-scope gold labels for weeks 2026-09-21 and 2026-09-28 (`../scope_week_*.jsonl`, 3,000 articles) were written
by an AI labeler. In this audit, one human relabeled 140 of those articles without seeing the AI labels. The goal is
to see where the human and AI labels differ: by category, by AI confidence, and among articles that layer 1 of the
news filter drops.

Everything specific to the audit lives in this folder. The weekly gold files and `GUIDELINES_v2_scope.md` stay in
`../`.

```text
dev/gold/human_audit/
├── README.md                    this overview
├── ANNOTATION.md                annotation manual: browser workflow, export format, labeling rules
├── human_audit_sample.py        draws the sample; on rerun only verifies the files
├── human_audit_html.py          blind labeling pages: build, ingest, check, selftest
├── human_audit_eval.py          validation; writes human_gold.csv and the report
├── human_audit_ui/              app.js, app.css for the labeling pages
├── human_audit_blind.csv        the 140 audit articles as the annotator saw them (no AI labels)
├── human_gold.csv               shareable human reference labels (columns below)
├── human_audit_report.md        evaluation report
├── calibration/                 calibration_blind.csv: 10 practice articles, outside the sample
├── key/                         private key: gold ids, AI labels, layer-1 decisions, cells, weights, manifest
└── labels/                      raw annotation export, kept unchanged
```

## Sampling (140 articles)

The 3,000 gold articles split into 9 cells by three things: the layer-1 decision, the AI category and the AI
confidence.

- **D1-D3, dropped by layer 1:**
  - D1: AI relevant (3 audited).
  - D2: AI `none`, medium/low confidence (15).
  - D3: AI `none`, high confidence (25).
- **K1-K6, kept by layer 1:** AI `policy`, `disruption` or `none`, each at high or medium/low confidence
  (15, 15, 10, 15, 20 and 22 audited).

Each cell is a simple random sample with seed 215, and the 140 articles are shuffled into anonymous ids
`h001`-`h140`. The quotas deliberately over-sample relevant, low-confidence and dropped articles. Each row therefore
carries a `final_weight`:

`final_weight` = gold-sample weight x cell size / audited count

This is the inverse of the row's inclusion probability. Unweighted numbers describe the sample only; numbers meant to
describe the two weeks must be weighted. Cell sizes are in `key/manifest.json` and in the report.

## Workflow

1. **Calibration.** 10 practice articles drawn from outside the sample (`calibration/`) were labeled and
   discussed. The criteria were then aligned with a teammate. Calibration articles are never evaluated.
2. **Blind annotation.** The annotator used local browser pages and gave each article:
   - first, a title-only category and confidence;
   - optionally, after opening the article, a separate after-reading category.

   The AI labels, filter decisions and weights stayed in `key/` until labeling was done. Details are in
   `ANNOTATION.md`.
3. **Validation.** `human_audit_eval.py` checks four things:
   - the sample, key and gold inputs match the recorded sha256;
   - the raw export is complete and well formed;
   - the calibration set is disjoint from the sample;
   - the only change to the labels is the after-reading rule. Under that rule, an opened article with no new
     after-reading category keeps its title-only category (10 articles).
4. **Evaluation.** The same script writes `human_gold.csv` and `human_audit_report.md`.

## Scripts

| Script | Responsibility |
|---|---|
| `human_audit_sample.py` | Draws the sample and calibration set and writes the blind files, `key/` and the manifest. On rerun it only checks that the files match a fresh build; it never overwrites them |
| `human_audit_html.py`, `human_audit_ui/` | Blind labeling pages and their commands: `build`, `ingest` (store an export), `check`, `selftest` |
| `human_audit_eval.py` | Validates the labels and writes the shareable CSV and the report. `--check` verifies the outputs without writing anything |

## How to run

All commands run from `src/data-collector`. [`ANNOTATION.md`](ANNOTATION.md) has the detailed labeling instructions.

1. **Generate the annotation pages.** They go to `dev/gold/human_audit/html/`, which is not in git:

   ```bash
   uv run python dev/gold/human_audit/human_audit_html.py build
   ```

2. **Open the interface in Chrome.** Labels autosave in the browser:

   ```bash
   open -a "Google Chrome" dev/gold/human_audit/html/index.html
   ```

3. **Export and ingest labels.**
   1. Click **Export CSV** on any page. This saves `~/Downloads/human_audit_labels_<UTC time>.csv`.
   2. Store the file in `labels/` and check it:

      ```bash
      uv run python dev/gold/human_audit/human_audit_html.py ingest ~/Downloads/human_audit_labels_<time>.csv
      uv run python dev/gold/human_audit/human_audit_html.py check
      ```

      `ingest` never overwrites an earlier file. `human_audit_eval.py` pins the final export
      (`FINAL` and its sha256), so a newer ingested file is only used after `FINAL` is updated on purpose.

4. **Validate and reproduce the evaluation:**

   ```bash
   uv run python dev/gold/human_audit/human_audit_sample.py          # sample and key match a fresh build (seed 215)
   uv run python dev/gold/human_audit/human_audit_eval.py --check   # labels valid; CSV and report up to date
   uv run python dev/gold/human_audit/human_audit_eval.py           # regenerate human_gold.csv and the report
   uv run python dev/gold/human_audit/human_audit_html.py selftest  # labeling tool tests (Chrome part optional)
   ```

## `human_gold.csv` columns

| Column | Meaning |
|---|---|
| `gold_id`, `week` | join keys to `../week_<week>.csv` and `../scope_week_<week>.jsonl` (`gold_id` = `id`) |
| `audit_id` | id in the audit pages and label exports (`h001`-`h140`) |
| `date`, `source`, `title`, `url` | article metadata |
| `human_category` | **primary reference label**, judged from the title only: `policy`, `disruption` or `none`. `unreadable` means there is no reference label; treat it as missing |
| `human_confidence`, `human_notes` | confidence (`high`, `medium`, `low`) and an optional note for the title-only label |
| `opened_article`, `category_after_reading`, `notes_after_reading` | the optional after-reading label, kept separate; it never replaces `human_category`. No after-reading confidence was collected |
| `title_label_changed_after_opening` | `yes` if the title-only label was edited after opening the article |
| `review_flags` | `;`-separated list of: `unreadable_title`, `confidence_missing`, `title_changed_after_opening`, `seen_before_labeling` (the article and its AI label were discussed while the audit was planned) |

## Limitations

- **Single annotator, no adjudication.** These are human reference labels pending team review, not ground truth.
  An AI-human disagreement is an observed difference, not a confirmed AI error.
- **Titles only.** GDELT has no description, so labels are judged from titles; 13 titles were `unreadable`.
- **Weighted agreement is dominated by cell D3,** which carries about 82% of the weight.
- **No layer-1 recall estimate.** The audit does not estimate population-level layer-1 recall: too few dropped
  articles are audited to bound the number of relevant ones they contain.
- **Open review items** (h042, the `unreadable` cases and others) are listed in the report and flagged in
  `review_flags`.

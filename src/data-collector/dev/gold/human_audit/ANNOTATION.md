# Human audit: annotation manual

How the 140 audit articles were labeled: audit versions, files, the browser workflow, the export format and the
labeling rules. For the purpose, sampling, outputs and how to reproduce the evaluation, see `README.md`.

## Audit versions

| Version | Status | Labels | Browser storage key |
|---|---|---|---|
| v1 | stopped 2026-10-23 (42/140 in the last export), archived | `archive/v1/` | `human_audit:aa757cac202e` |
| v2 | complete 2026-10-24 (140/140), restarted from scratch after the criteria were aligned with a teammate | `labels/v2/` | `human_audit:aa757cac202e:v2` |

Same 140 articles, audit ids, cells, weights, seed and key in every version; only the human labels restart.
`AUDIT_VERSION` in `human_audit_html.py` sets the version: pages, export file names, the `audit_version` column,
the storage key and `labels/<version>/` all follow it, so labels of one version never load into another.

## Files

| File | Open while labeling? | Content |
|---|---|---|
| `html/index.html`, `html/page_01.html`-`page_10.html` | yes | labeling pages, 14 articles each (built from the blind CSV; local only, not in git) |
| `human_audit_blind.csv` | yes (read-only) | 140 audit articles in random order, ids `h001`-`h140`; source of the pages |
| `labels/v2/human_audit_v2_labels_<time>.csv` | yes | ingested v2 exports, one new file per ingest; `20261024-103321-207544` is the final one |
| `labels/v2/human_audit_v2_blank.csv` | yes | clean v2 starting point: 140 rows, every label field blank (local only, not in git) |
| `archive/v1/` | yes | final v1 export, labeled calibration, `MANIFEST.json` with sha256 (v1 pages and earlier snapshots local only) |
| `calibration/calibration_blind.csv` | yes | 10 practice articles (labeled in v1, unchanged), not part of the audit |
| `key/` | **no** | original gold ids, AI labels, filter decisions, strata, weights, manifest |

Do not open anything in `key/`, the gold `scope_week_*.jsonl` / `week_*.csv` files or the Jev outputs until all 140
audit rows are labeled. Do not search the repository for a title.

## Workflow (browser)

All commands run from `src/data-collector`.

1. Build the pages (not in git; rebuild after a fresh checkout or when `human_audit_blind.csv` or
   `human_audit_ui/` changes):

       uv run python dev/gold/human_audit/human_audit_html.py build

2. Open `html/index.html` in Chrome (Finder: right-click > Open With > Google Chrome, or
   `open -a "Google Chrome" dev/gold/human_audit/html/index.html`). Work page by page.
3. For each article:
   - **Stage 1, title only**: `category` and `confidence` (required), `notes` (optional), judged from title,
     source, URL words and date.
   - **Stage 2, after reading (optional)**: "Open article" is enabled once category and confidence are set; it opens
     a new tab, records `opened_article = yes` and locks stage 1 (category, confidence and title-only notes). Then set the revised category and optional notes. Leave stage 2
     as "not opened" to stay title-only, or pick "no, chose not to read" / "URL unavailable". Changing a locked
     stage-1 label needs a confirmation and flags the row (`title_label_changed_after_opening = yes`).
4. **Save**: every change autosaves in Chrome's local storage (shared by all pages and kept across restarts in the same
   Chrome profile). This is a convenience, not the record: click **Export CSV** after each page and before closing
   Chrome. The file lands in Downloads as `human_audit_v2_labels_<UTC time>.csv` (each export is a full snapshot of
   all 140 rows). Then store it in the repo:

       uv run python dev/gold/human_audit/human_audit_html.py ingest ~/Downloads/human_audit_v2_labels_<time>.csv

   `ingest` checks the file against the audit sample, writes a new `labels/v2/human_audit_v2_labels_<time>.csv` and
   never overwrites an earlier one. It refuses files from another audit version (v1 exports have no `audit_version`
   column; `--allow-version-mismatch` overrides). It skips a file identical to the latest one and refuses a file that would empty labels
   present in the latest one (`--allow-removals` overrides).
5. **Resume**: reopen any page in the same Chrome profile. On another browser, or if storage was cleared, click
   **Import CSV** and choose the latest export (or the latest file in `labels/v2/`); it warns before replacing labels.
   A file from another version (e.g. a v1 export) is only imported after you type its version in a warning dialog.
   **Reset v2 browser labels** on the index page clears the v2 storage only, after typing `RESET v2`.
6. Check progress and problems at any time (never shows AI labels):

       uv run python dev/gold/human_audit/human_audit_html.py check

`uv run python dev/gold/human_audit/human_audit_html.py selftest` re-runs the setup checks: page-to-CSV mapping, no key data in the
pages, JS/Python CSV round trips, ingest safety and a headless Chrome test of the page logic.

## Label columns (export format)

| Column | Values | Rule |
|---|---|---|
| `audit_id`, `date`, `source`, `title`, `url`, `url_slug` | read-only | `url_slug` = words from the URL path (GDELT has no description) |
| `category` | `policy`, `disruption`, `none`, `unreadable` | title only |
| `confidence` | `high`, `medium`, `low` | about relevant vs `none`; may be blank if `unreadable` |
| `notes` | free text | optional; the page shows a reminder when `confidence` is `low` and there is no note |
| `opened_article` | blank, `yes`, `no`, `unavailable` | blank or `no`/`unavailable` = title-only |
| `category_after_reading` | blank or a category | only when `opened_article` is `yes` |
| `notes_after_reading` | free text | optional |
| `title_labeled_at`, `opened_at` | UTC timestamps | set by the page; show stage 1 came before opening |
| `title_label_changed_after_opening` | blank or `yes` | set by the page |
| `audit_version` | `v2` | set by the page; missing in v1 exports |

`unreadable` is for a title you cannot read or understand at all; never skip a row.

## Labeling rules (summary of `../GUIDELINES_v2_scope.md`)

A story is relevant if it could plausibly change the cost, timing, legality or availability of goods traded across
borders, for anyone in the world. It must fit one of two categories:

- `policy`: a specific government trade-policy measure or a concrete development in one, by any country, in any
  direction: tariffs and duties, import or export bans, quotas, licences, export controls, anti-dumping and
  countervailing duties, safeguards, trade deals and negotiations, trade-related sanctions and their waivers,
  de minimis, customs and rules-of-origin rules, trade-related subsidies or local-content rules. Reactions to and
  effects of a named measure count.
- `disruption`: a non-policy event that affects the physical or commercial flow of traded goods: port, canal or
  shipping-lane closures or congestion; attacks on shipping; logistics, port, rail or factory strikes; natural
  disasters, fires or accidents that hit production or transport of traded goods; shortages of traded inputs or
  commodities; sharp commodity or freight price moves explained by a supply event; a major producer halting output
  or exports of a traded good.
- `none`: everything else, including general macro and markets (inflation, rates, stock moves, earnings) unless tied
  to a specific supply event or trade measure; purely domestic events; sports trades; sanctions that only list people
  or firms without restricting goods; politics where trade is only mentioned in passing.

Examples: "US raises tariffs on Vietnamese furniture" -> policy. "China halts rare-earth magnet exports" -> policy.
"Houthis attack container ship in Red Sea" -> disruption. "Strike shuts Port of Montreal" -> disruption.
"Drought cuts Brazil coffee crop, prices jump" -> disruption. "Fed holds rates steady" -> none.
"Yankees trade pitcher" -> none. "EU sanctions 1,600 Russian individuals" -> none.

No web search. If unsure, make the best call and lower `confidence`.

## Calibration

`calibration/calibration_blind.csv` was labeled by editing the CSV directly; check it with
`uv run python dev/gold/human_audit/human_audit_sample.py --check-labels`. It is never part of the evaluation.

# Adjudication queue: prefill and blind review

Input: `../data/registry/adjudication_queue.csv` (69 rows, one per document and reason; reasons are explained in
`../README.md`, section "adjudication_queue.csv"). Documents run from 2018-06-20 to 2024-12-16; nothing dated 2025 or
later was opened.

| File | What it is |
|---|---|
| `queue_prefilled.csv` | All 69 rows: the original columns plus `suggested_resolution`, `source_passage`, `source_location`, `confidence`, `note`, `suggested_by`, `blind_second_review`. `resolution`, `resolved_by` and `resolved_at` are blank. |
| `blind_review_10.csv` | The 10 rows for the second reviewer: only the queue's own columns, with blank `resolution`, `resolved_by`, `resolved_at`. No suggestion, passage, confidence or note. |
| `select_blind.py` | Draws the 10 rows with `random.Random(215)`, stratified by reason (the 4 largest reasons get 1 row each, the other 6 go to reasons in proportion to their counts). It reads only the raw queue, and it was run before any suggestion was written. |
| `check_passages.py` | Asserts that every quoted piece is a verbatim substring of `../data/raw/fr/text/<document_number>.txt` (whitespace normalised only), that `source_location` points at it, that the resolution columns are blank, and that the blind file is the sampled set. |

Run both from the repo root: `python3 src/measure-registry/adjudication/select_blind.py`, then
`python3 src/measure-registry/adjudication/check_passages.py`.

**The suggestions are unverified.** They were prefilled by Claude from the FR text alone. Treat them as a draft to
confirm, never as labels.

## Resolution format, by reason

Dates are YYYY-MM-DD. Lists are named as USTR names them (List 1-3, List 4A/4B), with the annex in brackets.

| Reason | Format |
|---|---|
| `no_docket` | `link: <docket>[, <docket>...] (<what the notice does>)`, or `own_candidate: <kind> - <what it is>`. Exclusion-chain notices link to `china_tech_transfer:undocketed-exclusions` or to their exclusion docket. |
| `multiple_body_dockets` | `link: <docket> (own)`, followed by what the other dockets are (parent or cross-reference). |
| `final_without_date` | `scheduled_effective: <date> (<what applies>)`, or `no_effective_date: <postponement / continuation / ...> - <why>`. |
| `multiple_scheduled_dates` | `<part>: <date> = <true effective date / rate step / end of transit window / ...>`, one entry per date, separated by `;`. |
| `tranche_split` | `tranches: <list or annex> \| <scheduled effective date> \| <rate>; ...`, or `tranches: none - <why>`. |
| `conflicting_stages` | `<stage>: <part> \| <rate> \| <date> -> <candidate it belongs to>; ...` |
| `date_without_year` | `not_a_schedule: '<text>' = <what it refers to>`, or the dated reading. |
| `suspended`, `suspension` | `suspended: <what> from <date> <until when>; <settlement consequence>`. |
| `scope_search_only` | `in_scope: yes\|no - <reason>`. |

`confidence` is high, medium or low. `note` says what the reviewer must check: another document, HTS lines in a
graphic annex, a convention call. `source_location` is `char N`, a character offset into the raw `.txt`.

## How to review

1. **Primary reviewer** works in `queue_prefilled.csv`. For each row, open the document at `source_location`, then
   confirm or edit the suggestion, writing the final answer in `resolution` (same format). Fill `resolved_by`
   (your name) and `resolved_at` (YYYY-MM-DD). Do not overwrite `suggested_resolution`, because agreement with the
   prefill is measured too.
2. **Second reviewer** fills `blind_review_10.csv` from the documents only (`html_url` or the cached text), **without
   opening `queue_prefilled.csv`** or talking to the primary reviewer about these rows.
3. **Agreement** on the 10 rows: report raw agreement (exact match after normalising format) for each field
   (docket, date, rate). Where the answers fall into categories (for example link target, or
   effective / postponed / suspended / none), also report Cohen's kappa. With 10 rows kappa is noisy, so report it
   with the counts. Disagreements go to a third person, who adjudicates them (PLAN section 4.1).

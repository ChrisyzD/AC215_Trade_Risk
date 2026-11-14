# Measure Registry

A candidate-measure registry for **US Section 301 actions published 2018-01-01 to 2024-12-31**, built from the
Federal Register (FR) API. It answers, for each action: which documents belong to it, which stage each document
marks, when each became knowable, and what effective date the text schedules. This is the first official-stream
track in [docs/ambition/PLAN.md](../../docs/ambition/PLAN.md) (sections 2, 3.1 and 4.2).

The registry uses rules, and the rules are not the judge. Cases they cannot settle go to an adjudication queue
for people to resolve. A scheduled effective date is what a notice *says*. Whether duties actually applied is
checked later against HTS releases (PLAN section 4).

## Run

```bash
uv sync
export REGISTRY_DATA_DIR=./data                                 # the default
uv run registry fetch-fr --start 2018-01-01 --end 2024-12-31    # network: about 4 minutes, ~220 requests
uv run registry build                                           # offline: about 2 s
uv run pytest -q                                                # offline, on recorded fixtures
```

`fetch-fr` sends one request at a time, with a 1 s pause between them. The FR API is open: no key, no signup.
`build` reads only what `fetch-fr` stored, so it can be run again without the network.

## The quarantine

2025 is the sealed evaluation period (PLAN sections 5 and 7). **Nothing published on or after 2025-01-01 may be
fetched, stored or processed.** `quarantine.py` enforces this with a guard that raises `QuarantineError`. The guard
runs at four points:

1. the CLI window, before anything touches the network;
2. every API response page, before it is written;
3. every document body, before it is fetched;
4. every raw page and body that `build` reads.

A document with no publication date also raises, because an unknown date cannot be shown to fall before the
seal. `tests/test_quarantine.py` covers each entry point, including a real 2024 record re-dated into 2025.

The seal applies to *publication* dates. A 2024 notice that schedules duties for 2025 (for example, the four-year
review's increases) was knowable in 2024, so it stays in the registry.

## What `fetch-fr` stores

Everything is stored under `$REGISTRY_DATA_DIR/raw/fr/`. The repo ignores `data/`.

| Path | Contents |
|---|---|
| `documents/<YYYY>_p<N>.json` | Every USTR document published that year (all fields in `config.FR_FIELDS`), one file per response page. Each file wraps the API response with `request_url`, `fetched_at`, `window` and `page`. |
| `term/<YYYY>_p<N>.json` | The same window queried through the FR full-text search for `"Section 301"`, keeping only the document number and publication date. The search engine's verdict is one of the scope signals. |
| `text/<document_number>.txt` + `.meta.json` | The plain-text body of each in-scope document, with `url`, `fetched_at`, `sha256`. The bodies supply docket numbers that the API's `docket_ids` field leaves out. |

The API returns at most 2,000 results per query. USTR publishes about 60 documents a year, so the fetch uses
one query per calendar year and raises if any query's count goes over the cap.

## What `build` writes

The outputs go to `$REGISTRY_DATA_DIR/registry/`.

### `documents.parquet`: one row per USTR document (in scope or not)

| Column | Meaning |
|---|---|
| `document_number`, `citation`, `type`, `action`, `title`, `abstract`, `html_url`, `raw_text_url`, `pdf_url` | As the API gives them |
| `publication_date` | FR publication day |
| `public_inspection_at` | Filing time on public inspection, read from the epoch in `public_inspection_pdf_url`. It matched the public-inspection endpoint's `filed_at` to within a minute on four documents. It is dropped if it falls after the publication day or more than 30 days before it. |
| `available_at`, `available_at_source` | When the document became knowable: `public_inspection_at` if known, else the publication day at 12:00 UTC (late on purpose: the FR is online by 06:00 Eastern) |
| `in_scope`, `scope_rule`, `fr_search_hit` | Whether this is a Section 301 document, and the rule that decided (below) |
| `investigation`, `investigation_rule` | e.g. `china_tech_transfer`, `large_civil_aircraft`, `dst_france`, `vietnam_currency`, `china_shipbuilding` |
| `docket_ids_raw` | The API's docket strings, untouched |
| `api_docket_ids`, `text_docket_ids` | Dockets normalised to `USTR-YYYY-NNNN`, from the API field and from the body |
| `docket_id`, `docket_rule`, `candidate_id` | The docket the document is filed under and the candidate it joins (below) |
| `effective_on`, `dates`, `comments_close_on` | As the API gives them. `effective_on` is usually empty for USTR notices. |
| `stages`, `stage_rules`, `primary_stage` | Every stage rule that fired, and the highest-precedence stage |
| `extracted_dates`, `extracted_date_spans`, `extracted_date_sources`, `extracted_date_about_exclusion`, `extracted_date_suspended` | Every date stated in effect language, with the sentence it came from (provenance) and the field it came from (`dates`, then `abstract`) |
| `scheduled_effective_dates`, `scheduled_effective_spans` | For final and modified notices: the extracted dates that are not about exclusions or suspensions, with the API's `effective_on` as a fallback. **Scheduled, not verified.** |
| `dates_without_year`, `tranche_markers`, `suspended_language` | Signals that send a document to the queue |
| `fetched_at`, `raw_file`, `has_text` | Provenance |

### `stage_events.parquet`: one row per fired rule

`candidate_id, document_number, stage, date, available_at, rule, evidence`. A document that fires two rules (a
notice acting on List 1 while proposing List 2) gives two events. Every `scheduled_effective` event carries its
matched sentence in `evidence`.

### `candidates.parquet`: one row per candidate

`candidate_id, kind (action | exclusion | review | other), investigation, dockets, n_documents,
document_numbers, first_seen (earliest available_at), first/last_publication_date, first_title, stage_history
("2018-06-20 final+proposed; ..."), stages, latest_ladder_stage, scheduled_effective_dates, status,
needs_adjudication`.

Each status reflects the last document in the window: `scheduled_effective`, `final_no_scheduled_date`,
`determined_no_action_yet`, `proposed`, `investigation_open`, `petition`, `review_open`, `suspended`,
`terminated`, `withdrawn`, `exclusion_process`.

### `adjudication_queue.csv`: what the rules cannot settle

One row per document and reason, with blank `resolution, resolved_by, resolved_at` columns for the reviewer. The
reasons:

| Reason | Meaning |
|---|---|
| `no_docket` | An action document with no resolvable docket. It is its own `FR-<number>` candidate until a person links it. |
| `multiple_body_dockets` | No API docket, and the body names more than one docket (often its own plus earlier ones) |
| `conflicting_stages` | One notice fires final and proposed, or terminated with another ladder stage: usually a tranche split |
| `final_without_date` | A final or modified notice with no extractable effective date |
| `multiple_scheduled_dates` | More than one scheduled date: rate steps, tranches, or a stray reference date |
| `date_without_year` | e.g. "January 1 of the corresponding year": the extractor cannot date the step |
| `tranche_split` | A final or modified notice that mentions lists, annexes B+ or "$N billion" tranches |
| `suspension`, `suspended` | The notice suspends duties: neither in force nor terminated |
| `effective_on_disagrees` | The API's `effective_on` does not match the extracted dates |
| `scope_search_only` | In scope only because the FR search matched "Section 301" |
| `investigation_unknown` | No investigation rule matched |

The adjudicated case set in PLAN section 4.1 (every action and tranche, with its three dates) starts from this queue
and from the candidates of kind `action`.

### `manifest.json`

Includes the source query, `quarantine_start`, the publication window, every input file (path, SHA-256,
`fetched_at`, rows), every output (rows, SHA-256), the counts below, `code_version` (`GIT_SHA` or `CODE_VERSION`
from the environment, else `git rev-parse HEAD`), and `created_at`.

## The rules

All the rules are regular expressions in `parse.py` and `stages.py`; queue reasons are in `adjudication.py`. Each output row names the rule that produced it.
There is no LLM in this service.

**Scope** (`parse.scope`). The rules check the title, action and abstract of every USTR document, in this order:

1. Out: Special 301, Notorious Markets, or Section 182 (the annual IP review, which is not a Section 301 action).
2. Out: information-collection and paperwork notices.
3. Out: "Waiver of Discriminatory Purchasing" notices, which fall under Section 301 of the Trade Agreements Act of
   1979 (procurement), not the Trade Act of 1974.
4. In: the text mentions Section 301, or names the China technology-transfer investigation.
5. In, and queued: only the FR full-text search matched.

**Stages** (`stages.RULES`). The rules run on the title, and every rule that matches fires. The vocabulary follows
PLAN section 3, plus labels the documents needed:

- **Ladder:** `initiated`, `proposed`, `determination`, `final`, `modified`, `terminated`, `withdrawn`.
  - `determination` is separate from `final`. A Section 301 determination that practices are actionable often
    imposes nothing: India's DST determination came in January 2021, its proposed action in March, and its
    (suspended) action in June.
- **Side stages:** `exclusion` and `extended` mark exclusion processes and their extensions. They never undo
  effectiveness (PLAN section 4.2).
- **Other stages:**
  - `petition`;
  - `review` (four-year review openings);
  - `procedural` (hearings, comment-period extensions, corrections);
  - `unclassified` (no rule fired; queued).
- **Scheduled effective dates:** a `scheduled_effective` event is emitted only for final or modified notices,
  from a sentence with effect language ("effective", "applicable", "entered for consumption", "increase",
  "impose") and no comment or hearing language. Dates right after "published", "on or before", "through",
  "until", or "terminate" are skipped, and so are dates right before "notice", "action", or "(84 FR". **This is
  the in-force stage in PLAN terms, and it is not verified.**

**Dockets and candidates** (`candidates.assign_candidates`):

1. Dockets that appear together in one document's API field (for example, "Docket Nos. USTR-2024-0024 and
   USTR-2024-0025") form one candidate, named after the lower docket.
2. If the API field is empty but the body names exactly one docket, the document joins that docket's candidate
   (rule `docket.text_single`).
3. Otherwise there is no docket:
   - Exclusion, extension and procedural notices pool into `<investigation>:undocketed-exclusions`. They do not
     decide whether an action took effect.
   - Any other document becomes its own candidate `FR-<number>` and is queued.

## Results of the run on 2026-11-01 (code 936dba3, plus this uncommitted service)

| | |
|---|---|
| USTR documents 2018–2024 | 430 (FR search hits for "Section 301": 206) |
| In scope | 198. Out of scope: 208 with no Section 301 signal, 15 Special 301, 6 paperwork, 3 procurement waivers. |
| Distinct dockets | 53 (45 used as candidate dockets) |
| Candidates | 74: 49 action, 24 exclusion, 1 review |
| Stage events | 70 exclusion, 49 extended, 33 scheduled_effective, 27 modified, 14 proposed, 12 determination, 10 final, 9 initiated, 5 review, 5 procedural, 4 terminated, 1 petition |
| Final or modified notices | 36. 24 have a scheduled date; 12 do not. |
| Adjudication queue | 69 rows |

## Second track: AD/CVD (antidumping and countervailing duty investigations)

```bash
uv run registry fetch-adcvd     # ITC + Commerce notices 2018-2024 into raw/adcvd/, ITC investigation bodies too
uv run registry build-adcvd     # offline: registry_adcvd/{notices,candidates,stage_events,commerce_events}.parquet
```

Added because Section 301 alone has too few settled events to tell forecasting models apart (docs/ambition/LOG.md,
2026-11-11). Same quarantine: every window and every document is checked against 2025-01-01.

- **Candidate = case**: the ITC investigation numbers (701-TA-* countervailing, 731-TA-* antidumping) that share
  any investigation-phase notice, joined transitively. Five-year reviews are out of scope.
- **Stages** from ITC notices: `itc_instituted`, `itc_prelim_aff`, `itc_final_phase`. **Outcome**: effective
  (`scheduled_effective`) at the first final determination with an affirmative finding, since an order follows;
  `terminated` when every number closed by a negative determination or a termination. Mixed determinations
  (affirmative for some countries) count as affirmative and the case is flagged `mixed`.
- Determinations are read from the determinations paragraph of the notice body. A negative clause ("not materially
  injured ...", "no reasonable indication ...") is removed up to "by reason of" before affirmative wording is
  looked for, because negative clauses repeat it.
- **Commerce notices** (`commerce_events.parquet`) are features, never outcomes: initiation, preliminary and final
  findings (affirmative or negative) and postponements, from the title. Linked to an ITC case when they share a
  country, fall within 120 days of the case's ITC notices, and their product words overlap by Jaccard >= 0.5
  (mean 0.95 on the first build; the low end checked by hand, e.g. "Forged Steel Fluid End Blocks" to "Fluid End
  Blocks").
- Limitations: outcome is per case, not per country; ITC notices without a parsable "(Preliminary)" or "(Final)"
  header are skipped; AD/CVD settlement is the ITC's final vote as published, not the order's effective date.

## Known limitations

- **Only USTR documents.** Presidential proclamations and executive orders that carry Section 301 actions are filed
  under other agencies and are not fetched. The CBP and USITC implementation notices are not fetched either.
- **Docket attachment is approximate.** Many China modification notices carry no docket at all, so they stay as
  `FR-` candidates. A body that cites a single earlier docket attaches the notice to that docket, which is usually
  but not always the right action.
- **Tranches are flagged, not split.** Lists 1, 2, 3, 4A and 4B live inside a few dockets and many undocketed
  notices. Splitting them into per-tranche outcomes is adjudication work.
- **Dates come only from `dates` and `abstract`.** A schedule stated only in the body or an annex is missed (counted
  in `final_without_date`). Year-less schedules ("January 1 of the corresponding year") are queued, not dated.
- **Some `scheduled_effective` dates are not new duties.** For example, a "no revision" notice in the aircraft
  dispute is applicable from a date but changes nothing. The status labels a candidate; it does not prove a duty.
- **`public_inspection_at` comes from a URL heuristic.** It was checked on four documents, not on all of them.
- Exclusion notices are kept and labelled, but are not modelled as outcomes.

## Code

| File | Role |
|---|---|
| `config.py` | Constants, env settings, the quarantine date, `code_version()` |
| `quarantine.py` | The guard |
| `fetch.py` | FR API requests and raw storage (the only module with network access) |
| `parse.py` | Scope, investigation, dockets, availability, effective-date extraction (pure) |
| `stages.py` | Stage rules, precedence, conflicts (pure) |
| `documents.py` | One row per document, scheduled dates of final and modified notices (pure) |
| `candidates.py` | Docket grouping (`UnionFind`), candidate assignment, stage history and status |
| `adjudication.py` | The queue's reasons, one function per group (pure) |
| `build.py` | The steps in order: load, documents, candidates, schedules, stage events, queue, candidate table, write outputs and manifest (no network) |
| `cli.py` | `registry fetch-fr`, `registry build` |

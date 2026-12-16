# Measure Registry

A candidate-measure registry for **US Section 301 actions published 2018-01-01 to 2024-12-31**, built from the
Federal Register (FR) API. It answers, for each action: which documents belong to it, which stage each document
marks, when each became knowable, and what effective date the text schedules. This is the first official-stream
track in [docs/archive/ambition/PLAN.md](../../docs/archive/ambition/PLAN.md) (sections 2, 3.1 and 4.2).

The registry uses rules, and the rules are not the judge. Cases they cannot settle go to an adjudication queue
for people to resolve. A scheduled effective date is what a notice *says*. Whether duties actually applied is
checked later against HTS releases (PLAN section 4).

A second, separate part builds the **official record of US trade measures from 2025 on**, refreshed hourly by the
`official-live` container on the pipeline VM (compose profile `live`), for the product (step 1 of
[docs/official-verification/PLAN.md](../../docs/official-verification/PLAN.md)). It sits outside the quarantine by
design and writes only to its own folder: see [Official record, 2025 on](#official-record-2025-on).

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

The official record (`official-pull`, `official-build`) does not go through this guard: the product cannot show the
official state of any current measure without 2025 documents. It is kept apart instead. It writes only to its own
folder (`OFFICIAL_DIR`, default `<repo>/data/official`), and `official/sources.out_dir` refuses any folder inside
`REGISTRY_DATA_DIR`, which the forecaster's containers mount. Training and evaluation still see only the sealed
2018-2024 registry.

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

Added because Section 301 alone has too few settled events to tell forecasting models apart (docs/archive/ambition/LOG.md,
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

## Official record, 2025 on

Every US trade measure from 2025-01-01 on that the official documents show, each with its stage, its dates and a
timeline of linked documents. Rules, plus a model's readings of rates, countries and dates where `<out>/readings/` holds
them (`official-read`, below; the build itself calls no model); no news: a step appears only once it is on paper.

```bash
export OFFICIAL_DIR=../../data/official           # the default when run from a checkout; never inside REGISTRY_DATA_DIR
uv run registry official-pull                     # network: ~4,400 FR documents, ~1,500 bodies (~30 min the first time)
uv run registry official-build                    # offline: a few seconds
uv run registry official-pull --build --watch 3600   # what the official-live container runs: every hour, for good
uv run registry official-build --as-of 2026-08-01    # point in time: only what was public then -> <out>/as-of-<time>/
```

On the VM, `official-live` (docker-compose.yml, profile `live`, started by `make live` and `vm.sh live`) runs the
watch loop into `data/official`, and the API serves it at `/v2/official`
([api-service](../api-service/README.md#the-official-record-v2official)).
`OFFICIAL_SLEEP_S` (default `1.0`) is the pause after every official-source request, one request at a time; retries
of a failed request back off from it.

### Sources

| Source | What is taken | Stored under `raw/` | Note |
|---|---|---|---|
| Federal Register API | Every document of USTR, BIS, ITA (Commerce), ITC and CBP, and every presidential document, from 2025-01-01; bodies of the ones the rules want | `fr/<source>/<YYYY-MM>.json`, `fr/text/` | A month is fetched again on each pull until it was fetched 7 days after it ended. `effective_on` is empty for most trade notices: times, rates and codes come from the text |
| FR public inspection | Today's filings by those agencies and the President | `public_inspection/` | About a working day before publication. A filing keeps its id (`fr:<number>`) when it is published |
| White House presidential actions (RSS) | Proclamations, orders and memoranda on the day they are signed; nominations skipped | `white_house/` | The FR prints them 3 to 11 days later. The feed pages back to 2025-01-20 |
| CBP CSMS (GovDelivery widget feed) | The last 100 messages to importers, full text | `csms/` | The feed forgets after ~11 weeks, so the archive starts on the first pull (here 2026-09-15). Older messages exist only in CBP's monthly PDFs, which are not read |
| USITC HTS | The release list; chapter 99 of each current release | `hts/` | Confirmation only. Older releases are PDFs, so a heading's first release is known only from the first snapshot on |
| USITC Investigations Data System | Import-injury records (AD/CVD, safeguards) with any date from 2024 on, without staff and parties; their votes, and the scheduled conference, hearing, vote and determination days | `usitc/ids-<date>.json.gz` | ~40 MB, fetched at most once a day, and again when the code keeps more of a record (`IDS_REDUCER`) |
| USTR press releases | Every release listed on the press office's year pages (day, title, link); the page of each one whose headline announces a Section 301 step | `ustr_press/`, `ustr_press/text/`, `ustr_press/listings/` | USTR announces an investigation or an action days before its Federal Register notice. The listing gives only a day, so a release counts as public from the end of that day in Washington, or from our first sighting when that is earlier |
| Attachments | The PDFs a stored White House post links (its annexes, not its own print `eo-NNNNN.pdf`) and the files a CSMS message attaches (CBP's lists), each fetched once, with its text | `attachments/<name>-<hash>.pdf`, `.txt`, `.meta.json` (`linked_from`: the documents that link it); `csms/pages/` | A message only names its files ("ANNEX-I-DAIRY.pdf"): its bulletin page, which links them, is fetched once for a message that names a PDF. Text by poppler's `pdftotext -layout` (the Docker image installs `poppler-utils`; run locally, install it too): it keeps an annex's labels with their lists. A file's text is read again, offline, when the extractor changes (`TEXT_BY`) |

Every stored item carries when it was fetched; `raw/pulls.jsonl` has one line per pull. A source that fails is
reported and the others still run. Attachments runs after the White House and CSMS sources, from what they stored;
it needs `pdftotext` only when it has a file to read.

### Outputs

Written to `OFFICIAL_DIR`, each file replaced whole, `manifest.json` last (the API reloads when it changes):

- `documents.parquet`: one row per document, in scope or not. `doc_id` (`fr:`, `wh:`, `csms:`, `usitc:`, `ustr:`), source,
  agency, number, title, url, `published_on`, `signed_on`, `public_inspection_at`, `available_at` (when it became
  public), `instrument`, `stage`, `role`, the rules that decided them (`rule`, `stage_rule`), `product`,
  `countries`, `effective_times` (each with the sentence it came from), `in_transit_until`, `rates`, `hs` (the codes
  its lists cover), `hs_removed` (the codes a list takes off), `codes` (each listed code as written, with its role
  and the chapter 99 heading its list sits under: see [goods](#goods)), `ch99`, `ch99_defined` (the headings whose
  list of goods it writes), `attachments` (the files read with it), `keys` (identifiers it is known by) and `cites`
  (identifiers it names), `same_as` (its other appearance), `announces` (the notice a USTR release is tied to),
  `deadlines` (the dates still ahead that it sets: see [the next official date](#the-next-official-date)).
- `measures.parquet` and `measures.json`: one row per measure. `measure_id` (stable: instrument plus its first
  document's key, e.g. `s232-fr-2025-13100`, `adcvd-a-570-198`; a safeguard by its investigation, `s201-ta-201-79`),
  `aliases` (ids the measure had or would have had without its earlier steps), `instrument`, `title`, `product`,
  `countries` or `all_partners`, `stage` (proposal, passed, in_force), `status` (active, ended), `in_force_evidence`,
  `proposed_at`, `passed_at`, `effective_at` and the document that states it, `in_transit_until`, `in_force_at`,
  `ended_at`, `next_date` with its kind and label, `passed_date` with its kind and label, `dates`
  ([the next official date](#the-next-official-date)), `rates`, `hs`, `hs_removed` (subheadings taken off, none of
  their lines left), `ch99`, `hts_release`, `needs_review` and the reasons, and
  the `timeline` (every document and dated USITC step, plus the start time, each with its link). Each document's
  entry also says what that document names: `countries`, `all_partners`, `hs4` (the HS headings it put on the list,
  or for a shared document the headings it lists), `hs4_own` (a shared document's headings listed under this
  measure's own chapter 99 heading), `hs4_removed` (headings that left the list with it), `rates` (the duty
  rates a decision or an implementation notice sets, by [the rate rule](#the-rules-1); none on an AD/CVD case),
  `starts` (the start times a decided document sets) and
  `shared` (it sits on other measures too), and the measure's `schedule` lists its start as known over time
  (`known_at`, `effective_at`), so a reader can see the measure as it stood at any time (the API's linker and
  forecasts, steps 2 and 3 of the plan). A CBP message that cites an in-scope presidential action, by number or by
  title, joins it as CBP's implementation record even when its title is not about duties (a quota bulletin).
  For the tariff instruments, `rates`, `hs` and `ch99` come only from documents this measure alone holds; what a
  document shared with other measures lists (a suspension of three Section 338 proclamations, a CBP message about all
  three) is in `rates_shared`, `hs_shared` and `ch99_shared`, because it does not say whose goods it names. A measure
  whose codes are all shared is flagged `goods_only_in_shared_documents`. AD/CVD pools them: its shared documents
  cover the same goods.

### The rules

**Scope and stage of a document** (`official/classify.py`):

| Source | In scope | proposal | passed | in_force | ended |
|---|---|---|---|---|---|
| President (FR or White House) | A proclamation, order or memorandum whose authority clause names section 232, 301, 122, 338, 201 or IEEPA (or that sets an ad valorem rate under another law: `other`) and that speaks of duties in a customs phrase (a tariff, a rate of duty, "duties on", "duties imposed"; the bare word is also a person's, as in "separation of duties") | An order directing a 232 investigation | Signed action; a memorandum only when it directs Section 301 action | | Titles that end duties ("Ending ...") |
| USTR | The 2018-2024 scope rules (Section 301), and a notice of action titled by its subject alone; its comment and hearing notices in a Section 201 case | Initiation, proposal, determination; a safeguard hearing notice | Notice of action(s), of implementation, modification, continuation | | Termination |
| USTR press release | A headline that announces a Section 301 step (not a reaction, statement or readout) | A new investigation (may start a measure); a determination or proposed action | An action or a modification | | |
| BIS | Section 232 notices and rules; other rules are `export_control` | 232 investigation; proposed rule | Rule | | |
| ITA (Commerce) | AD/CVD investigation notices ('<product> From <country>: <step>') | Initiation, preliminary determination | Final affirmative determination, whatever it finds on critical circumstances (a notice on critical circumstances alone is procedural) | Order | Termination, negative final |
| ITC | AD/CVD notices with an investigation header (`[Investigation Nos. ... (Final)]`, the same with no opening bracket, `[Inv. No. ...]`); safeguard notices, by title or by docket (`TA-201-79`) | Institution (starts a safeguard measure), preliminary determination, a safeguard report | Final affirmative determination | | Negative determination, termination, "Closure of Investigation" |
| CBP (FR and CSMS) | Notices and messages about duties | | | Implementation record (joins only) | |

An ITC determination is known by the words its text opens with ("Determinations On the basis of the record"): its
title often leaves the word out ("Glass Wine Bottles From China and Mexico").

A presidential title that starts with what it does to imports ("Imposing", "Adjusting Imports", "Excluding", ...)
may start a measure; any other signed document joins what it cites ("Temporary Suspension ...", "Progress on the
Situation at Our Northern Border").

**From documents to measures** (`official/measures.py`): a White House post and the FR publication of the same
document are one act (same title, signed within two days); then acts are grouped as the table in that module's
docstring says: AD/CVD by Commerce case number (USITC numbers mapped through USITC's orders, else by country,
product words and time), Section 301 by USTR docket, export controls by RIN, Section 232 and 201 by product (product
words decide; citations only for a document that names no product, since a copper proclamation cites the steel one
in passing), presidential actions by citation. Citations are FR citations ("91 FR 51975", "91 Fed. Reg. 12884"),
proclamation and order numbers, CSMS numbers, dockets, case and investigation numbers, and, until the FR numbers a
new action, its full title. A document that modifies several measures joins each of them. For presidential
actions grouped by citation, a document that names one measure's own document and also a document shared by several
measures joins only the one it names (a modification of the motor-vehicle Section 338 proclamation that also cites
the suspension of all three joins motor vehicles only). Known miss: a CBP notice that implements two orders through
amendments they share joins only the order it names directly (`fr:2025-07325`, the April 2025 increases on goods of
China, sits on the fentanyl measure, not on the reciprocal tariff).

**Earlier steps** (step 4 of [PLAN_V2.md](../../docs/official-verification/PLAN_V2.md)): a measure starts at its
first official step, not at its decision.

- A USTR release is tied to the notice that follows it (`documents.tie_releases`): USTR's first Section 301 notice
  from a day before the release to two weeks after it that is the same kind of step, names no other country and
  shares at least half of the shorter title's subject words. The release then sits on the notice's measure and takes
  its stage. The announcement of a new investigation starts the measure on its own until the notice is out; the
  measure then takes the docket's id and keeps the release's id as an alias. Any other release joins the
  investigation whose subject it names, or stays unattached. A release's dates, rates and goods are not read.
- A safeguard case (Section 201) is one measure from the ITC's investigation on: the USITC record gives the
  institution, the injury vote (the Commission's vote as a whole; a negative one ends the case), the remedy vote and
  the report to the President; the ITC's notices join by their docket, USTR's hearing notice and the proclamation by
  the product. The proclamation's id stays as an alias.
- A Section 232 proclamation that names its goods differently from the investigation joins the investigation its
  text says it acts on ("investigation into the effects of imports of ... on the national security"), when exactly
  one undecided investigation matches.
- Aliases are unique: one that equals another measure's id, or that two measures claim, is dropped.
- A Section 301 investigation and its later steps are one measure (since 2026-12-13, `measures.docket_family`).
  USTR gives a determination its own docket, so the docket alone split them: the 14 determinations of 25 November
  2026 were one measure apart from the investigation of excess capacity they conclude. A document filed under a
  new docket joins the investigation whose docket it cites when it is on the same subject (at least half of the
  shorter title's subject words) and names no country outside the investigation's. The measure is named by the
  first docket of its earliest document, so its id does not depend on the order documents arrive in; the first
  docket of every other document is an alias.

**A duty case and the ITC's record of its investigation** (since 2026-12-13). One USITC record covers every
country's case of an investigation, and they do not all end alike (silicon metal: orders on Angola and Laos in
April 2026, on Australia and Norway in August, none on Thailand, whose imports the Commission found negligible).

- A dated step of the record that is one case's alone says whose (`documents.ids_events`): an order names
  Commerce's case and the ITC number; where the countries' outcomes differ, each outcome names its ITC number. A
  case reads only the steps that are its own or the whole investigation's (`measures.own_event`): the petition,
  Commerce's dates, a vote with one outcome for all.
- A record is dated by its steps, each from its own date. The day the record was first seen dates nothing.
- A finished record with no vote date ends a case whose every finding is negative, negligible or terminated, on
  the determination's date.
- What undoes a case's ending is Commerce's own decision or the case's order, not the ITC's notice of a joint
  determination, which is affirmative for some countries in the same lines that end others. A case ends at its
  first ending that no decision follows (Commerce's negative final, not the notice two weeks later that the ITC's
  investigation is terminated).
- USITC writes some Commerce case numbers with long dashes, spaces or a bracket ('A–475– 845'); they are read as
  'A-475-845' (`documents.order_case`).

**Start time** (`schedule`): the signed texts set it ("on or after 12:01 a.m. eastern daylight time on August 22,
2026", "will not take effect until March 4, 2025, at 12:01 a.m."), and a later document published before that time
re-sets it (a suspension, a pause). A start CBP states within a week of that wins (it is the implemented time).
A start counted from the signing is read too ("12:01 a.m. eastern daylight time 7 days after the date of this
order": the day in "THE WHITE HOUSE, July 30, 2025", else the Federal Register's signing date, else the Washington
day the post went up). The time a suspension begins is not a start ("suspend ... the action ... as of 12:01 a.m.
eastern standard time on November 10, 2025"); the time a suspended action applies again is.
`in_force` once the start has passed; `in_force_evidence` is `cbp` when CBP's own records (CSMS, or a CBP notice in
the FR) exist for it, else `text`. AD/CVD: in force from Commerce's order. Export controls: from the rule's effective
date. Eastern time is converted to UTC with the US daylight-saving rules (no tz database needed).

**Duty rates** (`text.rates`; this form since 2026-12-12): a percentage counts only when the words of its own
clause make it a duty rate the text sets or proposes.

- **Counted.**
  - A number with a duty word attached: "25 percent ad valorem", "a 10 percent additional tariff", "a duty of 50
    percent", "the rate of duty ... shall be 15 percent".
  - The later rates of the same clause: "to 10 percent on January 1, 2027, and to 15 percent on January 1, 2028".
  - A table of "name N%" entries under a heading with a duty word (the reciprocal order's annex of countries).
- **Not counted.**
  - "percentage points", a share ("50 percent of", "by weight"), and a number that market words (share, capacity,
    penetration, production, price) separate from its duty word.
  - A recommendation, an example, a ceiling ("up to", "not to exceed"), a commenter's figure.
  - A foreign country's own tariff, an average or a range.
  - The rate another replaces ("from 25 percent", "in lieu of 10 percent").
- **AD/CVD notices give no rate** (`documents.no_case_rates`). Their margins sit in tables, and what a pattern finds
  in them is scope text and footnotes. A case's margins are the model's (`read`,
  [below](#the-models-readings-in-the-record-step-5-built-2026-12-09-in-dataofficial-since-2026-12-10)).
- **Still read:** the rate of an earlier action that a recital repeats. Nothing in its words tells it from the rate
  set here.
- At most twelve values a document, highest first.

How the rule was checked: [the rates the rules read](#the-duty-rates-the-rules-read-checked-2026-12-12).

**Point in time**: `--as-of` keeps only documents with `available_at` by then (and USITC steps dated by then).

#### Goods

A document's codes come from its text and from each file it links, read on its own (`text.code_lines`,
`documents.goods_of`):

- **What is a code.** A dotted tariff line ("2208.30.6020"), cut to six digits in `hs`. A heading ("heading 8703")
  counts too, and so does a whole list stated as HTSUS headings ("HTSUS headings 0404, 1702, 1703, 2202-2208, and
  8711", a range within one chapter written out).
- **What is not.**
  - A section of a regulation or a statute: "5 CFR 1320.13", the Paperwork Reduction Act clearance that
    "Adjusting Imports of Automobiles" had read as goods.
  - In an annex, a description's reference written mid-line ("other than of heading 6203.41.25", "not in 4412.33").
    A code that starts its line is an entry, its description wrapped around it.
- **What a list does with its codes.** It covers them by default.
  - **Removed:** "deleting the following", "Products No Longer Covered", "Removed from Scope ... will not be
    subject to".
  - **Exempt:** "the duties imposed by ... shall not apply to ... the following", or an annex noted "listed in this
    Annex are not covered by the duties". Exempt codes are not goods.
  - **Reach.** A role holds for its list: up to the next one, or a gap of 1,500 characters. An annex's note holds to
    the next annex, and a line that starts an annex starts afresh.
  - **Overlaps.** A code a document lists plainly and also exempts is an amendment of the exemption note ("inserting
    in the new subdivision (v)(iii)(a) the following provisions"), so it is not goods. A code listed under a
    chapter 99 heading stays (CBP's civil-aircraft carve-out from the motor-vehicle list).
- **Whose goods.** The chapter 99 heading a list sits under says whose goods they are: a line holding only
  "9903.03.14" (CBP's lists), "Heading 9903.03.13 applies to articles ...", "corresponding to HTSUS 9903.03.14".
- **The running list** (`measures.goods`). Each measure takes its documents in the order they became public.
  - Each document first takes codes off, then puts codes on. A line of 8 digits or more takes its longer lines
    with it. A shorter code takes only itself.
  - A code under a heading that another measure's own documents define goes to that measure.
  - A document shared with other measures puts on the list only the codes under this measure's own heading. The
    rest is `hs_shared`, except codes that another measure holding the document already had on its own list by
    then: those are that measure's and are not lent. CBP's message on the three Section 338 bans lists "HTSUS
    headings 0404, 1702, 1703, 2202-2208, and 8711" once. Each ban's annex says which are its own, so none is lent
    to the other five Section 338 measures.
  - Each timeline entry says what changed (`hs4`, `hs4_own`, `hs4_removed`), so the API rebuilds the list at any
    time.

### The next official date

Step 3 of [PLAN_V2.md](../../docs/official-verification/PLAN_V2.md): a measure in process says what happens next
and when. `dates` lists every official date its documents set; `next_date` is the first one still ahead (or the
scheduled start or end of the duties), and `passed_date` the latest one whose day is over with no document since,
for a measure not yet in force: it is shown as passed, not dropped. A determination's date is first `due_date` for
a grace period (below): its day is over, and its notice may still be printed.

| Kind | From | Closed by |
|---|---|---|
| `commerce_preliminary`, `commerce_final` | Commerce's own notices. A stated day wins ("will issue its preliminary determination no later than January 20, 2027", "postponing ... until October 5, 2026"); otherwise the notice counts days, from the initiation (140 for antidumping, 65 for countervailing) or from the publication or signature of the preliminary determination (135, 75), moved off a weekend | The determination (or an order, a termination), or a later notice that sets the same deadline again (a postponement) |
| `comments_close`, `hearing_requests_close`, `hearing` | The DATES section of a notice, read from its text ("July 7, 2026: The Section 301 Committee will convene a public hearing"), else the API's `comments_close_on` | The next step in the case after that day, or a later notice that sets the same kind of date |
| `itc_conference`, `itc_hearing` | USITC's file | The day itself |
| `itc_vote`, `itc_determination` | USITC's file: a vote with no result recorded, the day the determination goes to Commerce | Any later step |
| `scheduled_effective`, `scheduled_end` | The measure's `schedule` and stated end (not in `dates`) | |

Each entry of `dates` has `date`, `at`, `kind`, `label` and `label_passed` (how it reads ahead and once passed),
`note_due` and `due_until` (below), `doc_id` (the document that sets it), `basis` (`stated`, or "140 days after the
initiation on 2026-05-27"), `known_at`, `closed_at`, `closed_by` and its `status` at the build (`upcoming`, `due`,
`passed`, `closed`). `known_at`, `closed_at` and `due_until` let a reader ask what was awaited at any time: the API
does (`View.awaited`).

**Due, not passed.** Commerce signs a determination on the day it is due and the Federal Register prints it days
later; the USITC's notices lag the same way. So a determination's date (`commerce_preliminary`, `commerce_final`,
`itc_determination`, `itc_vote`) with no notice yet stays `due` until `due_until`, `GRACE_DAYS` after its day, and
only then is `passed`. The measure then has `due_date`, `due_date_kind`, `due_date_label` ("Commerce's final
determination due"), `due_date_note` ("no notice printed yet"; for a vote "no result printed yet") and `due_until`,
and no `passed_date` for it. Dates that await no notice (a comment deadline, a hearing) pass on their day.

The grace comes from the record's own history (`print_delays`, written to the manifest on every build). Of the dates
the agency's own notice closed after their day, the delays up to the first gap of a week are printing; later ones
are decisions taken late. The grace is the first whole day past the longest printing delay:

| Agency | Closed after the day by its own notice | Printing | Longest | Next, after the gap | Grace |
|---|---|---|---|---|---|
| Commerce (`commerce_preliminary`, `commerce_final`) | 268 | 199 | 7.6 days | 18.6 days (the 2025 shutdown tolling) | 8 days |
| USITC (`itc_determination`; `itc_vote` takes the same, having no history) | 59 | 45 | 8.0 days | 47.0 days | 9 days |

A notice that closes the same date of several cases counts once. When a build's `print_delays` gives another grace
than `GRACE_DAYS`, the constants are due for a look; they are not changed by the build itself, so that a
point-in-time view reads every date the same way.

- A countervailing case aligned with its antidumping companion (same goods and country, a shared USITC record)
  takes the companion's later deadlines for the final determination; if the companion's notice sets one that
  cannot be read, the aligned date is dropped, not kept stale.
- Commerce sometimes corrects a case number it gave in an initiation ("correct the case number from A-570-203 to
  A-570-207"). The initiation then joins the case's later notices, and the old number stays as an alias.
- A USITC vote counts as held when the file records the Commission's vote, also where it lists no determinations
  per country.

Limits: federal holidays are not known (a counted deadline may be a day early); a deadline Commerce tolls for every
case at once, as in the 2025 shutdown, keeps the date its notice gave; a preliminary determination that states no
deadline for the final one gives none (27 of 181).

### Results of the run on 2026-12-01

First pull: 31 minutes, no errors (144 monthly FR windows, 1,503 bodies, 23 White House feed pages, 100 CSMS
messages back to 2026-09-15, one HTS and one USITC snapshot). A later hourly pull with its build: under a minute
(12 open windows fetched again, 132 settled). A build alone: about 11 s.

| | |
|---|---|
| Documents | 5,213: 4,397 Federal Register, 607 White House, 100 CSMS, 102 USITC records, 7 public-inspection filings. In scope: 1,242 |
| Measures | 359: 278 AD/CVD cases, 31 export-control rules, 16 Section 232, 12 IEEPA, 10 Section 301, 6 Section 338, 4 other presidential, 1 Section 122, 1 Section 201 |
| Stage | 104 proposal, 24 passed, 231 in force; 23 ended |
| In-force evidence | 170 Commerce order, 30 rule effective date, 15 CBP record, 16 signed text only |
| Flagged for review | 35: 12 several start times, 11 decided without a start time (e.g. the robotics 232 proclamation, which orders negotiations), 9 ended by one broad order, 3 AD/CVD country unknown, 1 joined by title words, 1 expired |
| Unattached | 28 documents in scope that start nothing and cite no measure: 17 from CBP (USMCA rules, tariff-rate quotas, de minimis rules, a few CSMS messages), 7 USTR procedural notices on the 2018 China action, 4 others |

**Check against the documents** (step 1 of the plan: known measures, stage and start time, read against the
sentence each date came from):

| Measure | The record says | The date's source | |
|---|---|---|---|
| Section 301, forced labor (60 economies) | in force from 2026-07-24 | USTR notice 2026-15181: "on or after 12:01 a.m. eastern time on July 24, 2026" | as the plan says |
| Section 338, Canada: motor vehicles, dairy, alcohol | in force from 2026-08-22 | CSMS 70314289: "As a result of the suspension in Proclamation 11056, the additional duties went into effect on 12:01 a.m. eastern time on August 22, 2026" (the signed proclamations alone say August 19) | as the plan says |
| Section 338, Canada import bans (three) | from 2026-09-29 | CSMS 70050970 | correct |
| Section 232, polysilicon | decided 2026-08-06, starts 2026-12-04 | Proclamation 11052: "on or after 12:01 a.m. eastern time on December 4, 2026"; the stockpiling rule of September is on the timeline but does not move the start | as the plan says |
| Section 232, steel (2025) | in force from 2025-03-12 | Proclamation 10896 | correct |
| Section 232, automobiles | from 2025-04-03 (vehicles; parts later) | Proclamation 10908 | correct, flagged for its two dates |
| Section 232, copper | from 2025-08-01 | Proclamation 10962 | correct |
| Section 232, timber and lumber | from 2025-10-14 | Proclamation 10976 | correct |
| Section 232, medium and heavy trucks | from 2025-11-01 | Proclamation 10984 | correct |
| Section 122 surcharge | 2026-02-24, ended 2026-07-24 | Proclamation 11012: "continue in effect through 12:01 a.m. ... July 24, 2026" (150 days) | correct |
| IEEPA, China (fentanyl) | from 2025-02-04, ended 2026-02-21 | CBP notice 2025-02293; "Ending Certain Tariff Actions" | correct |
| IEEPA, Canada (fentanyl) | from 2025-03-04, ended 2026-02-21 | the pause order ("will not take effect until March 4, 2025, at 12:01 a.m."), CBP notice 2025-03664 | correct |
| IEEPA, reciprocal tariff | from 2025-04-05, ended 2026-02-21 | Executive Order 14257 | correct |
| AD, temporary steel fencing from China | in force from 2026-05-13 | Commerce's order (FR) and USITC's order date | correct |

The checks found and fixed, before this run: CBP notices that back-date a technical change (steel had read
2025-03-07), a rule carrying out another part of an action (polysilicon had read in force from September), White
House and FR titles worded differently (one import ban counted twice), and USTR's plural "Notice of Actions".

### Known limitations

- **The CSMS archive starts on 2026-09-15.** Measures that started earlier have `in_force_evidence: cbp` only when CBP
  also put a notice in the Federal Register (it did for the 2025 IEEPA duties); otherwise `text`.
- **HS codes and countries are what the texts name.** HS codes are read as [goods](#goods) say: a list the
  text calls exempt or removed is not goods. An exemption list that does not say so stays covered. Countries come
  from the title, else from the countries the text keeps returning to after "articles of"; a USTR notice of an
  investigation of many economies gives the list its text announces ("the economies subject to these
  investigations are: ..."), and an export-control rule the destinations its summary names
  ([below](#the-countries-the-rules-read-checked-2026-12-13)).
- **Rates are every rate a measure's own documents set, not its current rate.** An earlier action's rate that a
  recital repeats is listed (steel shows 10%, the rate on aluminum derivatives). A rate set only in an annex file
  or in a document shared with other measures is missing (steel shows 50% because a recital repeats Turkey's rate
  of 2018; the proclamations that set 50% in June 2025 are shared with aluminum). AD/CVD cases have no rule-read
  rate.
- **Annexes printed only in the Federal Register are not read.** The FR prints them as images, and no White House
  post links them. "Adjusting Imports of Automobiles and Automobile Parts" (Proclamation 10908, Annex I) therefore
  has no goods of its own. It is flagged `goods_only_in_shared_documents` and matched on country and legal basis.
  Codes written without dots ("05080000", the April 2025 reciprocal tariff's Annex II) are not read.
- **Several start times** (phased duties, parts after vehicles) give the earliest; such measures are flagged
  `several_effective_times`.
- **One order ending many measures** ("Ending Certain Tariff Actions") ends every measure it cites; flagged
  `ended_by_broad_act`.
- **Not covered yet**: AD/CVD reviews, scope rulings and circumvention inquiries; trade-agreement tariff cuts that
  name no ad valorem rate; CBP's forced-labor findings; older CSMS messages.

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
| `cli.py` | `registry fetch-fr`, `registry build`; `registry official-pull`, `registry official-build` |
| `official/sources.py` | The official record's sources, politeness and folder (refuses the sealed data folder) |
| `official/net.py` | The official record's only network access: one GET at a time, retries |
| `official/pull.py` | One function per source into `raw/` (attachments read with `pdftotext`); one line per pull in `pulls.jsonl` |
| `official/text.py` | Effective times (Eastern to UTC), in-transit cutoffs, rates, HTS codes with their lists' roles and headings, citations, authorities, target countries (pure) |
| `official/countries.py` | Country names and Commerce country codes to ISO codes |
| `official/classify.py` | Scope, instrument, stage and role of each document (pure) |
| `official/documents.py` | Raw archive to one row per document, its attachments' codes included; White House and FR twins; title citations |
| `official/measures.py` | Acts, grouping into measures, start times, stages, timelines, the running list of goods |
| `official/build.py` | Writes the tables and the manifest, or a point-in-time build |

### Earlier steps, run on 2026-12-05

USTR press: 256 releases since 2025-01-01, 23 in scope, 21 tied to a notice, 19 on a measure (the two others are
tied to exclusion-extension notices of the 2018 China action, which no 2025 measure holds). 5,549 documents, 361
measures; no id of the 2026-12-02 build is lost (old ids are ids or aliases).

| Measure | Started | Now starts |
|---|---|---|
| Section 201, quartz surface products (`s201-ta-201-79`) | 2026-07-31, the proclamation | 2025-11-17, the ITC's institution; votes, report and USTR's hearing notice (2026-05-14) on the timeline |
| Section 301, Vietnam, intellectual property | 2026-06-02 | 2026-05-29, USTR's release |
| Section 301, Germany, pharmaceutical pricing | 2026-06-23 | 2026-06-18, USTR's release |
| Section 301: Brazil, Nicaragua, China (Phase One), structural excess capacity, forced labor | the notice | USTR's release, 1 to 4 days earlier |
| Section 232, trucks | two measures (investigation, proclamation) | one, from the investigation (2025-04-23) |

New measures: the lamb-meat safeguard investigation (`s201-ta-201-80`) and the anthracite-coal 232 investigation.

The lead-time analysis again (fitting weeks 2026-05-18 to 2026-08-02, the production linker): 27 measures have their
first document in the window, and no report leads any of them by a real margin. The linker still puts reports before
6: Vietnam and Germany by 0.2 to 3.8 hours (the news of the release itself: a release's hour is not known, so it
counts from the end of its day), and four on links that name neither the measure nor its legal basis (the three
Section 338 measures on Canada, and anthracite coal), the kind step 6 of the plan is about.

Known gaps: the 14 structural-excess-capacity determinations (2026-12-03, new dockets) form their own measure
(`s301-ustr-2026-0729`) apart from the investigation (`s301-ustr-2026-0067`), because nothing in their identifiers
ties them; releases about exclusion extensions and the October 2025 ship-fee modification stay unattached.

### The next official date, run on 2026-12-05

357 measures (four cases Commerce renumbered in 2025 are whole again; their old ids are aliases). Of the 121 not in
force, 75 have a next date; the build of 2026-12-02 gave 27 of 128.

| | |
|---|---|
| In process (not in force, not ended) | 107: 75 with a next date, 6 with only a passed one, 26 with neither (decided without a start date, or waiting for a step no notice dates) |
| Next date | 29 Commerce preliminary determinations, 24 Commerce final determinations, 13 USITC hearings, 4 USITC conferences, 4 USITC votes, 1 comment deadline |
| Passed, no document since | 3 comment deadlines, 3 public hearings |
| Due, no notice printed yet (with the grace, 2026-12-06) | 2 Commerce final determinations (Fresh Mushrooms, due 30 November, until 8 December), 2 USITC determinations (Railway Tank Cars, due 4 December, until 13 December); before the grace these four read as passed |
| Commerce deadlines read | 84 of 84 initiations, 78 of 78 postponements of the preliminary determination, 154 of 181 preliminary determinations, 7 of 9 postponements of the final one |

Check against what happened: from March 2026 on, every one of the 107 deadlines later closed by its determination
was met by a notice within 12 days of the date (Commerce signs on the day, the Federal Register prints it some days
later; the grace above measures this per agency). Of the 157 earlier ones, 62 came weeks late, 60 of them due between October 2025 and February 2026: "Due to
the lapse in appropriations and Federal Government shutdown, on November 14, 2025, Commerce tolled all deadlines in
administrative proceedings by 47 days", as later notices say in a footnote. No notice per case moved those dates.

### Goods from annexes and CBP's lists, run on 2026-12-05

**Archive.** 58 attachments, 19 MB: White House annexes and CBP's lists, from 4 CSMS bulletin pages. The new build
has the same 357 measures as the build of the same day without them. One document moved: an October 2026
modification of the motor-vehicle duty had sat on the alcohol duty too, because the `TITLE:` key kept only 120
characters.

**Section 338.** Each duty's running list, just before CBP's message 70314289, equals CBP's consolidated list line
for line:

| Measure | Heading | Lines (ours / CBP's) | Headings now |
|---|---|---|---|
| Alcohol duty | 9903.03.12 | 101 / 101 | 24 |
| Dairy duty | 9903.03.13 | 52 / 52 | 13 |
| Motor-vehicle duty | 9903.03.14 | 591 / 591 | 214 |

The bans have the headings of their own annexes: dairy 0404, 1702, 1703, 2202; motor vehicles 8711; alcohol
2203-2208.

**Other measures.**
- The blanket duties have no goods of their own again, that is all goods: the reciprocal tariff, Section 122, and the
  Brazil IEEPA duty, which drops from 132 headings to none. The two Section 301 actions on Brazil and on "various
  economies" drop from 384 to 5 and from 13 to 0. In each case their exemption lists had been read as goods.
- Section 232 measures gain goods from their annexes: trucks 1 to 42, timber 0 to 5, drones 0 to 4, semiconductors
  0 to 2.
- The metals' shared lists now leave out Annex II ("Removed from Scope").
- Pharmaceuticals and polysilicon lose "1320.13".

**Links**, on the 494 policy reports of the committed seed (each on its own day): 489 are unchanged.
- **Right:** a report on tariffs on Canadian art now links the motor-vehicle duty, whose list includes chapter 97. A
  report on Chile loses a Section 301 measure it had matched only through that measure's exemption list.
- **Losses:** three reports on the three Section 338 bans together keep only the ban whose heading they name (8711
  or 1703). Layer 3 wrote the other goods as chapters ('22', '04'), and the linker's margin (1.0) drops a sibling
  that matches by chapter only.

### A model reads the documents: the test of 2026-12-09

An experiment, not part of the build: `official/reading.py` and `scripts/reading_*.py`
([plan](../../docs/official-verification/PLAN_READING.md), account in `tests/eval/reading/PILOT.md`). gemini-3.8-flash
on Vertex AI (`us`), prompt `reading-v4`, reads a document's text and gives its countries, goods lists by role, rates
and dates, each with the words it was read from; a check drops what the text does not bear out. It was tuned on 120
labelled documents and scored once on 80 others, against blind labels (Opus 5.5 subagents, two readings a document,
differences settled by a third). The rule, fixed before the test: precision at least 0.95 (dates 0.90) and recall 10
points above the rules'.

| Field | Model P / R | Rules P / R | Meets the rule |
|---|---|---|---|
| Rates | 1.00 / 0.97 | 0.69 / 0.34 | yes |
| Countries a measure falls on | 0.96 / 1.00 | 0.96 / 0.24 | yes |
| Dates, day and kind | 0.90 / 0.91 (165 of 184 right: 0.897) | 0.94 / 0.25 | no |
| All partners (share of documents alike) | 0.91 | 0.88 | no |
| Countries exempted | 0.62 / 1.00 (one document) | none read | no |
| Codes, covered | 0.65 / 0.80 | 0.64 / 0.80 | no |

The user chose to take the model's dates as well, against the rule (a decision, not a pass). Step 5 of the plan,
first put off, was restarted the same day: the next section.

### The model's readings in the record (step 5, built 2026-12-09, in `data/official` since 2026-12-10)

`official/readings.py`. reading-v4 as scored (fingerprint `a9c6e05c9afe2b46`, pinned in a test): gemini-3.8-flash
on Vertex AI's `us` endpoint, ADC, temperature 0, thinking LOW, at most 4 calls at a time. Only rates, the countries
a measure falls on and dates are taken from it; everything else stays with the rules.

```bash
cd src/measure-registry
uv run registry official-read --seed-from tests/eval/reading/pilot/cache    # the pilot's 200 readings, no call (pilot/ is local, not in Git)
uv run registry official-read --dry-run [--active] [--instruments s232,s301] [--since 2026-01-01] [--one-per-act]
export GOOGLE_CLOUD_PROJECT=...                                             # Vertex AI, Application Default Credentials
uv run --with google-genai==2.32.0 registry official-read --cap 5 [scope options]
uv run registry official-build                                              # merges what the cache holds
```

- **The folder.** `<data>/official/readings/` holds `cache/` (one file per part), `ledger.jsonl` (every call and its
  price) and `runs.jsonl` (one line per run). Keep it with the data volume: it is what has been paid for.
- **Caps.** A run needs `--cap` (USD for the run), `--daily-cap` (USD for the UTC day on the ledger) or both. Each
  call holds 1.5 times its estimate against them while it runs.
- **Failures.** A part whose calls failed twice waits for `--retry-failed`. A quota error or a timeout is not held
  against a document. A public-inspection filing is read once the Federal Register prints it.
- **Price.** By the pilot's measure: USD 0.0087 a call plus 0.733 a million characters, doubled from 2027-01-01.
  The live archive brings about two in-scope documents a day (USD 0.05; 20 on the busiest day of the last 90).
  `official-pull --read-daily-cap USD` reads them after each pull; it is off by default. google-genai is not a
  dependency of the registry or its image.
- **The build.** `official-build` merges what the cache holds, offline. Each document is checked again against its
  text (reading.check2) and its values counted as `scripts/reading_score.py` counted them. With no readings, the
  tables are byte for byte the tables without the step.
- **On each measure: `read`.** The model, the prompt and its fingerprint; the documents a reading covers and how
  many are read. Per field (`rates`, `countries`, `dates`):
  - `added`: the values the page shows beside the rules', each with `read_by: "model"`, its document and its words;
  - `agrees`: the values the rules hold too;
  - `held`: the model's countries and dates in a document where the rules read others (the rules' stand, `review`
    lists the document). A rate is never held: it is `added` wherever the rules do not hold it, and `review` still
    lists the document (until 2026-12-12 the rules' rates took scope text and background figures, which held
    back 326 of the model's rates: `docs/official-verification/KNOWN_ISSUES.md`);
  - `elsewhere`: values from documents the field does not draw on.
- **Which documents a field draws on.** The same as the rules' fields: rates from the own documents of decided acts,
  countries from the root act (an AD/CVD case keeps its case number's country, or takes the model's when the rules
  have none and the model names exactly one), dates from every document. One exception: an AD/CVD case takes the
  model's rates only from acts that are its alone. A notice shared by several cases (AD and CVD orders in one
  notice, several countries' orders) lists each case's rates, and the reading does not say whose; its rates are
  `elsewhere` on every case. The hand check found 5 of 15 sampled AD/CVD rates on the wrong case before this.
- **A measure on every partner keeps its reach.** When the rules read a measure as reaching every partner
  (`all_partners`), the countries a model reads in it are `held`, not added. A proclamation names partners for other
  reasons: the ones whose exemptions end (steel, aluminum), the ones with rates of their own (the reciprocal tariff),
  or the ones it exempts (the Section 122 surcharge, where the model read Canada, Mexico and six others as subject).
  Five measures, 88 countries, found when the API showed them.
- **A shared notice's dates go to the case they are about.** A document an AD/CVD case shares with other cases gives
  it the dates that are not plainly another case's, by the model's words for each date (`what`;
  `readings.Case`): a start or end that names only the other kind (an AD and CVD order notice states both cases'
  provisional periods), or a day that names only another case's country ("Q&V questionnaire responses for Chinese
  producers" on the Taiwan case). Hearings, votes and deadlines that name neither stay on every case; a deadline
  naming the other kind stays too (an aligned CVD final falls on the AD final's day). A case whose country the rules
  do not know keeps the days that name countries. Found by looking at the page (2026-12-10): the fencing CVD case
  showed the AD case's provisional period. 104 dates on 62 cases moved to `elsewhere`, none of them still ahead.
- **Not read by anything else.** The rules' fields, `needs_review`, `next_date`, the timeline, the API's matching,
  alerts, the linker and the forecasts are unchanged. The manifest's `readings` counts what the model added. The API
  shows the values (`official.read_shown`; the hand-over is `docs/official-verification/HANDOVER_READING.md`).
- **In `data/official` (2026-12-10).** The cache read into a staging folder (1,026 documents, USD 22.88) was moved in
  and the record rebuilt from the same raw files, with no new pull. Every rules-built field is identical to the
  record before the readings, which the base rates and the tested news model were built on:
  - `documents.parquet` is the same file, byte for byte;
  - `measures.parquet` has the same 49 columns and the new `read`;
  - each `measures.json` row is the same, `read` left out;
  - the manifest differs only in its times, its code version and `readings`.

  The model added rates to 133 measures (327 values), countries to 23 (156), dates to 301 (4,070; taken by the
  user's decision against the rule). Rebuilt again on 2026-12-10 with the rule for a shared notice's dates, from the
  same raw files: every rules-built field identical, dates 3,966.
- **Known limits.** A case whose final rates are printed only in a shared notice gets none from the model (16 of the
  147 cases with model rates before the exception). Dates still come from every document, shared ones too: the
  ITC's schedule and Commerce's initiation dates hold for every case of a joint investigation. A shared notice's
  date whose words name no case stays on all of them, even when it is one case's. The model's values
  are per document: a later document's rate is listed beside an earlier one's, with its date.

### The duty rates the rules read, checked 2026-12-12

The rule before this (every percentage within 160 characters of a duty word) put 98 wrong values among the 161 the
record showed, and a wrong value on all 40 AD/CVD cases with a rate
([issue 1](../../docs/official-verification/KNOWN_ISSUES.md)). [The rule](#the-rules-1) was rewritten on 2026-12-12.

```bash
cd src/measure-registry
uv run python scripts/rates_check.py --record <official folder or its as-of-<time>/> [--show]
```

- **The check** (`scripts/rates_check.py`, no model call, exit 1 if a bar is missed). Every rate a measure shows
  from its own documents is:
  - right, when the model's cached reading of one of its documents reads it as set, proposed or conditional;
  - else the hand verdict in `tests/eval/rates/verdicts.jsonl` (the 161 values read on 2026-12-10, two more since);
  - else unchecked: printed with its words, to be read by hand and added to that file.

  The reading is the check and never an input: no rule reads a model value.
- **The bars**, fixed before the rule was tuned, on the record of 2026-12-10 built again with the new rule (same raw
  files, same time):

  | Bar | Before | After |
  |---|---|---|
  | 1. No AD/CVD case shows a rule-read rate | 40 cases | 0 |
  | 2. None of the 53 values that are not rates remains | 53 | 0 |
  | 3. Wrong values at most 10% of the values shown | 98 of 161 (61%) | 3 of 61 (4.9%) |
  | 4. At least 54 of the 60 right values on other measures stay | 60 | 56 |

- **Still wrong (3).** Recitals of earlier proclamations, in words that read like a rate set: steel's 10% (the
  rate on aluminum derivatives) and 50% (Turkey's rate of 2018), and aluminum's 10% (its own rate of 2018, which
  the proclamation raises to 25%).
- **Right values lost (4).** The April 2025 reciprocal order's 17%, 31% and 50%: the old rule took them from other
  countries' tariffs in the recitals; the annex that sets them is not in the body text. `s301-fr-2025-01540`'s
  100%: USTR proposed "additional duties of up to 100 percent" on Chinese ship-to-shore cranes, which the rule
  reads as a ceiling.
- **Against the reading labels** (120 development documents, the rule's own tuning set; no held-out figure is
  claimed): documents other than AD/CVD, precision 0.80 and recall 0.44 (0.53 and 0.55 before). 8 of the 10 wrong
  values are the measure's own rate repeated in a later notice. Most of what is missed sits in annex files and
  tables.
- **The record.** `data/official` was rebuilt with the rule on 2026-12-12, from the same raw files (the record
  before it: `data/official_staging/record-before-rates-fix/`). Its measures are the staging build's, value for
  value. Documents with a rate 274 to 140, values 580 to 256. Every other rules-built field is identical.
  The merge no longer holds a model's rate back: 440 rates added on 173 measures (327 on 133 before), none held (326
  on 40 before).
- **Tuned on** the development labels, the audit's verdicts and the model's cached readings. The 80 test documents
  of the reading round and their twins were kept out.

### The record's rules after the checks of 2026-12-13

The replay of the rates and the comparison with two public trackers
([docs/evaluation/README.md](../../docs/evaluation/README.md)) found errors in the record. Eight rules changed on
2026-12-13; each is described [above](#the-rules-1), and each has a test that fails on the rule before it.

| | Before | Now |
|---|---|---|
| 1 | A duty case took the first order of its investigation and the outcome of all its countries together | It reads its own order and outcome from the ITC's record |
| 2 | A step of the ITC's record counted from the day the record was first seen | From the step's own date |
| 3 | A finished ITC record with no vote date ended nothing | It ends its cases on the determination's date |
| 4 | ITC determination notices read as procedural; two printed headers not read | Found by their opening words; both headers and "Closure of Investigation" read |
| 5 | A final with a negative finding on critical circumstances read as a negative final | The finding on critical circumstances is set aside first |
| 6 | "7 days after the date of this order" not read | Read from the signing day |
| 7 | The time a suspension begins read as a start | Not a start |
| 8 | A presidential order in scope on the bare word "duties" | Only in a customs phrase |

**Checked** on the record of 2026-12-13 built again with the rules (same raw files, same time, no pull and no model
call: `data/official_staging/record-fixes/`). What is served with them is in the status of
[docs/evaluation/README.md](../../docs/evaluation/README.md).

- **Documents**, 61 of 5,592 change stage: 35 ITC notices become determinations (20 preliminary, 14 final
  affirmative, 1 final negative); 2 ITC notices come into scope; 11 Commerce finals are decisions, not endings; 10
  notices on critical circumstances alone are procedural; 3 presidential documents leave. 11 documents state a
  different start.
- **Measures**, 357 before and after: two new (glass wine bottles from Chile and, countervailing, from China, both
  ended early in 2025), two gone (the cybersecurity order of January 2025 and the end of the Syria sanctions). 153
  differ: 39 in their start, 20 in their end, 16 in the day they were decided, 11 in their stage. Each was read
  against its documents.
- **Each duty case against its own order** (`scripts/orders_check.py`; `--strict` exits 1 on a case that starts on
  another day than its order's):

  | | Before | Now |
  |---|---|---|
  | Duty cases shown in force | 173 | 164 |
  | Start on the day their own order was published | 135 of 162 | 162 of 162 |
  | Start is a date a model read as effective in the case's documents | 135 of 173 | 162 of 164 |
  | In force with no order notice of their own | 11 | 2 |

  The 2 are the ferrosilicon cases on Russia: their orders of November 2024 are before the record's first document.
- **Against the two public trackers** (`scripts/outside_check.py`): start day 20 of 22 to 22 of 22; the suspended
  action no longer shown in force; nothing else moves (end day 7 of 8, rate 22 of 23).
- 94 awaited ITC determinations are now closed by the determination's own notice, days after the date, where a
  later document had closed them months on (the mushroom case's of 2026-01-16: by the notice of 21 January, not
  one of 15 May). No measure's next date, passed date or due date changes.

**Still open.** The IEEPA duty on India ends with "Ending Certain Tariff Actions" (2026-02-20), not with the order
titled "Modifying Duties ..." that ended it two weeks earlier. A suspended action reads as decided with no start:
there is no suspended status. What the replay, the base rates and the report links do on this build is in the
evaluation document, section 7.

### The countries the rules read, checked 2026-12-13

A measure meets a user's lane only if it names the lane's country or applies to every partner
(`user_measures.lane_match`), so a measure with no country is shown to nobody. The blind reading of the stored
links (`src/api-service/tests/eval/links/README.md`) found one such story, and a count found more
([KNOWN_ISSUES.md](../../docs/official-verification/KNOWN_ISSUES.md), issue 3). Four rules changed:

| | Before | Now |
|---|---|---|
| 1 | A USTR notice with no country in its title took the first three countries of its summary | A notice that announces its list ("the economies subject to these investigations are: ...", in the summary, the text or a numbered annex) gives the whole list when it names at least four (`documents.economies_listed`); else as before |
| 2 | An export-control rule of BIS gave a country only from its title | Also the destinations its summary names, leaving out a sentence that only corrects or revises existing entries (`documents.destinations`). Never for a Section 232 notice of BIS, which applies to every partner |
| 3 | Commerce case numbers of Trinidad and Tobago (274) and Qatar (518) unknown; "T[uuml]rkiye", as the Federal Register's plain text prints it, not read | Read (`countries.py`) |
| 4 | A Section 301 determination under its own docket was a measure of its own | It joins the investigation it cites ([above](#the-rules-1)) |

**Checked** on the record of 2026-12-13 built again (same raw files, same time, no pull and no model call:
`data/official_staging/countries/`), against the build with the rules of the section above.

- **Measures**, 357 to 356: the measure of the 14 determinations is now part of the investigation of excess
  capacity (`s301-ustr-2026-0067`: 16 economies, 17 documents, comments close 2027-01-05), its id an alias. 19
  measures differ: the forced-labor action (`s301-ustr-2026-0265`, 10% and 12.5% since 2026-07-24) names its 60
  economies, where it named none; 14 export-control measures name their destinations; three melamine cases get
  their country. 21 documents' countries differ.
- **A measure no lane can meet** (`scripts/countries_check.py`: no country, and not every partner):

  | | Record served until 2026-12-13 | Rules of the section above | Now |
  |---|---|---|---|
  | Measures no lane can meet | 33 | 32 | 14 |
  | ... of them in force | 29 | 29 | 11 |
  | Countries the rules and a model's reading both give | 28 | 28 | 143 |
  | ... only the rules | 5 | 4 | 6 |
  | ... only the model | 172 | 172 | 56 |

  The model's reading is the check, never an input (reading-v4's subject countries: precision 0.96, recall 1.00 on
  80 labelled documents). The 14 left are 11 export-control rules whose summaries name no destination and three
  other measures.
- **The labelled documents** (`scripts/reading_score.py`, the 120 development documents; the 80 test documents
  were not used): the rules' subject countries go from 110 right, 3 extra and 282 missed to 138 right, 3 extra and
  254 missed (precision 0.97 to 0.98, recall 0.28 to 0.35). Every other field is unchanged. Most of what is still
  missed sits in four documents whose lists the rules do not read (the forced-labor action's own notice and its
  White House twin, the reciprocal order's annex, a CBP message).
- **Point in time**: built as of 2026-03-14, both investigations stand under their releases' ids with 16 and 60
  economies; as of 2026-11-27 and 2026-12-02 the investigation keeps one id while its documents go from 3 to 17.
- **Unchanged**: each duty case against its own order (162 of 162) and the two public trackers
  (`scripts/orders_check.py`, `scripts/outside_check.py`).
- **Report links** move, since the linker reads a measure's countries: 304 go and 1,064 come over the 16
  backfilled weeks. A stratified sample of 158 of the 1,134 reports was labelled blind and scored once by a rule
  fixed before: more links get better than worse and precision on those reports rises (0.15 to 0.33; recall 0.19
  to 0.72), but about half of the new links are wrong and one kind of right link is lost. The account is in
  `src/api-service/tests/eval/links/README.md`, last section.

**Still open.** One measure for an investigation of 16 or 60 economies cannot say which economy's action is in
force or ended; a country on a long list is weak evidence for the linker, which weighs it as any other.

**One more rule, the same day** (`documents.reach`; KNOWN_ISSUES.md, issue 4). An export-control rule of BIS that
names its destination is not marked as reaching every partner, whatever its text says of "all countries". The rule
on Syria's country group quotes the regulations ("... for all countries except: Cuba, Iran, and North Korea"), was
marked all partners for it, and so was shown to every US exporter. One document and one measure change
(`export_control-rin-0694-ak55`); nothing dated before December 2026 does, so links on the backfilled weeks, base
rates and the replay stand; the checks above are unchanged. Served since 2026-12-13 20:39 UTC (the VM's registry
image and `data/official` rebuilt with it; the dry run on the VM's own files is in KNOWN_ISSUES.md).
Two export-control measures that name no country keep the same accidental mark (`-aj98`, `-aj46`).

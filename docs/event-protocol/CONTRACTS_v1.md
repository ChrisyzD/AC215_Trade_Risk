# Shared data contracts v1 (`eval-protocol-v1`)

Code: `src/data-processor/src/trade_risk_processor/event_protocol/contracts.py` (pyarrow schemas with a description on
every field; write with `event_data.schema.table(df, SCHEMA)`). Mentions of the shared Gemini extraction keep
`event_data.schema.MENTIONS` / `LLM_ARTICLES` (extract-v2) unchanged: the extraction schema is frozen.

## 1. Pinning rule

Every downstream run pins the **protocol run** by run id and manifest SHA-256 and never follows `CURRENT.json`:

| Item | Value |
|---|---|
| Protocol run | `data/dev/events/eval_protocol/runs/20261113T161932665333Z-6346d0/` |
| Its manifest SHA-256 | `6f68736fe27789b2f635dd5be8154600350b9b5b79c30af66e83372b9083f6f3` |
| Superseded (kept, immutable) | `20261113T161716229083Z-0ba44c`: same partition, without the `prompt_design_llm_output_read` flag |

The protocol run itself pins its seven sources by run id and manifest SHA-256 (`event_protocol/config.py`, `SOURCES`).

## 2. Tables written by the protocol run

| File | Rows | One row per | Schema |
|---|---|---|---|
| `eval_articles.parquet` | 531 | L3 policy-input article | `EVAL_ARTICLES`: partition, eligibility, `dup_component_id`, history overlap, `risk_reasons` |
| `dup_pairs.parquet` | 156 | strong text duplicate or title near-duplicate pair (L3–L3, gold–L3) | `DUP_PAIRS` |
| `historical_inventory.parquet` | 1,034 | gold article | `HISTORICAL`: chronology, overlap, suspected same-event, the two candidate flags |
| `reference_input.parquet` | 477 | cohort article (development + locked) | `REFERENCE_INPUT` (section 3) |

Partition values: `development`, `locked_evaluation`, `not_in_cohort`. Mentions inherit the partition of their
article (`partition.mention_partitions`), so the mentions of a multi-event article never span partitions.

## 3. Blind reference input (Task 2)

### Allowed fields (exact allowlist, in this order)

| Field | Source column (pinned run) | Note |
|---|---|---|
| `article_id` | dataset `articles.article_id` | **reconciliation only**: not rendered as evidence |
| `title` | dataset `articles.title` | original title |
| `source_name` | dataset `articles.source_name` | publishing site |
| `crawl_time` | dataset `articles.crawl_time` | when GDELT first saw it |
| `publication_date` | full-text `text_articles.page_date` | page metadata (trafilatura); can be an update date |
| `publication_date_status` | derived: page date vs crawl day | `same_day` / `before_crawl_day` / `after_crawl_day` / `missing` / `unparseable` |
| `text`, `text_sha256` | full-text `text_articles.text`, `.text_sha256` | cleaned text, verified byte for byte |
| `chunks` | full-text `chunks.parquet` | list of {chunk_id, chunk_index, char_start, char_end, text}; `text[char_start:char_end]` |

Render chunks to the model by position (`C0`, `C1`, ...), as extract-v2 does, and map labels back to `chunk_id`
outside the prompt.

### Disallowed (actual field names inspected in the pinned sources)

- **L3 dataset `articles.parquet`:** `sample_stratum` and `sample_weight` (= the L3 tier), `url`, `source_file`,
  `source_record_id`, `dataset_version`, `extraction_status`, `html_*`, `gkg_join_status`, GKG lists.
- **`l3_context.parquet`:** every `l3_*` field (`l3_label`, `l3_category`, `l3_summary`, `l3_measure_name`,
  `l3_instrument`, `l3_direction`, `l3_stage`, `l3_evidence`, `l3_products`, `l3_hs_codes`, `l3_effective_date`,
  `l3_implementers`, `l3_affected`, `l3_more_measures`, `l3_sectors`, `l3_borderline_type`, `l3_note`); every `l2_*`
  field; `tier`, `gold_split`, `gold_in_pilot`, `policy_input_run`.
- **Policy input:** the same `l3_*` and `l2_*` fields, `tier`, `final_url`, `available_at`.
- **L3 full-text `text_articles.parquet`:** `split` (**it holds the L3 tier**), `raw_text`, `removed_lines`,
  `quality_notes`, the quality flags, `url`, `final_url`, `page_title`.
- **Everything from the Gemini extraction:** mentions, descriptions, `event_mention_id`, `no_event_reason`, raw output.
- **Everything from the gold dataset:** weak labels, `weak_event_id`, event maps, splits.
- **Everything else:** Review UI records (`decision`, `mentions`, `added_events`); protocol columns (`partition`,
  `risk_reasons`, `hist_*`, `dup_component_id`); any clustering, encoder or student output.

### Safeguards

1. `blind.project` builds the table from named source columns only.
2. `blind.validate` refuses:
   - columns that are not exactly `ALLOWED`, in that order;
   - chunk structs with other fields;
   - column names matching `FORBIDDEN` (`l1_`/`l2_`/`l3_`, weak, gold, split, partition, tier, stratum, mention,
     cluster, review, label, score, model, prompt, url, risk, pilot, ...);
   - text whose SHA-256 differs;
   - chunks that are not `text[char_start:char_end]` or differ from the source chunk table.
3. `blind.leak_scan` is a secondary check. It looks for model-written strings (36 Gemini descriptions, layer-3
   summaries, weak event titles) inside the projected text. Published run: 0 hits for each.
4. The protocol build refuses to publish when any check fails. `verify` rebuilds and compares bytes.

## 4. Contracts frozen for later tasks (not written yet)

| Schema | Task | Key fields |
|---|---|---|
| `REFERENCE_ARTICLES` | 2 | article_id, annotation_run_id, status, n_mentions, no_event_reason, review_status |
| `REFERENCE_MENTIONS` | 2 | reference_mention_id (`<annotation_run_id>:<article_id>:r<NN>`), article_id, description, is_primary, modality, **development_type**, **actor_type**, event_date + date_status, supporting_chunk_ids, evidence_quote, annotation_source, annotator, review_status, annotation_run_id, guideline_version |
| `REFERENCE_CLUSTERS` | 2 | reference_mention_id, reference_event_id (null = unresolved), decision_source, decision_run_id, status (silver / human_confirmed / human_adjudicated / uncertain / unresolved) |
| `REFERENCE_RELATIONS` | 2 | mention_a, mention_b, relation (SAME_EVENT / RELATED_EVENT / SAME_TOPIC / UNRELATED / UNCERTAIN), decision_source, status |
| `STUDENT_ASSIGNMENTS` | 4, 6 | run_id, extraction_run_id, model_mention_id (= extract-v2 `event_mention_id`), article_id, canonical_event_id, supporting_chunk_ids, method, decision_source, model_name/version, prompt_version, config_fingerprint, confidence, decided_at_stream_time |
| `COST_LEDGER` | all | stage, run_id, model, n_calls, n_cached_calls, n_articles, n_mentions, input/output/thinking tokens, compute_seconds, hardware, cost_usd, cost_kind (observed / estimated), pricing_source, pricing_checked, prices per 1M |

Reference mention ids and student mention ids live in **different id spaces**. They are linked only by the matching
step of the evaluation (EVALUATION_PROTOCOL_v1.md, section 3), never by the annotator.

## 5. Output namespaces (separate, so Tasks 2 and 3 can run concurrently)

| Task | Writes to | Must record in its manifest |
|---|---|---|
| 2 Reference annotation | `data/dev/events/reference_annotation/<partition>/runs/<run_id>/` (development and locked_evaluation in **separate** runs) | protocol run id + manifest SHA-256, `reference_input.parquet` SHA-256, model id, prompt and guideline version, cost ledger |
| 3 Gemini extraction scaling | its own `out_dir`, e.g. `data/dev/events/gemini_extraction/runs/<run_id>/` (`extractrun.run(out_dir=...)`), **not** `l3_policy/20261012/llm_extraction/` | protocol run id; dataset run `20261112T131221988999Z-8138c3` and text run `20261112T131419449735Z-748a91` (extractrun resolves these through CURRENT.json, so the run must check them); cost ledger |
| 4 / 6 Clustering | `data/dev/events/clustering/<method>/runs/<run_id>/` | extraction run id, protocol run id, `STUDENT_ASSIGNMENTS`, cost ledger |

Locked-evaluation reference labels stay in their own run folder. Student development (Tasks 5–6) reads only development
references and must not open the locked folder before the frozen Task 7 scoring.

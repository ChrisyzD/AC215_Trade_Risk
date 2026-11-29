"""Column contracts of evaluation protocol v1 (docs/event-protocol/CONTRACTS_v1.md).

Written by this package (Task 1B):
  EVAL_ARTICLES      eval_articles.parquet: one row per article of the pinned L3 policy input, with its partition
  DUP_PAIRS          dup_pairs.parquet: strong text duplicates and title near-duplicates (within L3, gold vs L3)
  HISTORICAL         historical_inventory.parquet: one row per gold article, its training-eligibility flags
  REFERENCE_INPUT    reference_input.parquet: the blind projection the reference annotator may see (blind.ALLOWED)

Frozen here for later tasks, not written by this package:
  REFERENCE_ARTICLES, REFERENCE_MENTIONS, REFERENCE_CLUSTERS, REFERENCE_RELATIONS   Task 2 (reference annotation)
  STUDENT_ASSIGNMENTS                                                               Tasks 4 and 6 (clustering)
  COST_LEDGER                                                                       every task that spends

Mentions of the shared Gemini extraction (Task 3) keep event_data.schema.MENTIONS and LLM_ARTICLES unchanged.
Conventions as event_data.schema: separate tables joined on ids, every field documented, schema.table() to write.
"""

import pyarrow as pa

TS = pa.timestamp("us", tz="UTC")


def _f(name: str, typ: pa.DataType, nullable: bool, doc: str) -> pa.Field:
    return pa.field(name, typ, nullable=nullable, metadata={"description": doc})


# ---------------------------------------------------------------- enumerations

RELATIONS = ("SAME_EVENT", "RELATED_EVENT", "SAME_TOPIC", "UNRELATED", "UNCERTAIN")
MODALITIES = ("actual", "announced", "planned", "speculative")          # as event_data.extraction (extract-v2)
DATE_STATUS = ("stated", "month_only", "relative_resolved", "not_stated", "conflicting")
# Reference-only descriptors, so the open scope decisions (guidelines section 7) become scoring-time filters
DEVELOPMENT_TYPES = ("policy_action", "negotiation_or_agreement", "official_statement", "legal_action",
                     "market_or_business_reaction", "enforcement", "other")
ACTOR_TYPES = ("government", "non_government", "mixed", "unknown")
ANNOTATION_SOURCES = ("llm_reference", "human")
REVIEW_STATUS = ("unreviewed", "human_confirmed", "human_corrected", "human_added", "human_rejected", "uncertain")
CLUSTER_STATUS = ("silver", "human_confirmed", "human_adjudicated", "uncertain", "unresolved")
DECISION_SOURCES = ("llm_reference", "human", "rule")
STUDENT_METHODS = ("full_llm", "encoder_selective_llm", "encoder_only", "lexical", "other")
STUDENT_DECISIONS = ("llm", "encoder", "rule")
COST_STAGES = ("extraction", "reference_annotation", "full_llm_clustering", "encoder_training", "encoder_inference",
               "selective_llm_clustering")
COST_KINDS = ("observed", "estimated")

# ---------------------------------------------------------------- written by Task 1B

EVAL_ARTICLES = pa.schema([
    _f("article_id", pa.string(), False, "sha1(url)[:16], as every event dataset"),
    _f("gkg_record_id", pa.string(), True, "GDELT GKGRECORDID"),
    _f("source_dataset_run", pa.string(), False, "pinned l3_policy dataset run id"),
    _f("source_text_run", pa.string(), False, "pinned l3_policy full-text run id"),
    _f("crawl_time", TS, False, "when GDELT first saw the article: the protocol's clock"),
    _f("text_sha256", pa.string(), True, "SHA-256 of the cleaned text in the pinned full-text run"),
    _f("extraction_status", pa.string(), False, "full-text status in the pinned full-text run"),
    _f("eligibility", pa.string(), False, "extractrun.eligibility: eligible | needs_review | no_full_text | "
                                          "excluded_partial_text | excluded_after_review"),
    _f("partition", pa.string(), False, "development | locked_evaluation | not_in_cohort"),
    _f("dup_component_id", pa.string(), False, "dup:<smallest article_id> of the strong text-duplicate component "
                                               "(an article without a duplicate is its own component)"),
    _f("dup_component_size", pa.int32(), False, "articles in the component (all eligibility values)"),
    _f("has_identical_text_copy", pa.bool_(), False, "another L3 article has exactly the same cleaned text"),
    _f("in_pilot_extraction", pa.bool_(), False, "selected in the pinned 40-article Gemini pilot run"),
    _f("hist_overlap", pa.bool_(), False, "the same article_id is in the historical (gold) dataset"),
    _f("hist_split", pa.string(), True, "its gold partition, if hist_overlap"),
    _f("title_near_dup_cross_partition", pa.bool_(), False,
       "a title near-duplicate is in the other cohort partition (risk flag; not a component)"),
    _f("publication_date_status", pa.string(), False, "page date vs crawl day: same_day | before_crawl_day | "
                                                      "after_crawl_day | missing | unparseable"),
    _f("risk_reasons", pa.list_(pa.string()), False, "leakage-risk and quarantine reasons, sorted; empty if none"),
])

DUP_PAIRS = pa.schema([
    _f("kind", pa.string(), False, "text (strong duplicate: shingle Jaccard / containment / identical) | title"),
    _f("scope", pa.string(), False, "l3_l3 (both in the L3 input) | gold_l3 (a gold, b L3)"),
    _f("a", pa.string(), False, "article_id (the smaller one for l3_l3; the gold one for gold_l3)"),
    _f("b", pa.string(), False, "article_id"),
    _f("jaccard", pa.float64(), False, "shingle Jaccard (text) or title word Jaccard (title)"),
    _f("containment", pa.float64(), True, "share of the shorter text's shingles in the other (text only)"),
    _f("identical", pa.bool_(), False, "same cleaned-text SHA-256 (text) or same dedupe key (title)"),
    _f("group_a", pa.string(), False, "L3 partition, or gold:<split> for a gold article"),
    _f("group_b", pa.string(), False, "L3 partition"),
    _f("cross_group", pa.bool_(), False, "group_a != group_b"),
])

HISTORICAL = pa.schema([
    _f("article_id", pa.string(), False, "gold article_id"),
    _f("week_start", pa.string(), False, "gold week"),
    _f("crawl_time", TS, False, "when GDELT first saw it"),
    _f("time_relation", pa.string(), False, "before_eval_day | eval_day | after_eval_day (crawl_time vs the window)"),
    _f("gold_split", pa.string(), False, "gold partition (read only)"),
    _f("gold_split_readable", pa.bool_(), False, "false for heldout_eval and human_annotation"),
    _f("weak_event_id", pa.string(), False, "AI weak event id: a leakage-risk signal, never an identity label"),
    _f("weak_group_conflict", pa.bool_(), False, "generic_topic or map_conflict weak group"),
    _f("split_unit", pa.string(), False, "gold split unit (weak event + title links)"),
    _f("full_text_available", pa.bool_(), False, "cleaned text in the pinned gold full-text run"),
    _f("supervision", pa.string(), False, "always ai_weak_title_level: labels made from title, URL and GKG fields"),
    _f("l3_overlap", pa.bool_(), False, "same article_id in the L3 policy input"),
    _f("l3_partition", pa.string(), True, "its L3 partition, if l3_overlap"),
    _f("near_dup_development", pa.bool_(), False, "text or title near-duplicate of a development article"),
    _f("near_dup_locked", pa.bool_(), False, "text or title near-duplicate of a locked-evaluation article"),
    _f("weak_event_touches_development", pa.bool_(), False, "its weak event or split unit holds an L3 development "
                                                            "article (suspected same-event overlap)"),
    _f("weak_event_touches_locked", pa.bool_(), False, "its weak event or split unit holds an L3 locked article"),
    _f("strict_chronological_candidate", pa.bool_(), False, "may enter training for the strict chronological setting"),
    _f("event_disjoint_candidate", pa.bool_(), False, "may enter training for the event-disjoint offline setting"),
    _f("quarantine_reasons", pa.list_(pa.string()), False, "why it is excluded or flagged, sorted"),
    _f("training_status", pa.string(), False, "quarantined | candidate_weak_signal_only (never supervised gold)"),
])

CHUNK = pa.struct([pa.field("chunk_id", pa.string(), nullable=False),
                   pa.field("chunk_index", pa.int32(), nullable=False),
                   pa.field("char_start", pa.int32(), nullable=False),
                   pa.field("char_end", pa.int32(), nullable=False),
                   pa.field("text", pa.string(), nullable=False)])

REFERENCE_INPUT = pa.schema([
    _f("article_id", pa.string(), False, "internal id, for reconciliation only (not annotation evidence)"),
    _f("title", pa.string(), False, "original article title"),
    _f("source_name", pa.string(), False, "publishing site (GDELT SourceCommonName)"),
    _f("crawl_time", TS, False, "when GDELT first saw the article"),
    _f("publication_date", pa.string(), True, "page metadata date (trafilatura); may be an update date"),
    _f("publication_date_status", pa.string(), False, "same_day | before_crawl_day | after_crawl_day | missing | "
                                                      "unparseable: how far to trust publication_date"),
    _f("text", pa.string(), False, "cleaned full text of the pinned full-text run"),
    _f("text_sha256", pa.string(), False, "SHA-256 of text"),
    _f("chunks", pa.list_(CHUNK), False, "deterministic chunks (chunk-v1), in order; text[char_start:char_end]"),
])

# ---------------------------------------------------------------- frozen for later tasks

REFERENCE_ARTICLES = pa.schema([
    _f("article_id", pa.string(), False, "joins REFERENCE_INPUT"),
    _f("annotation_run_id", pa.string(), False, "the reference annotation run"),
    _f("status", pa.string(), False, "ok | no_events | invalid_output | api_error | budget_stopped"),
    _f("n_mentions", pa.int32(), False, "reference mentions of the article"),
    _f("no_event_reason", pa.string(), True, "why there is no event (zero-event articles)"),
    _f("review_status", pa.string(), False, "REVIEW_STATUS of the article-level decision (zero events, completeness)"),
    _f("annotator", pa.string(), False, "model id, or reviewer id for human rows"),
    _f("guideline_version", pa.string(), False, "config.GUIDELINE_VERSION"),
    _f("created_at", TS, False, "when written"),
])

REFERENCE_MENTIONS = pa.schema([
    _f("reference_mention_id", pa.string(), False, "<annotation_run_id>:<article_id>:r<NN>"),
    _f("article_id", pa.string(), False, "joins REFERENCE_INPUT"),
    _f("mention_index", pa.int32(), False, "NN"),
    _f("description", pa.string(), False, "one self-contained sentence: who did what, to whom, on what"),
    _f("is_primary", pa.bool_(), False, "among the article's main events"),
    _f("modality", pa.string(), False, "MODALITIES"),
    _f("development_type", pa.string(), False, "DEVELOPMENT_TYPES (reference only; extract-v2 has no such field)"),
    _f("actor_type", pa.string(), False, "ACTOR_TYPES of the acting party"),
    _f("event_date", pa.string(), True, "YYYY-MM-DD or YYYY-MM, null when not supported by the text"),
    _f("event_date_text", pa.string(), True, "event_date's wording in the text"),
    _f("date_status", pa.string(), False, "DATE_STATUS: how certain event_date is"),
    _f("supporting_chunk_ids", pa.list_(pa.string()), False, "REFERENCE_INPUT chunk ids stating the event"),
    _f("evidence_quote", pa.string(), True, "short verbatim span from the supporting chunks"),
    _f("annotation_source", pa.string(), False, "ANNOTATION_SOURCES"),
    _f("annotator", pa.string(), False, "model id, or reviewer id"),
    _f("review_status", pa.string(), False, "REVIEW_STATUS"),
    _f("annotation_run_id", pa.string(), False, "run provenance (its manifest pins model, prompt and input run)"),
    _f("guideline_version", pa.string(), False, "config.GUIDELINE_VERSION"),
    _f("created_at", TS, False, "when written"),
])

REFERENCE_CLUSTERS = pa.schema([
    _f("reference_mention_id", pa.string(), False, "joins REFERENCE_MENTIONS"),
    _f("reference_event_id", pa.string(), True, "canonical reference event; null while unresolved"),
    _f("decision_source", pa.string(), False, "DECISION_SOURCES"),
    _f("decision_run_id", pa.string(), False, "the run or adjudication session that decided it"),
    _f("status", pa.string(), False, "CLUSTER_STATUS"),
    _f("guideline_version", pa.string(), False, "config.GUIDELINE_VERSION"),
    _f("note", pa.string(), True, "adjudication note"),
])

REFERENCE_RELATIONS = pa.schema([
    _f("mention_a", pa.string(), False, "reference_mention_id (the smaller)"),
    _f("mention_b", pa.string(), False, "reference_mention_id"),
    _f("relation", pa.string(), False, "RELATIONS"),
    _f("decision_source", pa.string(), False, "DECISION_SOURCES"),
    _f("decision_run_id", pa.string(), False, "run or session"),
    _f("status", pa.string(), False, "CLUSTER_STATUS"),
    _f("note", pa.string(), True, "free text"),
])

STUDENT_ASSIGNMENTS = pa.schema([
    _f("run_id", pa.string(), False, "the clustering run"),
    _f("extraction_run_id", pa.string(), False, "the pinned Gemini extraction run whose mentions are clustered"),
    _f("model_mention_id", pa.string(), False, "event_mention_id of that extraction run (<article_id>:m<NN>)"),
    _f("article_id", pa.string(), False, "joins EVAL_ARTICLES"),
    _f("canonical_event_id", pa.string(), True, "predicted event; null when the method left it unresolved"),
    _f("supporting_chunk_ids", pa.list_(pa.string()), False, "the mention's evidence, copied from the extraction"),
    _f("method", pa.string(), False, "STUDENT_METHODS"),
    _f("decision_source", pa.string(), False, "STUDENT_DECISIONS: what decided this assignment"),
    _f("model_name", pa.string(), False, "LLM or encoder checkpoint"),
    _f("model_version", pa.string(), False, "pinned version or revision"),
    _f("prompt_version", pa.string(), True, "LLM prompt version, if any"),
    _f("config_fingerprint", pa.string(), False, "hash of method settings (thresholds, K, window)"),
    _f("confidence", pa.float64(), True, "method confidence, if any"),
    _f("decided_at_stream_time", TS, False, "simulated stream time of the decision (the mention's crawl_time)"),
    _f("created_at", TS, False, "when written"),
])

COST_LEDGER = pa.schema([
    _f("stage", pa.string(), False, "COST_STAGES"),
    _f("run_id", pa.string(), False, "the run that spent"),
    _f("model", pa.string(), False, "model id or encoder checkpoint"),
    _f("n_calls", pa.int64(), False, "API calls answered (or encoder batches)"),
    _f("n_cached_calls", pa.int64(), False, "of them, answered from a cache (no spend)"),
    _f("n_articles", pa.int64(), False, "articles covered"),
    _f("n_mentions", pa.int64(), True, "mentions covered, where applicable"),
    _f("input_tokens", pa.int64(), True, "reported input tokens"),
    _f("output_tokens", pa.int64(), True, "reported output tokens"),
    _f("thinking_tokens", pa.int64(), True, "reported thinking tokens (billed as output)"),
    _f("compute_seconds", pa.float64(), True, "wall-clock compute for local or GPU stages"),
    _f("hardware", pa.string(), True, "device of local or GPU stages"),
    _f("cost_usd", pa.float64(), True, "USD; null when no verified price exists"),
    _f("cost_kind", pa.string(), False, "COST_KINDS"),
    _f("pricing_source", pa.string(), True, "price list URL or billing export"),
    _f("pricing_checked", pa.string(), True, "date the price was checked (YYYY-MM-DD)"),
    _f("price_input_per_1m", pa.float64(), True, "USD per 1M input tokens used"),
    _f("price_output_per_1m", pa.float64(), True, "USD per 1M output tokens used"),
    _f("note", pa.string(), True, "free text"),
])

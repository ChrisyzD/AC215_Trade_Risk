"""Column contracts of the event dataset. Source data, weak labels, derived split fields and model predictions are
separate tables joined on article_id, so a label or a prediction can never overwrite a source field.

article_id is the first 16 hex characters of SHA-1 of the article URL as the source holds it (no normalization): it is
stable across rebuilds and matches the full-text cache key of rag-baseline's fulltext.py (SHA-1 of the URL).
"""

import pyarrow as pa

TS = pa.timestamp("us", tz="UTC")


def _f(name: str, typ: pa.DataType, nullable: bool, doc: str) -> pa.Field:
    return pa.field(name, typ, nullable=nullable, metadata={"description": doc})


ARTICLES = pa.schema([
    _f("article_id", pa.string(), False, "sha1(url)[:16]"),
    _f("dataset_version", pa.string(), False, "config.VERSION"),
    _f("source_file", pa.string(), False, "gold file the row comes from, e.g. week_20261012.csv"),
    _f("source_record_id", pa.string(), False, "the gold file's id (w0001, g0001); unique across the gold weeks"),
    _f("gkg_record_id", pa.string(), True, "GDELT GKGRECORDID (the gold file's gid); null where the file has none"),
    _f("week_start", pa.string(), False, "the gold week (Monday, YYYYMMDD)"),
    _f("title", pa.string(), False, "title as in the gold file"),
    _f("url", pa.string(), False, "DocumentIdentifier as in the gold file"),
    _f("source_name", pa.string(), False, "SourceCommonName"),
    _f("crawl_time", TS, False, "when GDELT published the record: the point-in-time timestamp"),
    _f("pub_time", TS, True, "publication time; null: not in the gold files"),
    _f("n_copies", pa.int32(), True, "copies of the title in the gold week (syndication), per the gold file"),
    _f("sample_stratum", pa.string(), False, "stratum of the gold sample design"),
    _f("sample_weight", pa.float64(), False, "stratum size / sample size of the gold design"),
    _f("text", pa.string(), True, "clean article text; null until retrieved (Module 2B)"),
    _f("text_source", pa.string(), True, "where text comes from (e.g. html_extract); null until retrieved"),
    _f("extraction_status", pa.string(), False, "not_attempted | ok | http_error | empty | failed"),
    _f("html_http_status", pa.int16(), True, "HTTP status of the retrieval; null until attempted"),
    _f("html_fetched_at", TS, True, "when the HTML was retrieved (not as of crawl_time); null until attempted"),
    _f("extractor", pa.string(), True, "extractor and version; null until attempted"),
    _f("gkg_join_status", pa.string(), False, "not_joined | joined | not_found: GKG metadata below"),
    _f("locations", pa.list_(pa.string()), True, "GKG location names; null until joined"),
    _f("country_codes", pa.list_(pa.string()), True, "GKG FIPS 10-4 country codes (not ISO); null until joined"),
    _f("persons", pa.list_(pa.string()), True, "GKG persons; null until joined"),
    _f("organizations", pa.list_(pa.string()), True, "GKG organizations; null until joined"),
    _f("themes", pa.list_(pa.string()), True, "GKG theme codes; null until joined"),
])

WEAK_LABELS = pa.schema([
    _f("article_id", pa.string(), False, "joins articles"),
    _f("source_record_id", pa.string(), False, "the label file's id"),
    _f("label_set", pa.string(), False, "config.LABEL_SET"),
    _f("label_files", pa.string(), False, "label file and event map, '|'-separated"),
    _f("guideline", pa.string(), False, "labelling instructions"),
    _f("annotator_type", pa.string(), False, "ai: weak labels, not independent ground truth"),
    _f("measure_name", pa.string(), False, "the labeller's free-text name of the measure"),
    _f("weak_event_id", pa.string(), False, "event id the event map gives measure_name"),
    _f("weak_event_title", pa.string(), False, "the event map's title of weak_event_id"),
    _f("event_kind", pa.string(), False, "generic_topic (id starts with generic_) | specific_claimed"),
    _f("impact", pa.string(), False, "direct | indirect | none (US-importer scope)"),
    _f("evidence", pa.string(), False, "signal | decision | effect_report | commentary"),
    _f("impact_confidence", pa.string(), False, "the labeller's confidence about impact, not about the event"),
    _f("label_note", pa.string(), True, "the labeller's one-sentence note"),
    _f("alt_map_event_id", pa.string(), True, "event id of the same measure_name in the earlier event map, if any"),
    _f("map_conflict", pa.bool_(), False, "the two event maps group this event's measure names differently"),
    _f("event_n_articles", pa.int32(), False, "articles labelled with weak_event_id"),
    _f("event_n_measure_names", pa.int32(), False, "distinct measure names merged into weak_event_id"),
])

SPLITS = pa.schema([
    _f("article_id", pa.string(), False, "joins articles"),
    _f("dedupe_key", pa.string(), False, "layer1_eval.rules.dedupe_key(clean_title(title))"),
    _f("near_dup_group", pa.string(), False, "smallest article_id of the article's near-duplicate component"),
    _f("split_unit", pa.string(), False, "smallest article_id of the articles linked by weak event or by title "
                                        "Jaccard >= UNIT_LINK_JACCARD; a unit is never split"),
    _f("unit_n_articles", pa.int32(), False, "articles in the unit"),
    _f("unit_n_events", pa.int32(), False, "weak events in the unit"),
    _f("size_bucket", pa.string(), False, "config.SIZE_BUCKETS label of the unit"),
    _f("split", pa.string(), False, "dev | teacher_train | heldout_eval | human_annotation | quarantine"),
    _f("split_reason", pa.string(), False, "assigned | generic_topic | map_conflict"),
    _f("in_pilot", pa.bool_(), False, "selected for the pilot"),
    _f("pilot_reasons", pa.string(), True, "why, ';'-separated"),
])

REMOVED_LINE = pa.struct([pa.field("line", pa.int32(), nullable=False), pa.field("rule", pa.string(), nullable=False)])

# Module 2B: one extraction run's article results (every dataset article; unselected ones not_attempted) and the
# chunks of the articles extracted ok. The fields 2A's ARTICLES left null for text have the same names here. Raw and
# cleaned text are both kept: text is rebuilt from raw_text and removed_lines (cleaning.restore).
TEXT_ARTICLES = pa.schema([
    _f("article_id", pa.string(), False, "joins the dataset run's articles"),
    _f("selected", pa.bool_(), False, "selected for this run"),
    _f("url", pa.string(), False, "the article URL requested"),
    _f("split", pa.string(), False, "the dataset run's partition (read only)"),
    _f("extraction_status", pa.string(), False,
       "ok | content_mismatch | too_short | no_text | not_html | access_denied | not_found | http_error | "
       "robots_disallowed | robots_unavailable | timeout | network_error | too_large | too_many_redirects | "
       "invalid_url | not_attempted"),
    _f("transient", pa.bool_(), True, "the failure may pass: retried by a later run under --retry transient"),
    _f("http_status", pa.int16(), True, "HTTP status of the last response"),
    _f("final_url", pa.string(), True, "URL after redirects"),
    _f("content_type", pa.string(), True, "Content-Type of the last response"),
    _f("robots", pa.string(), True, "allowed | disallowed | denied | unavailable"),
    _f("attempts", pa.int16(), True, "attempts of the fetch that produced the record"),
    _f("fetched_at", TS, True, "when the page was fetched (today, not as of crawl_time)"),
    _f("from_cache", pa.bool_(), True, "the fetch record came from the cache, not from this run"),
    _f("html_sha256", pa.string(), True, "SHA-256 of the page bytes"),
    _f("html_bytes", pa.int32(), True, "page size"),
    _f("extractor", pa.string(), True, "extractor and version"),
    _f("extract_config", pa.string(), True, "fingerprint of the extraction settings"),
    _f("page_title", pa.string(), True, "title the extractor found on the page"),
    _f("page_date", pa.string(), True, "date the extractor found on the page"),
    _f("title_overlap", pa.float64(), True, "share of the headline's content words found on the page"),
    _f("title_check", pa.string(), True, "match | weak | mismatch"),
    _f("raw_text", pa.string(), True, "the extractor's text, one paragraph per line, before cleaning"),
    _f("raw_text_sha256", pa.string(), True, "SHA-256 of raw_text"),
    _f("extracted_chars", pa.int32(), True, "characters of raw_text"),
    _f("extracted_words", pa.int32(), True, "whitespace words of raw_text"),
    _f("boilerplate_markers", pa.list_(pa.string()), True, "navigation, consent or paywall phrases in raw_text"),
    _f("removed_lines", pa.list_(REMOVED_LINE), True,
       "raw_text lines cleaning dropped, with the rule; the other lines, in order, are text"),
    _f("clean_config", pa.string(), True, "fingerprint of config.CLEAN"),
    _f("text", pa.string(), True, "cleaned text (what is judged and chunked); kept for every status it exists"),
    _f("text_source", pa.string(), True, "html_extract when text exists"),
    _f("text_sha256", pa.string(), True, "SHA-256 of text"),
    _f("clean_chars", pa.int32(), True, "characters of text"),
    _f("clean_words", pa.int32(), True, "whitespace words of text (min_words applies to these)"),
    _f("n_paragraphs", pa.int32(), True, "lines of text"),
    _f("residual_markers", pa.list_(pa.string()), True, "boilerplate phrases left on short lines of text"),
    _f("short_text", pa.bool_(), True, "ok but shorter than QUALITY short_words (often a valid brief)"),
    _f("partial_text", pa.bool_(), True, "probably only part of the article (paywall preview, excerpt page)"),
    _f("boilerplate_suspected", pa.bool_(), True, "text probably still holds non-article content"),
    _f("quality_notes", pa.list_(pa.string()), True, "reasons for the three flags above"),
    _f("n_chunks", pa.int32(), True, "chunks made (status ok only)"),
    _f("error", pa.string(), True, "short error message of a failed fetch"),
])

CHUNKS = pa.schema([
    _f("chunk_id", pa.string(), False, "<article_id>:<chunk_index, 3 digits>"),
    _f("article_id", pa.string(), False, "joins TEXT_ARTICLES and the dataset's articles (title and metadata)"),
    _f("chunk_index", pa.int32(), False, "order in the article, from 0"),
    _f("n_chunks", pa.int32(), False, "chunks of the article"),
    _f("char_start", pa.int32(), False, "offset of the chunk in the article's text"),
    _f("char_end", pa.int32(), False, "text[char_start:char_end] is the chunk"),
    _f("token_start", pa.int32(), False, "first word index (whitespace words)"),
    _f("token_end", pa.int32(), False, "end word index, exclusive"),
    _f("n_tokens", pa.int32(), False, "words in the chunk"),
    _f("overlap_tokens", pa.int32(), False, "words shared with the previous chunk"),
    _f("paragraph_start", pa.int32(), False, "paragraph (line) of the first word"),
    _f("paragraph_end", pa.int32(), False, "paragraph (line) of the last word"),
    _f("text", pa.string(), False, "the chunk's text"),
    _f("text_sha256", pa.string(), False, "SHA-256 of the chunk's text"),
    _f("chunk_config", pa.string(), False, "fingerprint of config.CHUNK"),
])

# Module 3A: one LLM extraction run's result per selected article, and the event mentions of the valid answers
LLM_ARTICLES = pa.schema([
    _f("article_id", pa.string(), False, "joins the dataset run's articles"),
    _f("status", pa.string(), False, "ok | no_events | invalid_output | api_error | budget_stopped"),
    _f("error", pa.string(), True, "the exception of an api_error"),
    _f("model", pa.string(), False, "model asked (config.LLM)"),
    _f("prompt_version", pa.string(), False, "extraction.PROMPT_VERSION"),
    _f("text_sha256", pa.string(), False, "SHA-256 of the cleaned text sent (Module 2B text)"),
    _f("n_chunks", pa.int32(), False, "chunks shown to the model"),
    _f("request_keys", pa.list_(pa.string()), False, "cache keys of the requests, in order (a second one repeats "
                                                       "the request with the validation errors)"),
    _f("n_requests", pa.int32(), False, "requests answered"),
    _f("cached_requests", pa.int32(), False, "of them, answered from the cache"),
    _f("model_version", pa.string(), True, "model version the last response reported"),
    _f("finish_reason", pa.string(), True, "finish reason of the last response"),
    _f("prompt_tokens", pa.int32(), False, "reported input tokens, all requests"),
    _f("output_tokens", pa.int32(), False, "reported answer tokens, all requests"),
    _f("thinking_tokens", pa.int32(), False, "reported thinking tokens (billed as output), all requests"),
    _f("cost_usd", pa.float64(), False, "USD of all requests at the run day's price, cached ones included"),
    _f("cost_this_run_usd", pa.float64(), False, "USD of the requests this run made"),
    _f("n_mentions", pa.int32(), False, "event mentions stored"),
    _f("no_event_reason", pa.string(), True, "the model's reason when it found no event"),
    _f("errors", pa.list_(pa.string()), False, "validation errors of the last answer (invalid_output)"),
    _f("warnings", pa.list_(pa.string()), False, "validation warnings of the valid answer"),
    _f("raw_output", pa.string(), True, "the last response's text, as returned"),
])

MENTIONS = pa.schema([
    _f("event_mention_id", pa.string(), False, "<article_id>:m<NN>, NN in the canonical order (extraction.mentions)"),
    _f("article_id", pa.string(), False, "joins LLM_ARTICLES and the dataset run's articles"),
    _f("mention_index", pa.int32(), False, "NN"),
    _f("description", pa.string(), False, "self-contained one-sentence description"),
    _f("salience_score", pa.int32(), False, "1-3, importance within the article"),
    _f("is_primary", pa.bool_(), False, "among the article's main events (top salience)"),
    _f("evidence_confidence", pa.string(), False, "high | medium | low"),
    _f("modality", pa.string(), False, "actual | announced | planned | speculative"),
    _f("event_date", pa.string(), True, "YYYY-MM-DD or YYYY-MM: when it happened or was announced"),
    _f("event_date_text", pa.string(), True, "event_date's wording in the article"),
    _f("effective_date", pa.string(), True, "YYYY-MM-DD or YYYY-MM: when the measure takes or took effect"),
    _f("effective_date_text", pa.string(), True, "effective_date's wording in the article"),
    _f("supporting_chunk_ids", pa.list_(pa.string()), False, "chunk ids (Module 2B) stating the event"),
    _f("content_sha256", pa.string(), False, "SHA-256 of the mention's fields and chunk ids"),
    _f("warnings", pa.list_(pa.string()), False, "validation warnings of this mention"),
    _f("model", pa.string(), False, "model asked"),
    _f("prompt_version", pa.string(), False, "extraction.PROMPT_VERSION"),
    _f("request_key", pa.string(), False, "cache key of the response the mention comes from"),
])


_DISRUPTION_FIELDS = [
    _f("disruption_type", pa.string(), False, "disruption.DISRUPTION_TYPES (layer 3's codes)"),
    _f("disruption_status", pa.string(), False, "threatened | ongoing | resolved | unknown"),
    _f("place", pa.string(), True, "most specific place the article names"),
    _f("countries", pa.list_(pa.string()), False, "ISO 3166-1 alpha-2 codes, at most four"),
    _f("chokepoint", pa.string(), False, "disruption.CHOKEPOINTS (layer 3's codes)"),
]

# A disruption extraction run's mentions (extract-disruption-v1): MENTIONS plus the disruption fields; ids
# <article_id>:d<NN>
DISRUPTION_MENTIONS = pa.schema([*list(MENTIONS)[:12], *_DISRUPTION_FIELDS, *list(MENTIONS)[12:]])

# The extractor's output for event clustering: one row per mention of either type, from any extraction run of either
# scope (unified.py). Policy rows are the policy runs' rows unchanged (same ids, same content_sha256); disruption
# fields are null on them.
EVENT_MENTIONS = pa.schema([
    _f("mention_id", pa.string(), False, "<article_id>:m<NN> (policy) or <article_id>:d<NN> (disruption)"),
    _f("article_id", pa.string(), False, "joins the dataset run's articles"),
    _f("event_type", pa.string(), False, "policy | disruption"),
    _f("mention_index", pa.int32(), False, "NN, the canonical order within the article and type"),
    *list(MENTIONS)[3:14],                     # description .. content_sha256: as MENTIONS
    *[pa.field(f.name, f.type, True, f.metadata) for f in _DISRUPTION_FIELDS],   # null on policy rows
    _f("warnings", pa.list_(pa.string()), False, "validation warnings of this mention"),
    _f("title", pa.string(), False, "the article's title (its dataset run)"),
    _f("source_name", pa.string(), False, "the article's source (its dataset run)"),
    _f("crawl_time", pa.string(), False, "when GDELT first saw the article, YYYY-MM-DDTHH:MM:SSZ (its dataset run)"),
    _f("model", pa.string(), False, "model asked"),
    _f("prompt_version", pa.string(), False, "extract-v2 (policy) | extract-disruption-v1 (disruption)"),
    _f("request_key", pa.string(), False, "cache key of the response the mention comes from"),
    _f("extraction_run", pa.string(), False, "run id of the extraction run the mention comes from"),
])


def table(df, schema: pa.Schema) -> pa.Table:
    """df as a table of exactly this schema: every column present, in order, no extra ones."""
    missing = [n for n in schema.names if n not in df.columns]
    extra = [c for c in df.columns if c not in schema.names]
    if missing or extra:
        raise ValueError(f"columns do not match the schema: missing {missing}, extra {extra}")
    nulls = [f.name for f in schema if not f.nullable and df[f.name].isna().any()]
    if nulls:
        raise ValueError(f"nulls in non-nullable columns: {nulls}")
    return pa.Table.from_pandas(df[schema.names], schema=schema, preserve_index=False)

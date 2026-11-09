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

# Future model outputs, one row per article and model run. Not written by this module.
PREDICTIONS = pa.schema([
    _f("article_id", pa.string(), False, "joins articles"),
    _f("run_id", pa.string(), False, "the prediction run"),
    _f("model_kind", pa.string(), False, "llm_extraction | encoder | clustering"),
    _f("model_name", pa.string(), False, "model or checkpoint name"),
    _f("model_version", pa.string(), False, "pinned version or revision"),
    _f("config_fingerprint", pa.string(), False, "prompt, schema or training configuration hash"),
    _f("created_at", TS, False, "when the prediction was made"),
    _f("event_representation", pa.string(), True, "structured extraction as JSON"),
    _f("embedding_path", pa.string(), True, "where the vector is stored"),
    _f("predicted_event_id", pa.string(), True, "cluster or resolved event id"),
    _f("confidence", pa.float64(), True, "model confidence, if any"),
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

"""Inputs and fixed settings of the event dataset. Every value here is part of the build's input fingerprint, so a
change makes the next build a new run instead of keeping the selected one."""

from trade_risk_processor import config as proc
from trade_risk_processor.jev_lab.cli import GOLD_DIR  # noqa: F401  $JEV_LAB_GOLD_DIR, or src/data-collector/dev/gold

DATASET = "event_gold"
VERSION = "v1"                                  # bump when the schema or the split rules change
OUT_DIR = proc.DATA_DIR / "events" / DATASET    # runs/<run_id>/ and CURRENT.json, as layers 1 and 2 (runs.py)

# The two gold weeks that carry event labels. week_20260928.csv has none: event_map_20260928.jsonl belongs to labels
# that are not in the repository, so it is read only to flag measure names the two maps group differently.
WEEKS = ("20260921", "20261012")
LABELS = "impact_labels.jsonl"
EVENT_MAP = "event_map_20261012_20260921.jsonl"
ALT_EVENT_MAP = "event_map_20260928.jsonl"
GUIDELINE = "GUIDELINES_impact.md"              # the labelling instructions of measure_name, impact and evidence
LABEL_SET = "impact_labels+event_map_20261012_20260921"
ANNOTATOR_TYPE = "ai"                           # the gold is AI-annotated (experiments/README.md, Caveats)


def week_file(week: str) -> str:
    return f"week_{week}.csv"


def input_files() -> list[str]:
    return [*(week_file(w) for w in WEEKS), LABELS, EVENT_MAP, ALT_EVENT_MAP, GUIDELINE]


GENERIC_PREFIX = "generic_"                     # event ids the labeller marked as a broad topic

# Near-duplicates: the same dedupe key (layer1_eval.rules.dedupe_key), or titles whose word sets overlap this much
NEAR_DUP_JACCARD = 0.6
NEAR_DUP_MIN_TOKENS = 4                         # shorter titles only match on an identical key
# Split units also link titles this similar: paraphrased copies of one story (0.43-0.58 on the gold files) carry
# different weak events, and would otherwise sit in different partitions. 0.5 merges two such cases there without
# chaining (largest unit 232 articles); 0.4 chains eight events into one unit of 536.
UNIT_LINK_JACCARD = 0.5
SAME_TOPIC_JACCARD = 0.3                        # cross-event pairs from here up to NEAR_DUP_JACCARD: pilot candidates

# Partitions of split units (an event with its near-duplicates). Units with a generic or conflicting event go to
# QUARANTINE whatever their size. Fractions are of units within a size bucket; the largest bucket is balanced on
# articles instead, so one big event cannot fill a partition alone.
SEED = 215
SPLITS = {"dev": 0.20, "teacher_train": 0.45, "heldout_eval": 0.20, "human_annotation": 0.15}
QUARANTINE = "quarantine"
SIZE_BUCKETS = (("1", 1, 1), ("2-5", 2, 5), ("6-20", 6, 20), ("21+", 21, None))
# Partitions whose labels may be read while designing prompts or models (pilot, label review). heldout_eval and
# human_annotation stay unread.
READABLE = ("dev", "teacher_train", QUARANTINE)

# Pilot: drawn from dev and quarantine only
PILOT = {"multi_events": 5, "per_event": 4, "large_events": 1, "singletons": 6, "same_topic_pairs": 5,
         "conflict_events": 3, "per_conflict_event": 2, "generic_events": 4, "min": 30, "max": 50}
# Label review: every quarantined event, every readable event with this many distinct measure names, and a sample
REVIEW_MIN_MEASURE_NAMES = 5
REVIEW_SAMPLE = 15
REVIEW_TITLES = 3


def settings() -> dict:
    """What the dataset build depends on besides its input files. (The full-text settings below are not part of it:
    an extraction run is a separate run linked to a dataset run.)"""
    return {"dataset": DATASET, "version": VERSION, "weeks": list(WEEKS), "label_set": LABEL_SET,
            "generic_prefix": GENERIC_PREFIX, "near_dup_jaccard": NEAR_DUP_JACCARD,
            "near_dup_min_tokens": NEAR_DUP_MIN_TOKENS, "unit_link_jaccard": UNIT_LINK_JACCARD,
            "same_topic_jaccard": SAME_TOPIC_JACCARD, "seed": SEED,
            "splits": SPLITS, "size_buckets": [list(b) for b in SIZE_BUCKETS], "pilot": PILOT,
            "review_min_measure_names": REVIEW_MIN_MEASURE_NAMES, "review_sample": REVIEW_SAMPLE}


# ---------------------------------------------------------------- full text (Module 2B)
# An extraction run reads the selected dataset run, fetches and extracts the selected articles' pages, chunks the text,
# and writes runs/<run_id>/ under TEXT_OUT_DIR. Pages and extractions are cached in TEXT_CACHE_DIR (mutable, local,
# gitignored); a run records the hashes of what it used. Article text is never committed.
TEXT_OUT_DIR = proc.DATA_DIR / "events" / "fulltext"
TEXT_CACHE_DIR = proc.DATA_DIR / "events" / "fulltext_cache"
MAX_SELECTED = 50                  # articles one run may fetch without --allow-large (no bulk fetching by accident)

FETCH = {
    "user_agent": "Mozilla/5.0 (compatible; TradeRiskWeekly/0.1; AC215 academic research)",  # as rag-baseline
    "robots_agent": "TradeRiskWeekly",   # the token robots.txt rules are matched against
    "global_concurrency": 4,             # requests in flight overall
    "domain_delay_s": 2.0,               # between two requests to one host (one at a time per host); a longer
                                         # robots.txt Crawl-delay wins
    "connect_timeout_s": 5.0,
    "read_timeout_s": 15.0,
    "max_attempts": 3,                   # per URL, for transient failures (timeout, network, 429, 5xx)
    "backoff_s": 2.0,                    # 2 s, then 4 s; a Retry-After up to max_retry_after_s is honoured
    "max_retry_after_s": 30.0,
    "max_redirects": 5,                  # followed one by one, each hop checked against its host's robots.txt
    "max_bytes": 5_000_000,
}
EXTRACT = {
    "extractor": "trafilatura",
    "include_comments": False,           # rag-baseline's settings; no character limit
    "include_tables": False,
    "favor_precision": False,
    "min_words": 80,                     # fewer words after cleaning: too_short
    "title_match": 0.6,                  # share of headline words found on the page: match from here,
    "title_mismatch": 0.4,               # weak in between, content_mismatch below
}
CLEAN = {                                # cleaning.clean: whole lines dropped by rule, raw text kept beside it
    "max_rule_words": 40,                # wording rules (prompts, navigation, profiles) only on lines this short
    "footer_lines": 6,                   # legal_footer: only among the last lines
    "block_min_lines": 6,                # metadata_block: at least this many lines, two of them URL/contact/time
    "repeat_shingle": 5,                 # repeated_passage: word shingles,
    "repeat_min_words": 8,               # on lines of at least this many words,
    "repeat_coverage": 0.9,              # this share of their words inside shingles found in later kept lines
    "version": "clean-v1",
}
QUALITY = {                              # cleaning.quality: flags only, extraction_status is not changed by them
    "short_words": 150,                  # ok but shorter: short_text (often valid: wire briefs)
    "partial_max_words": 300,            # a paywall or excerpt signal under this many words: partial_text
    "marker_line_words": 30,             # boilerplate phrases on kept lines this short: boilerplate_suspected
    "heavy_cleanup_share": 0.25,         # or this share of the raw words removed
}
CHUNK = {"tokenizer": "whitespace_words", "target_tokens": 200, "overlap_tokens": 30, "min_tail_tokens": 40,
         "version": "chunk-v1"}
DUP_SHINGLE = 5                          # word shingles for full-text duplicate checks
DUP_JACCARD = 0.8
DUP_CONTAINMENT = 0.8                     # or this share of the shorter text's shingles (copies with extra teasers)
PILOT_SUBSET = 25                        # first bounded test: this many pilot articles (selection in textrun)

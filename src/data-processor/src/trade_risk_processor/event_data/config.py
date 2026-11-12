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
ANNOTATOR_TYPE = "ai"                           # the gold is AI-annotated: weak labels, not independent ground truth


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


# ---------------------------------------------------------------- LLM event extraction (Module 3A)
# extractrun reads the selected dataset run (OUT_DIR) and extraction run (TEXT_OUT_DIR), asks the model for the event
# mentions of each selected article, and writes runs/<run_id>/ under LLM_OUT_DIR. API responses are cached in
# LLM_CACHE_DIR (local, gitignored); a run records the cache keys it used. No weak label reaches a prompt.
LLM_OUT_DIR = proc.DATA_DIR / "events" / "llm_extraction"
LLM_CACHE_DIR = proc.DATA_DIR / "events" / "llm_cache"
LLM = {                                  # the prompt version is extraction.PROMPT_VERSION
    "provider": "vertex",                # google-genai on Vertex AI (ADC, GOOGLE_CLOUD_PROJECT); "gemini" for the
                                         # Gemini API with GEMINI_API_KEY, as rag-baseline and api-service
    "location": "global",                # Vertex AI endpoint (gemini-3.8-flash: global, us, eu)
    "model": "gemini-3.8-flash",         # the repository's GEMINI_MODEL default
    # no temperature: the request leaves it to the model's default (recommended for Gemini 3 models)
    "seed": SEED,
    "thinking_level": "LOW",             # types.ThinkingLevel; thinking tokens are billed as output
    "max_output_tokens": 8192,
    "api_attempts": 5,                   # per request, on 408/429/5xx and connection errors (rag-baseline's rule)
    "backoff_s": 2.0,                    # 2, 4, 8, 16 s
    "validation_retries": 1,             # one more request, with the validation errors, after an invalid answer
    "sleep_s": 1.0,                      # between live requests
}
LLM_MAX_SELECTED = 40                    # articles per run without allow_large
LLM_MAX_COST_USD = 1.00                  # a live run's hard budget, retries included (see LLM_BUDGET); a run whose
                                         # estimate exceeds it is refused up front without allow_cost
# Before each new request the run reserves its worst case, and sends it only if what was spent plus the reservation
# stays within LLM_MAX_COST_USD: input estimated from characters plus a margin, and worst_output_tokens at the output
# price (twice max_output_tokens, in case the cap does not include thinking tokens).
LLM_BUDGET = {"input_margin": 0.25, "worst_output_tokens": 16384}

# USD per 1M tokens per provider, standard (online, not batch or off-peak). Output includes thinking tokens.
# gemini: Gemini API paid tier, from https://ai.google.dev/gemini-api/docs/pricing (now
#   aistudio.google.com/docs/pricing), checked 2026-11-10; several prices change on the dates given. Its free tier
#   costs nothing but Google may use its prompts to improve its products.
# vertex: Cloud Billing Catalog API, service C7E2-9256-1C43 (Vertex AI), SKUs "Gemini 3.8 Flash Global Text Input -
#   Predictions" and "... Text Output - Predictions", checked 2026-11-11 (regional endpoints: 1.65 / 8.25).
PRICING_SOURCE = {
    "gemini": {"url": "https://ai.google.dev/gemini-api/docs/pricing", "checked": "2026-11-10", "tier": "paid"},
    "vertex": {"url": "https://cloudbilling.googleapis.com/v1/services/C7E2-9256-1C43/skus", "checked": "2026-11-11",
               "endpoint": "global"},
}
PRICING = {
    "gemini": {
        "gemini-3.8-flash": [{"from": "2026-01-01", "input": 0.75, "output": 3.75},
                             {"from": "2027-01-01", "input": 1.50, "output": 7.50}],
        "gemini-3.6-flash": [{"from": "2026-01-01", "input": 0.75, "output": 3.75},
                             {"from": "2027-01-01", "input": 1.50, "output": 7.50}],
        "gemini-3.5-flash-lite": [{"from": "2026-01-01", "input": 0.30, "output": 2.50}],
        "gemini-4-carbon": [{"from": "2026-01-01", "input": 2.00, "output": 10.00},
                            {"from": "2026-12-01", "input": 4.00, "output": 20.00}],
    },
    "vertex": {
        "gemini-3.8-flash": [{"from": "2026-01-01", "input": 1.50, "output": 7.50}],
    },
}
# Offline estimate (no tokenizer call): ~4 characters per token for English, and an output allowance per call
ESTIMATE = {"chars_per_token": 4.0, "output_base": 150, "output_per_event": 110, "words_per_event": 250,
            "max_events": 8, "thinking": {"low": 0, "expected": 1000, "high": 4000}, "invalid_retry_rate": 0.1}

# Articles of the initial pilot (8-10 of the eligible full-text pilot), with why each is there. Chosen with the weak
# labels in view; the labels never reach the model.
LLM_PILOT = {
    "c5b5f5b6a4e48d5a": "single_event: China adds precursor chemicals to export controls (Xinhua brief)",
    "251c547685ff29d8": "same_event_other_source: the precursor controls again, another outlet and wording",
    "1f8c33214700129f": "multiple_developments: US-China tariff cuts on $30bn of goods, an AI dialogue and more",
    "1d6725e24ff1d4d2": "same_event_short_brief: the $30bn tariff cuts in 103 words (short_text); its weak event "
                        "differs from 1f8c's for the same deal",
    "e9fb6c01366cbcbe": "follow_up: Chinese exporters' orders after the tariff cuts (effect report, background deal)",
    "291fb819b696b064": "single_event: the US-Russia diesel import deal",
    "d4d7fd908293efa6": "follow_up_multiple: backlash over the diesel deal, plus an energy ceasefire announcement",
    "cda52cc53fc3e313": "same_topic_different_event: India's fuel export duty revision (diesel, not the US deal); "
                        "several rates in one decision",
    "452af2182f0c0383": "ambiguous: a proposed bill inside an opinion piece (planned modality, commentary framing)",
    "d05935c1194f910e": "ambiguous_background: an explainer whose measures are background; zero events is plausible",
}
# boilerplate_suspected articles (Module 2B) enter only after review: True includes, False excludes
BOILERPLATE_REVIEW = {
    "ff6d57fe439ae976": (True, "residue is the press release's contact lines only; the body is intact"),
    "ddc94be4f9629714": (False, "the 9 lines after the author bio are the site's other stories (false events)"),
    "1a2c2200c150312f": (False, "partial_text: paywall preview"),
}

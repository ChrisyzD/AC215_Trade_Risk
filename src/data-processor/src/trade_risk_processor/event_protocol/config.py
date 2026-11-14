"""Pinned sources and fixed settings of evaluation protocol v1. Every value here is part of the build's input
fingerprint: a change makes the next build a new run instead of keeping the selected one.

Source runs were resolved once from their CURRENT.json on 2026-11-13 and are pinned here by run id and the SHA-256 of
their manifest.json. The build reads runs/<run_id>/ directly and refuses a manifest whose hash differs; it never reads
a source's CURRENT.json, so a later run of a source cannot change this protocol.
"""

import pandas as pd

from trade_risk_processor import config as proc
from trade_risk_processor.event_data import config as ev

VERSION = "eval-protocol-v1"
GUIDELINE_VERSION = "event-identity-v1"          # docs/event-protocol/EVENT_IDENTITY_GUIDELINES_v1.md
OUT_DIR = proc.DATA_DIR / "events" / "eval_protocol"

# Pinned source runs: dir relative to DATA_DIR, run id, SHA-256 of runs/<run_id>/manifest.json, and the outputs read
SOURCES = {
    "policy_input": {
        "dir": "events/policy_input/20261012", "run_id": "20261112T045330001088Z-226a5c",
        "manifest_sha256": "d8e295af31195e8f42d06ce5f25ad5e4c800627612bd495c9f4dfd3ce01ceda6",
        "files": ["input.parquet"]},
    "l3_dataset": {
        "dir": "events/l3_policy/20261012/dataset", "run_id": "20261112T131221988999Z-8138c3",
        "manifest_sha256": "2b7f0017dfb6fe8a465d11e770be91a37f1757b59706a0be263b4c22bae686f5",
        "files": ["articles.parquet", "l3_context.parquet"]},
    "l3_fulltext": {
        "dir": "events/l3_policy/20261012/fulltext", "run_id": "20261112T131419449735Z-748a91",
        "manifest_sha256": "e9532a0ddc3cc2a10df58a51b0994c49b5d5ab45cca943fe08a94e5bc6900120",
        "files": ["text_articles.parquet", "chunks.parquet"]},
    "l3_pilot_extraction": {
        "dir": "events/l3_policy/20261012/llm_extraction", "run_id": "20261112T140657285431Z-ffb19d",
        "manifest_sha256": "cf55e545b11be89215bf5987fee4a7255d1c0fcb47679ede670becf675be13db",
        "files": ["article_results.parquet", "event_mentions.parquet"]},
    "gold_dataset": {
        "dir": "events/event_gold", "run_id": "20261108T050619889698Z-5f8f5d",
        "manifest_sha256": "9d9a26eb726c30887e18851f4048bbccdf6bf603c1fd6abec34e5ffbfcc17aea",
        "files": ["articles.parquet", "weak_labels.parquet", "splits.parquet"]},
    "gold_fulltext": {
        "dir": "events/fulltext", "run_id": "20261111T022126613333Z-da7ae1",
        "manifest_sha256": "aaa4a1e29dbe101e4fd785693c6d73e0f221b14a4a8a6b0995453f27a5907428",
        "files": ["text_articles.parquet"]},
    # the 10-article Gemini run read while designing extract-v2: its articles' model output has been seen
    "gold_llm_pilot": {
        "dir": "events/llm_extraction", "run_id": "20261112T020423946302Z-79c477",
        "manifest_sha256": "830d1fa2b14306f97664645626cc2157d15a2f33e765bb407c3c6b98878689f4",
        "files": ["article_results.parquet"]},
}

# The evaluation day: every cohort article was first seen by GDELT within [start, end)
EVAL_DAY = "20261012"
EVAL_DAY_START = pd.Timestamp("2026-10-12T00:00:00Z")
EVAL_DAY_END = pd.Timestamp("2026-10-13T00:00:00Z")

# Partitions of the L3 policy population (one row per article of the policy input)
DEVELOPMENT = "development"
LOCKED = "locked_evaluation"
OUTSIDE = "not_in_cohort"                         # not eligible for extraction: never in either partition
PARTITIONS = (DEVELOPMENT, LOCKED, OUTSIDE)

# Strong text duplicates: the full-text runs' own rule (event_data.config: 5-word shingles, Jaccard or containment
# >= 0.8, or identical text). Components of these pairs are never split between partitions.
DUP_SHINGLE = ev.DUP_SHINGLE
DUP_JACCARD = ev.DUP_JACCARD
DUP_CONTAINMENT = ev.DUP_CONTAINMENT
# Title near-duplicates: the gold build's rule (layer 1 dedupe key, word Jaccard >= 0.6). A risk flag only: two
# different articles with similar titles are different articles, often about the same event.
TITLE_JACCARD = ev.NEAR_DUP_JACCARD

# Historical (gold) partitions whose weak labels were never read while designing prompts or models
GOLD_UNREADABLE = ("heldout_eval", "human_annotation")
GOLD_CONFLICT_REASONS = ("generic_topic", "map_conflict")
# A page date this many days before the crawl day flags possible repeated or old coverage (a risk reason only)
OLD_PAGE_DAYS = 7


def settings() -> dict:
    return {"version": VERSION, "guideline_version": GUIDELINE_VERSION, "eval_day": EVAL_DAY,
            "eval_window": [EVAL_DAY_START.isoformat(), EVAL_DAY_END.isoformat()],
            "dup": {"shingle": DUP_SHINGLE, "jaccard": DUP_JACCARD, "containment": DUP_CONTAINMENT},
            "title_jaccard": TITLE_JACCARD, "near_dup_min_tokens": ev.NEAR_DUP_MIN_TOKENS,
            "gold_unreadable": list(GOLD_UNREADABLE), "partitions": list(PARTITIONS),
            "old_page_days": OLD_PAGE_DAYS}

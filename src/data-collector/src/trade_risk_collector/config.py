"""Collector settings. Constants all defined here. Anything that differes per environment comes from env vars."""

import os
from pathlib import Path

# Basic Gdelt
BASE_URL = "https://data.gdeltproject.org/gdeltv2"
TS_FORMAT = "%Y%m%d%H%M%S"
BATCH_MINUTES = 15
MAX_LOOKBACK = 8 # look back 2 hours
HTTP_TIMEOUT = 60 #seconds

# Storage
DATA_DIR = Path(os.environ.get("COLLECTOR_DATA_DIR","data"))
RAW_DIR = DATA_DIR/ "raw" / "gkg"
CLEAN_DIR = DATA_DIR / "clean" / "gkg"
RUNS_LOG = DATA_DIR / "runs.jsonl"

# Official GKG 2.0 column order
GKG_COLUMNS = [
    "GKGRECORDID", "DATE", "SourceCollectionIdentifier", "SourceCommonName",
    "DocumentIdentifier", "Counts", "V2Counts", "Themes", "V2Themes",
    "Locations", "V2Locations", "Persons", "V2Persons", "Organizations",
    "V2Organizations", "V2Tone", "Dates", "GCAM", "SharingImage",
    "RelatedImages", "SocialImageEmbeds", "SocialVideoEmbeds", "Quotations",
    "AllNames", "Amounts", "TranslationInfo", "Extras",
]
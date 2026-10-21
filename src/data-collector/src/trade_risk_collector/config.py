"""Collector settings. Constants all defined here. Anything that differes per environment comes from env vars."""

import os
from pathlib import Path

# Basic Gdelt
BASE_URL = "https://data.gdeltproject.org/gdeltv2"
TS_FORMAT = "%Y%m%d%H%M%S"
BATCH_MINUTES = 15
MAX_LOOKBACK = 8 # look back 2 hours
HTTP_TIMEOUT = 30 # seconds per read/write; a ~5 MB batch normally downloads in under 1s
HTTP_CONNECT_TIMEOUT = 10 # an unreachable host fails fast instead of hanging
HTTP_RETRIES = 3 # attempts per request on network errors / 429 / 5xx
RETRY_BACKOFF_S = 1 # wait 1s, then 2s, between attempts
MAX_RETRY_AFTER_S = 30 # cap on a 429 Retry-After wait
BREAKER_THRESHOLD = 5 # consecutive batches failing on network / 429 / 5xx before the run aborts
# Stop starting new batches after this many seconds, so a run ends cleanly before the
# Cloud Run task timeout (10 min) kills it. Worst case one batch is ~95s, so 420s leaves margin.
RUN_BUDGET_S = int(os.environ.get("COLLECTOR_RUN_BUDGET_S", 420))

# Storage
DATA_DIR = Path(os.environ.get("COLLECTOR_DATA_DIR","data"))
GCS_BUCKET = os.environ.get("COLLECTOR_GCS_BUCKET") # unset -> local disk
RAW_PREFIX = "raw/gkg"
CLEAN_PREFIX = "clean/gkg"
RAW_DIR = DATA_DIR / RAW_PREFIX
CLEAN_DIR = DATA_DIR / CLEAN_PREFIX
RUNS_LOG = DATA_DIR / "runs.jsonl"

# Metadata
DATABASE_URL = os.environ.get("COLLECTOR_DATABASE_URL") # unset -> runs.jsonl; any libpq URL (local, Cloud SQL socket)
DB_TIMEOUT_S = 5 # connect and statement timeout; a down database costs at most one wait per run
# Local-disk runs may only record into a database declared as development; production metadata must point at GCS
DEV_DATABASE = os.environ.get("COLLECTOR_DEV_DATABASE") == "1"

# Official GKG 2.0 column order
GKG_COLUMNS = [
    "GKGRECORDID", "DATE", "SourceCollectionIdentifier", "SourceCommonName",
    "DocumentIdentifier", "Counts", "V2Counts", "Themes", "V2Themes",
    "Locations", "V2Locations", "Persons", "V2Persons", "Organizations",
    "V2Organizations", "V2Tone", "Dates", "GCAM", "SharingImage",
    "RelatedImages", "SocialImageEmbeds", "SocialVideoEmbeds", "Quotations",
    "AllNames", "Amounts", "TranslationInfo", "Extras",
]
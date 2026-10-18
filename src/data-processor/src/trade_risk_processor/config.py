"""Processor settings. Constants all defined here. Anything that differs per environment comes from env vars."""

import os
from pathlib import Path

# Storage: reads the collector's clean Parquet, writes one folder per snapshot
DATA_DIR = Path(os.environ.get("PROCESSOR_DATA_DIR", "data"))
CLEAN_DIR = DATA_DIR / "clean/gkg"
PROCESSED_DIR = DATA_DIR / "processed"

# Stamped into every manifest so each output names the code that made it (set from the git SHA at build time)
CODE_VERSION = os.environ.get("CODE_VERSION", "dev")

# An article is trade-related if its V2Themes contain any of these GKG themes
TRADE_THEMES = frozenset({
    "WB_698_TRADE",
    "ECON_TRADE_DISPUTE",
    "EPU_CATS_TRADE_POLICY",
    "WB_775_TRADE_POLICY_AND_INTEGRATION",
    "WB_772_TRADE_FACILITATION_AND_LOGISTICS",
    "WB_2601_TRADE_LINKAGES_SPILLOVERS_AND_CONNECTIVITY",
    "WB_2290_OIL_AND_GAS_EXPORT",
    "WB_167_PORTS",
    "SANCTIONS",
})
MAX_LIST_ITEMS = 8  # countries / organizations kept per document

# Chunking (in words). GKG docs are title + metadata, so most fit in one chunk
CHUNK_WORDS = 200
CHUNK_OVERLAP = 40

# Embeddings: ONNX (fastembed), no torch, so it fits a small Docker memory budget
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
MODEL_CACHE = os.environ.get("FASTEMBED_CACHE_PATH", "models")
EMBED_BATCH = 64

# Vector DB
CHROMA_HOST = os.environ.get("CHROMA_HOST", "localhost")
CHROMA_PORT = int(os.environ.get("CHROMA_PORT", 8001))

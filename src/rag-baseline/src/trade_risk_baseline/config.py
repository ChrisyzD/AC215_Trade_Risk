"""Baseline settings. Constants live here; anything that differs per environment comes from env vars.

Deliberately plain ``os.environ`` + module-level constants, matching ``trade_risk_collector.config``,
so tests can ``monkeypatch.setattr(config, ...)`` instead of juggling environment variables.
"""

import os
from pathlib import Path

from dotenv import load_dotenv


def _find_dotenv() -> Path | None:
    """Nearest .env walking up from the cwd, then from this file."""
    for base in (Path.cwd(), Path(__file__).resolve().parent):
        for d in (base, *base.parents):
            p = d / ".env"
            if p.is_file():
                return p
    return None


_DOTENV = _find_dotenv()
if _DOTENV:
    load_dotenv(_DOTENV, override=False)  # a real env var always wins over the file

# --- Input: what the collector wrote ---------------------------------------
COLLECTOR_DATA_DIR = Path(os.environ.get("COLLECTOR_DATA_DIR", "data")).expanduser()
CLEAN_GKG_DIR = COLLECTOR_DATA_DIR / "clean" / "gkg"

# --- Output ----------------------------------------------------------------
BASELINE_DIR = Path(os.environ.get("BASELINE_DATA_DIR", "data/baseline")).expanduser()
CANDIDATES_PATH = BASELINE_DIR / "candidates.parquet"
INDEX_PATH = BASELINE_DIR / "index.parquet"
FULLTEXT_DIR = BASELINE_DIR / "fulltext"
TRACE_DIR = BASELINE_DIR / "traces"
ALERT_DIR = BASELINE_DIR / "alerts"
REPORT_DIR = BASELINE_DIR / "reports"

# --- Corpus window (UTC, 15-min grid timestamps) ---------------------------
CORPUS_START = "20261004000000"
CORPUS_END = "20261018000000"

# --- Point in time ---------------------------------------------------------
DEFAULT_AS_OF = "2026-10-18"
DEFAULT_LOOKBACK_DAYS = 14
HORIZON_DAYS = 56  # the "within 8 weeks" question

# --- Embedding: local model, no API calls ----------------------------------
# Own names: data-processor embeds the same corpus with fastembed/ONNX under the plain
# EMBEDDING_* vars, and the query prefix below is bge-specific.
EMBED_MODEL = os.environ.get("BASELINE_EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
EMBED_REVISION = os.environ.get("BASELINE_EMBEDDING_REVISION", "main")
EMBED_DEVICE = os.environ.get("BASELINE_EMBED_DEVICE", "auto")
EMBED_DIM = int(os.environ.get("BASELINE_EMBEDDING_DIMENSION", "384"))
EMBED_BATCH = 64
# bge-*-en-v1.5 takes an instruction on the query side only; documents go in bare.
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

# --- Generation: Gemini ----------------------------------------------------
GEN_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
TEMPERATURE = float(os.environ.get("BASELINE_TEMPERATURE", "0"))
PROMPT_VERSION = "v1"
GEN_RETRIES = 5          # attempts per call on 429 / 5xx
GEN_BACKOFF_S = 2.0      # 2s, 4s, 8s, 16s
GEN_SLEEP_S = float(os.environ.get("BASELINE_SLEEP_S", "1.0"))  # free-tier pacing

# --- Retrieval -------------------------------------------------------------
TOP_K = 40
MAX_DOCS_IN_PROMPT = 24

# --- Full text: fetched late, only for retrieved documents -----------------
FULLTEXT_TIMEOUT = 10
FULLTEXT_CONCURRENCY = 3
FULLTEXT_MAX_CHARS = 4000
FULLTEXT_ENABLED = os.environ.get("BASELINE_FULLTEXT", "1") != "0"

# --- Standing queries ------------------------------------------------------
# Bumping this list is a prompt change: bump PROMPT_VERSION with it.
STANDING_QUERIES: dict[str, str] = {
    "us_tariff": "United States new or increased import tariffs on specific products, with an announced effective date",
    "us_trade_defence": "United States anti-dumping or countervailing duty investigation, preliminary or final determination",
    "us_export_control": "United States export controls, entity list additions, semiconductor or technology export restrictions",
    "us_import_restriction": "United States import ban, import licensing requirement, or quota on specific goods",
    "us_statutory_action": "Section 232 or Section 301 trade action by the United States Trade Representative",
    "eu_tariff": "European Union customs duty changes or tariff-rate quotas on imports",
    "eu_trade_defence": "European Commission anti-dumping or anti-subsidy investigation into imports",
    "eu_import_compliance": "European Union carbon border adjustment, deforestation regulation, or other import compliance requirement",
    "eu_export_control": "European Union export restrictions or dual-use export control measures",
    "gb_tariff": "United Kingdom import tariff changes or trade remedy measures",
    "gb_trade_defence": "UK Trade Remedies Authority investigation into dumped or subsidised imports",
    "jp_measures": "Japan import restrictions, tariff changes, or export control measures",
    "au_measures": "Australia anti-dumping commission investigation or import tariff changes",
    "cn_retaliation": "China retaliatory tariffs or export restrictions affecting United States or European Union trade",
    "subsidy": "new government subsidy or state aid programme for domestic manufacturers",
    "localisation": "local content requirement or domestic procurement preference in government contracts",
    "fdi_screening": "foreign investment screening, review, or restriction on acquisitions in strategic sectors",
    "export_promotion": "export subsidy, export credit, or export promotion scheme",
    "steel_aluminium": "steel and aluminium import restrictions, safeguard measures, or tariff quotas",
    "catch_all": "new trade policy measure announced with a date on which it takes effect",
}

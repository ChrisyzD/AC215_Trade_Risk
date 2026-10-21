"""API settings. Constants live here; anything that differs per environment comes from env vars.

Plain ``os.environ`` + module-level constants, as in the other services, so tests can
``monkeypatch.setattr(config, ...)`` instead of juggling environment variables.
"""

import os
from datetime import date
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

SERVICE_DIR = Path(__file__).resolve().parents[2]  # src/api-service

# --- Server ------------------------------------------------------------------
API_HOST = os.environ.get("API_HOST", "0.0.0.0")
API_PORT = int(os.environ.get("API_PORT", "8000"))
API_RELOAD = os.environ.get("API_RELOAD", "false").lower() == "true"
ALLOWED_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "ALLOWED_ORIGINS",
        "http://localhost:3000,http://localhost:5173,http://localhost:8000",
    ).split(",")
    if o.strip()
]

# --- Data ----------------------------------------------------------------------
# The skeleton serves a committed seed from memory. DATABASE_URL is accepted (compose sets it)
# but unused until Postgres replaces the in-memory Store.
SEED_PATH = Path(os.environ.get("API_SEED_PATH", SERVICE_DIR / "seed" / "events.jsonl")).expanduser()
DATABASE_URL = os.environ.get("DATABASE_URL")

# Default as-of date when a request gives none. Unset means "the Monday after the newest
# data in the seed", so the demo always shows a populated week however late it is run.
_AS_OF = os.environ.get("API_AS_OF", "").strip()
DEFAULT_AS_OF: date | None = date.fromisoformat(_AS_OF) if _AS_OF else None

# --- LLM: Gemini for profile parsing and natural-language search ------------------
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY") or None
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_TIMEOUT_S = float(os.environ.get("API_GEMINI_TIMEOUT_S", "20"))

# --- Product rules ---------------------------------------------------------------
HORIZON_DAYS = 56  # "takes effect within 8 weeks"
MARKETS = ("US", "EU", "GB", "JP", "AU")

# Brief: a version counts as "changed" if any of these moved since last week.
BRIEF_PROB_DELTA = 0.10

# Alerts: which changes are serious enough to interrupt someone.
ALERT_EFFECTIVE_WITHIN_DAYS = 14
ALERT_PROB_THRESHOLD = 0.50

# Report card: per CLAUDE.md, warnings issued when the measure had already passed or was
# in force are excluded from calibration statistics.
ELIGIBLE_STAGES = ("rumor", "proposal")
CALIBRATION_BINS = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)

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
# Two ways to reach Gemini, chosen per process:
# - Vertex AI (preferred: bills to the team's GCP credits). GOOGLE_GENAI_USE_VERTEXAI=true plus
#   GOOGLE_CLOUD_PROJECT; auth is Application Default Credentials (gcloud ADC on a laptop, the
#   attached service account with roles/aiplatform.user on GCP). No key files.
# - Gemini API key (fallback for teammates without GCP access): GEMINI_API_KEY.
# The env names are the google-genai SDK's own, so the SDK and this config agree.
GEMINI_USE_VERTEX = os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "").strip().lower() in {"1", "true", "yes"}
GOOGLE_CLOUD_PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT") or None
GOOGLE_CLOUD_LOCATION = os.environ.get("GOOGLE_CLOUD_LOCATION") or "global"
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY") or None
# Vertex AI lists only unversioned ids (no -001), so the id can change models under us: every call
# records the response's model_version, and a change raises an alert (nl._record_model_version).
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_TIMEOUT_S = float(os.environ.get("API_GEMINI_TIMEOUT_S", "20"))

# --- The fine-tuned relevance model (src/relevance-tuner) ------------------------------------
# A tuned gemini-3.1-flash-lite on a Vertex AI endpoint: "projects/<n>/locations/us/endpoints/<id>". Tuned models
# serve on the multi-region "us" endpoint, so the location and base URL differ from GOOGLE_CLOUD_LOCATION's.
# Unset: /v2/stories returns the overlap shortlist without the model's judgment.
RELEVANCE_ENDPOINT = os.environ.get("RELEVANCE_ENDPOINT") or None
RELEVANCE_LOCATION = os.environ.get("RELEVANCE_LOCATION", "us")
RELEVANCE_BASE_URL = os.environ.get("RELEVANCE_BASE_URL", "https://aiplatform.us.rep.googleapis.com")
RELEVANCE_SHORTLIST = int(os.environ.get("RELEVANCE_SHORTLIST", "60"))   # stories judged per request, at most
RELEVANCE_CONCURRENCY = int(os.environ.get("RELEVANCE_CONCURRENCY", "8"))
# What the API's own model calls (reading a description, judging the news) may cost in one UTC day, at list price;
# past it the rule-based reader and the matched shortlist answer until the next day (spend.py)
API_DAY_BUDGET_USD = float(os.environ.get("API_DAY_BUDGET_USD", "3"))
# The live feed (v2/live.py): the folder the processor's live path writes after each 15-minute batch
# (<processor data>/live). Unset: the committed export, seed/stories.jsonl.gz, is served.
LIVE_DIR = os.environ.get("API_LIVE_DIR") or None
LIVE_DAYS = int(os.environ.get("API_LIVE_DAYS", "7"))            # days of stories served
LIVE_CHECK_S = float(os.environ.get("API_LIVE_CHECK_S", "20"))   # how often LATEST.json is looked at
# A new batch's stories are read and grouped into storylines off the request path (seconds for a week of news), and
# served once ready. The request that notices the batch waits this long for them; past it, it gets the stories before
LIVE_SWAP_WAIT_S = float(os.environ.get("API_LIVE_SWAP_WAIT_S", "1"))
# The official record (v2/official.py): the folder `registry official-build` writes every hour (<pipeline data>/official,
# src/measure-registry). Unset or empty: /v2/official lists nothing and says so.
OFFICIAL_DIR = os.environ.get("API_OFFICIAL_DIR") or None
OFFICIAL_CHECK_S = float(os.environ.get("API_OFFICIAL_CHECK_S", "60"))   # how often manifest.json is looked at
# Forecasts (v2/forecast.py, step 3 of docs/official-verification/PLAN.md): the folder freeze and settle write
# (<pipeline data>/forecasts), and the base rates they are priced with (scripts/base_rates.py writes the seed's)
FORECAST_DIR = os.environ.get("API_FORECAST_DIR") or None
FORECAST_CHECK_S = float(os.environ.get("API_FORECAST_CHECK_S", "60"))   # how often the track record looks for new files
BASE_RATES_PATH = Path(os.environ.get("API_BASE_RATES") or SERVICE_DIR / "seed" / "base_rates.json").expanduser()
# The walk-forward backtest of the rates on the measures page (scripts/backtest.py), served by
# /v2/track-record/backtest.
BACKTEST_PATH = Path(os.environ.get("API_BACKTEST") or SERVICE_DIR / "seed" / "backtest.json").expanduser()
# The fitted news model (v2/news_model.py). Only its Q1 weights are read, to order the reported-only news of
# POST /v2/official (v2/user_measures.py); no probability from it is shown, logged or settled
NEWS_MODEL_PATH = Path(os.environ.get("API_NEWS_MODEL") or SERVICE_DIR / "seed" / "news_model.json").expanduser()
# Stored links (v2/link_store.py, v2/links.py; docs/official-verification/PLAN_LINKS.md): the folder the linking job
# writes one answer per report into. Unset: there is no store and the rule linker links every report, as before.
LINKS_DIR = os.environ.get("API_LINKS_DIR") or None
LINKS_CHECK_S = float(os.environ.get("API_LINKS_CHECK_S", "60"))        # how often the folder is looked at
# The job itself runs only where this is set (forecast-live): the API reads the store and never writes it
LINKS_JOB = os.environ.get("API_LINKS_JOB", "").strip().lower() in {"1", "true", "yes"}
LINKS_MODEL = os.environ.get("API_LINKS_MODEL", "gemini-3.8-flash")       # the model the experiment was scored with
LINKS_LOCATION = os.environ.get("API_LINKS_LOCATION") or None             # default: GOOGLE_CLOUD_LOCATION (global)
LINKS_DAY_USD = float(os.environ.get("API_LINKS_DAY_USD", "3"))           # per UTC day, at list price
LINKS_RUN_CALLS = int(os.environ.get("API_LINKS_RUN_CALLS", "600"))       # model calls in one run, at most
LINKS_WORKERS = int(os.environ.get("API_LINKS_WORKERS", "4"))             # calls at a time
LINKS_DAYS = int(os.environ.get("API_LINKS_DAYS", "90"))                  # how long a report is asked again
# Where users' reactions to stories are appended (JSONL): real labels for the next tuning round
FEEDBACK_PATH = Path(os.environ.get("API_FEEDBACK_PATH", SERVICE_DIR / "data" / "story_feedback.jsonl")).expanduser()


def adc_available() -> bool:
    """Whether Google credentials can be found without waiting for them.

    Vertex AI is on by default, so on a machine with no credentials every call would first wait for
    google-auth to look for a metadata server (about 30 s each, measured: 95 s for one news request)
    before failing. This answers at once from what is on disk and in the environment: a key file,
    gcloud's Application Default Credentials file, or a Google runtime (Cloud Run, GKE). When it says
    no, Vertex AI is not tried at all and the rule-based paths answer. Set API_ASSUME_ADC=1 where
    credentials come from a metadata server this cannot see (a plain Compute Engine VM).
    """
    if os.environ.get("API_ASSUME_ADC", "").strip().lower() in {"1", "true", "yes"}:
        return True
    key = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if key and os.path.isfile(key):
        return True
    sdk = Path(os.environ.get("CLOUDSDK_CONFIG") or Path.home() / ".config" / "gcloud")
    if (sdk / "application_default_credentials.json").is_file():
        return True
    return any(os.environ.get(k) for k in ("K_SERVICE", "CLOUD_RUN_JOB", "KUBERNETES_SERVICE_HOST"))


def gemini_backends() -> list[str]:
    """Configured Gemini backends in the order to try them: "vertex" first, then "api_key".

    A call that fails on Vertex AI (no IAM role) is retried with the API key when one is set, so a
    teammate without GCP access still gets Gemini. Vertex AI is skipped when no credentials are on
    the machine (adc_available). Read at call time, so tests can switch it by setting the module
    attributes.
    """
    out = []
    if GEMINI_USE_VERTEX and GOOGLE_CLOUD_PROJECT and adc_available():
        out.append("vertex")
    if GEMINI_API_KEY:
        out.append("api_key")
    return out


def gemini_backend() -> str | None:
    """The first backend tried, or None when only the rule-based parser is available."""
    backends = gemini_backends()
    return backends[0] if backends else None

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

# --- The verify agent (v2/verify.py, docs/official-verification/PLAN_VERIFY.md) ----------------------------------
# A run is a few Gemini calls on Vertex AI (never the API key) and, for a link, one fetch of the page. Runs and their
# cost are kept on disk under VERIFY_DIR, so the daily cap survives a restart.
VERIFY_DIR = Path(os.environ.get("API_VERIFY_DIR") or SERVICE_DIR / "data" / "verify").expanduser()
VERIFY_MODEL = os.environ.get("API_VERIFY_MODEL", "gemini-3.8-flash")       # layer 3's quality profile
# The "us" multi-region endpoint, not GOOGLE_CLOUD_LOCATION's global one: a person waits for this answer, and on
# 2026-12-06 global calls took 2 to 60 seconds (with gateway timeouts) where "us" took 1.5 to 3.5. It costs 10% more.
VERIFY_LOCATION = os.environ.get("API_VERIFY_LOCATION", "us")
VERIFY_TURNS = int(os.environ.get("API_VERIFY_TURNS", "8"))                 # model calls in one run, at most
VERIFY_RUN_USD = float(os.environ.get("API_VERIFY_RUN_USD", "0.25"))        # ... and what they may cost
VERIFY_RUN_SECONDS = float(os.environ.get("API_VERIFY_RUN_SECONDS", "150"))
VERIFY_DAY_USD = float(os.environ.get("API_VERIFY_DAY_USD", "3"))           # per UTC day, all runs
VERIFY_DAY_RUNS = int(os.environ.get("API_VERIFY_DAY_RUNS", "200"))
VERIFY_REUSE_H = float(os.environ.get("API_VERIFY_REUSE_H", "6"))           # the same link or text: the stored answer
VERIFY_WORKERS = int(os.environ.get("API_VERIFY_WORKERS", "2"))             # runs at a time
VERIFY_QUEUE = int(os.environ.get("API_VERIFY_QUEUE", "8"))                 # runs waiting, at most
# the report's rate, start and stage beside the record's: shown only while the hand check in
# tests/eval/verify/README.md holds (docs/official-verification/PLAN_VERIFY.md, "How it is judged")
VERIFY_COMPARE = os.environ.get("API_VERIFY_COMPARE", "1") not in ("0", "false", "off")
# The one page a run may fetch, with the processor's user agent (src/data-processor config.FETCH_UA)
FETCH_UA = "Mozilla/5.0 (compatible; TradeRiskWeekly/0.1; AC215 academic research)"
FETCH_ROBOTS_AGENT = "TradeRiskWeekly"
FETCH_TIMEOUT_S = float(os.environ.get("API_FETCH_TIMEOUT_S", "10"))
FETCH_MAX_BYTES = int(os.environ.get("API_FETCH_MAX_BYTES", "2000000"))

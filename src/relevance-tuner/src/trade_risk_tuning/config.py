"""Settings from the environment. Paths default to the repo's layout; models to the ones measured in this project."""

import os
from pathlib import Path

REPO = Path(os.environ.get("TRADE_RISK_REPO_ROOT", Path(__file__).resolve().parents[4]))
# The processor's output: layer 1 and layer 3 runs, read through each day's CURRENT.json
PROCESSED = Path(os.environ.get("TUNER_PROCESSED_DIR", REPO / "src" / "data-collector" / "data" / "processed"))
# Everything this service writes: profiles, pairs, labels, datasets, evaluation results, the answer cache
WORK = Path(os.environ.get("TUNER_WORK_DIR", REPO / "src" / "relevance-tuner" / "work"))

GCP_PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT") or None
LOCATION = os.environ.get("GOOGLE_CLOUD_LOCATION") or "global"
GCS_BUCKET = os.environ.get("TUNER_GCS_BUCKET", "trade-risk-ml")
GCS_PREFIX = os.environ.get("TUNER_GCS_PREFIX", "tuning/relevance")

# The teacher labels pairs; gemini-3.8-flash is layer 3's quality model (the best measured on our articles)
TEACHER_MODEL = os.environ.get("TUNER_TEACHER_MODEL", "gemini-3.8-flash")
TEACHER_THINKING = os.environ.get("TUNER_TEACHER_THINKING", "LOW")
# Profiles are written by a cheaper model: they need variety, not judgment
WRITER_MODEL = os.environ.get("TUNER_WRITER_MODEL", "gemini-3.5-flash-lite")
# The student: the model the course tutorial tunes on Vertex AI (tuning in one region, serving on the "us" endpoint)
STUDENT_BASE = os.environ.get("TUNER_STUDENT_BASE", "gemini-3.1-flash-lite")
TUNING_LOCATION = os.environ.get("TUNER_TUNING_LOCATION", "us-central1")
SERVING_LOCATION = os.environ.get("TUNER_SERVING_LOCATION", "us")
SERVING_BASE_URL = os.environ.get("TUNER_SERVING_BASE_URL", "https://aiplatform.us.rep.googleapis.com")
TUNED_ENDPOINT = os.environ.get("TUNER_ENDPOINT") or None   # set once a tuning job has succeeded

CONCURRENCY = int(os.environ.get("TUNER_CONCURRENCY", "8"))
TIMEOUT_S = float(os.environ.get("TUNER_TIMEOUT_S", "60"))
# List prices per million tokens (input, output with thinking), as the processor records them (PRICE_VERSION
# 2026-11-02); for cost estimates only. A model without a price is reported with tokens and no dollars
PRICES = {"gemini-3.5-flash-lite": (0.30, 2.50), "gemini-3.8-flash": (0.75, 3.75)}
SEED = int(os.environ.get("TUNER_SEED", "215"))

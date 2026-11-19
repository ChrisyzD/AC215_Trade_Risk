"""Settings, from the environment."""

import os

# The model: a registered bundle downloaded at start-up (Cloud Run: STUDENT_MODEL_URI, set by deploy/gcp.sh to the
# champion's artifact URI; Vertex AI: AIP_STORAGE_URI), or else the bundle already in MODEL_DIR (tests, local runs)
MODEL_URI = os.environ.get("AIP_STORAGE_URI") or os.environ.get("STUDENT_MODEL_URI") or None
MODEL_DIR = os.environ.get("STUDENT_MODEL_DIR", "/tmp/model")
MODEL_VERSION = os.environ.get("STUDENT_MODEL_VERSION")            # the Model Registry version deployed, if known
HOST = os.environ.get("STUDENT_API_HOST", "0.0.0.0")
PORT = int(os.environ.get("AIP_HTTP_PORT") or os.environ.get("PORT") or "8080")   # Vertex AI, else Cloud Run
PREDICT_ROUTE = "/v1/predict"                                      # Vertex AI's request format (registry.py names it)
MAX_BATCH = int(os.environ.get("STUDENT_MAX_BATCH", "256"))
LOG_LEVEL = os.environ.get("STUDENT_LOG_LEVEL", "INFO")
PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "dulcet-record-511903-t2")   # for trace links in the logs

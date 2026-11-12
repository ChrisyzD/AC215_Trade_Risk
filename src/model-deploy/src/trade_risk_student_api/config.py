"""Settings, from the environment."""

import os

MODEL_DIR = os.environ.get("STUDENT_MODEL_DIR", "/app/model")    # the bundle baked into the image
HOST = os.environ.get("STUDENT_API_HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8080"))                         # Cloud Run sets PORT
MAX_BATCH = int(os.environ.get("STUDENT_MAX_BATCH", "256"))
LOG_LEVEL = os.environ.get("STUDENT_LOG_LEVEL", "INFO")
PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "dulcet-record-511903-t2")   # for trace links in the logs

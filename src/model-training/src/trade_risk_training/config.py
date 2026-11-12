"""Constants of the Jev student. Anything that differs per environment comes from env vars."""

import os

PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "dulcet-record-511903-t2")
REGION = os.environ.get("STUDENT_REGION", "us-central1")     # where the Spot T4 quota is
BUCKET = os.environ.get("STUDENT_BUCKET", "trade-risk-ml")
SERVICE_ACCOUNT = os.environ.get("STUDENT_SERVICE_ACCOUNT", f"trade-risk-train@{PROJECT}.iam.gserviceaccount.com")

SNAPSHOT = os.environ.get("STUDENT_SNAPSHOT", "sdbfc578052")
CACHE_DIR = os.environ.get("STUDENT_CACHE_DIR", os.path.expanduser("~/.cache/trade-risk-student"))

WANDB_ENTITY = os.environ.get("WANDB_ENTITY", "woohorin-harvard-university")
WANDB_PROJECT = os.environ.get("WANDB_PROJECT", "trade-risk-student")
WANDB_SECRET = os.environ.get("WANDB_SECRET", "wandb-api-key")   # Secret Manager, read by jobs on Vertex AI

def _git_version() -> str:
    """The commit of this checkout, with -dirty when the service has uncommitted changes; 'unknown' outside git."""
    import subprocess
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        sha = subprocess.run(["git", "rev-parse", "--short=7", "HEAD"], cwd=here, capture_output=True, text=True,
                             check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "../.."], cwd=here, capture_output=True,
                               text=True, check=True).stdout.strip()
        return sha + ("-dirty" if dirty else "")
    except Exception:
        return "unknown"


# the git commit a run's code came from: set by `student submit` for a Vertex AI job (whose wheel has no .git)
CODE_VERSION = os.environ.get("STUDENT_CODE_VERSION") or _git_version()

BUDGET = 0.12              # the production retention budget: share of layer 1's pass set layer 2 keeps
CATEGORIES = ("policy", "disruption", "none")
SEED = 215


def snapshot_uri(snapshot: str = SNAPSHOT) -> str:
    return f"gs://{BUCKET}/snapshots/{snapshot}"


def runs_uri() -> str:
    return f"gs://{BUCKET}/runs"


def registry_uri() -> str:
    return f"gs://{BUCKET}/models/student"

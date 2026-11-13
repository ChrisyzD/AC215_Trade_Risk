"""The images a pipeline run uses. Each is tagged with the commit that last changed its files, the rule its service's
deploy/gcp.sh builds by, so a pipeline run is reproducible from the commits it names.

    processor  src/data-processor, target pipeline: the build_snapshot step
    cpu, gpu   src/model-training: every other step (cpu) and the training jobs (cpu for TF-IDF, gpu for MiniLM)
    api        src/model-deploy: the student API, the serving container each Model Registry version names
"""

import subprocess
from pathlib import Path

from trade_risk_training import config, vertex

SRC = Path(__file__).resolve().parents[3]                    # the repo's src/
REGISTRY = f"{config.REGION}-docker.pkg.dev/{config.PROJECT}/trade-risk-ml"
# service folder and the files its image is built from (each deploy/gcp.sh has the same list; a test checks)
SERVICES = {
    "processor": ("data-processor", ("Dockerfile", ".dockerignore", "pyproject.toml", "uv.lock", "src",
                                     "experiments/layer1/manifest.json")),
    "training": ("model-training", vertex.IMAGE_PATHS),
    "api": ("model-deploy", ("Dockerfile", ".dockerignore", "pyproject.toml", "uv.lock", "src")),
}


def _git(service: str, *args) -> str:
    return subprocess.run(["git", *args], cwd=SRC / service, capture_output=True, text=True, check=True).stdout.strip()


def commit(key: str) -> tuple[str, bool]:
    """The commit that last changed a service's image files, and whether they have uncommitted changes now."""
    service, paths = SERVICES[key]
    dirty = bool(_git(service, "status", "--porcelain", "--", *paths))
    return _git(service, "log", "-1", "--format=%H", "--", *paths)[:7], dirty


def current() -> dict:
    """Every image of the current commits: {name: uri}, plus `commits` and `dirty` (services with uncommitted
    changes to their image files: their images would not match the code)."""
    shas = {k: commit(k) for k in SERVICES}
    t = shas["training"][0]
    return {"processor": f"{REGISTRY}/data-processor:{shas['processor'][0]}",
            "cpu": vertex.image("tfidf", t), "gpu": vertex.image("minilm", t),
            "api": f"{REGISTRY}/student-api:{shas['api'][0]}",
            "commits": {k: v[0] for k, v in shas.items()},
            "dirty": [SERVICES[k][0] for k, v in shas.items() if v[1]]}


def needed(which: str, model: str | None) -> list[str]:
    """The images a pipeline (see pipeline.PIPELINES) runs."""
    job = ["gpu"] if model == "minilm" else []
    return {"pipeline": ["processor", "cpu", *job, "api"], "snapshot": ["processor"], "train": ["cpu", *job],
            "evaluate": ["cpu"], "register": ["cpu", "api"]}[which]


def exists(uri: str) -> bool:
    return vertex.image_exists(uri)

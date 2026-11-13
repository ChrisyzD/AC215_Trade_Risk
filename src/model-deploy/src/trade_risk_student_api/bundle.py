"""Where the API's model comes from: a folder (tests, a local run), or a registered bundle in Cloud Storage that is
downloaded at start-up.

Cloud Run passes STUDENT_MODEL_URI: the artifact URI of the Model Registry version deploy/gcp.sh deploys, so each
revision serves one version. Vertex AI passes AIP_STORAGE_URI, its copy of a version's artifacts, if a version is
ever deployed there. Files are fetched by name (no listing), so the runtime account needs read access to the objects
only.
"""

import json
import shutil
from pathlib import Path

# The files of a bundle by kind: model-training's registry.bundle_files (tests/test_bundle.py checks they agree)
FILES = {"tfidf": ["metadata.json", "model.joblib"],
         "minilm": ["metadata.json", "student.json", "check.json", "model.onnx", "tokenizer.json",
                    "tokenizer_config.json", "special_tokens_map.json", "vocab.txt"]}


def _join(base: str, name: str) -> str:
    return str(base).rstrip("/") + "/" + name


def _gcs_download(uri: str, dest: Path) -> bool:
    """One object to a file; False when it does not exist."""
    from google.api_core.exceptions import NotFound
    from google.cloud import storage
    bucket, _, name = uri[len("gs://"):].partition("/")
    try:
        storage.Client().bucket(bucket).blob(name).download_to_filename(str(dest))
    except NotFound:
        dest.unlink(missing_ok=True)
        return False
    return True


def _get(uri: str, dest: Path) -> bool:
    if str(uri).startswith("gs://"):
        return _gcs_download(uri, dest)
    if not Path(uri).exists():
        return False
    shutil.copyfile(uri, dest)
    return True


def fetch(uri: str, dest: Path) -> dict:
    """Download the bundle at `uri` into `dest`: metadata.json, the files of its kind, and the run's metrics_val.json
    beside the bundle when it is there (the validation numbers /v1/model reports). Returns what was fetched."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    if not _get(_join(uri, "metadata.json"), dest / "metadata.json"):
        raise FileNotFoundError(f"no bundle at {uri}: metadata.json is missing")
    kind = json.loads((dest / "metadata.json").read_text()).get("kind")
    if kind not in FILES:
        raise ValueError(f"{uri} holds a {kind!r} bundle; known kinds: {sorted(FILES)}")
    for name in FILES[kind][1:]:
        if not _get(_join(uri, name), dest / name):
            raise FileNotFoundError(f"{_join(uri, name)} is missing")
    run_dir = str(uri).rstrip("/").rsplit("/", 1)[0]
    has_metrics = _get(_join(run_dir, "metrics_val.json"), dest / "metrics_val.json")
    return {"uri": uri, "kind": kind, "files": len(FILES[kind]) + int(has_metrics),
            "bytes": sum(p.stat().st_size for p in dest.iterdir() if p.is_file())}

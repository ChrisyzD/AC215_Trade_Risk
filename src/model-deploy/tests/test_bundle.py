"""The model comes from a registered bundle's URI at start-up: by name, with the run's validation numbers."""

import ast
import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import BUNDLE
from trade_risk_student_api import app as app_module
from trade_risk_student_api import bundle, config
from trade_risk_student_api.model import Student

REGISTRY = Path(__file__).parents[2] / "model-training" / "src" / "trade_risk_training" / "registry.py"


def registered(tmp_path) -> Path:
    """A run as the registry keeps it: <run>/bundle/... and <run>/metrics_val.json."""
    run = tmp_path / "models" / "student" / "runs" / "minilm-x"
    shutil.copytree(BUNDLE, run / "bundle")
    (run / "metrics_val.json").write_text(json.dumps({
        "weeks": ["20261005"], "student": {"budget": 0.12, "recall": 0.93, "recall_by_category": {"policy": 0.9}},
        "jev": {"recall": 0.97}, "agreement": {"keep_agreement_at_budget": 0.95}}))
    return run / "bundle"


def test_fetch_a_registered_bundle(tmp_path):
    got = bundle.fetch(str(registered(tmp_path)), tmp_path / "model")
    assert got["kind"] == "minilm" and got["files"] == len(bundle.FILES["minilm"]) + 1
    s = Student(tmp_path / "model")
    assert s.run_id == "tiny-test" and s.validation["student"]["recall"] == 0.93


def test_a_missing_file_stops_the_start(tmp_path):
    b = registered(tmp_path)
    (b / "model.onnx").unlink()
    with pytest.raises(FileNotFoundError, match="model.onnx is missing"):
        bundle.fetch(str(b), tmp_path / "model")
    with pytest.raises(FileNotFoundError, match="no bundle"):
        bundle.fetch(str(tmp_path / "nowhere"), tmp_path / "model2")


def test_gs_uris_are_fetched_by_name(tmp_path, monkeypatch):
    local = registered(tmp_path)
    asked = []

    def fake(uri, dest):
        asked.append(uri)
        src = Path(uri.replace("gs://trade-risk-ml", str(tmp_path)))
        if not src.exists():
            return False
        shutil.copyfile(src, dest)
        return True
    monkeypatch.setattr(bundle, "_gcs_download", fake)
    uri = "gs://trade-risk-ml/" + str(local.relative_to(tmp_path))
    bundle.fetch(uri, tmp_path / "model")
    assert asked[0] == uri + "/metadata.json" and asked[-1] == uri.rsplit("/", 1)[0] + "/metrics_val.json"
    assert {a.rsplit("/", 1)[1] for a in asked[:-1]} == set(bundle.FILES["minilm"])


def test_the_app_loads_the_version_it_is_given(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MODEL_URI", str(registered(tmp_path)))
    monkeypatch.setattr(config, "MODEL_DIR", str(tmp_path / "model"))
    monkeypatch.setattr(config, "MODEL_VERSION", "3")
    c = TestClient(app_module.create_app())
    m = c.get("/v1/model").json()
    assert m["registry"] == {"model": "jev-student", "version": "3", "uri": config.MODEL_URI}
    assert m["validation"]["recall"] == 0.93 and c.get("/health").json()["model_version"] == "3"


@pytest.mark.skipif(not REGISTRY.exists(), reason="src/model-training is not next to this service")
def test_the_files_are_model_trainings():
    tree = ast.parse(REGISTRY.read_text())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "bundle_files")
    ns = {}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(REGISTRY), "exec"), ns)
    assert {k: ns["bundle_files"](k) for k in bundle.FILES} == bundle.FILES

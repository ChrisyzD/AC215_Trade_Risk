"""deploy/cloud_smoke.py and deploy/processor-smoke-job.yaml: the Job spec embeds the wrapper verbatim and keeps the
tested parameters; the wrapper refuses production prefixes, writes create-only under its execution's prefix, and exits
with the processor's exit code. The processor itself is faked: these tests cover the wrapper, not layer 1."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"
DIGEST = "sha256:bc0900877b0107724b57d5e4a87ffa8fac6bfdf23f96db763359ffa3d41034a8"
DAY = "20261116"


def _load():
    spec = importlib.util.spec_from_file_location("cloud_smoke", DEPLOY / "cloud_smoke.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _job() -> dict:
    return json.loads((DEPLOY / "processor-smoke-job.yaml").read_text())   # JSON, which is YAML


def _container(job: dict) -> dict:
    return job["spec"]["template"]["spec"]["template"]["spec"]["containers"][0]


def test_job_embeds_the_wrapper_verbatim():
    c = _container(_job())
    assert c["command"] == ["python"]
    assert c["args"][0] == "-c" and len(c["args"]) == 2
    assert c["args"][1] == (DEPLOY / "cloud_smoke.py").read_text()


def test_job_keeps_the_tested_parameters():
    job = _job()
    task = job["spec"]["template"]["spec"]
    pod = task["template"]["spec"]
    c = _container(job)
    assert job["metadata"]["name"] == "trade-risk-processor-smoke"
    assert c["image"].endswith("/trade-risk-ml/data-processor@" + DIGEST)    # pinned by digest, not by tag
    assert pod["serviceAccountName"].startswith("trade-risk-processor-smoke@")
    assert (task["taskCount"], task["parallelism"], pod["maxRetries"], pod["timeoutSeconds"]) == (1, 1, 0, 900)
    assert c["resources"]["limits"] == {"cpu": "2", "memory": "4Gi"}
    env = {e["name"]: e.get("value") for e in c["env"]}
    assert env == {"PROCESSOR_DATA_DIR": "/data", "SMOKE_DAY": DAY, "SMOKE_LAYER2_PLAN": "1",
                   "SMOKE_BUCKET": "trade-risk-data"}
    assert not any("valueFrom" in e for e in c["env"])                       # no secrets: no Jev or Gemini key


@pytest.fixture
def bucket(tmp_path, monkeypatch):
    """A local bucket holding the day's 96 batches, an empty staging folder and a fixed execution id."""
    from trade_risk_processor import steps
    root = tmp_path / "bucket"
    (root / "clean/gkg").mkdir(parents=True)
    for ts in steps.day_batches(DAY):
        (root / f"clean/gkg/{ts}.parquet").write_bytes(ts.encode())
    monkeypatch.setenv("PROCESSOR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CLOUD_RUN_EXECUTION", "exec-test")
    for v in ("SMOKE_DAY", "SMOKE_LAYER2_PLAN", "SMOKE_BUCKET"):
        monkeypatch.delenv(v, raising=False)
    return root


def _fake_processor(data: Path, layer1_code: int = 0):
    """Stands in for `processor`: layer 1 publishes one run the way runs.publish lays it out."""
    def run(cmd, capture_output, text):
        if cmd[1] == "layer1" and layer1_code == 0:
            d = data / "processed/layer1" / DAY
            (d / "runs/r1").mkdir(parents=True)
            (d / "runs/r1/articles.parquet").write_bytes(b"rows")
            (d / "runs/r1/manifest.json").write_text("{}")
            (d / "CURRENT.json").write_text('{"run_id": "r1"}')
            return subprocess.CompletedProcess(cmd, 0, json.dumps([{"day": DAY, "kept": 1}]), "")
        if cmd[1] == "layer1":
            return subprocess.CompletedProcess(cmd, layer1_code, "", "boom")
        assert cmd[-1] == "--plan"                                           # layer 2 only ever plans
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"to_call": 1, "usd": 0.0}), "")
    return run


def _main(mod, monkeypatch, *args) -> int:
    monkeypatch.setattr(sys, "argv", ["cloud_smoke.py", *args])
    return mod.main()


def test_run_writes_create_only_under_the_execution_prefix(bucket, tmp_path, monkeypatch):
    mod = _load()
    monkeypatch.setattr(mod.subprocess, "run", _fake_processor(tmp_path / "data"))
    assert _main(mod, monkeypatch, DAY, "--bucket", f"file://{bucket}", "--layer2-plan") == 0
    out = bucket / "pilot/ms3-smoke/exec-test"
    prov = json.loads((out / "provenance.json").read_text())
    assert len(prov["inputs"]) == 96 and prov["missing"] == [] and prov["exit_code"] == 0
    assert [s["cmd"].split()[1:2] + s["cmd"].split()[4:] for s in prov["steps"]] == [["layer1"], ["layer2", "--plan"]]
    keys = [o["key"] for o in prov["outputs"]]
    assert keys[-1] == f"pilot/ms3-smoke/exec-test/processed/layer1/{DAY}/CURRENT.json"   # selection last
    assert all(k.startswith("pilot/ms3-smoke/exec-test/processed/") for k in keys)
    # Only the pilot prefix was written: the inputs are untouched and nothing else appeared
    written = sorted(p.relative_to(bucket).as_posix() for p in bucket.rglob("*") if p.is_file())
    assert [w for w in written if not w.startswith("clean/gkg/")] == sorted(keys + [
        "pilot/ms3-smoke/exec-test/provenance.json"])
    # A second execution with the same id refuses to overwrite anything
    monkeypatch.setattr(mod.subprocess, "run", _fake_processor(tmp_path / "data2"))
    monkeypatch.setenv("PROCESSOR_DATA_DIR", str(tmp_path / "data2"))
    with pytest.raises(FileExistsError):
        _main(mod, monkeypatch, DAY, "--bucket", f"file://{bucket}")


def test_processor_failure_is_the_exit_code(bucket, tmp_path, monkeypatch):
    mod = _load()
    monkeypatch.setattr(mod.subprocess, "run", _fake_processor(tmp_path / "data", layer1_code=3))
    assert _main(mod, monkeypatch, DAY, "--bucket", f"file://{bucket}", "--layer2-plan") == 3
    prov = json.loads((bucket / "pilot/ms3-smoke/exec-test/provenance.json").read_text())
    assert prov["exit_code"] == 3 and len(prov["steps"]) == 1 and prov["outputs"] == []


@pytest.mark.parametrize("prefix", ["clean/", "raw/x/", "processed/", "ops/processor/", "/", ""])
def test_production_prefixes_are_refused(bucket, monkeypatch, prefix):
    mod = _load()
    with pytest.raises(SystemExit, match="overlaps production data"):
        _main(mod, monkeypatch, DAY, "--bucket", f"file://{bucket}", "--output-prefix", prefix)


def test_day_is_required(bucket, monkeypatch):
    mod = _load()
    with pytest.raises(SystemExit, match="YYYYMMDD"):
        _main(mod, monkeypatch, "--bucket", f"file://{bucket}")

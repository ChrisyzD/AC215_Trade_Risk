"""The pipelines compile for given images, with the steps, settings and gate they should have (offline)."""

import json
import re
from pathlib import Path

import pytest
import yaml

from trade_risk_ml_workflow import cli, images, pipeline

IMAGES = {"processor": "r/data-processor:p111111", "cpu": "r/student-train:t222222-cpu",
          "gpu": "r/student-train:t222222-gpu", "api": "r/student-api:a333333"}


def compiled(tmp_path, which: str) -> dict:
    path = pipeline.compile(IMAGES, "t222222", which, str(tmp_path / f"{which}.yaml"))
    return yaml.safe_load(open(path))


def tasks(spec: dict) -> dict:
    """Every task of the pipeline, condition branches included, by display name."""
    out = {}

    def walk(dag):
        for t in dag["tasks"].values():
            out[t["taskInfo"]["name"]] = t
            comp = spec["components"][t["componentRef"]["name"]]
            if "dag" in comp:
                walk(comp["dag"])
    walk(spec["root"]["dag"])
    return out


def executor(spec: dict, task: dict) -> dict:
    comp = spec["components"][task["componentRef"]["name"]]
    return spec["deploymentSpec"]["executors"][comp["executorLabel"]]["container"]


def test_the_full_pipeline_runs_the_steps_in_order(tmp_path):
    spec = compiled(tmp_path, "pipeline")
    assert spec["pipelineInfo"]["name"] == "jev-student"
    params = spec["root"]["inputDefinitions"]["parameters"]
    assert set(params) == {"model", "run_tag"} and params["model"]["defaultValue"] == "minilm"
    t = tasks(spec)
    assert set(t) == {"build snapshot", "train", "evaluate (20261005)", "gate", "gate passed", "register"}
    after = {n: set(x.get("dependentTasks", [])) for n, x in t.items()}
    key = {x["taskInfo"]["name"]: k for k, x in spec["root"]["dag"]["tasks"].items()}
    assert after["train"] == {key["build snapshot"]} and after["evaluate (20261005)"] == {key["train"]}
    assert {key["train"], key["evaluate (20261005)"]} <= after["gate"]          # gate reads what evaluate wrote
    assert "passed" in t["gate passed"]["triggerPolicy"]["condition"]
    for name, x in t.items():
        if name != "gate passed":
            assert x.get("cachingOptions", {}).get("enableCache") is not True, name
    # build_snapshot is data-processor's image with a time limit; the rest run model-training's cpu image
    snap = executor(spec, t["build snapshot"])
    assert snap["image"] == IMAGES["processor"] and snap["command"][:3] == ["timeout", "3600", "layer2-eval"]
    assert snap["args"][:3] == ["student-snapshot", "--gcs", "gs://trade-risk-ml"]
    for name in ("train", "evaluate (20261005)", "gate", "register"):
        assert executor(spec, t[name])["image"] == IMAGES["cpu"], name
    # train passes model-training's commit, so the job runs the image of the same code; register names the API image
    assert t["train"]["inputs"]["parameters"]["sha"]["runtimeValue"]["constant"] == "t222222"
    assert t["register"]["inputs"]["parameters"]["serving_image"]["runtimeValue"]["constant"] == IMAGES["api"]


@pytest.mark.parametrize("which,steps,params", [
    ("snapshot", {"build snapshot"}, set()),
    ("train", {"train"}, {"model", "run_tag", "snapshot"}),
    ("evaluate", {"evaluate (20261005)"}, {"run_uri"}),
    ("register", {"gate", "gate passed", "register"}, {"run_uri"}),
])
def test_each_step_is_a_pipeline_of_its_own(tmp_path, which, steps, params):
    spec = compiled(tmp_path, which)
    assert spec["pipelineInfo"]["name"] == f"jev-student-{which}"
    assert set(tasks(spec)) == steps
    assert set(spec["root"].get("inputDefinitions", {}).get("parameters", {})) == params


def test_costs_grow_with_the_steps():
    full_m, full_t = cli.cost("pipeline", "minilm"), cli.cost("pipeline", "tfidf")
    assert 0 < full_t["expected_usd_at_most"] < full_m["expected_usd_at_most"] < full_m["cap_usd_at_most"] < 3
    assert full_t["cap_usd_at_most"] < full_m["cap_usd_at_most"]
    assert cli.cost("evaluate", None)["cap_usd_at_most"] < cli.cost("snapshot", None)["cap_usd_at_most"] < 0.25


def test_the_image_files_match_each_deploy_script():
    for key, (service, paths) in images.SERVICES.items():
        script = (images.SRC / service / "deploy" / "gcp.sh").read_text()
        listed = re.search(r"^IMAGE_PATHS=\((.*)\)$", script, re.M).group(1).split()
        assert tuple(listed) == tuple(paths), service


def test_plan_writes_the_yaml_and_sends_nothing(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(images, "current", lambda: IMAGES | {"commits": {"processor": "p111111", "training": "t222222",
                                                                         "api": "a333333"}, "dirty": []})
    cli.main(["--pipeline", "--model", "tfidf", "--no-check"])
    p = json.loads(capsys.readouterr().out.split("\n\nnothing")[0])
    assert p["parameters"]["model"] == "tfidf" and set(p["images"]) == {"processor", "cpu", "api"}
    assert p["service_account"].startswith("trade-risk-train@") and p["pipeline_root"].endswith("/pipeline-root")
    assert Path(p["yaml"]).exists() and p["location"] == "us-central1"
    with pytest.raises(SystemExit, match="needs --run"):
        cli.main(["--register", "--no-check"])
    with pytest.raises(SystemExit, match="not in Artifact Registry"):
        cli.main(["--evaluate", "--run", "gs://b/runs/x", "--no-check", "--yes"])

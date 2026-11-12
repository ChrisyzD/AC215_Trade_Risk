"""The pipeline compiles for a given image and commit, with the steps, settings and gate it should have."""

import json

import yaml

from trade_risk_ml_workflow import cli, pipeline

IMAGE = "us-central1-docker.pkg.dev/p/trade-risk-ml/student-train:abc1234-cpu"


def compiled(tmp_path) -> dict:
    path = pipeline.compile(IMAGE, "abc1234", str(tmp_path / "p.yaml"))
    return yaml.safe_load(open(path))


def test_steps_images_and_parameters(tmp_path):
    spec = compiled(tmp_path)
    assert spec["pipelineInfo"]["name"] == "jev-student"
    assert set(spec["root"]["inputDefinitions"]["parameters"]) == {"snapshot", "run_tag"}
    execs = spec["deploymentSpec"]["executors"]
    assert {e["container"]["image"] for e in execs.values()} == {IMAGE}
    tasks = spec["root"]["dag"]["tasks"]
    names = {t["taskInfo"]["name"] for t in tasks.values()}
    assert {"check snapshot", "train tfidf", "train minilm", "evaluate tfidf", "evaluate minilm", "choose"} <= names
    for t in tasks.values():
        if t["taskInfo"]["name"].startswith(("train", "evaluate", "choose")):
            assert t.get("cachingOptions", {}).get("enableCache") is not True
    # train passes the commit, so the job runs the image of the same code
    train = next(t for t in tasks.values() if t["taskInfo"]["name"] == "train minilm")
    assert train["inputs"]["parameters"]["sha"]["runtimeValue"]["constant"] == "abc1234"


def test_register_runs_only_past_the_gate(tmp_path):
    spec = compiled(tmp_path)
    text = json.dumps(spec)
    assert "gate passed" in text and "register" in text
    cond = [t for t in spec["root"]["dag"]["tasks"].values() if "triggerPolicy" in t]
    assert cond and "passed" in cond[0]["triggerPolicy"]["condition"]


def test_plan_sends_nothing(monkeypatch, capsys):
    from trade_risk_training import vertex
    monkeypatch.setattr(vertex, "commit", lambda: "abc1234")
    monkeypatch.setattr(vertex, "image_exists", lambda uri: True)
    cli.main(["submit", "--plan"])
    out = capsys.readouterr().out
    p = json.loads(out.split("\n\nnothing")[0])
    assert p["commit"] == "abc1234" and p["image"].endswith(":abc1234-cpu") and p["images_pushed"]
    assert p["service_account"].startswith("trade-risk-train@") and p["pipeline_root"].endswith("/pipeline-root")
    assert 0 < p["cost"]["expected_usd_at_most"] < p["cost"]["cap_usd_at_most"] < 5

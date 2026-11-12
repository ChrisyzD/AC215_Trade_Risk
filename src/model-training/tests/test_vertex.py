"""The Vertex AI job spec and plan: built and printed without touching GCP."""

import json

import pytest

from trade_risk_training import config, vertex


def test_gpu_job_is_spot_t4_as_the_training_account():
    s = vertex.spec("minilm", "minilm-x", "abc1234", "gs://b/packages/abc1234/w.whl", {"epochs": 2})
    pool = s["worker_pool_specs"][0]
    assert s["spot"] and s["location"] == "us-central1" and s["service_account"] == config.SERVICE_ACCOUNT
    assert pool["machine_spec"] == {"machine_type": "n1-standard-4", "accelerator_type": "NVIDIA_TESLA_T4",
                                    "accelerator_count": 1}
    pps = pool["python_package_spec"]
    assert pps["executor_image_uri"].endswith("pytorch-gpu.2-4.py310:latest")
    assert pps["python_module"] == "trade_risk_training.cli"
    assert pps["args"][:4] == ["train", "--model", "minilm", "--run-id"] and "minilm-x" in pps["args"]
    assert "epochs=2" in pps["args"] and pps["args"][-1] == "--evaluate"
    env = {e["name"]: e["value"] for e in pps["env"]}
    assert env["STUDENT_CODE_VERSION"] == "abc1234" and env["STUDENT_WANDB_FROM_SECRET"] == "1"
    assert not any("KEY" in k for k in env)                       # the W&B key is read from Secret Manager, not sent
    assert s["timeout_s"] == 7200 and s["run_uri"].endswith("/runs/minilm-x")


def test_cpu_job_is_on_demand_and_the_cost_is_an_upper_bound():
    s = vertex.spec("tfidf", "tfidf-x", "abc1234", "gs://w.whl", {}, evaluate=False)
    assert not s["spot"] and "accelerator_type" not in s["worker_pool_specs"][0]["machine_spec"]
    assert "--evaluate" not in s["worker_pool_specs"][0]["python_package_spec"]["args"]
    c = vertex.cost("minilm")
    assert c["usd_per_hour_on_demand"] == pytest.approx(0.75) and c["cap_usd_at_most"] == pytest.approx(1.5)


def test_plan_submits_nothing(monkeypatch, capsys):
    monkeypatch.setattr(vertex, "commit", lambda: "abc1234")
    monkeypatch.setattr(vertex, "build_wheel", lambda sha: pytest.fail("a plan builds no wheel"))
    monkeypatch.setattr(vertex, "_submit", lambda s, wait: pytest.fail("a plan submits nothing"))
    plan = vertex.submit("minilm", plan_only=True)
    out = capsys.readouterr().out
    assert "nothing submitted" in out and json.loads(out.split("\n\nnothing")[0])["cost"]["spot"] is True
    assert plan["job"]["labels"]["commit"] == "abc1234"

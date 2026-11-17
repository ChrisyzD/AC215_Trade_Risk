"""The Vertex AI job spec and plan: built and printed without touching GCP."""

import json

import pytest

from trade_risk_training import config, vertex


def test_gpu_job_is_spot_t4_in_our_image_as_the_training_account():
    s = vertex.spec("minilm", "minilm-x", "abc1234", {"epochs": 2})
    pool = s["worker_pool_specs"][0]
    assert s["spot"] and s["location"] == "us-central1" and s["service_account"] == config.SERVICE_ACCOUNT
    assert pool["machine_spec"] == {"machine_type": "n1-standard-4", "accelerator_type": "NVIDIA_TESLA_T4",
                                    "accelerator_count": 1}
    cs = pool["container_spec"]
    assert cs["image_uri"] == f"{vertex.REPOSITORY}:abc1234-gpu"
    assert vertex.REPOSITORY.startswith("us-central1-docker.pkg.dev/") and vertex.REPOSITORY.endswith("/trade-risk-ml/student-train")
    assert cs["args"][:4] == ["train", "--model", "minilm", "--run-id"] and "minilm-x" in cs["args"]
    assert "epochs=2" in cs["args"] and cs["args"][-1] == "--evaluate"
    env = {e["name"]: e["value"] for e in cs["env"]}
    assert env["STUDENT_CODE_VERSION"] == "abc1234" and env["STUDENT_WANDB_FROM_SECRET"] == "1"
    assert not any("KEY" in k for k in env)                       # the W&B key is read from Secret Manager, not sent
    assert s["timeout_s"] == 7200 and s["run_uri"].endswith("/runs/minilm-x")


def test_cpu_job_is_on_demand_and_the_cost_is_an_upper_bound():
    s = vertex.spec("tfidf", "tfidf-x", "abc1234", {}, evaluate=False)
    assert not s["spot"] and "accelerator_type" not in s["worker_pool_specs"][0]["machine_spec"]
    cs = s["worker_pool_specs"][0]["container_spec"]
    assert cs["image_uri"].endswith(":abc1234-cpu") and "--evaluate" not in cs["args"]
    c = vertex.cost("minilm")
    assert c["usd_per_hour_on_demand"] == pytest.approx(0.75) and c["cap_usd_at_most"] == pytest.approx(1.5)


def test_plan_submits_nothing_and_a_missing_image_is_refused(monkeypatch, capsys):
    monkeypatch.setattr(vertex, "commit", lambda: "abc1234")
    monkeypatch.setattr(vertex, "image_exists", lambda uri: False)
    monkeypatch.setattr(vertex, "_submit", lambda s, wait: pytest.fail("nothing may be submitted"))
    plan = vertex.submit("minilm", plan_only=True)
    out = capsys.readouterr().out
    assert "nothing submitted" in out and json.loads(out.split("\n\nnothing")[0])["cost"]["spot"] is True
    assert plan["job"]["labels"]["commit"] == "abc1234" and plan["image_pushed"] is False
    with pytest.raises(SystemExit, match="deploy/gcp.sh build"):
        vertex.submit("minilm", plan_only=False)


def test_launch_waits_for_the_job_and_checks_its_run(monkeypatch, tmp_path):
    sent = {}
    monkeypatch.setattr(config, "runs_uri", lambda: str(tmp_path / "runs"))

    def fake_submit(s, wait):
        sent.update(s=s, wait=wait)
        (tmp_path / "runs" / s["run_id"]).mkdir(parents=True)
        (tmp_path / "runs" / s["run_id"] / "run.json").write_text("{}")
        return "projects/p/locations/l/customJobs/1"
    monkeypatch.setattr(vertex, "_submit", fake_submit)
    uri = vertex.launch("minilm", "abc1234", "minilm-pipe", "gs://b/snapshots/s1")
    args = sent["s"]["worker_pool_specs"][0]["container_spec"]["args"]
    assert sent["wait"] and uri.endswith("/runs/minilm-pipe") and "--evaluate" not in args
    assert args[args.index("--snapshot") + 1] == "gs://b/snapshots/s1"
    monkeypatch.setattr(vertex, "_submit", lambda s, wait: "job")
    with pytest.raises(SystemExit, match="no run.json"):
        vertex.launch("minilm", "abc1234", "minilm-missing")


def test_a_gpu_job_requires_its_gpu():
    env = lambda kind: {e["name"]: e["value"] for e in  # noqa: E731
                        vertex.spec(kind, "x", "abc1234", {})["worker_pool_specs"][0]["container_spec"]["env"]}
    assert env("minilm")["STUDENT_REQUIRE_GPU"] == "1" and "STUDENT_REQUIRE_GPU" not in env("tfidf")

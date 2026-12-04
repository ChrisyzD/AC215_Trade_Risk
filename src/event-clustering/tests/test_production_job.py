"""Production inference and publication gates, with no paid calls or downloaded models."""

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from trade_risk_event_clustering import io, production_cli as job, snapshot
from test_production import daily


@pytest.fixture
def setup(tmp_path, monkeypatch):
    daily(tmp_path)
    cfg = tmp_path / "bge.json"
    cfg.write_text(json.dumps({"algorithm": "online_best", "threshold": 0.75, "same_article": False, "variant": "desc"}))

    class Model:
        def encode(self, texts, **kw):
            return np.array([[1.0, 0.0] for _ in texts], dtype="float32")

    monkeypatch.setattr(job.encoder, "load", lambda checkpoint=None: Model())
    return {"data": tmp_path, "day": "20261012", "config": cfg, "out": tmp_path / "out",
            "vector_cache": tmp_path / "vectors"}


def test_snapshot_and_cached_rerun(setup):
    first = job.run_job(**setup)
    second = job.run_job(**setup)
    assert not first["embedding"]["cache_hit"] and second["embedding"]["cache_hit"]
    r, m = io.current(setup["out"] / "policy/bge-pretrained")
    snapshot.validate(r, m)
    assert m["schema"] == "event-clustering-snapshot-v1" and m["n_mentions"] == m["clusters"] == 1
    assert m["cost"]["new_api_usd"] == 0 and m["cost"]["compute"]["usd"] is None
    assert m["eligible_articles"] == 1 and not m["judge"]["applicable"]
    A = pd.read_parquet(r / "assignments.parquet")
    assert A.mention_id.is_unique and A.iloc[0].evidence.tolist() == ["The minister announced an export ban."]
    assert not {"partition", "in_s1", "reference_event_id"} & set(A)


def test_invalid_predictions_do_not_replace_current(setup, monkeypatch):
    job.run_job(**setup)
    before = (setup["out"] / "policy/bge-pretrained/CURRENT.json").read_bytes()
    monkeypatch.setattr(job, "run_method", lambda *a: ({}, {}))
    with pytest.raises(ValueError, match="every unique"):
        job.run_job(**setup)
    assert (setup["out"] / "policy/bge-pretrained/CURRENT.json").read_bytes() == before
    assert len(list((setup["out"] / "policy/bge-pretrained/attempts").glob("*.json"))) == 1


def test_serialized_validation_failure_does_not_select_or_leave_partial(setup, monkeypatch):
    job.run_job(**setup)
    before = (setup["out"] / "policy/bge-pretrained/CURRENT.json").read_bytes()

    def fail(folder, manifest):
        raise ValueError("injected serialization validation failure")

    monkeypatch.setattr(snapshot, "validate", fail)
    with pytest.raises(ValueError, match="serialization"):
        job.run_job(**setup)
    assert (setup["out"] / "policy/bge-pretrained/CURRENT.json").read_bytes() == before
    assert not list((setup["out"] / "policy/bge-pretrained/runs").glob(".*.partial"))


def test_dry_run_does_not_load_encoder_or_write_output(setup, monkeypatch):
    monkeypatch.setattr(job.encoder, "load", lambda *a: pytest.fail("dry-run loaded encoder"))
    plan = job.run_job(**setup, dry_run=True)
    assert plan["dry_run"] and plan["n_mentions"] == 1 and not setup["out"].exists()


def test_partial_requires_explicit_acceptance_and_empty_is_valid(setup):
    daily(setup["data"], status="api_error")
    with pytest.raises(ValueError, match="partial"):
        job.run_job(**setup)
    accepted = job.run_job(**setup, accept_partial=True)
    assert accepted["inputs"][0]["status"] == "partial" and accepted["n_mentions"] == accepted["clusters"] == 0
    daily(setup["data"], status="no_events")
    empty = job.run_job(**setup)
    assert empty["inputs"][0]["status"] == "empty" and empty["assignment_coverage"] == 1


def test_live_and_checkpoint_guards(setup):
    with pytest.raises(ValueError, match="positive --budget"):
        job.run_job(**setup, method="llm_batch", live=True)
    with pytest.raises(ValueError, match="positive --budget"):
        job.run_job(**setup, live=True, budget=1)
    with pytest.raises(ValueError, match="unavailable"):
        job.run_job(**setup, method="finetuned_bge")


def test_llm_cache_miss_fails_without_live_client(setup, monkeypatch):
    monkeypatch.setattr(job, "make_judge", lambda *a: pytest.fail("client setup reached before missing cache check"))
    with pytest.raises(ValueError, match="explicit --cache"):
        job.run_job(**setup, method="llm_batch")


def test_llm_and_hybrid_share_dispatcher_offline(setup, monkeypatch):
    from trade_risk_event_clustering import inference as cli
    from trade_risk_event_clustering.judge import Judge
    assert job.run_method is cli.run_method
    # Check the production wrapper's accounting/publication with a fake method; actual algorithms have their own
    # batch/Hybrid tests. The fake never calls a transport and asserts a cache-only Judge.
    def fake(method, M, config, X, judge):
        assert isinstance(judge, Judge) and judge.client is None
        return {m["mention_id"]: "fixture-cluster" for m in M}, {"reconciliation_complete": True}

    monkeypatch.setattr(job, "run_method", fake)
    for method in ("llm_batch", "bge_cluster_hybrid"):
        r = job.run_job(**setup, method=method, cache=setup["data"] / "judge-cache")
        assert r["judge"]["applicable"] and r["cost"]["new_api_usd"] == 0


def test_production_import_has_no_research_modules():
    code = """import sys
from trade_risk_event_clustering import production_cli
assert not any('trade_risk_processor' in m for m in sys.modules)
assert not any(m.startswith('trade_risk_event_clustering_model') for m in sys.modules)
assert not any(m.endswith(('.pipeline','.training_data','.finetune','.evaluate','.app_export','.track'))
               for m in sys.modules if m.startswith('trade_risk_event_clustering.'))
"""
    subprocess.run([sys.executable, "-B", "-c", code], check=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})


def test_cli_single_day(setup, capsys):
    job.main(["--data", str(setup["data"]), "job", "--day", setup["day"], "--config", str(setup["config"]),
              "--out", str(setup["out"]), "--vector-cache", str(setup["vector_cache"])])
    assert json.loads(capsys.readouterr().out)["assignment_coverage"] == 1


def test_rolling_window_and_range_publish_missing_days_explicitly(setup):
    daily(setup["data"], day="20261013", article="b" * 16)
    kw = {k: v for k, v in setup.items() if k != "day"}
    r = job.run_job(**kw, as_of="20261013", allow_missing=True)
    assert r["window"]["days"] == [f"202610{d:02d}" for d in range(7, 14)]
    assert len(r["inputs"]) == 7 and r["n_mentions"] == 2 and not r["complete_window"]
    I = pd.read_parquet(Path(r["run"]) / "inputs.parquet")
    assert I.status.eq("missing").sum() == 5
    complete = job.run_job(**kw, start="20261012", end="20261013")
    assert complete["complete_window"] and complete["window"]["window_days"] == 2


def test_existing_cli_routes_job_without_research(setup, capsys):
    from trade_risk_event_clustering import cli
    cli.main(["--data", str(setup["data"]), "job", "--day", "20261012", "--config", str(setup["config"]), "--dry-run"])
    assert json.loads(capsys.readouterr().out)["dry_run"]


def test_method_pointers_are_isolated_and_versions_are_recorded(setup, monkeypatch):
    first = job.run_job(**setup, model_version="release-1")
    current = setup["out"] / "policy/bge-pretrained/CURRENT.json"
    before = current.read_bytes()
    monkeypatch.setattr(job, "run_method", lambda method, M, *a: ({m["mention_id"]: "test-only" for m in M}, {}))
    llm = job.run_job(**setup, method="full-llm", cache=setup["data"] / "offline-cache")
    assert llm["method"] == "full-llm" and current.read_bytes() == before
    assert (setup["out"] / "policy/full-llm/CURRENT.json").is_file()
    second = job.run_job(**setup, model_version="release-2")
    assert first["model_version"] == "release-1" and second["model_version"] == "release-2"
    assert Path(first["run"]).is_dir() and Path(second["run"]) != Path(first["run"])


def test_production_has_no_dataset_readers():
    assert not hasattr(io, "mentions") and not hasattr(io, "reference") and not hasattr(io, "pairs")

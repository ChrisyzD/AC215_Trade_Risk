import pytest

from trade_risk_training import config, registry, storage, train


@pytest.fixture
def local_registry(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "registry_uri", lambda: str(tmp_path / "registry"))
    return tmp_path / "registry"


def fake_run(tmp_path, run_id: str, recall: float) -> str:
    uri = str(tmp_path / "runs" / run_id)
    storage.write_json(f"{uri}/run.json", {"run_id": run_id, "kind": "tfidf", "snapshot": "s1",
                                           "environment": {"code_version": "abc1234"}})
    storage.write_json(f"{uri}/metrics_val.json", {"student": {"recall": recall, "budget": config.BUDGET}})
    storage.write_json(f"{uri}/bundle/metadata.json", {"threshold": 0.5})
    storage.write_bytes(f"{uri}/bundle/model.joblib", b"model")
    return uri


def test_gate_then_current_moves_only_forward(tmp_path, local_registry):
    low = registry.register(fake_run(tmp_path, "a", 0.85))
    assert not low["registered"] and "< 0.9" in low["reason"] and not (local_registry / "CURRENT.json").exists()
    first = registry.register(fake_run(tmp_path, "b", 0.93))
    assert first["registered"] and first["previous"] is None
    assert storage.read_json(str(local_registry / "CURRENT.json"))["run_id"] == "b"
    assert (local_registry / "runs" / "b" / "bundle" / "model.joblib").read_bytes() == b"model"
    worse = registry.register(fake_run(tmp_path, "c", 0.91))
    assert not worse["registered"] and "below the registered b" in worse["reason"]
    better = registry.register(fake_run(tmp_path, "d", 0.95))
    assert better["registered"] and better["previous"] == "b"
    assert storage.read_json(str(local_registry / "CURRENT.json"))["run_id"] == "d"


def test_a_real_run_can_be_registered(snap_dir, tmp_path, local_registry, monkeypatch):
    monkeypatch.setattr(registry, "GATE_RECALL", 0.0)              # the synthetic week's recall is capped near 0.24
    uri = train.train("tfidf", str(snap_dir), str(tmp_path / "runs"), "tfidf-real", {"min_df": 1})
    train.evaluate(uri)
    out = registry.register(uri)
    assert out["registered"] and out["current"]["threshold"] > 0

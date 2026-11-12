import pytest

from trade_risk_training import config, pipeline_steps, storage


def test_check_snapshot_passes_and_fails(snap_dir, monkeypatch):
    with pytest.raises(SystemExit, match="keep"):              # half the synthetic week is relevant: not layer 2's 12%
        pipeline_steps.check_snapshot(str(snap_dir))
    monkeypatch.setattr(pipeline_steps, "TRAIN_KEPT_SHARE", (0.0, 1.0))
    s = pipeline_steps.check_snapshot(str(snap_dir))
    assert s["snapshot"] == "stest000001" and s["numbers"]["rows_train"] == 240 and s["numbers"]["labels"] == 120


def test_choose_takes_the_higher_recall_and_reads_the_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "registry_uri", lambda: str(tmp_path / "registry"))
    runs = []
    for name, r in (("tfidf-x", 0.87), ("minilm-x", 0.93)):
        uri = str(tmp_path / name)
        storage.write_json(f"{uri}/metrics_val.json", {"run_id": name, "student": {"recall": r, "budget": 0.12},
                                                        "jev": {"recall": 0.97}})
        runs.append(uri)
    c = pipeline_steps.choose(runs)
    assert c["run_id"] == "minilm-x" and c["passed"] and c["candidates"] == {"tfidf-x": 0.87, "minilm-x": 0.93}
    storage.write_json(str(tmp_path / "registry" / "CURRENT.json"), {"run_id": "older", "recall": 0.95})
    c = pipeline_steps.choose(runs)
    assert not c["passed"] and "below the registered older" in c["reason"]

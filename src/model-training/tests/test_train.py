import json

import numpy as np
import pandas as pd
import pytest

from trade_risk_training import cli, snapshot, storage, train
from trade_risk_training.tfidf import TfidfStudent


def test_snapshot_checks_its_files(snap_dir):
    s = snapshot.load(str(snap_dir))
    assert s.id == "stest000001" and s.weeks("train") == ["20260105", "20260112"]
    assert s.split("train")["score"].notna().all()
    (snap_dir / "teacher.parquet").write_bytes(b"changed")
    with pytest.raises(SystemExit, match="sha256"):
        snapshot.load(str(snap_dir))


def test_tfidf_learns_the_soft_labels(snap_dir, tmp_path):
    s = snapshot.load(str(snap_dir))
    T = s.split("train")
    P, te = snapshot.targets(T)
    from trade_risk_training.text import render_rows
    m = TfidfStudent(min_df=1).fit(render_rows(T), P, te)
    out = m.predict(["US raises tariffs on steel imports from China 7", "Weather today is sunny again 9"])
    probs = np.column_stack([out["p_policy"], out["p_disruption"], out["p_none"]])
    assert np.allclose(probs.sum(1), 1)
    assert out["p_policy"][0] > 0.5 and out["p_none"][1] > 0.5 and out["score"][0] > out["score"][1]
    assert np.allclose(out["score"], ((1 - out["p_none"]) + out["trade_effect"]) / 2)
    m.save(tmp_path)
    again = TfidfStudent.load(tmp_path).predict(["US raises tariffs on steel imports from China 7"])
    assert again["score"][0] == pytest.approx(out["score"][0])


def test_a_run_end_to_end_and_never_rewritten(snap_dir, tmp_path):
    out = tmp_path / "runs"
    uri = train.train("tfidf", str(snap_dir), str(out), "tfidf-test", {"min_df": 1})
    run = storage.read_json(f"{uri}/run.json")
    assert run["snapshot"] == "stest000001" and run["rows"]["train"] == 240
    pred = pd.read_parquet(f"{uri}/predictions.parquet")
    assert list(pred.columns) == train.PRED_COLUMNS and len(pred) == 120
    meta = json.loads((out / "tfidf-test" / "bundle" / "metadata.json").read_text())
    assert meta["kind"] == "tfidf" and meta["text_version"] == 1 and 0 < meta["threshold"] < 1
    res = train.evaluate(uri)
    # half of the synthetic week is relevant, so a 12% budget caps recall near 0.24 for Jev and the student alike
    assert res["student"]["kept_share"] <= 0.12 and res["student"]["recall"] == pytest.approx(res["jev"]["recall"], abs=0.05)
    assert 0.2 < res["agreement"]["score_spearman"] <= 1
    assert (out / "tfidf-test" / "metrics_val.json").exists()
    assert train.evaluate(uri)["student"] == res["student"]         # evaluating again is allowed: same numbers
    with pytest.raises(SystemExit, match="never rewritten"):
        train.train("tfidf", str(snap_dir), str(out), "tfidf-test", {"min_df": 1})


def test_cli_train_with_parameters(snap_dir, tmp_path, capsys):
    cli.main(["train", "--model", "tfidf", "--snapshot", str(snap_dir), "--out", str(tmp_path / "r"),
              "--run-id", "cli-run", "--param", "min_df=1", "C=2.5", "--evaluate"])
    assert "recall at 12%" in capsys.readouterr().out
    assert storage.read_json(str(tmp_path / "r" / "cli-run" / "run.json"))["params"]["C"] == 2.5


def test_storage_local_files_are_create_only(tmp_path):
    p = tmp_path / "a" / "x.json"
    storage.write_json(str(p), {"a": 1})
    with pytest.raises(FileExistsError):
        storage.write_json(str(p), {"a": 2})
    storage.write_json(str(p), {"a": 2}, create_only=False)
    assert storage.read_json(str(p)) == {"a": 2}
    assert storage.join("gs://b/runs/", "x", "/y.json") == "gs://b/runs/x/y.json"

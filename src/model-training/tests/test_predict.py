"""Scoring a snapshot's split with a run's bundle: TF-IDF offline; MiniLM's ONNX path when torch is installed."""

import json

import numpy as np
import pandas as pd
import pytest

from trade_risk_training import predict, snapshot, text, train


def test_tfidf_bundle_scores_like_training(snap_dir, tmp_path):
    uri = train.train("tfidf", str(snap_dir), str(tmp_path / "runs"), "tfidf-p", {"min_df": 1})
    res = predict.predict(uri, str(snap_dir), "val", str(tmp_path / "p.parquet"))
    mine = pd.read_parquet(tmp_path / "p.parquet")
    theirs = pd.read_parquet(f"{uri}/predictions.parquet")
    assert res["rows"] == len(theirs) and res["kind"] == "tfidf" and res["weeks"] == snapshot.load(str(snap_dir)).weeks("val")
    assert mine["row_id"].tolist() == theirs["row_id"].tolist()
    assert np.allclose(mine["score"], theirs["score"], atol=1e-12)
    with pytest.raises(SystemExit, match="never replaced"):
        predict.predict(uri, str(snap_dir), "val", str(tmp_path / "p.parquet"))
    with pytest.raises(SystemExit, match="no test rows"):
        predict.predict(uri, str(snap_dir), "test", str(tmp_path / "q.parquet"))


def test_onnx_bundle_scores_like_torch(snap_dir, tmp_path):
    pytest.importorskip("torch")
    from test_transformer import tiny_student
    s = snapshot.load(str(snap_dir))
    T = s.split("train")
    P, te = snapshot.targets(T)
    m = tiny_student(tmp_path)
    m.fit(text.render_rows(T), P, te)
    b = tmp_path / "bundle"
    b.mkdir()
    m.save(b)
    (b / "metadata.json").write_text(json.dumps({"kind": "minilm", "threshold": 0.5}))
    meta, onnx = predict.load_bundle(b)
    texts = text.render_rows(s.split("val"))
    got, ref = onnx.predict(texts), m.predict(texts)
    assert onnx.check < 1e-4 and max(float(np.abs(got[k] - ref[k]).max()) for k in ref) < 1e-4
    chk = json.loads((b / "check.json").read_text())
    chk["score"][0] += 0.01
    (b / "check.json").write_text(json.dumps(chk))
    with pytest.raises(SystemExit, match="away from training"):
        predict.OnnxStudent(b)
    (b / "check.json").unlink()
    with pytest.raises(SystemExit, match="no check.json"):
        predict.OnnxStudent(b)

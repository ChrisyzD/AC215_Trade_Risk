"""The transformer student with a tiny random BERT and a tokenizer built here: no download, CPU only. Skipped when
torch is not installed (uv sync --group gpu)."""

import json

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from trade_risk_training import snapshot, text  # noqa: E402
from trade_risk_training.transformer import TransformerStudent, build_net, outputs  # noqa: E402

WORDS = sorted({w for t in ("us raises tariffs on steel imports from china eu proposes export ban scrap metal japan "
                            "announces anti dumping duties korean india curbs rice exports again port strike halts "
                            "container shipping rotterdam houthi attack disrupts red sea tanker traffic factory fire "
                            "shuts chip plant taiwan drought cuts panama canal transits local football club wins the "
                            "cup weather today is sunny celebrity wedding photos released city council debates new "
                            "park news example com",) for w in t.split()})


def tiny_student(tmp_path) -> TransformerStudent:
    from transformers import BertConfig, BertTokenizerFast
    vocab = tmp_path / "vocab.txt"
    vocab.write_text("\n".join(["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]", "|", ",", *WORDS, *map(str, range(10))]))
    m = TransformerStudent(base="tiny-test", epochs=2, batch_size=16, max_len=24, lr=3e-3, warmup=0.0, fp16=False)
    m.tok = BertTokenizerFast(vocab_file=str(vocab))
    cfg = BertConfig(vocab_size=m.tok.vocab_size, hidden_size=32, num_hidden_layers=2, num_attention_heads=2,
                     intermediate_size=64, max_position_embeddings=64)
    m.net = build_net("tiny-test", 0.0, pretrained=False, enc_config=cfg)
    return m


def test_trains_resumes_and_exports_onnx(snap_dir, tmp_path):
    s = snapshot.load(str(snap_dir))
    T = s.split("train")
    P, te = snapshot.targets(T)
    m = tiny_student(tmp_path)
    run_uri = str(tmp_path / "run")
    m.fit(text.render_rows(T), P, te, run_uri=run_uri, val=s.split("val"))
    assert [h["epoch"] for h in m.history] == [1, 2] and m.history[-1]["val_loss"] < m.history[0]["val_loss"] + 1.0
    assert (tmp_path / "run" / "checkpoints" / "last.pt").exists()
    out = m.predict(["US raises tariffs on steel imports from China", "Weather today is sunny again"])
    assert np.allclose(out["p_policy"] + out["p_disruption"] + out["p_none"], 1)
    assert out["score"][0] > out["score"][1]                               # it learned something
    # a restarted job finds the checkpoint and does not train again
    again = tiny_student(tmp_path)
    again.fit(text.render_rows(T), P, te, run_uri=run_uri, val=s.split("val"))
    assert again.history == m.history
    # the bundle: ONNX equal to torch, the tokenizer, and what serving needs to know
    b = tmp_path / "bundle"
    b.mkdir()
    m.save(b)
    meta = json.loads((b / "student.json").read_text())
    assert (b / "model.onnx").exists() and (b / "tokenizer.json").exists()
    assert meta["onnx_check"]["max_abs_diff"] < 1e-4 and meta["logits"] == ["policy", "disruption", "none", "trade_effect"]


def test_outputs_are_probabilities():
    z = np.array([[2.0, 0.0, -1.0, 3.0], [0.0, 0.0, 5.0, -4.0]])
    o = outputs(z)
    assert np.allclose(o["p_policy"] + o["p_disruption"] + o["p_none"], 1)
    assert o["score"][0] > 0.8 and o["score"][1] < 0.1


def test_a_gpu_job_without_a_gpu_stops(snap_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("STUDENT_REQUIRE_GPU", "1")
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    s = snapshot.load(str(snap_dir))
    T = s.split("train")
    P, te = snapshot.targets(T)
    with pytest.raises(SystemExit, match="needs a GPU"):
        tiny_student(tmp_path).fit(text.render_rows(T), P, te)

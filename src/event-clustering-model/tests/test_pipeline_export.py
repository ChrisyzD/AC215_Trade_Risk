"""Validation-only tuning, encoder training and checkpoint export, through the CLI, on a tiny labelled fixture. The encoder is
a stand-in that embeds a mention by its group, and the torch training loop is replaced by one that writes a checkpoint and
runs the real validation callback: everything around the loop (gates, provenance, selection, the atomic checkpoint and the
export) is the real code."""

import json

import numpy as np
import pandas as pd
import pytest

from trade_risk_event_clustering import encoder
from trade_risk_event_clustering.registry import Unavailable
from trade_risk_event_clustering_model import artifacts, cli, evaluate, finetune, io, pipeline


class Encoder:
    """One-hot by the 'groupN' word of the text: mentions of one group are identical, of two groups orthogonal."""

    def encode(self, texts, **kw):
        X = np.zeros((len(texts), 4), dtype="float32")
        for i, t in enumerate(texts):
            X[i, int(t.split("group")[1][0])] = 1.0
        return X


def split(prefix, partition, groups, articles=None):
    n = len(groups)
    ids = [f"{prefix}{i}:m00" for i in range(n)]
    return pd.DataFrame({
        "mention_id": ids, "article_id": articles or [f"{prefix}{i}" for i in range(n)], "mention_index": 0,
        "crawl_time": [f"2026-10-{i + 1:02d}T00:00:00Z" for i in range(n)], "day": "20261026", "in_s1": False,
        "title": "t", "partition": partition, "source_name": "s", "page_date": None,
        "description": [f"group{g} report {i}" for i, g in enumerate(groups)], "modality": "actual", "is_primary": True,
        "event_date": None, "effective_date": None, "gkg_record_id": "g"})


def publish_reference(ref, partition, D, pairs):
    A = pd.DataFrame({"mention_id": D["mention_id"], "reference_event_id": [d.split()[0] for d in D["description"]],
                      "validity": "valid", "status": "agreed", "partition": partition})
    P = pd.DataFrame(pairs, columns=["mention_a", "mention_b", "decision", "relation"])
    io.publish(ref / f"published_{partition}", {"assignments.parquet": A, "pairs.parquet": P},
               {"reference_version": "v", "guideline": {"version": "1.2"}})


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.delenv("WANDB_MODE", raising=False)
    monkeypatch.setattr(encoder, "load", lambda checkpoint=None: Encoder())
    root, ref = tmp_path / "events" / "identity_v2", tmp_path / "ref"
    T, V = split("t", "train", [0, 1, 0, 1, 0, 1, 2, 2]), split("v", "validation", [0, 1, 2, 0, 1, 2])
    D = pd.concat([T, V], ignore_index=True)
    rid = io.publish(root / "mentions", {"mentions.parquet": D}, {}).name
    io.publish(root / "passages", {"passages.parquet": pd.DataFrame({"mention_id": D["mention_id"],
                                                                     "passages": [["p"]] * len(D)})}, {"mentions_run": rid})
    publish_reference(ref, "train", T, [("t0:m00", "t1:m00", "DIFFERENT", "RELATED_EVENT"),
                                        ("t2:m00", "t6:m00", "DIFFERENT", "SAME_TOPIC")])
    publish_reference(ref, "validation", V, [("v0:m00", "v1:m00", "DIFFERENT", "RELATED_EVENT")])
    return tmp_path


def run_cli(capsys, *args):
    cli.main(list(args))
    return json.loads(capsys.readouterr().out)


def fake_training(monkeypatch, seen):
    def train(model, text_of, T, event, validate, out, params, log=None):
        seen.update(triples=T, params=params, texts=text_of)
        out.mkdir(parents=True)
        (out / "modules.json").write_text("[]")
        (out / "model.safetensors").write_bytes(b"weights")
        best = validate(model)
        return {"best": best, "best_epoch": 1, "history": [best], "seconds": 0.1}
    monkeypatch.setattr(finetune, "train", train)
    monkeypatch.setattr(finetune, "validation_loss", lambda model, text_of, batches, scale: 0.25)
    monkeypatch.setattr(finetune, "freeze_lower_layers", lambda model: seen.setdefault("frozen", 6))


def test_gate_reports_the_training_reference(data, capsys):
    r = run_cli(capsys, "--data", str(data), "gate", "--reference", str(data / "ref"))
    assert r["events"] == 3 and r["multi_article_events"] == 3 and r["hard_negatives"] == {"RELATED_EVENT": 1, "SAME_TOPIC": 1}
    assert not r["gate"]["passed"] and r["mentions_run"] and r["reference_version"] == "v"


def test_tune_selects_on_validation_and_never_overwrites(data, capsys):
    out = data / "tune" / "selected.json"
    r = run_cli(capsys, "--data", str(data), "tune", "--reference", str(data / "ref"), "--out", str(out))
    assert r["partition"] == "validation" and r["selected"]["b3_f1"] == pytest.approx(1.0)
    assert set(r["best_by_variant"]) == set(encoder.VARIANTS) and json.loads(out.read_text()) == r
    with pytest.raises(FileExistsError):
        pipeline.tune(data / "events" / "identity_v2", data / "ref", out)


def test_low_data_training_needs_explicit_consent(data, monkeypatch):
    fake_training(monkeypatch, {})
    with pytest.raises(SystemExit, match="gate failed"):
        pipeline.train(data / "events" / "identity_v2", data / "ref", data / "ckpt", 1, False)
    assert not (data / "ckpt").exists()


def test_train_then_export_a_serving_artifact(data, capsys, monkeypatch):
    seen = {}
    fake_training(monkeypatch, seen)
    ckpt = data / "models" / "ckpt"
    meta = run_cli(capsys, "--data", str(data), "train", "--reference", str(data / "ref"), "--out", str(ckpt),
                   "--epochs", "2", "--allow-low-data")
    assert meta["low_data"] and meta["frozen_transformer_layers"] == 6 and meta["params"]["epochs"] == 2
    assert meta["best"]["loss"] == 0.25 and meta["best"]["bge_b3_f1"] == pytest.approx(1.0)
    assert seen["triples"] and {e for *_, e in seen["triples"]} <= {"group0", "group1", "group2"}
    assert set(seen["texts"]) >= {"t0:m00", "v5:m00"}
    assert {p.name for p in ckpt.iterdir()} == {"modules.json", "model.safetensors", "metadata.json", "bge.json",
                                                "finetuned_bge.json"}
    assert not list(ckpt.parent.glob(".training-*"))                       # the temporary folder is gone
    with pytest.raises(SystemExit, match="already exists"):
        pipeline.train(data / "events" / "identity_v2", data / "ref", ckpt, 1, True)

    art = data / "artifact"
    report = run_cli(capsys, "export-model", "--checkpoint", str(ckpt), "--out", str(art), "--model-version", "ft-v1")
    serving = json.loads((art / "serving.json").read_text())
    chosen = json.loads((ckpt / "finetuned_bge.json").read_text())
    assert report["model_version"] == "ft-v1" and report["method"] == "bge-finetuned"
    assert serving["encoder"]["checkpoint"] == "encoder" and serving["clustering"]["threshold"] == chosen["threshold"]
    assert set(report["files"]) >= {"encoder/model.safetensors", "serving.json"}
    assert json.loads((art / "encoder" / "metadata.json").read_text())["model_version"] == "ft-v1"
    assert json.loads((ckpt / "metadata.json").read_text()).get("model_version") is None     # the checkpoint is untouched
    with pytest.raises(ValueError, match="already exists"):
        artifacts.export(ckpt, art, "ft-v2")


def test_export_refuses_what_cannot_serve(data, capsys, monkeypatch):
    fake_training(monkeypatch, {})
    ckpt = data / "ckpt"
    pipeline.train(data / "events" / "identity_v2", data / "ref", ckpt, 1, True)
    with pytest.raises(ValueError, match="path-safe"):
        artifacts.export(ckpt, data / "a", "../bad")
    with pytest.raises(ValueError, match="fine-tuned method"):
        artifacts.export(ckpt, data / "a", "v1", method="bge-pretrained")
    (ckpt / "model.safetensors").write_bytes(b"")
    with pytest.raises(Unavailable, match="weights"):
        artifacts.export(ckpt, data / "a", "v1")
    (ckpt / "model.safetensors").write_bytes(b"other weights")
    with pytest.raises(SystemExit, match="fingerprint"):
        artifacts.export(ckpt, data / "a", "v1")
    assert not (data / "a").exists()


def test_training_refuses_an_article_in_both_splits(tmp_path, monkeypatch):
    monkeypatch.setattr(encoder, "load", lambda checkpoint=None: Encoder())
    root, ref = tmp_path / "root", tmp_path / "ref"
    T, V = split("t", "train", [0, 1]), split("v", "validation", [0, 1], articles=["t0", "v1"])
    D = pd.concat([T, V], ignore_index=True)
    rid = io.publish(root / "mentions", {"mentions.parquet": D}, {}).name
    io.publish(root / "passages", {"passages.parquet": pd.DataFrame({"mention_id": D["mention_id"],
                                                                     "passages": [["p"]] * len(D)})}, {"mentions_run": rid})
    publish_reference(ref, "train", T, [])
    publish_reference(ref, "validation", V, [])
    with pytest.raises(evaluate.PopulationError, match="both training and validation"):
        pipeline.train(root, ref, tmp_path / "ckpt", 1, True)


def test_labeled_split_refuses_a_reference_of_another_population(data):
    root, ref = data / "events" / "identity_v2", data / "ref"
    A = pd.read_parquet(next((ref / "published_validation" / "runs").glob("*/assignments.parquet")))
    A.loc[0, "partition"] = "train"
    io.publish(ref / "published_validation", {"assignments.parquet": A}, {"reference_version": "v2", "guideline": {"version": "1.2"}})
    with pytest.raises(evaluate.PopulationError, match="outside validation"):
        pipeline.labeled_split(root, ref, "validation")
    io.publish(ref / "published_validation", {"assignments.parquet": A.iloc[1:]},
               {"reference_version": "v3", "guideline": {"version": "1.2"}})
    with pytest.raises(evaluate.PopulationError, match="missing"):
        pipeline.labeled_split(root, ref, "validation")

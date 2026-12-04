"""Serving identity/availability/configuration tests. No trained model or paid inference is synthesized."""

import copy
import json

import pytest

from trade_risk_event_clustering import encoder, inference, registry


def test_public_catalog_has_five_methods_and_explicit_missing_checkpoints():
    rows = {r["method"]: r for r in registry.catalog()}
    assert set(rows) == set(registry.METHODS) and len(rows) == 5
    assert rows["bge-finetuned"]["status"] == rows["hybrid-finetuned"]["status"] == "unavailable"
    assert rows["bge-pretrained"]["status"] == rows["full-llm"]["status"] == "configured"


def test_legacy_bge_config_keeps_verified_representation_and_algorithm(tmp_path):
    p = tmp_path / "old.json"
    old = {"algorithm": "online_best", "threshold": 0.75, "same_article": False, "k": 10, "variant": "desc"}
    p.write_text(json.dumps(old))
    cfg = registry.resolve("bge", p)
    assert cfg["method"] == "bge-pretrained" and registry.algorithm_config(cfg) == old
    assert cfg["encoder"]["fingerprint"] == encoder.fingerprint(None)


@pytest.mark.parametrize("name", ["bge-finetuned", "hybrid-finetuned"])
def test_unavailable_never_falls_back_to_pretrained(name):
    with pytest.raises(registry.Unavailable, match="unavailable"):
        registry.resolve(name)


@pytest.mark.parametrize("name", ["full-llm", "hybrid-pretrained"])
def test_llm_configuration_is_explicit_and_creates_no_live_client(tmp_path, name):
    from types import SimpleNamespace
    cfg = registry.resolve(name, seed=777)
    flat = registry.algorithm_config(cfg)
    assert flat["reconcile_window"] == 1000 and cfg["llm"]["seed"] == 777
    j = inference.make_judge(SimpleNamespace(live=False, cache=tmp_path, budget=0, seed=777), flat,
                             model_override=registry.judge_model(cfg))
    assert j.client is None and j.m["model"] == "gemini-3.8-flash" and j.m["max_output_tokens"] == 16384


def test_mismatched_method_and_bad_versions_are_rejected(tmp_path):
    p = tmp_path / "wrong.json"
    p.write_text(json.dumps(registry.default_config("full-llm")))
    with pytest.raises(ValueError, match="does not match"):
        registry.resolve("bge-pretrained", p)
    for version in ("", "../other", "bad/version"):
        with pytest.raises(ValueError, match="path-safe"):
            registry.resolve("bge-pretrained", model_version=version)


def test_bad_clustering_or_encoder_fingerprint_cannot_publish(tmp_path):
    cfg = registry.default_config("bge-pretrained")
    bad = copy.deepcopy(cfg)
    bad["clustering"]["threshold"] = 2
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(bad))
    with pytest.raises(ValueError, match="threshold"):
        registry.resolve("bge-pretrained", p)
    cfg["encoder"]["fingerprint"] = "incorrect-weights"
    p.write_text(json.dumps(cfg))
    with pytest.raises(ValueError, match="fingerprint"):
        registry.resolve("bge-pretrained", p)


def test_custom_llm_needs_explicit_cost_basis(tmp_path):
    cfg = registry.default_config("full-llm")
    cfg["llm"]["model"] = "other-explicit-model"
    p = tmp_path / "llm.json"
    p.write_text(json.dumps(cfg))
    with pytest.raises(ValueError, match="prices"):
        registry.resolve("full-llm", p)
    cfg["llm"]["price"] = {"input": 1.0, "output": 2.0}
    p.write_text(json.dumps(cfg))
    resolved = registry.resolve("full-llm", p)
    assert registry.judge_model(resolved)["price"] == cfg["llm"]["price"]

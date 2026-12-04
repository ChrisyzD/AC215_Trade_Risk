"""Experiment-level checks of experiments/validation_baselines. References here are SYNTHETIC (plumbing only, no scientific value)."""
import importlib.util
import json
import os
import random
from pathlib import Path

import pandas as pd
import pytest

from trade_risk_event_clustering_model import io

SCRIPTS = Path(__file__).resolve().parents[1] / "experiments" / "validation_baselines"
from trade_risk_event_clustering_model.paths import LEGACY_EXPERIMENTS
ROOT = LEGACY_EXPERIMENTS / "validation_baselines"
DATA = Path(os.environ.get("CLUSTERING_DATA_DIR", Path(__file__).resolve().parents[3] / "data" / "dev"))
pytestmark = pytest.mark.skipif(not (ROOT / "bge" / "runs").exists() or not (DATA / "events" / "identity_v2").exists(),
                                reason="frozen data or experiment runs absent")


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def synthetic_reference(tmp_path, name, seed):
    M, lk = io.mentions(DATA / "events" / "identity_v2", "validation")
    rnd = random.Random(seed)
    A = pd.DataFrame({"mention_id": [m["mention_id"] for m in M],
                      "reference_event_id": [f"syn-{rnd.randrange(300)}" for _ in M],
                      "validity": [rnd.choice(["valid"] * 20 + ["invalid"]) for _ in M],
                      "status": [rnd.choice(["agreed"] * 20 + ["unresolved"]) for _ in M], "partition": "validation"})
    io.publish(tmp_path / name / "published_validation", {"assignments.parquet": A},
               {"reference_version": "SYNTHETIC", "guideline": {"version": "x"}, "mentions_run": {"run_id": lk["mentions_run"]}})
    return tmp_path / name


def test_naming_is_descriptive():
    names = load("names", "scripts/names.py")
    assert names.bge_name("average", 0.75, False) == "average_linkage_threshold_0.750_same_article_allowed"
    assert names.bge_name("online_best", 0.7, True) == "online_best_link_threshold_0.700_same_article_blocked"


def test_all_114_bge_runs_cover_the_frozen_population():
    runs = list((ROOT / "bge" / "runs").glob("*/CURRENT.json"))
    assert len(runs) == 114
    hashes = set()
    for cur in runs:
        _, m = io.current(cur.parent)
        hashes.add(m["mention_ids_sha256"])
        assert m["method"] == "bge" and m["partition"] == "validation"
    assert hashes == {"5043655b337bb7be27478138377bc33b4633793060bcb7d9239f4699c9f27916"}


def test_hybrid_configs_differ_only_in_reject_lo():
    cfgs = [json.loads(p.read_text()) for p in sorted((ROOT / "policy_validation_v1" / "configs").glob("m3*_hybrid_*.json"))]
    assert len(cfgs) == 3
    assert {c.pop("reject_lo") for c in cfgs} == {0.65, 0.70, 0.75}
    assert all(c == cfgs[0] for c in cfgs)


def test_report_with_synthetic_references(tmp_path):
    ev = load("ev", "evaluation/evaluate_validation.py")
    opus, grok = synthetic_reference(tmp_path, "opus", 1), synthetic_reference(tmp_path, "grok", 2)
    out = tmp_path / "reports"
    ev.main(["--data", str(DATA), "--ref-opus", str(opus), "--ref-grok", str(grok), "--out", str(out)])
    rows = pd.read_csv(out / "validation_all_runs.csv")
    assert rows["B3_F1_mean"].between(0, 1).all()
    protocol = json.loads((out / "evaluation_protocol_and_coverage.json").read_text())
    assert protocol["jointly_eligible_evaluation_denominator"] < 663
    assert "status=unresolved" in protocol["excluded_opus"]


def test_report_without_references_leaves_scores_empty(tmp_path):
    ev = load("ev", "evaluation/evaluate_validation.py")
    ev.main(["--data", str(DATA), "--out", str(tmp_path)])
    rows = pd.read_csv(tmp_path / "validation_all_runs.csv")
    assert "B3_F1_mean" not in rows.columns and (rows["prediction_coverage"] == 1).all()


def policy_reference(tmp_path, name, seed, w=3):
    """SYNTHETIC reference-policy-v1 reference (explicit eligibility columns)."""
    M, lk = io.mentions(DATA / "events" / "identity_v2", "validation")
    rnd = random.Random(seed)
    status = [rnd.choice(["assigned"] * w + ["unresolved_contradiction", "excluded_invalid"]) for _ in M]
    A = pd.DataFrame({"mention_id": [m["mention_id"] for m in M],
                      "reference_event_id": [None if s != "assigned" else f"syn-{rnd.randrange(300)}" for s in status],
                      "validity": ["invalid" if s == "excluded_invalid" else "valid" for s in status], "status": status,
                      "reference_status": status, "primary_eligible": [s == "assigned" for s in status],
                      "lenient_eligible": [s == "assigned" for s in status], "partition": "validation"})
    ids = [m["mention_id"] for m in M]
    P = pd.DataFrame({"mention_a": ids[:3], "mention_b": ids[3:6], "constraint": ["must", "cannot", "must"], "directness": "direct",
                      "invalid_endpoint": False})
    io.publish(tmp_path / name / "published_validation", {"assignments.parquet": A, "pairs.parquet": P},
               {"reference_version": "SYNTHETIC", "guideline": {"version": "x"}, "mentions_run": {"run_id": lk["mentions_run"]},
                "policy_sha256": "x", "input_fingerprint": "x", "plan_sha256": "x"})
    return tmp_path / name


def test_policy_references_need_a_frozen_policy_before_any_score(tmp_path):
    ev = load("ev", "evaluation/evaluate_validation.py")
    opus, grok = policy_reference(tmp_path, "opus", 1), policy_reference(tmp_path, "grok", 2)
    with pytest.raises(SystemExit, match="freeze the evaluation policy"):
        ev.main(["--data", str(DATA), "--ref-opus", str(opus), "--ref-grok", str(grok), "--out", str(tmp_path / "r"),
                 "--policy", str(tmp_path / "missing.json")])


def test_eligibility_uses_the_reference_flag_not_the_legacy_status_rule():
    ev = load("ev", "evaluation/evaluate_validation.py")
    ok, why = ev.eligibility([{"mention_id": "a", "validity": "valid", "status": "silver", "primary_eligible": True,
                               "reference_status": "assigned"},
                              {"mention_id": "b", "validity": "valid", "status": "uncertain", "primary_eligible": False,
                               "reference_status": "unresolved_contradiction"}])
    assert ok == {"a": True, "b": False} and why == {"reference_status=unresolved_contradiction": 1}


def test_series_mode_scores_runs_with_a_frozen_policy(tmp_path):
    from trade_risk_event_clustering_model import cli
    vec = ROOT / "artifacts" / "embeddings" / "validation.bge-small-desc.npz"
    if not vec.exists():
        pytest.skip("validation vectors absent")
    ev, fz = load("ev", "evaluation/evaluate_validation.py"), load("fz", "evaluation/freeze_evaluation_policy.py")
    opus, grok = policy_reference(tmp_path, "opus", 1, 12), policy_reference(tmp_path, "grok", 2, 12)
    policy = tmp_path / "policy.json"
    fz.main(["--data", str(DATA), "--ref-opus", str(opus), "--ref-grok", str(grok), "--out", str(policy)])
    series = tmp_path / "series"
    (series).mkdir()
    (series / "experiment.json").write_text(json.dumps({"runs": [{"label": "m2_bge"}]}))
    cfg = tmp_path / "bge.json"
    cfg.write_text(json.dumps({"algorithm": "online_best", "threshold": 0.75, "same_article": False, "k": 10, "variant": "desc"}))
    cli.main(["--data", str(DATA), "cluster", "--method", "bge", "--partition", "validation", "--config", str(cfg), "--vectors", str(vec),
              "--out", str(series / "runs" / "m2_bge"), "--experiment-id", "t"])
    ev.main(["--data", str(DATA), "--root", str(series), "--series", "--ref-opus", str(opus), "--ref-grok", str(grok), "--policy", str(policy)])
    res = json.loads((series / "reports" / "comparison.json").read_text())
    row = res["runs"][0]
    assert row["status"] == "completed" and row["n_evaluated_mentions"] == res["protocol"]["reference_coverage"]["common_eligible"]
    assert 0 <= row["B3_F1_opus"] <= 1 and row["n_clusters"] > 1 and row["llm_api_requests"] == 0
    assert "git_commit" in row     # None inside the container image, which has no git checkout
    assert 0 <= res["protocol"]["opus_vs_grok_agreement"]["B3_F1"] <= 1
    assert "Opus P" in (series / "reports" / "tables.md").read_text()

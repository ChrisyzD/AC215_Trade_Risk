import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from trade_risk_event_clustering_model import io, select, training_data


def _run(d, name, df, **m):
    p = io.publish(d, {name: df}, m)
    return json.loads((p / "manifest.json").read_text())["run_id"]


@pytest.fixture
def root(tmp_path):
    ids = [f"a{i}:m00" for i in range(4)]
    D = pd.DataFrame({"mention_id": ids, "article_id": [f"a{i}" for i in range(4)], "mention_index": 0,
                      "crawl_time": [f"2026-10-0{i + 1}" for i in range(4)], "day": "d", "in_s1": False, "title": "t",
                      "partition": ["train", "train", "validation", "test"], "source_name": "s", "page_date": None,
                      "description": "x", "modality": "actual", "is_primary": True, "event_date": None,
                      "effective_date": None, "gkg_record_id": "g"})
    rid = _run(tmp_path / "mentions", "mentions.parquet", D)
    _run(tmp_path / "passages", "passages.parquet", pd.DataFrame({"mention_id": ids, "passages": [["p"]] * 4}), mentions_run=rid)
    return tmp_path


def test_mentions_are_read_by_partition_and_tampering_is_refused(root):
    M, lk = io.mentions(root, "train")
    assert [m["mention_id"] for m in M] == ["a0:m00", "a1:m00"] and M[0]["evidence"] == ["p"]
    assert lk["mention_ids_sha256"] == hashlib.sha256(b"a0:m00\na1:m00").hexdigest()
    with pytest.raises(SystemExit):
        io.mentions(root, "dev")
    f = next((root / "mentions" / "runs").glob("*/mentions.parquet"))
    f.write_bytes(f.read_bytes() + b"x")
    with pytest.raises(SystemExit, match="does not match"):
        io.mentions(root, "train")


def test_the_test_reference_is_sealed(tmp_path):
    A = pd.DataFrame([{"mention_id": "m", "reference_event_id": "e", "validity": "valid", "status": "agreed", "partition": "test"}])
    io.publish(tmp_path / "published_test", {"assignments.parquet": A}, {"reference_version": "v", "guideline": {"version": "g"}})
    with pytest.raises(SystemExit, match="sealed"):
        io.reference(tmp_path, "test")
    with pytest.raises(SystemExit, match="sealed"):
        io.pairs(tmp_path, "test")
    assert io.reference(tmp_path, "test", unseal_test=True)[0][0]["mention_id"] == "m"


def test_vectors_must_cover_the_mentions(tmp_path):
    np.savez(tmp_path / "v.npz", ids=np.array(["b", "a"]), vectors=np.eye(2, dtype="float32"))
    assert io.vectors(tmp_path / "v.npz", ["a", "b"]).tolist() == [[0, 1], [1, 0]]
    with pytest.raises(SystemExit, match="no vector"):
        io.vectors(tmp_path / "v.npz", ["a", "c"])
    np.savez(tmp_path / "w.npz", ids=np.array(["a"]), vectors=2 * np.ones((1, 2)))
    with pytest.raises(SystemExit, match="normalised"):
        io.vectors(tmp_path / "w.npz", ["a"])


def ref_rows():
    r = lambda m, e, v="valid", s="agreed": {"mention_id": m, "reference_event_id": e, "validity": v, "status": s}  # noqa: E731
    return [r("a", "1"), r("b", "1"), r("c", "1"), r("d", "2"), r("e", "2", "invalid"), r("f", "3", s="unresolved"), r("g", "4")]


ART = {"a": "A", "b": "A", "c": "C", "d": "D", "e": "E", "f": "F", "g": "G"}


def test_training_report_counts_only_settled_cross_article_pairs():
    P = pd.DataFrame([("a", "d", "DIFFERENT", "RELATED_EVENT"), ("a", "g", "DIFFERENT", "SAME_TOPIC"),
                      ("a", "f", "DIFFERENT", "RELATED_EVENT"), ("d", "g", "CONTESTED", None), ("c", "g", "DIFFERENT", "UNRELATED"),
                      ("a", "c", "DIFFERENT", "RELATED_EVENT")], columns=["mention_a", "mention_b", "decision", "relation"])
    r = training_data.report(ref_rows(), P, ART)
    assert (r["events"], r["multi_article_events"], r["cross_article_positive_pairs"]) == (3, 1, 2)      # a-b share an article
    assert r["hard_negatives"] == {"RELATED_EVENT": 1, "SAME_TOPIC": 1} and r["contested_pairs_not_used"] == 1
    assert r["excluded"] == {"invalid": 1, "unresolved": 1} and not r["gate"]["passed"]


def test_positives_are_capped_and_spread():
    ref = [{"mention_id": f"m{i:02d}", "reference_event_id": "big", "validity": "valid", "status": "agreed"} for i in range(30)]
    art = {f"m{i:02d}": str(i) for i in range(30)}
    p = training_data.positives(ref, art, per_event=10)
    assert len(p) == 10 and len({m for a, b, _ in p for m in (a, b)}) == 20


def test_hard_negatives_require_dual_agreement_and_valid_mentions():
    ref = ref_rows() + [{"mention_id": "h", "reference_event_id": "5", "validity": "ambiguous", "status": "agreed"}]
    P = pd.DataFrame([
        ("a", "d", "DIFFERENT", "RELATED_EVENT", "RELATED_EVENT", None),
        ("a", "g", "DIFFERENT", "RELATED_EVENT", "RELATED_EVENT", "SAME_TOPIC"),
        ("a", "h", "DIFFERENT", "RELATED_EVENT", "RELATED_EVENT", "RELATED_EVENT"),
        ("d", "g", "DIFFERENT", "SAME_TOPIC", "SAME_TOPIC", "SAME_TOPIC"),
    ], columns=["mention_a", "mention_b", "decision", "relation", "vote_opus", "vote_grok"])
    assert training_data.hard_negatives(ref, P) == [("d", "g", "SAME_TOPIC")]


def test_choose_shares_the_algorithm_and_keeps_own_thresholds():
    rng = np.random.default_rng(0)
    cs = rng.normal(size=(6, 16))
    X1 = np.repeat(cs, 4, axis=0) + 0.3 * rng.normal(size=(24, 16))
    X2 = np.repeat(cs, 4, axis=0) + 1.0 * rng.normal(size=(24, 16))
    X1, X2 = (x / np.linalg.norm(x, axis=1, keepdims=True) for x in (X1, X2))
    M = [{"mention_id": f"m{i:02d}", "article_id": f"a{i}", "mention_index": 0, "crawl_time": f"{i:03d}"} for i in range(24)]
    ref = [{"mention_id": f"m{i:02d}", "reference_event_id": str(i // 4), "validity": "valid"} for i in range(24)]
    c = select.choose({"bge": select.sweep(M, X1, ref, "bge"), "finetuned_bge": select.sweep(M, X2, ref, "finetuned_bge")})
    assert c["bge"]["algorithm"] == c["finetuned_bge"]["algorithm"] and c["bge"]["same_article"] == c["finetuned_bge"]["same_article"]
    assert c["bge"]["b3_f1"] > 0.95 >= 0 and c["bge"]["threshold"] != c["finetuned_bge"]["threshold"]

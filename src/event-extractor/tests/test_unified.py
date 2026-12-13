# ruff: noqa: F811  the imported fixture runs_dirs is a test parameter by design
"""The unified event-mention table (unified.py): policy rows are their extract-v2 rows unchanged, disruption rows add
their fields, the event type comes from the run, and the table refuses repeated ids and edited content. With the local
data folder, the frozen policy mentions and every reference annotation file are checked against it (read only)."""

import json
import os
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import pytest
from test_disruption import answer, dev
from test_event_extraction import FakeClient, go, ids, runs_dirs  # noqa: F401  fixtures used by name

from trade_risk_event_extractor import config, extractrun, runs, schema, unified

POL = json.dumps({"events": [{"description": "Officials announced the first measure on October 10, 2026.",
                              "salience_score": 3, "is_primary": True, "evidence_confidence": "high",
                              "modality": "actual", "event_date": None, "event_date_text": None,
                              "effective_date": None, "effective_date_text": None, "supporting_chunks": ["C0"]}],
                  "no_event_reason": None})


@pytest.fixture
def two_runs(runs_dirs, tmp_path):
    ds, tx, A = runs_dirs
    sel = ids(A, "g0001", "g0002")
    t = [A.loc[g, "title"] for g in ("g0001", "g0002")]
    go(runs_dirs, tmp_path, FakeClient({t[0]: [POL], t[1]: [POL]}), mode="ids", ids=sel, allow_live=True)
    extractrun.run(mode="ids", ids=sel, allow_live=True, dataset_dir=ds, text_dir=tx, out_dir=tmp_path / "dis",
                   cache_dir=tmp_path / "cache", client_factory=lambda: FakeClient({t[0]: [answer(dev())],
                                                                                   t[1]: [answer(reason="none")]}),
                   sleep=lambda s: None, scope="disruption")
    return runs.current(tmp_path / "llm")[0], runs.current(tmp_path / "dis")[0]


def test_policy_rows_are_the_runs_rows_unchanged(two_runs):
    p, d = two_runs
    U = unified.unify([p, d])
    M = pd.read_parquet(p / "event_mentions.parquet").rename(columns={"event_mention_id": "mention_id"})
    P = U[U["event_type"] == "policy"].set_index("mention_id")
    for c in M.columns:
        if c != "mention_id":
            assert [unified._plain(v) for v in P.loc[M["mention_id"], c]] == [unified._plain(v) for v in M[c]], c
    assert P[unified.DISRUPTION_COLUMNS].isna().all().all()
    D = U[U["event_type"] == "disruption"]
    assert D["mention_id"].str.endswith(":d00").all() and list(D["disruption_type"]) == ["strike"]
    assert set(U["extraction_run"]) == {json.loads((x / "manifest.json").read_text())["run_id"] for x in (p, d)}


def test_publish_writes_one_checked_run_and_keeps_it(two_runs, tmp_path):
    m = unified.publish(list(two_runs), tmp_path / "mentions")
    d, cur = runs.current(tmp_path / "mentions")
    assert pq.read_schema(d / "event_mentions.parquet").equals(schema.EVENT_MENTIONS)
    assert cur["counts"]["by_type"] == {"policy": 2, "disruption": 1}
    assert [s["event_type"] for s in cur["sources"]] == ["policy", "disruption"]
    assert unified.publish(list(two_runs), tmp_path / "mentions")["kept"] and m["run_id"] == cur["run_id"]


def test_repeated_ids_and_edited_content_are_refused(two_runs, tmp_path):
    p, _ = two_runs
    with pytest.raises(SystemExit, match="more than one row"):
        unified.unify([p, p])
    U = unified.from_run(p)
    r = U.iloc[0].to_dict()
    assert unified.content_sha(r, "policy") == r["content_sha256"]
    assert unified.content_sha(r | {"description": r["description"] + "!"}, "policy") != r["content_sha256"]


def test_a_run_without_a_known_type_is_refused():
    with pytest.raises(SystemExit, match="unknown event type"):
        unified.run_type({"run_id": "x", "settings": {"prompt_version": "extract-v1"}})
    with pytest.raises(SystemExit, match="scope disruption with prompt extract-v2"):
        unified.run_type({"run_id": "x", "settings": {"scope": "disruption", "prompt_version": "extract-v2"}})


LOCAL = Path(os.environ.get("EXTRACTOR_LOCAL_DATA") or config.REPO_ROOT / "data" / "dev")
MENTIONS = LOCAL / "events/identity_v2/mentions"


@pytest.mark.skipif(not (MENTIONS / "CURRENT.json").exists(), reason="no local data")
def test_frozen_policy_mentions_and_reference_annotations_are_preserved(monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", LOCAL)             # runs made in containers name their inputs /data/...
    d, _ = runs.current(MENTIONS)
    r = unified.check_frozen(d, LOCAL / "events", LOCAL / "events/identity_v2/reference")
    assert r["ok"], r
    assert r["frozen_mentions"] == r["matched"] == 1803 and r["n_missing"] == 0
    assert not any(r["field_differences"].values()) and all(r["source_manifests_match_pins"].values())
    assert {"title", "source_name", "crawl_time"} <= set(r["field_differences"])
    assert r["prompt_sha256"] == ["c96251d8abc252050afca78e79b6cfdd82b19e2fabf50c55173e076f6aff6676"]
    assert r["reference_files"] and all(v["not_in_frozen"] == 0 for v in r["reference_files"].values())
    # the v3 exports mix Policy and Disruption; their Disruption ids are checked in test_frozen_datasets
    assert any(v["other_scope_ids"] for v in r["reference_files"].values())


def test_only_policy_ids_are_held_to_the_frozen_policy_table():
    assert unified._is_policy_id("abc123:m00") and unified._is_policy_id("a:b:m12")
    assert not any(map(unified._is_policy_id, ("abc123:d00", "abc123:m", "abc123:mx1", "abc123")))


def test_policy_rows_can_be_limited_to_a_frozen_table(two_runs, tmp_path):
    p, d = two_runs
    U = unified.unify([p, d])
    pol = U[U["event_type"] == "policy"]
    m = unified.publish([p, d], tmp_path / "um", policy_frozen=_frozen_with(tmp_path / "f1", list(pol["mention_id"][:1])))
    assert m["counts"]["by_type"] == {"policy": 1, "disruption": 1} and m["policy_frozen"]["policy_rows_dropped"] == 1
    with pytest.raises(SystemExit, match="not in the policy runs"):
        unified.restrict_policy(U, _frozen_with(tmp_path / "f2", ["nope:m00"]))


def _frozen_with(root, ids):
    rid = runs.new_run_id()
    tmp = runs.begin(root, rid)
    pd.DataFrame({"mention_id": ids}).to_parquet(tmp / "mentions.parquet")
    runs.publish(root, tmp, {"run_id": rid, "outputs": {"mentions.parquet": {
        "rows": len(ids), "sha256": runs.sha256(tmp / "mentions.parquet")}}})
    return runs.run_dir(root, rid)

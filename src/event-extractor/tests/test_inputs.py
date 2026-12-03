"""inputs.py (moved from trade_risk_processor.policy_input), offline: tiers, scopes and reason codes of both input
versions from a layer-3 day on disk (layer3_fixture), the full text from the fetch log matching what layer 3 judged,
lineage, kept runs; and, with the local data folder, policy-input-v1 rebuilt from the real layer-3 runs equal to the
policy input the frozen mentions came from. No network."""

import hashlib
import os
from pathlib import Path

import pandas as pd
import pytest

import layer3_fixture as L3
from trade_risk_event_extractor import config, extractrun, inputs, l3input, runs

TRADE, TALKS, PORT, STORM, OIL, GRAIN, GARBLED, ERROR = L3.ROWS


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "LAYER3_DIR", tmp_path / "processed/layer3")
    L3.write(tmp_path)
    return tmp_path


def _run(data, version):
    m = inputs.main(L3.MON, version=version)
    d, _ = runs.current(inputs.default_dir(version) / L3.MON)
    return {"m": m, "I": pd.read_parquet(d / "input.parquet"), "E": pd.read_parquet(d / "excluded.parquet")}


def test_policy_input_v1_tiers_and_reason_codes(data):
    b = _run(data, "policy-input-v1")
    assert dict(zip(b["I"]["title"], b["I"]["tier"])) == {TRADE: "A_core", TALKS: "B_adjacent",
                                                          PORT: "C_rescue_audit"}       # the pool of one is sampled
    E = b["E"].set_index("title")["reason"].to_dict()
    assert E == {STORM: "borderline_disruption", OIL: "label_none", GRAIN: "gkg_card_only",
                 GARBLED: "text_not_ok", ERROR: "judge_error"}       # text_not_ok: a numpy False, once misread
    assert "scope" not in b["I"] and len(b["I"]) + len(b["E"]) == len(L3.ROWS)
    c = b["m"]["counts"]
    assert c["by_tier"] == {"A_core": 1, "B_adjacent": 1, "C_rescue_audit": 1} and c["rescue_pool"] == 1
    assert b["m"]["rules"]["C_rescue_audit"].startswith("relevant & disruption, sample 15 seed 215")
    assert b["m"]["builder"]["module"] == "trade_risk_event_extractor.inputs" and b["m"]["version"] == "policy-input-v1"


def test_event_input_v1_routes_both_types(data):
    b = _run(data, "event-input-v1")
    I = b["I"].set_index("title")
    assert I["tier"].to_dict() == {TRADE: "A_core", TALKS: "B_adjacent", PORT: "D_core", STORM: "E_adjacent"}
    assert I["scope"].to_dict() == {TRADE: "policy", TALKS: "policy", PORT: "disruption", STORM: "disruption"}
    assert I.at[PORT, "l3_disruption_type"] == "route_or_port_closure" and I.at[PORT, "l3_place"] == "Rotterdam"
    assert I.at[TRADE, "l3_instrument"] == "tariff"
    assert set(b["E"]["reason"]) == {"label_none", "gkg_card_only", "text_not_ok", "judge_error"}
    c = b["m"]["counts"]
    assert c["by_scope"] == {"policy": 2, "disruption": 2} and "rescue_pool" not in c
    assert c["relevant_disruption_excluded"] == {} and c["relevant_policy_excluded"] == {"gkg_card_only": 1,
                                                                                         "text_not_ok": 1}


def test_event_input_policy_rows_equal_policy_input_v1(data):
    """A and B rows: the same articles with the same values as policy-input-v1 (the frozen policy input)."""
    v1 = _run(data, "policy-input-v1")["I"]
    ev = _run(data, "event-input-v1")["I"]
    a = v1[v1["tier"].isin(["A_core", "B_adjacent"])].reset_index(drop=True)
    b = ev[ev["tier"].isin(["A_core", "B_adjacent"])][a.columns].reset_index(drop=True)
    pd.testing.assert_frame_equal(a, b)


def test_text_is_the_judged_fetch_and_lineage_is_recorded(data):
    b = _run(data, "event-input-v1")
    for r in b["I"].itertuples():
        assert r.text and hashlib.sha256(r.text.encode()).hexdigest() == r.text_sha256_full
        assert hashlib.sha256(r.text[:L3.CAP].encode()).hexdigest() == r.sent_sha256 and r.text_matches_judged
        assert r.text_chars_full > L3.CAP
    d3, m3 = runs.current(config.LAYER3_DIR / L3.MON)
    m = b["m"]
    assert m["layer3"]["run_id"] == m3["run_id"] and m["layer3"]["manifest_sha256"] == runs.sha256(d3 / runs.MANIFEST)
    assert m["rules"]["text"].endswith(f"first {L3.CAP} chars hash == judged text")


def test_same_inputs_keep_the_run(data):
    first = _run(data, "event-input-v1")["m"]
    again = inputs.main(L3.MON, version="event-input-v1")
    assert again["kept"] and again["run_id"] == first["run_id"]
    assert len(runs.history(inputs.default_dir("event-input-v1") / L3.MON)) == 1


def test_a_text_that_is_not_what_layer3_judged_is_refused(data):
    log = next((config.LAYER3_DIR / "text").glob("*/*.jsonl"))
    log.write_text(log.read_text().replace("officials00", "officialsXX", 1))
    with pytest.raises(SystemExit, match="does not match the text layer 3 judged"):
        inputs.main(L3.MON, version="event-input-v1")


def test_event_input_becomes_dataset_and_fulltext_runs_with_scopes(data, tmp_path):
    inputs.main(L3.MON, version="event-input-v1")
    m = l3input.make(L3.MON, policy_dir=inputs.default_dir("event-input-v1"), root=tmp_path / "l3_event",
                     gold_dir=tmp_path / "no_gold", input_version="event-input-v1")
    assert m["dataset"]["dataset"] == "l3_event" and m["dataset"]["version"] == "l3-input-v2"
    assert m["counts"]["by_tier"] == {"A_core": 1, "B_adjacent": 1, "D_core": 1, "E_adjacent": 1}
    out = l3input.dirs(L3.MON, tmp_path / "l3_event", "event-input-v1")
    dd, _ = runs.current(out["dataset"])
    X = pd.read_parquet(dd / "l3_context.parquet").set_index("tier")
    assert X["scope"].to_dict() == {"A_core": "policy", "B_adjacent": "policy", "D_core": "disruption",
                                    "E_adjacent": "disruption"}
    assert X.at["D_core", "l3_disruption_type"] == "route_or_port_closure"
    A = pd.read_parquet(dd / "articles.parquet")
    assert A["source_file"].str.startswith(f"event_input/{L3.MON}/").all() and (A["sample_weight"] == 1.0).all()
    data_ = extractrun.load(out["dataset"], out["text"])
    assert set(extractrun.eligibility(data_["A"])) == {"eligible"}
    with pytest.raises(SystemExit, match="is event-input-v1, not policy-input-v1"):
        l3input.make(L3.MON, policy_dir=inputs.default_dir("event-input-v1"), root=tmp_path / "x",
                     gold_dir=tmp_path / "no_gold")


def test_processor_alias_path_still_runs_policy_input_v1():
    assert inputs.VERSION == "policy-input-v1"          # trade_risk_processor.policy_input's main() default


# ---------------------------------------------------------------- local data (skipped without it)

LOCAL = Path(os.environ.get("EXTRACTOR_LOCAL_DATA") or config.REPO_ROOT / "data" / "dev")


@pytest.mark.skipif(not (LOCAL / "events/policy_input/20261012/CURRENT.json").exists(), reason="no local data")
def test_real_layer3_rebuilds_the_frozen_policy_input(tmp_path, monkeypatch):
    """policy-input-v1 from the real 20261012 layer-3 run, written to tmp: the same rows and values as the selected
    policy-input run the frozen policy mentions were extracted from. Reads the local data folder only."""
    monkeypatch.setattr(config, "DATA_DIR", LOCAL)
    monkeypatch.setattr(config, "LAYER3_DIR", LOCAL / "processed/layer3")
    m = inputs.main("20261012", out_dir=tmp_path, version="policy-input-v1")
    new = pd.read_parquet(runs.run_dir(tmp_path / "20261012", m["run_id"]) / "input.parquet")
    d, old_m = runs.current(LOCAL / "events/policy_input/20261012")
    old = pd.read_parquet(d / "input.parquet")
    pd.testing.assert_frame_equal(new, old)
    assert m["counts"] == old_m["counts"] and m["layer3"] == old_m["layer3"]

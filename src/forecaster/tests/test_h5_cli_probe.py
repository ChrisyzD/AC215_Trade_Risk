import json
from datetime import date

import pandas as pd

from trade_risk_forecaster import cli, cutoff_probe, gemini, h5
from trade_risk_forecaster.cutoff_probe import Order


def _registry(tmp_path):
    ts = lambda d: pd.Timestamp(d, tz="UTC")  # noqa: E731
    pd.DataFrame([
        {"candidate_id": "A", "kind": "action", "status": "scheduled_effective"},
        {"candidate_id": "X", "kind": "exclusion", "status": "exclusion_process"},
    ]).to_parquet(tmp_path / "candidates.parquet")
    pd.DataFrame([
        {"candidate_id": "A", "document_number": "1", "stage": "proposed", "date": "2019-01-07", "available_at": ts("2019-01-07"), "rule": "r", "evidence": ""},
        {"candidate_id": "A", "document_number": "2", "stage": "final", "date": "2019-03-04", "available_at": ts("2019-03-04"), "rule": "r", "evidence": ""},
        {"candidate_id": "A", "document_number": "2", "stage": "scheduled_effective", "date": "2019-03-25", "available_at": ts("2019-03-04"), "rule": "r", "evidence": ""},
        {"candidate_id": "X", "document_number": "3", "stage": "exclusion", "date": "2019-05-01", "available_at": ts("2019-05-01"), "rule": "r", "evidence": ""},
    ]).to_parquet(tmp_path / "stage_events.parquet")
    return tmp_path


def test_h5_durations(tmp_path):
    d = h5.durations(_registry(tmp_path))
    assert list(d.index) == ["A"]
    row = d.loc["A"]
    assert row["days_proposed_to_final"] == 56 and row["days_final_to_effective"] == 21
    assert row["days_to_scheduled_effective"] == 77
    s = h5.summary(d)
    assert set(s["interval"]) >= {"days_to_final", "days_final_to_effective"}


def test_baselines_run(tmp_path):
    from trade_risk_forecaster import baselines
    out = baselines.run(_registry(tmp_path))
    assert out["candidates"] == 1 and out["rows"] > 0 and "provisional" in out["settlement"]


def test_probe_run_with_fake_model(monkeypatch, tmp_path):
    orders = [Order(14000 + i, f"T{i}", date(2025, 1, 2 + i)) for i in range(6)]
    monkeypatch.setattr(cutoff_probe, "fetch_orders", lambda start, end: orders)
    answers = iter(['{"answer": "A"}', "garbage"] * 10)

    def fake_generate(model, prompt, schema=None):
        return gemini.Call(model, "v1", "vertex", "MINIMAL", next(answers), 10, 2, 0)

    monkeypatch.setattr(gemini, "generate", fake_generate)
    summary = cutoff_probe.run("m", date(2025, 1, 1), date(2025, 2, 28), 4, tmp_path)
    assert summary["questions"] == 4 and summary["model_versions"] == ["v1"]
    assert summary["blocks"]["2025-01"]["n"] == 4 and summary["tokens"]["prompt"] == 40
    raw = [json.loads(line) for line in (tmp_path / "raw_m.jsonl").read_text().splitlines()]
    assert len(raw) == 4 and {"number", "block", "answer", "got", "model_version"} <= set(raw[0])


def test_cli_cutoff_probe(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cutoff_probe, "run", lambda *a: {"model": a[0], "measured_cutoff": "2025-01"})
    assert cli.main(["cutoff-probe", "--model", "m", "--out", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["model"] == "m"

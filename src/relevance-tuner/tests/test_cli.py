"""The tuner's file-to-file steps on a fake processor output: layer 3's selected run of two days -> events.jsonl ->
pairs.jsonl -> the export the API serves. No model call, no network."""

import gzip
import json

import pandas as pd
import pytest

from trade_risk_tuning import cli, config, events, prompts
from trade_risk_tuning.schema import Event, Good, Profile

DAYS = ("20260921", "20260922")


def _day(processed, day, rows):
    """One day as the processor leaves it: layer 3's CURRENT.json, its run with judgments.parquet and a manifest
    that names the layer-1 run holding the titles."""
    l1 = processed / "layer1" / day / "runs" / "r1"
    l3 = processed / "layer3" / day / "runs" / "r3"
    l1.mkdir(parents=True)
    l3.mkdir(parents=True)
    t = pd.Timestamp(day, tz="UTC")
    J = pd.DataFrame([{"GKGRECORDID": f"{day}-{i}", "dkey": r.get("dkey", f"k-{day}-{i}"),
                       "crawl_time": t + pd.Timedelta(hours=i), "judge_status": "ok", "label": r["label"],
                       "category": r["category"], "summary": r.get("summary"), "sectors": r.get("sectors", []),
                       "implementers": r.get("implementers", []), "affected": r.get("affected", []),
                       "hs_codes": [], "disruption_countries": r.get("disruption_countries", []),
                       "instrument": r.get("instrument"), "direction": None, "stage": r.get("stage"),
                       "products": None, "effective_date": None, "measure_name": None,
                       "disruption_type": r.get("disruption_type"), "place": None, "chokepoint": None,
                       "disruption_status": None} for i, r in enumerate(rows)])
    J.to_parquet(l3 / "judgments.parquet", index=False)
    pd.DataFrame([{"GKGRECORDID": f"{day}-{i}", "title": r["title"], "SourceCommonName": "reuters.com",
                   "DocumentIdentifier": f"https://r/{day}/{i}"} for i, r in enumerate(rows)]
                 ).to_parquet(l1 / "articles.parquet", index=False)
    (l3 / "manifest.json").write_text(json.dumps({"layer1": {"path": f"processed/layer1/{day}/runs/r1"}}))
    (processed / "layer3" / day / "CURRENT.json").write_text(json.dumps({"run_id": "r3"}))


@pytest.fixture
def work(tmp_path, monkeypatch):
    processed = tmp_path / "processed"
    monkeypatch.setattr(config, "PROCESSED", processed)
    monkeypatch.setattr(config, "WORK", tmp_path / "work")
    _day(processed, DAYS[0], [
        {"title": "US duties on aluminium extrusions", "label": "relevant", "category": "policy",
         "summary": "The US set duties.", "implementers": ["US"], "affected": ["VN"], "instrument": "trade_defence",
         "stage": "passed", "sectors": ["metals"], "dkey": "duties"},
        {"title": "Local bakery wins award", "label": "none", "category": "none"},
        {"title": "Port strike in Montreal", "label": "borderline", "category": "disruption",
         "disruption_type": "strike", "disruption_countries": ["CA"]}])
    _day(processed, DAYS[1], [
        {"title": "US duties on aluminium extrusions, again", "label": "relevant", "category": "policy",
         "dkey": "duties"},                                   # the same story a day later: kept with its first day
        {"title": "EU opens a safeguard probe", "label": "relevant", "category": "policy", "implementers": ["EU"]}])
    return tmp_path


def test_events_reads_each_days_selected_run_once_per_story(work, capsys):
    cli.main(["events", *DAYS])
    out = json.loads(capsys.readouterr().out)
    assert out == {"events": 3, "by_day": {DAYS[0]: {"policy": 1, "disruption": 1}, DAYS[1]: {"policy": 1, "disruption": 0}}}
    evs = cli.read_jsonl(cli.W("events.jsonl"), Event)
    assert [e.title for e in evs] == ["US duties on aluminium extrusions", "Port strike in Montreal",
                                      "EU opens a safeguard probe"]
    assert evs[0].source == "reuters.com" and evs[0].url == f"https://r/{DAYS[0]}/0" and evs[0].stage == "passed"
    assert events.day_frame("20260923").empty                # a day layer 3 has not run: no rows, no error


def test_pairs_and_the_export_follow_from_the_events(work, capsys):
    cli.main(["events", *DAYS])
    cli.write_jsonl(cli.W("profiles.jsonl"), [Profile(
        id="u0001", text="we import aluminium extrusions from vietnam", role="importer", home="US",
        goods=[Good(label="aluminium extrusions", hs="7604")], partners=["VN"], sectors=["metals"])])
    capsys.readouterr()
    cli.main(["pairs"])
    p = json.loads(capsys.readouterr().out)
    assert p["events"] == 3 and p["profiles"] == 1 and p["pairs"] == sum(p["by_reason"].values()) >= 1

    out = work / "stories.jsonl.gz"
    cli.main(["export", "--days", "1", "--out", str(out)])
    assert json.loads(capsys.readouterr().out) == {"stories": 1, "days": [DAYS[1]], "out": str(out)}
    with gzip.open(out, "rt") as fh:
        head, story = (json.loads(x) for x in fh)
    assert head["meta"]["student_system"] == prompts.STUDENT_SYSTEM and head["meta"]["days"] == [DAYS[1]]
    assert story["title"] == "EU opens a safeguard probe" and story["countries"] == ["EU"]
    assert story["card"] == events.render(cli.read_jsonl(cli.W("events.jsonl"), Event)[2])
    assert story["card"].splitlines()[0] == "Title: EU opens a safeguard probe" and "Implemented by: EU" in story["card"]


def test_a_step_names_the_step_that_must_run_first(work, monkeypatch):
    monkeypatch.setattr(config, "TUNED_ENDPOINT", None)
    with pytest.raises(SystemExit, match="run the step that writes it first"):
        cli.main(["pairs"])
    assert cli.days_between("20260930", "20261002") == ["20260930", "20261001", "20261002"]
    with pytest.raises(SystemExit, match="TUNER_ENDPOINT"):
        cli.student("tuned")
    assert cli.student("base")[1] == prompts.STUDENT_SYSTEM and cli.student("base_guideline")[1] == prompts.TEACHER_SYSTEM

"""Immutable runs of layer 1 and layer 2 on synthetic batches and a fake Jev: one folder per run, CURRENT.json, reuse
of an unchanged run, failed runs that change nothing, layer 1 -> layer 2 lineage and the week's consistency."""

import json
import shutil
import sys

import pandas as pd
import pytest

from test_layer2 import BROKEN, GRAIN, MON, PORT, TRADE, TUE, FakeJev, _batch, _day
from trade_risk_processor import cli, config, runs, steps, steps_layer2
from trade_risk_processor.jev_lab import client

NEW = "Tariffs on aluminium imports rise"   # a story that reaches Monday in a backfilled batch


@pytest.fixture
def clean(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "CLEAN_DIR", tmp_path / "clean/gkg")
    monkeypatch.setattr(config, "OUT_DIR", tmp_path / "processed/layer1")
    monkeypatch.setattr(config, "OUT2_DIR", tmp_path / "processed/layer2")
    monkeypatch.setattr(config, "BATCH_MINUTES", 720)
    monkeypatch.setattr(config, "JEV_RETRY_WAIT_S", 0.0)
    (tmp_path / "clean/gkg").mkdir(parents=True)
    return tmp_path / "clean/gkg"


def _week(clean):
    _day(clean, MON, [(TRADE, "a.com"), (PORT, "c.com")])
    _day(clean, TUE, [(GRAIN, "d.com")])


def _pointer(day_dir):
    return json.loads((day_dir / runs.CURRENT).read_text())


def _no_partials(day_dir):
    return not list((day_dir / "runs").glob(".*")) if (day_dir / "runs").exists() else True


def test_first_run_writes_a_run_folder_and_selects_it(clean):
    _week(clean)
    m1 = steps.run_day(MON)
    m2 = steps_layer2.run_day(MON, call=FakeJev())
    for day_dir, m, out in ((steps.day_dir(MON), m1, "articles.parquet"),
                            (steps_layer2.day_dir(MON), m2, "scores.parquet")):
        d = runs.run_dir(day_dir, m["run_id"])
        assert sorted(p.name for p in day_dir.iterdir()) == [runs.CURRENT, "runs"]   # nothing outside the runs
        assert sorted(p.name for p in d.iterdir()) == sorted(["manifest.json", out])
        cur = _pointer(day_dir)
        assert set(cur) == {"run_id", "manifest_sha256", "updated_at"} and cur["run_id"] == m["run_id"]
        assert cur["manifest_sha256"] == runs.sha256(d / "manifest.json")
        assert json.loads((d / "manifest.json").read_text()) == m and m["input_fingerprint"]
        assert runs.history(day_dir) == [m["run_id"]] and _no_partials(day_dir)


def test_layer2_names_the_layer1_run_it_read(clean):
    _week(clean)
    m1 = steps.run_day(MON)
    m2 = steps_layer2.run_day(MON, call=FakeJev())
    d1 = runs.run_dir(steps.day_dir(MON), m1["run_id"])
    assert m2["layer1"] == {"day": MON, "run_id": m1["run_id"], "path": f"processed/layer1/{MON}/runs/{m1['run_id']}",
                            "manifest_sha256": runs.sha256(d1 / "manifest.json"),
                            "articles_sha256": m1["outputs"]["articles.parquet"]["sha256"], "articles": 2}
    assert (config.DATA_DIR / m2["layer1"]["path"] / "articles.parquet").exists()


def test_an_unchanged_rerun_keeps_the_selected_run(clean):
    _week(clean)
    m1, jev = steps.run_day(MON), FakeJev()
    m2 = steps_layer2.run_day(MON, call=jev)
    pointers = (steps.day_dir(MON) / runs.CURRENT).read_bytes(), (steps_layer2.day_dir(MON) / runs.CURRENT).read_bytes()
    assert steps.run_day(MON) == m1 and steps_layer2.run_day(MON, call=jev) == m2
    assert runs.history(steps.day_dir(MON)) == [m1["run_id"]]
    assert runs.history(steps_layer2.day_dir(MON)) == [m2["run_id"]]
    assert ((steps.day_dir(MON) / runs.CURRENT).read_bytes(),
            (steps_layer2.day_dir(MON) / runs.CURRENT).read_bytes()) == pointers
    assert jev.calls == {TRADE: 1, PORT: 1}


def test_changed_inputs_or_settings_make_new_runs_and_keep_the_old(clean, monkeypatch):
    _week(clean)
    old1 = steps.run_day(MON)
    old2 = steps_layer2.run_day(MON, call=FakeJev())
    _batch(clean, f"{MON}120000", [(NEW, "g.com")])         # a backfilled batch
    new1 = steps.run_day(MON)
    assert new1["run_id"] != old1["run_id"] and new1["input_fingerprint"] != old1["input_fingerprint"]
    monkeypatch.setattr(config, "FINGERPRINT", "changedrule0")               # another rule version
    rule1 = steps.run_day(MON)
    assert rule1["method"]["fingerprint"] == "changedrule0"
    assert runs.history(steps.day_dir(MON)) == sorted([old1["run_id"], new1["run_id"], rule1["run_id"]])
    assert steps.current(MON)[1] == rule1
    # every earlier run is still there and intact
    for m in (old1, new1):
        d = runs.run_dir(steps.day_dir(MON), m["run_id"])
        assert json.loads((d / "manifest.json").read_text()) == m and runs.valid(d, m)
    assert len(pd.read_parquet(runs.run_dir(steps.day_dir(MON), old1["run_id"]) / "articles.parquet")) == 2
    assert len(pd.read_parquet(steps.current(MON)[0] / "articles.parquet")) == 3
    monkeypatch.setattr(config, "THRESHOLD_VERSION", "test")                 # layer 2 on the new layer-1 run
    new2 = steps_layer2.run_day(MON, call=FakeJev())
    assert new2["layer1"]["run_id"] == rule1["run_id"] and new2["counts"]["articles"] == 3
    assert runs.history(steps_layer2.day_dir(MON)) == sorted([old2["run_id"], new2["run_id"]])
    old_scores = runs.run_dir(steps_layer2.day_dir(MON), old2["run_id"]) / "scores.parquet"
    assert len(pd.read_parquet(old_scores)) == 2


def test_a_failed_rerun_keeps_the_selected_run(clean, monkeypatch):
    _week(clean)
    m1 = steps.run_day(MON)
    m2 = steps_layer2.run_day(MON, call=FakeJev())
    _batch(clean, f"{MON}120000", [(BROKEN, "b.com")])                       # Jev always fails on it
    new1 = steps.run_day(MON)
    with pytest.raises(SystemExit, match=f"no run is published; run {m2['run_id']} stays selected"):
        steps_layer2.run_day(MON, call=FakeJev())
    assert steps_layer2.current(MON)[1] == m2 and runs.history(steps_layer2.day_dir(MON)) == [m2["run_id"]]
    assert _no_partials(steps_layer2.day_dir(MON))
    assert steps_layer2.week_record(MON)["days"][MON]["stale"]               # it read layer 1's previous articles

    def broken(*a, **k):
        raise RuntimeError("disk full")
    monkeypatch.setattr(steps, "judge", broken)
    _batch(clean, f"{MON}120000", [])
    with pytest.raises(RuntimeError, match="disk full"):
        steps.run_day(MON)
    assert steps.current(MON)[1] == new1 and runs.history(steps.day_dir(MON)) == sorted([m1["run_id"], new1["run_id"]])
    assert _no_partials(steps.day_dir(MON))


def test_current_json_is_only_moved_to_a_checked_run(clean):
    _week(clean)
    m = steps.run_day(MON)
    day_dir = steps.day_dir(MON)
    bad = dict(m, run_id=runs.new_run_id(), outputs={"articles.parquet": {"rows": 99, "sha256": "0" * 64}})
    tmp = runs.begin(day_dir, bad["run_id"])
    shutil.copy(runs.run_dir(day_dir, m["run_id"]) / "articles.parquet", tmp / "articles.parquet")
    with pytest.raises(SystemExit, match="does not match its manifest"):
        runs.publish(day_dir, tmp, bad)
    assert _pointer(day_dir)["run_id"] == m["run_id"] and runs.history(day_dir) == [m["run_id"]]
    # a selected run is never edited: a changed manifest is refused, not read
    mpath = runs.run_dir(day_dir, m["run_id"]) / "manifest.json"
    mpath.write_text(mpath.read_text().replace(MON, "20991231", 1))
    with pytest.raises(SystemExit, match="manifest is missing or changed"):
        steps.current(MON)


def test_reprocessing_an_earlier_day_flags_the_later_days(clean, monkeypatch, caplog):
    _week(clean)
    steps.run(MON, TUE)
    tue1 = steps.current(TUE)[1]
    jev = FakeJev()
    tue2 = steps_layer2.run(MON, TUE, call=jev)[1]
    assert steps.week_problems(TUE) == [] and steps_layer2.week_record(MON)["alerts"] == []

    _batch(clean, f"{MON}120000", [(NEW, "g.com")])         # backfill Monday; Tuesday unaffected
    with caplog.at_level("WARNING"):
        steps.run_day(MON)
    assert f"{TUE} no longer agree with this run of {MON}" in caplog.text
    assert steps.week_problems(TUE) == [f"{MON}'s selected run was made on other batches than {TUE}'s"]
    with pytest.raises(SystemExit, match="layer 1's week is inconsistent"):
        steps_layer2.run_day(TUE, call=jev)
    w = steps_layer2.week_record(MON)
    assert w["days"][MON]["stale"] and w["days"][TUE]["stale"] and any("process them again" in a for a in w["alerts"])

    steps.run(MON, TUE)                                                      # the week from Monday, as asked
    tue1b = steps.current(TUE)[1]
    assert tue1b["run_id"] != tue1["run_id"] and steps.week_problems(TUE) == []
    assert tue1b["outputs"] == tue1["outputs"]                               # same articles, new run
    # Layer 2 compares content: Tuesday's articles did not change, so its run is still valid and kept as it is
    assert not steps_layer2.week_record(MON)["days"][TUE]["stale"]
    calls = dict(jev.calls)
    assert steps_layer2.run_day(TUE, call=jev) == tue2 and jev.calls == calls
    steps_layer2.run_day(MON, call=jev)                                      # Monday did change: a new run
    assert steps_layer2.week_record(MON)["alerts"] == []


def test_a_week_cannot_mix_rule_versions(clean, monkeypatch):
    _week(clean)
    steps.run_day(MON)
    with monkeypatch.context() as mp:
        mp.setattr(config, "FINGERPRINT", "changedrule0")
        with pytest.raises(SystemExit, match="20261019 was processed with rule .*; process the week again from Mon"):
            steps.run_day(TUE)
        steps.run(MON, TUE)
        assert steps.week_problems(TUE) == []
    steps.run_day(MON)                                                       # Monday alone goes back to the old rule
    assert "20261019 was processed with another rule (abb84651834f)" in steps.week_problems(TUE)


def test_output_of_the_layout_before_runs_is_left_alone(clean, caplog):
    _week(clean)
    legacy = steps.day_dir(MON)
    legacy.mkdir(parents=True)
    (legacy / "manifest.json").write_text("{}")
    (legacy / "articles.parquet").write_bytes(b"old")
    with pytest.raises(SystemExit, match="layer 1 has not processed 20261019 \\(its output is in the layout before"):
        steps_layer2.run_day(MON, call=FakeJev())
    with pytest.raises(SystemExit, match="20261019 is not processed \\(its output is in the layout before runs\\)"):
        steps.run_day(TUE)
    with caplog.at_level("WARNING"):
        steps.run_day(MON)
    assert "layout before runs" in caplog.text
    assert (legacy / "manifest.json").read_text() == "{}" and (legacy / "articles.parquet").read_bytes() == b"old"


def test_cli_date_ranges_print_the_runs(clean, monkeypatch, capsys):
    _week(clean)
    fake = FakeJev()

    async def calls(states, questions, concurrency):                        # stands in for TypeSafe: nothing is paid
        return [await fake(s, questions) for s in states]
    monkeypatch.setattr(client, "_typesafe_calls", calls)
    for step in ("layer1", "layer2"):
        monkeypatch.setattr(sys, "argv", ["processor", step, f"{MON}000000", f"{TUE}120000"])
        cli.main()
        out = json.loads(capsys.readouterr().out)
        layer = steps if step == "layer1" else steps_layer2
        assert [d["day"] for d in out] == [MON, TUE]
        for d in out:
            assert d["run_id"] == layer.current(d["day"])[1]["run_id"]
            assert d["out"] == str(runs.run_dir(layer.day_dir(d["day"]), d["run_id"]))
    assert out[1]["layer1_run_id"] == steps.current(TUE)[1]["run_id"]

"""The processor's layer 1 on synthetic batches: whole-week dedupe, the day split, the completeness and backfill
checks, and the pins that tie the rule to the version accepted on the test week."""

import hashlib
import inspect
import json
import subprocess
import sys

import pandas as pd
import pytest

from trade_risk_processor import cli, config, layer1, steps

TRADE = "Tariffs on steel imports rise"             # the instrument terms pass it
PLAIN = "Local bakery wins regional award"          # nothing passes it
MON, TUE = "20261019", "20261020"


def _batch(clean, ts, rows, shift=pd.Timedelta(0)):
    """One collector batch; rows are (title, Themes, source)."""
    df = pd.DataFrame([{"GKGRECORDID": f"{ts}-{i}", "SourceCommonName": src,
                        "DocumentIdentifier": f"https://{src}/news/{ts}-{i}.html", "Themes": themes, "V2Themes": "",
                        "title": title, "crawl_time": pd.Timestamp(ts, tz="UTC") + shift, "batch_ts": ts}
                       for i, (title, themes, src) in enumerate(rows)],
                      columns=["GKGRECORDID", "SourceCommonName", "DocumentIdentifier", "Themes", "V2Themes", "title",
                               "crawl_time", "batch_ts"])
    # typed as the collector writes them, so an empty batch keeps the schema
    df = df.astype({c: "str" for c in df.columns if c != "crawl_time"} | {"crawl_time": "datetime64[us, UTC]"})
    df.to_parquet(clean / f"{ts}.parquet", index=False)


def _day(clean, day, morning=(), noon=()):
    """Both batches of a day (BATCH_MINUTES is 720 here)."""
    _batch(clean, f"{day}000000", list(morning))
    _batch(clean, f"{day}120000", list(noon))


def _out(day):
    return pd.read_parquet(steps.current(day)[0] / "articles.parquet")


@pytest.fixture
def clean(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "CLEAN_DIR", tmp_path / "clean/gkg")
    monkeypatch.setattr(config, "OUT_DIR", tmp_path / "processed/layer1")
    monkeypatch.setattr(config, "BATCH_MINUTES", 720)
    (tmp_path / "clean/gkg").mkdir(parents=True)
    return tmp_path / "clean/gkg"


def test_weeks_and_batches():
    assert layer1.week_start("20261021") == layer1.week_start(MON) == layer1.week_start("20261025") == MON
    assert layer1.week_start("20261026") == "20261026"
    assert steps.week_so_far("20261021") == [MON, TUE, "20261021"]
    b = steps.day_batches(MON)
    assert len(b) == 96 and b[0] == "20261019000000" and b[1] == "20261019001500" and b[-1] == "20261019234500"


def test_first_copies_match_the_eval_frame(clean):
    from trade_risk_processor.layer1_eval import frame
    _day(clean, MON, [(TRADE + " - Site A", "", "a.com"), ("  ", "", "b.com"), ("Port strike &amp; delays", "", "c.com")],
         [("Exclusive: " + TRADE, "", "d.com"), (PLAIN, "", "e.com"), ("Port strike & delays | Radio 830", "", "f.com")])
    _day(clean, TUE, [(PLAIN + " - Site B", "", "g.com"), ("Grain exports halted", "", "h.com")])
    files = sorted(clean.glob("*.parquet"))
    rows, counts = steps.scan(files)
    ours = layer1.first_copies(rows)
    theirs = frame.pick_rows(files)
    cols = ["file", "row", "dkey"]
    assert ours[cols].to_numpy().tolist() == theirs[cols].to_numpy().tolist()
    assert counts == [3, 3, 2, 0]
    assert len(ours) == 4                              # TRADE, port strike, PLAIN, grain: one first copy each


def test_only_the_first_copy_is_judged(clean):
    _day(clean, MON,
         [("Ministers meet in Geneva - Site A", "", "a.com"), ("Council approves budget - Site A", "WB_698_TRADE;", "a.com"),
          ("Tariff &amp; steel news", "", "c.com"), ("Acme (NASDAQ:ACME) shares bought by fund", "WB_698_TRADE;", "d.com"),
          (PLAIN, "", "e.com")],
         [("Ministers meet in Geneva - Site B", "WB_698_TRADE;", "b.com"), ("Council approves budget - Site B", "", "b.com")])
    steps.run_day(MON)
    out = _out(MON)
    # the theme on a later copy does not count; the first copy's theme does, with that copy's fields; the
    # exclusions apply after the theme
    assert out["title"].tolist() == ["Council approves budget - Site A", "Tariff & steel news"]
    assert out["GKGRECORDID"].tolist() == ["20261019000000-1", "20261019000000-2"]
    assert out["dkey"].tolist() == ["council approves budget", "tariff steel news"]
    assert {"Themes", "V2Themes", "crawl_time", "batch_ts"} <= set(out.columns)


def test_a_story_is_judged_once_a_week(clean):
    _day(clean, MON, [(TRADE + " - Site A", "", "a.com")])
    _day(clean, TUE, [(TRADE + " - Site B", "", "b.com"), ("Port strike halts shipping", "", "c.com")])
    _day(clean, "20261026", noon=[(TRADE + " - Site C", "", "d.com")])
    steps.run(MON, TUE)
    assert _out(MON)["GKGRECORDID"].tolist() == ["20261019000000-0"]
    assert _out(TUE)["title"].tolist() == ["Port strike halts shipping"]    # the copy was judged on Monday
    steps.run_day("20261026")                                               # a new week starts over
    assert _out("20261026")["GKGRECORDID"].tolist() == ["20261026120000-0"]


def test_incomplete_days_need_allow_missing(clean):
    _batch(clean, f"{MON}000000", [(TRADE, "", "a.com")])
    with pytest.raises(SystemExit, match="1 of 2 batches from 20261019 to 20261019 are not collected"):
        steps.run_day(MON)
    m = steps.run_day(MON, allow_missing=True)
    assert m["missing"] == [f"{MON}120000"] and [i["batch"] for i in m["inputs"]] == [f"{MON}000000"]
    with pytest.raises(SystemExit, match="no batch of 20261021"):
        steps.run_day("20261021", allow_missing=True)


def test_days_go_in_order_and_a_backfill_reruns_the_week(clean):
    _day(clean, TUE, [(PLAIN, "", "b.com")])
    _batch(clean, f"{MON}000000", [(TRADE, "", "a.com")])
    with pytest.raises(SystemExit, match="20261019 is not processed"):
        steps.run_day(TUE, allow_missing=True)
    steps.run_day(MON, allow_missing=True)
    _batch(clean, f"{MON}120000", [("Grain exports halted", "", "c.com")])     # backfilled after Monday ran
    with pytest.raises(SystemExit, match="20261019120000\\); process the week again from Monday: "
                                         "processor layer1 20261019000000 20261020120000"):
        steps.run_day(TUE)
    steps.run(MON, TUE)
    assert _out(MON)["title"].tolist() == [TRADE, "Grain exports halted"]


def test_manifest_records_inputs_method_and_output(clean):
    _day(clean, MON, [(TRADE, "", "a.com"), (PLAIN, "", "b.com")])
    _day(clean, TUE, [(TRADE + " - Site B", "", "c.com")], [("Grain exports halted", "", "d.com")])
    steps.run_day(MON)
    m = steps.run_day(TUE)
    assert json.loads((steps.current(TUE)[0] / "manifest.json").read_text()) == m
    assert [i["batch"] for i in m["inputs"]] == [f"{MON}000000", f"{MON}120000", f"{TUE}000000", f"{TUE}120000"]
    assert [i["rows"] for i in m["inputs"]] == [2, 0, 1, 1]
    assert m["inputs"][0]["file"] == f"clean/gkg/{MON}000000.parquet"
    assert m["inputs"][0]["sha256"] == hashlib.sha256((clean / f"{MON}000000.parquet").read_bytes()).hexdigest()
    assert m["method"] == {"name": "mine_vocab_x", "fingerprint": config.FINGERPRINT,
                           "disruption_fingerprint": config.DISRUPTION_FINGERPRINT}
    assert (m["day"], m["week_start"], m["stories"], m["missing"]) == (TUE, MON, 1, [])
    assert m["outputs"]["articles.parquet"]["rows"] == 1 == len(_out(TUE))


def test_crawl_time_must_be_the_batch_time(clean):
    _batch(clean, f"{MON}000000", [(TRADE, "", "a.com")], shift=pd.Timedelta(minutes=1))
    _batch(clean, f"{MON}120000", [])
    with pytest.raises(SystemExit, match="crawl_time differs"):
        steps.run_day(MON)


def test_cli_takes_whole_days_only(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["processor", "layer1", "20261019001500", "20261019234500"])
    with pytest.raises(SystemExit):
        cli.main()
    assert "only whole days" in capsys.readouterr().err


def test_rule_is_the_version_accepted_on_the_test_week():
    from trade_risk_processor.jev_lab import inputs
    from trade_risk_processor.layer1_eval import methods
    from trade_risk_processor.layer1_eval.methods import mine_vocab_x
    # Changing the rule text breaks these: evaluate the new rule (experiments/layer1/README.md) before updating them
    assert methods.fingerprint(mine_vocab_x) == config.FINGERPRINT
    src = (inputs.DISRUPTION_KW.pattern + inputs.SLUG_JUNK.pattern + inspect.getsource(inputs.slug)
           + inspect.getsource(inputs.disruption_kw))
    assert hashlib.sha256(src.encode()).hexdigest()[:12] == config.DISRUPTION_FINGERPRINT
    f = pd.DataFrame({"title": [TRADE, PLAIN, "Ship attacked by drones"], "DocumentIdentifier": ["https://a.com/x"] * 3,
                      "Themes": ["", "", ""], "SourceCommonName": ["a.com"] * 3})
    assert layer1.keep(f).tolist() == mine_vocab_x.layer1(f).tolist() == [True, False, True]


def test_the_processor_does_not_import_eval_config():
    # layer1_eval.config resolves repo paths that do not exist in the image (/app/src/...): importing it there fails
    code = "import sys, trade_risk_processor.cli; assert 'trade_risk_processor.layer1_eval.config' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)

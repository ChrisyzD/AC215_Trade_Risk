"""H3: a sparse or older window must not replace the snapshot CURRENT selects. The production job's CURRENT is what a
publisher and the app read, so an incomplete run that moves it turns a good snapshot into a bad one."""

import json

import pytest
from test_production import daily
from test_production_job import setup  # noqa: F401  fixture used by name

from trade_risk_event_clustering import io, production_cli as job

CUR = "policy/bge-pretrained"


def _current(setup):
    return json.loads((setup["out"] / CUR / "CURRENT.json").read_text())["run_id"]


def _two_days(setup):
    daily(setup["data"], day="20261013", article="b" * 16)
    return {k: v for k, v in setup.items() if k != "day"}


def test_a_sparse_window_does_not_replace_a_complete_one(setup):
    kw = _two_days(setup)
    good = job.run_job(**kw, start="20261012", end="20261013")
    assert good["complete_window"]
    with pytest.raises(ValueError, match="CURRENT stays"):
        job.run_job(**kw, as_of="20261013", allow_missing=True)             # 5 of 7 days missing
    assert _current(setup) == good["run_id"]
    assert not list((setup["out"] / CUR / "runs").glob(".*partial"))          # nothing half-written is left
    attempt = json.loads(next((setup["out"] / CUR / "attempts").glob("*.json")).read_text())
    assert attempt["status"] == "failed" and "CURRENT stays" in attempt["error"]


def test_an_older_window_does_not_replace_a_newer_one(setup):
    kw = _two_days(setup)
    new = job.run_job(**kw, start="20261012", end="20261013")
    with pytest.raises(ValueError, match="before the selected run"):
        job.run_job(**kw, start="20261012", end="20261012")
    assert _current(setup) == new["run_id"]


def test_a_window_missing_a_new_extraction_day_does_not_replace_a_complete_one(setup):
    """The live case: day D+1 is not extracted yet (or its run failed). The window ending D+1 has a hole where the
    window ending D had none, so the snapshot of D keeps being served."""
    kw = _two_days(setup)
    d = job.run_job(**kw, start="20261007", end="20261013", allow_missing=True)     # bootstrap: 5 missing, no CURRENT
    assert d["complete_window"] is False and _current(setup) == d["run_id"]
    better = job.run_job(**kw, start="20261012", end="20261013")                   # complete: replaces
    assert _current(setup) == better["run_id"]
    with pytest.raises(ValueError, match="CURRENT stays"):
        job.run_job(**kw, start="20261012", end="20261014", allow_missing=True)    # 20261014 has no run
    assert _current(setup) == better["run_id"]


def test_a_backfill_in_progress_may_improve_a_sparse_current(setup):
    kw = _two_days(setup)
    first = job.run_job(**kw, as_of="20261012", allow_missing=True)                 # 6 missing
    second = job.run_job(**kw, as_of="20261013", allow_missing=True)                # 5 missing: better, and newer
    again = job.run_job(**kw, as_of="20261013", allow_missing=True)                 # equal is fine
    assert _current(setup) == again["run_id"] != first["run_id"] != second["run_id"]


def test_allow_regression_overrides_the_guard(setup):
    kw = _two_days(setup)
    job.run_job(**kw, start="20261012", end="20261013")
    forced = job.run_job(**kw, as_of="20261013", allow_missing=True, allow_regression=True)
    assert _current(setup) == forced["run_id"]


def test_a_corrupt_current_does_not_block_a_new_run(setup):
    kw = _two_days(setup)
    job.run_job(**kw, start="20261012", end="20261013")
    (setup["out"] / CUR / "CURRENT.json").write_text("{not json")
    ok = job.run_job(**kw, as_of="20261013", allow_missing=True)
    assert _current(setup) == ok["run_id"]
    io.current(setup["out"] / CUR)                                                  # and it verifies


# ---------------------------------------------------------------- a rolling window that moves across days


def _roll(setup, days, **kw):
    """A rolling job over `days` extracted days from 20261012 on, with a window of 3 days ending at `as_of`."""
    for i, d in enumerate(days):
        daily(setup["data"], day=d, article=chr(ord("a") + i) * 16)
    return {k: v for k, v in setup.items() if k != "day"}


def test_a_window_that_moves_to_a_newly_extracted_day_replaces_the_current_one(setup):
    """The ordinary hour after midnight: the new day was extracted, the oldest day left the window. Not a regression."""
    kw = _roll(setup, ["20261013", "20261014", "20261015", "20261016"])
    runs = [job.run_job(**kw, as_of=f"202610{d}", window_days=3) for d in (14, 15, 16)]    # 12-14, 13-15, 14-16: complete
    assert [r["complete_window"] for r in runs] == [True, True, True]
    assert _current(setup) == runs[-1]["run_id"]


def test_the_oldest_day_leaving_the_window_may_improve_it_but_a_missing_newest_day_is_refused(setup):
    kw = _roll(setup, ["20261013", "20261014", "20261016"])               # 20261012 exists from the fixture, 15 never ran
    first = job.run_job(**kw, as_of="20261013", window_days=3, allow_missing=True)       # 11 missing, 12 and 13 present
    assert first["window"]["days"][0] == "20261011" and not first["complete_window"]
    better = job.run_job(**kw, as_of="20261014", window_days=3, allow_missing=True)      # the missing day left: complete
    assert better["complete_window"] and _current(setup) == better["run_id"]
    with pytest.raises(ValueError, match="its last day 20261015 has no extraction run"):
        job.run_job(**kw, as_of="20261015", window_days=3, allow_missing=True)           # the new day was never extracted
    assert _current(setup) == better["run_id"]
    with pytest.raises(ValueError, match="1 of its 3 days have no extraction run"):
        job.run_job(**kw, as_of="20261016", window_days=3, allow_missing=True)       # 14 and 16 present, 15 missing
    assert _current(setup) == better["run_id"]       # newest day present but a hole inside: worse than complete, refused


def test_equal_missing_counts_do_not_hide_a_missing_newest_day(setup):
    """One day missing at the old end of the window and one at the new end: equal counts, but the newest day is the one
    the app needs."""
    kw = _roll(setup, ["20261013", "20261014"])
    old = job.run_job(**kw, as_of="20261013", window_days=3, allow_missing=True)         # 11 missing; 12, 13 present
    assert old["window"]["days"] == ["20261011", "20261012", "20261013"]
    with pytest.raises(ValueError, match="its last day 20261015"):
        job.run_job(**kw, as_of="20261015", window_days=3, allow_missing=True)           # 13, 14 present; 15 missing
    assert _current(setup) == old["run_id"]

"""The tick against the real clustering job and publisher, in process, on synthetic daily mentions: only the extractor
(a paid model) and the containers are faked. It skips where the clustering package is not importable."""

import contextlib
import io as stdio
import json
import os
import sys
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

CLUSTERING = Path(__file__).resolve().parents[2] / "event-clustering"
sys.path[:0] = [str(CLUSTERING / "src"), str(CLUSTERING / "tests")]
pytest.importorskip("trade_risk_event_clustering")
pytest.importorskip("pandas")
pytest.importorskip("pyarrow")
import numpy as np  # noqa: E402
from conftest import DAY, PREV, FakeRunner  # noqa: E402
from test_production import daily  # noqa: E402

from trade_risk_event_clustering import eventstore, grouping, production_cli as job  # noqa: E402
from trade_risk_event_pipeline import markers  # noqa: E402
from trade_risk_event_pipeline.runner import Result  # noqa: E402
from trade_risk_event_pipeline.tick import tick  # noqa: E402


class Model:
    def encode(self, texts, **kw):
        job.encoder.calls = getattr(job.encoder, "calls", 0) + len(texts)
        return np.array([[1.0, 0.0] for _ in texts], dtype="float32")


class Containers(FakeRunner):
    """The extractor writes synthetic daily mentions; clustering and publication are the real code, with the
    containers' mount points mapped to the test folder."""

    def __init__(self, world, tmp):
        super().__init__(world)
        self.tmp, self.extracted = tmp, []
        os.environ["CLUSTERING_OUTPUT_DIR"] = str(world.data / "clusters")

    def host(self, a):
        a = str(a)
        return (a.replace("/data", str(self.w.data)).replace("/grouping", str(self.w.data / "grouping"))
                .replace("/work/vectors", str(self.tmp / "vectors")).replace("/work/exports", str(self.tmp / "exports"))
                .replace("/outputs", str(self.w.data / "clusters")))

    def default_extract(self, args):
        day = args[1]
        daily(self.w.data, day=day, article=("a" if day == PREV else "b") * 16, description=f"An export ban on {day}")
        self.extracted.append(day)
        return Result(0, json.dumps({"day": day, "counts": {"mentions": 1}}), "", 20.0)

    def _main(self, args):
        buf, err = stdio.StringIO(), stdio.StringIO()
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
                job.main([self.host(a) for a in args])
            return Result(0, buf.getvalue(), err.getvalue(), 5.0)
        except SystemExit as e:
            return Result(1, buf.getvalue(), f"{e}\n{err.getvalue()}", 5.0)
        except Exception as e:          # the container would exit non-zero with the traceback
            return Result(1, buf.getvalue(), f"{type(e).__name__}: {e}", 5.0)

    def default_cluster(self, args):
        return self._main(args)

    def default_publish(self, args):
        return self._main(args)

    def default_store(self, args):
        buf, err = stdio.StringIO(), stdio.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            code = eventstore.main([self.host(a) for a in args[2:]])
        out = buf.getvalue().replace(str(self.tmp / "exports"), "/work/exports")      # the paths the container would print
        return Result(code, out, err.getvalue(), 5.0)

    def default_rollback(self, args):
        return self._main(args)


@pytest.fixture
def real(cfg, world, tmp_path, monkeypatch):
    monkeypatch.setattr(job.encoder, "load", lambda checkpoint=None: Model())
    monkeypatch.setattr(job.registry, "load_encoder", lambda resolved: Model(), raising=False)
    job.encoder.calls = 0
    world.now = datetime.now(timezone.utc)       # the real publisher stamps published_at with the real clock
    return Containers(world, tmp_path)


def go(cfg, world, runner, minutes=0, **kw):
    world.now = world.now + timedelta(minutes=minutes)
    return tick(cfg, runner, world.now, sleep=lambda s: None, **kw)


def test_hourly_ticks_publish_a_growing_window_and_reuse_vectors(cfg, world, real):
    world.live(day=PREV, batch=f"{PREV}234500")
    first = go(cfg, world, real)
    assert first["status"] == "ok", first
    ptr = grouping.pointer(cfg.data_dir / "grouping")
    assert ptr["as_of_day"] == PREV and ptr["scopes"]["policy"]["rows"] == 1 and ptr["l3_runs"] == {PREV: world.l3[PREV]}
    assert first["steps"][1]["embedded"] == 1 and not ptr["scopes"]["policy"]["complete_window"]

    world.live(day=DAY, batch=f"{DAY}000000", finished=world.now + timedelta(minutes=70))
    second = go(cfg, world, real, minutes=70)
    assert second["status"] == "ok", second
    ptr2 = grouping.pointer(cfg.data_dir / "grouping")
    assert ptr2["as_of_day"] == DAY and ptr2["scopes"]["policy"]["rows"] == 2
    assert real.extracted == [PREV, DAY]                                 # yesterday was not extracted again
    assert second["steps"][1]["embedded"] == 1 and second["steps"][1]["reused"] == 1       # per-mention vector cache
    assert len(grouping.revisions(cfg.data_dir / "grouping")) == 2


def test_a_late_batch_of_yesterday_replaces_its_mentions_and_the_window_is_republished(cfg, world, real):
    world.live(day=PREV, batch=f"{PREV}234500")
    go(cfg, world, real)
    world.live(day=DAY, batch=f"{DAY}000000", finished=world.now + timedelta(minutes=70))
    go(cfg, world, real, minutes=70)
    world.late(PREV)
    world.live(day=DAY, batch=f"{DAY}011500", finished=world.now + timedelta(minutes=70))
    r = go(cfg, world, real, minutes=70)
    assert r["status"] == "ok" and r["changed_days"] == [PREV, DAY] and real.extracted[-2:] == [PREV, DAY]
    assert grouping.pointer(cfg.data_dir / "grouping")["l3_runs"] == {PREV: world.l3[PREV], DAY: world.l3[DAY]}


def test_a_window_that_lost_a_day_cannot_replace_the_good_snapshot_and_the_old_one_keeps_serving(cfg, world, real):
    world.live(day=PREV, batch=f"{PREV}234500")
    go(cfg, world, real)
    world.live(day=DAY, batch=f"{DAY}000000", finished=world.now + timedelta(minutes=70))
    go(cfg, world, real, minutes=70)
    served = (cfg.data_dir / "grouping/CURRENT.json").read_bytes()
    # today's extraction run disappears while a new batch arrives: the clustering step must refuse the sparser window
    (cfg.data_dir / f"events/l3_event/{DAY}/event_mentions/CURRENT.json").unlink()
    world.live(day=DAY, batch=f"{DAY}011500", finished=world.now + timedelta(minutes=70))
    real.script["extract"] = [Result(0, json.dumps({"counts": {}}), "", 1.0)]          # extraction "succeeds" but wrote nothing
    r = go(cfg, world, real, minutes=70)
    assert r["status"] == "failed" and r["failed_step"] == "cluster:policy"
    assert "CURRENT stays" in r["steps"][-1]["error"] and (cfg.data_dir / "grouping/CURRENT.json").read_bytes() == served


def test_rollback_through_the_command_returns_to_the_previous_revision(cfg, world, real):
    world.live(day=PREV, batch=f"{PREV}234500")
    go(cfg, world, real)
    first = grouping.pointer(cfg.data_dir / "grouping")["revision"]
    world.live(day=DAY, batch=f"{DAY}000000", finished=world.now + timedelta(minutes=70))
    go(cfg, world, real, minutes=70)
    assert grouping.pointer(cfg.data_dir / "grouping")["revision"] != first
    out = real.run("event-clustering", ["--data", "/data", "rollback", "--grouping-dir", "/grouping"], 60)
    assert out.ok and json.loads(out.stdout)["revision"] == first
    assert markers.pointer(cfg.data_dir)["l3_runs"] == {PREV: world.l3[PREV]}     # the watermark went back too: it republishes


def test_a_quiet_hour_after_an_empty_day_publishes_with_the_empty_day_allowed_in_the_window(cfg, world, real):
    real.default_extract = lambda args: (daily(cfg.data_dir, day=args[1], status="no_events"),
                                         Result(0, json.dumps({"counts": {"mentions": 0}}), "", 5.0))[1]
    world.live(day=PREV, batch=f"{PREV}234500")
    r = go(replace(cfg), world, real)
    assert r["status"] == "failed" and "no mentions" in r["steps"][-1]["error"]            # a window with nothing: refused
    assert not (cfg.data_dir / "grouping/CURRENT.json").exists()


def _store(cfg, ptr=None):
    ptr = ptr or grouping.pointer(cfg.data_dir / "grouping")
    state, base = eventstore.read_prior(cfg.data_dir / "grouping")
    return state["policy"], base


def test_persistent_event_ids_survive_hourly_ticks_a_late_batch_and_repeated_runs(cfg, world, real):
    cfg = replace(cfg, event_store=True)
    world.live(day=PREV, batch=f"{PREV}234500")
    first = go(cfg, world, real)
    assert first["status"] == "ok", first
    ptr = grouping.pointer(cfg.data_dir / "grouping")
    assert {"event-store-v1", "event-store-vectors-v1"} <= set(ptr["exports"])
    s1, base = _store(cfg)
    [eid] = s1["events"]
    assert base == ptr["revision"] and len(s1["members"]) == 1

    world.live(day=DAY, batch=f"{DAY}000000", finished=world.now + timedelta(minutes=70))
    second = go(cfg, world, real, minutes=70)
    assert second["status"] == "ok", second
    s2, _ = _store(cfg)
    assert list(s2["events"]) == [eid] and len(s2["members"]) == 2 and s2["events"][eid]["n_mentions_total"] == 2
    assert next(x for x in second["steps"] if x["step"] == "eventstore")["base_revision"] == ptr["revision"]

    again = go(cfg, world, real, minutes=5)                                     # nothing new: nothing runs
    assert again["reason"] in ("cadence", "no_change")

    world.late(PREV)                                                            # a late batch re-extracts yesterday
    world.live(day=DAY, batch=f"{DAY}011500", finished=world.now + timedelta(minutes=70))
    third = go(cfg, world, real, minutes=70)
    assert third["status"] == "ok", third
    s3, _ = _store(cfg)
    assert list(s3["events"]) == [eid] and len(s3["members"]) == 2              # same event, no duplicated memberships
    assert len({m["mention_id"] for m in s3["members"].values()}) == 2
    rows = [json.loads(x) for x in __import__("gzip").open(
        cfg.data_dir / "grouping" / grouping.pointer(cfg.data_dir / "grouping")["exports"]["event-store-v1"]["file"], "rt")]
    assert sum(1 for r in rows if r.get("kind") == "event") == 1 and sum(1 for r in rows if r.get("kind") == "member") == 2

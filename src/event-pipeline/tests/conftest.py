"""A fake data folder and a fake runner: the tick is exercised end to end with no container, model or paid call."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from trade_risk_event_pipeline import config
from trade_risk_event_pipeline.runner import Result

T0 = datetime(2026, 12, 9, 10, 20, tzinfo=timezone.utc)
DAY, PREV = "20261209", "20261208"


def write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj))


class World:
    """The live processor's side of the data folder, advanced by hand."""

    def __init__(self, data: Path):
        self.data, self.now = data, T0
        self.batch_n = 0
        self.l3 = {}

    def live(self, day=DAY, batch=None, run=None, unjudged=0, finished=None, latest_run=None, **extra):
        """A finished live run: layer 3's selected run for the day, then LATEST.json (the commit marker)."""
        self.batch_n += 1
        run = run or f"l3-{day}-{self.batch_n}"
        self.l3[day] = run
        write(self.data / "processed/layer3" / day / "CURRENT.json", {"run_id": run})
        write(self.data / "live/LATEST.json", {
            "batch": batch or f"{day}{(self.batch_n % 96) * 15 // 60:02d}{(self.batch_n * 15) % 60:02d}00", "day": day,
            "finished_at": (finished or self.now - timedelta(minutes=2)).isoformat(timespec="seconds"),
            "runs": {"layer1": "l1", "layer2": "l2", "layer3": latest_run or run},
            "day_so_far": {"unjudged": unjudged, "stories": 10}, **extra})
        return run

    def late(self, day, run=None):
        """A late batch of an earlier day: the processor reprocessed it, so its layer-3 run changed."""
        run = run or f"l3-{day}-late{self.batch_n}"
        self.batch_n += 1
        self.l3[day] = run
        write(self.data / "processed/layer3" / day / "CURRENT.json", {"run_id": run})


class FakeRunner:
    """Stands in for the containers. `script[kind]` is a list of Results (or callables) used in order; the last repeats."""

    def __init__(self, world: World):
        self.w, self.calls, self.script, self.revs = world, [], {}, 0
        self.ledger_rows = 0.0

    def _kind(self, args):
        return "extract" if args[0] == "day" else ("store" if "eventstore" in args[1] else "export") if args[0] == "-m" \
            else "rollback" if "rollback" in args \
            else "publish" if "publish" in args else "cluster"

    def run(self, service, args, timeout, entrypoint=None):
        kind = self._kind(args)
        self.calls.append((kind, service, list(args)))
        queue = self.script.get(kind)
        if queue:
            r = queue.pop(0) if len(queue) > 1 else queue[0]
            return r(args) if callable(r) else r
        return getattr(self, f"default_{kind}")(args)

    def default_export(self, args):
        return Result(0, json.dumps({"status": "ok", "out": args[args.index("--out") + 1], "rows": 3}), "", 1.0)

    def host(self, cmd, timeout):
        self.calls.append(("gcs", "host", list(cmd)))
        queue = self.script.get("gcs")
        if queue:
            r = queue.pop(0) if len(queue) > 1 else queue[0]
            return r(cmd) if callable(r) else r
        return Result(0, "", "", 2.0)

    def default_store(self, args):
        out = args[args.index("--out-dir") + 1]
        return Result(0, json.dumps({"out": f"{out}/event-store-x.jsonl.gz", "vectors_out": f"{out}/event-store-vectors-x.npz",
                                     "rows": 9, "base_revision": None, "scopes": {"policy": {"new_events": 4}}}), "", 2.0)

    def default_extract(self, args):
        if "--ledger" in args:       # a paid run: the extractor writes its spend to the ledger
            path = self.w.data / "events/ledgers" / Path(args[args.index("--ledger") + 1]).name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a") as f:
                f.write(json.dumps({"usd": 0.12}) + "\n")
        return Result(0, json.dumps({"day": args[1], "counts": {"mentions": 3}}), "", 30.0)

    def default_cluster(self, args):
        return Result(0, json.dumps({"run_id": "c-" + args[args.index("--scope") + 1], "n_mentions": 10, "clusters": 4,
                                     "embedding": {"embedded": 2, "reused": 8}, "complete_window": False}), "", 12.0)

    def default_publish(self, args):
        def opt(name):
            return [args[i + 1] for i, a in enumerate(args) if a == name]
        self.revs += 1
        scopes = opt("--scope") + opt("--carry-scope")
        old = {}
        p = self.w.data / "grouping/CURRENT.json"
        if p.exists():
            old = json.loads(p.read_text())
        ptr = {"revision": f"rev{self.revs}", "published_at": (self.w.now + timedelta(seconds=44)).isoformat(),
               "as_of_day": opt("--as-of")[0], "covers_through_batch": opt("--covers-through-batch")[0],
               "l3_runs": dict(x.split("=") for x in opt("--l3-run")),
               "scopes": {s: {"carried_forward": s in opt("--carry-scope"), "clustering_run": f"c-{s}"} for s in scopes}, "prev": old.get("revision")}
        write(p, ptr)
        return Result(0, json.dumps(ptr), "", 3.0)

    def default_rollback(self, args):
        return Result(0, json.dumps({"revision": "rev0"}), "", 1.0)

    def kinds(self):
        return [c[0] for c in self.calls]


@pytest.fixture
def cfg(tmp_path):
    return config.Settings(data_dir=tmp_path / "data", repo_dir=tmp_path, backoff_s=(0.0, 0.0), event_store=False).validate()


@pytest.fixture
def world(cfg):
    return World(cfg.data_dir)


@pytest.fixture
def runner(world):
    return FakeRunner(world)


@pytest.fixture
def sleeps():
    return []

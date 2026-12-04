"""One annotator's unattended run of a frozen plan: catalogue, wait for the frozen candidates, then per partition annotate
and cross, again and again until complete, a STOP file, the budget or the time limit. Everything is a replay of the cache,
so a killed supervisor continues where it was when started again."""

import json
import time
from pathlib import Path

from trade_risk_processor import runs
from trade_risk_processor.event_identity import budget as bmod
from trade_risk_processor.event_identity import reference

WAIT_S = 120.0


class Log:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, **kw):
        line = json.dumps({"at": runs.now(), **kw}, default=str)
        with self.path.open("a") as f:
            f.write(line + "\n")
        print(line, flush=True)


def run(tag: str, name: str, root: Path, transport: str | None = None, workers: int | None = None, freezer: bool = False,
        hours: float = 30.0, client=None, sleep=time.sleep, settings: dict | None = None, parts: tuple | None = None) -> dict:
    plan, H = reference.load_plan(tag, root), reference.home(tag, root)
    parts = tuple(p for p in reference.PARTS if p in (parts or reference.PARTS))   # a subset leaves the other partitions untouched
    log, end = Log(H / f"supervise.{name}.jsonl"), time.time() + hours * 3600
    st = {**(settings or {}), **({"workers": workers} if workers else {})}
    stopped = lambda: (H / "STOP").exists() or (H / f"STOP.{name}").exists() or time.time() > end  # noqa: E731
    M = reference.get_mentions(plan, root)
    log(event="start", annotator=name, transport=transport, plan=plan["plan_sha256"][:16])

    def engine_(b):
        return reference.make_engine(plan, name, root, True, b, client=client, settings=st, transport=transport)

    def again(what, fn) -> bool:
        """Until complete; False when stopped or out of budget."""
        n = 0
        while not stopped():
            with reference.scope_budget(plan, name, root) as b:
                eng = engine_(b)
                r = fn(eng)
                log(event=what, complete=r["complete"], failed=len(r["failed"]), stop_reason=eng.stop_reason,
                    spent=b.spent(), sent=eng.stats["sent"], attempts=eng.stats["attempts"], http=eng.stats["http"])
            if r["complete"]:
                return True
            if eng.stop_reason and not eng.stop_reason.startswith(("circuit", "auth")):
                return False
            if any(f["status"] not in ("api_error", "stopped") for f in r["failed"]) and \
                    not any(f["status"] in ("api_error", "stopped") for f in r["failed"]):
                log(event="permanent_failures", stage=what, items=[f["id"] for f in r["failed"]][:20])
                return False
            n += 1
            sleep(900 if eng.stop_reason and "plan limit" in eng.stop_reason else min(WAIT_S * n, 900))
        return False

    def wait(cond, what) -> bool:
        log(event="waiting", for_=what)
        while not stopped():
            if cond():
                return True
            sleep(WAIT_S)
        return False

    def catalogs_done():
        return all(reference.make_engine(plan, a, root, False, reference.NoBudget()).run(
            reference.catalog_items(reference.catalog_mentions(plan, M)), "catalog-replay")["complete"] for a in plan["annotators"])
    frozen = lambda: runs.current(H / "candidates") is not None  # noqa: E731
    out = {"complete": False, "annotator": name}
    if not frozen():
        if not again("catalog", lambda e: e.run(reference.catalog_items(reference.catalog_mentions(plan, M)), "catalog", handle_signals=client is None)):
            return out
        if freezer:
            if not wait(catalogs_done, "the other catalogue"):
                return out
            log(event="candidates", report=reference.freeze_candidates(tag, root)["report"])
        elif not wait(frozen, "frozen candidates"):
            return out
    C = reference.candidate_table(tag, root)
    crossed = set()

    def try_cross(part) -> bool:
        base = reference.replay(plan, M, C, root, part)
        if any(r["failed"] for r in base.values()):
            return False
        if again(f"cross.{part}", lambda e: reference.cross(plan, name, M, base, e, part)):
            crossed.add(part)
        return part in crossed
    for part in parts:
        if not again(f"annotate.{part}", lambda e, p=part: reference.annotate(plan, name, M, C, e, part=p,
                                                                             signals=client is None)):
            return out | {"stopped_at": part}
        for p in parts[:parts.index(part) + 1]:
            if p not in crossed and not stopped():
                try_cross(p)
    while len(crossed) < len(parts):
        before = len(crossed)
        for p in parts:
            if p not in crossed:
                try_cross(p)
        if stopped():
            return out
        if len(crossed) == before:
            log(event="waiting", for_="the other annotator", crossed=sorted(crossed))
            sleep(WAIT_S)
    log(event="complete")
    return out | {"complete": True}


def status(tag: str, root: Path) -> dict:
    H, out = reference.home(tag, root), {}
    for f in sorted(H.glob("status.*.json")):
        out[f.stem.removeprefix("status.")] = json.loads(f.read_text())
    for f in sorted((H / "ledger").glob("*.jsonl")) if (H / "ledger").exists() else []:
        rows = bmod.rows(f)
        st = [r for r in rows if r["event"] == "settle"]
        ok = [r for r in st if r.get("kind") == "observed"]
        o = out.setdefault(f.stem, {})
        o["ledger"] = {"settled_usd": round(sum(r["usd"] for r in st), 4), "answers": len(ok), "attempts": len(st),
                       "open": sum(r["event"] == "reserve" for r in rows) - len(st)}
        if len(ok) > 1:
            t = [time.mktime(time.strptime(r["at"], "%Y-%m-%dT%H:%M:%SZ")) for r in ok]
            o["ledger"]["answers_per_min_overall"] = round(len(ok) / max(1.0, (t[-1] - t[0]) / 60), 2)
            last = [x for x in t if x > t[-1] - 1800]
            o["ledger"]["answers_per_min_last_30"] = round(len(last) / max(1.0, (last[-1] - last[0]) / 60), 2)
    for f in sorted(H.glob("supervise.*.jsonl")):
        lines = f.read_text().splitlines()
        out.setdefault(f.stem.removeprefix("supervise."), {})["last_events"] = [json.loads(x) for x in lines[-3:]]
    return out

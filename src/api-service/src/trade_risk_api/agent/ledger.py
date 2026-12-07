"""What agent runs cost, appended to a file: one JSON line per run. The daily cap reads it, so the cap holds across
restarts and across the processes that share the folder (the API and a command line).

The API's other model calls are counted in memory (spend.py); an agent run costs ten times one of those calls and is
started by anyone who opens the page, so its account is kept on disk.
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path

_LOCK = threading.Lock()


def _day(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).strftime("%Y-%m-%d")


class Ledger:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def add(self, run: str, usd: float, calls: int, task: str = "", now: datetime | None = None, **more) -> dict:
        now = now or datetime.now(UTC)
        line = {"at": now.isoformat(timespec="seconds"), "day": _day(now), "task": task, "run": run,
                "usd": round(float(usd), 6), "calls": int(calls), **more}
        with _LOCK:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(line, ensure_ascii=False) + "\n")
        return line

    def lines(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        with _LOCK, self.path.open(encoding="utf-8") as fh:
            for x in fh:
                try:
                    out.append(json.loads(x))
                except ValueError:      # a line cut by a crash is not an account of anything
                    continue
        return out

    def day(self, now: datetime | None = None) -> dict:
        """The UTC day so far: runs, model calls and USD."""
        d = _day(now)
        mine = [x for x in self.lines() if x.get("day") == d]
        return {"day": d, "runs": len(mine), "calls": sum(x.get("calls", 0) for x in mine),
                "usd": round(sum(x.get("usd", 0.0) for x in mine), 4)}

    def total(self) -> dict:
        ls = self.lines()
        return {"runs": len(ls), "calls": sum(x.get("calls", 0) for x in ls),
                "usd": round(sum(x.get("usd", 0.0) for x in ls), 4)}

    def allows(self, day_usd: float, day_runs: int, now: datetime | None = None) -> bool:
        d = self.day(now)
        return d["usd"] < day_usd and d["runs"] < day_runs

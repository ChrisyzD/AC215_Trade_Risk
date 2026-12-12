"""What agent runs cost, one JSON record per run. The daily cap reads it, so the cap holds across restarts and across
the processes that share the folder.

Two forms of the same account:

- `Ledger`: one file, a line appended per run. For a single process, or processes on one machine's disk (an
  evaluation script and its reruns).
- `RunLedger`: a folder, one file per run under `<day>/<run>.json`, written once by the process that ran it. Nothing
  is appended and no two processes write one file, so it also holds when the folder is a Cloud Storage bucket
  mounted by several API pods, where appends from two pods would overwrite each other. The verify runs use it.

The API's other model calls are counted in memory (spend.py); an agent run costs ten times one of those calls and is
started by anyone who opens the page, so its account is kept on disk.
"""

from __future__ import annotations

import json
import os
import re
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

_LOCK = threading.Lock()
_UNSAFE = re.compile(r"[^\w.-]")


def _day(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).strftime("%Y-%m-%d")


def _line(run: str, usd: float, calls: int, task: str, now: datetime | None, more: dict) -> dict:
    now = now or datetime.now(UTC)
    return {"at": now.isoformat(timespec="seconds"), "day": _day(now), "task": task, "run": run,
            "usd": round(float(usd), 6), "calls": int(calls), **more}


class Ledger:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def add(self, run: str, usd: float, calls: int, task: str = "", now: datetime | None = None, **more) -> dict:
        line = _line(run, usd, calls, task, now, more)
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

    def _of_day(self, d: str) -> list[dict]:
        return [x for x in self.lines() if x.get("day") == d]

    def day(self, now: datetime | None = None) -> dict:
        """The UTC day so far: runs, model calls and USD."""
        d = _day(now)
        mine = self._of_day(d)
        return {"day": d, "runs": len(mine), "calls": sum(x.get("calls", 0) for x in mine),
                "usd": round(sum(x.get("usd", 0.0) for x in mine), 4)}

    def total(self) -> dict:
        ls = self.lines()
        return {"runs": len(ls), "calls": sum(x.get("calls", 0) for x in ls),
                "usd": round(sum(x.get("usd", 0.0) for x in ls), 4)}

    def allows(self, day_usd: float, day_runs: int, now: datetime | None = None) -> bool:
        d = self.day(now)
        return d["usd"] < day_usd and d["runs"] < day_runs


class RunLedger(Ledger):
    """The account as a folder: `<day>/<run>.json`, one file per run, written once (to a temporary name, then moved
    into place, so a reader never sees half of one). The day's account lists that day's folder. A file once read is
    remembered, since it does not change, so a cap checked on every request reads only the runs that are new."""

    def __init__(self, folder: Path | str) -> None:
        super().__init__(folder)
        self._seen: dict[str, dict] = {}      # file -> its record

    def add(self, run: str, usd: float, calls: int, task: str = "", now: datetime | None = None, **more) -> dict:
        line = _line(run, usd, calls, task, now, more)
        p = self.path / line["day"] / f"{_UNSAFE.sub('_', str(run))[:80] or 'run'}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.{uuid.uuid4().hex[:6]}.tmp")
        tmp.write_text(json.dumps(line, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
        return line

    def _of_day(self, d: str) -> list[dict]:
        folder = self.path / d
        if not folder.is_dir():
            return []
        out = []
        for p in sorted(folder.glob("*.json")):
            k = str(p)
            with _LOCK:
                rec = self._seen.get(k)
            if rec is None:
                try:
                    rec = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError):     # gone between the listing and the read, or not ours: skipped
                    continue
                with _LOCK:
                    self._seen[k] = rec
            out.append(rec)
        return out

    def lines(self) -> list[dict]:
        if not self.path.is_dir():
            return []
        return [x for d in sorted(p.name for p in self.path.iterdir() if p.is_dir()) for x in self._of_day(d)]

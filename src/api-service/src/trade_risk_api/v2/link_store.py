"""Stored links, read (docs/official-verification/PLAN_LINKS.md, step 4): what the linking job (v2/links.py) wrote
about each report, for official.link to read instead of running the rules on every request. Nothing here links or
calls a model, and nothing here imports the linker, so official.py can import it.

**The folder** (config.LINKS_DIR, API_LINKS_DIR; unset: no store, and the rules link everything as before):

    lines/<day>.jsonl      one line per answer, appended on the UTC day it was asked; never edited
    reports/<day>.jsonl    the job's own memory of the reports it read (v2/links.py); not read here
    ledger.jsonl           what the job's calls cost (v2/links.py); not read here

**A line** is one answer about one report as it read at the time: `report` (its id), `fields` (`fingerprint` of the
fields the linker reads, since the live path re-reads a story under the same id), `as_of`, `asked_at`, `candidates`,
`measures` (the candidates the report is about), `evidence`, `outcome` and what the call was made with and cost.

- `outcome`: "ok" (the model answered), "none" (the rules drew no candidate, so nothing was asked and the report is
  about no measure) or "invalid" (an answer that could not be read: not a link and not an absence of one).
- `as_of`: the time by which everything the answer rests on was public: the report's own time, or the newest document
  among the candidates it was shown, whichever is later. `asked_at` is the clock time of the call.

**Point in time.** `of(report, fields, as_of)` gives the line asked last among those whose `as_of` is at or before the
time read, so a page, a forecast or a settlement as of t never reads an answer that saw a later document. A report
with no such line has no stored answer then, and the caller falls back to the rules.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from trade_risk_api import config

log = logging.getLogger(__name__)

ANSWERED = ("ok", "none")       # outcomes that say what a report is about


def _ts(s) -> datetime | None:
    if s is None or s == "":
        return None
    t = s if isinstance(s, datetime) else datetime.fromisoformat(str(s).replace(" ", "T").replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def fingerprint(r: dict, fields: tuple[str, ...]) -> str:
    """The report as the linker reads it, as a short hash: the same for a row of the feed and for the copy a frozen
    forecast keeps (its time is written two ways, so it is compared as a time)."""
    def norm(k: str):
        v = r.get(k)
        if k == "crawl_time":
            t = _ts(v)
            return t.astimezone(UTC).isoformat(timespec="seconds") if t else None
        return v
    return hashlib.sha256(json.dumps([norm(k) for k in fields], sort_keys=True, default=str,
                                     ensure_ascii=False).encode()).hexdigest()[:16]


@dataclass(frozen=True, eq=False)
class Line:
    """A stored answer, as the reader needs it."""

    report: str
    fields: str
    as_of: datetime
    asked_at: str
    outcome: str
    measures: tuple[str, ...]
    evidence: str
    n: int                    # its place in the store: later lines were asked later


def read_day(p: Path) -> list[dict]:
    """A day's lines as written. A line cut short by a crash is not an answer and is left out."""
    out = []
    try:
        with p.open(encoding="utf-8") as fh:
            for x in fh:
                if not x.strip():
                    continue
                try:
                    out.append(json.loads(x))
                except ValueError:
                    continue
    except OSError:
        return []
    return out


def lines_dir(folder: Path | str) -> Path:
    return Path(folder) / "lines"


def read_all(folder: Path | str) -> list[dict]:
    """Every line of a store, oldest file first, in the order written."""
    d = lines_dir(folder)
    if not d.is_dir():
        return []
    return [x for p in sorted(d.glob("[0-9]*.jsonl")) for x in read_day(p)]


class Store:
    """The lines by report id. Thread-safe; the folder is looked at no more often than config.LINKS_CHECK_S, and a
    day's file is read again only when it changed (only the current day's does)."""

    def __init__(self, folder: Path | str | None = None) -> None:
        self._given = folder
        self._lock = threading.Lock()
        self._files: dict[str, tuple[tuple, list[Line]]] = {}
        self._by: dict[str, list[Line]] = {}
        self._sig: tuple = ()
        self._checked = float("-inf")
        self.version = 0          # goes up each time the lines read change: a key for what is computed from them

    def folder(self) -> Path | None:
        f = self._given if self._given is not None else config.LINKS_DIR
        return Path(f) if f else None

    def get(self) -> dict[str, list[Line]]:
        with self._lock:
            now = time.monotonic()
            if now - self._checked < config.LINKS_CHECK_S:
                return self._by
            self._checked = now
            folder = self.folder()
            sig = []
            if folder is not None and lines_dir(folder).is_dir():
                for p in sorted(lines_dir(folder).glob("[0-9]*.jsonl")):
                    try:
                        st = p.stat()
                    except OSError:
                        continue
                    sig.append((str(p), st.st_size, st.st_mtime_ns))
            if tuple(sig) == self._sig:
                return self._by
            files: dict[str, tuple[tuple, list[Line]]] = {}
            for s in sig:
                had = self._files.get(s[0])
                files[s[0]] = had if had and had[0] == s else (s, self._parse(Path(s[0])))
            by: dict[str, list[Line]] = {}
            n = 0
            for name in sorted(files):
                for x in files[name][1]:
                    by.setdefault(x.report, []).append(Line(x.report, x.fields, x.as_of, x.asked_at, x.outcome,
                                                            x.measures, x.evidence, n))
                    n += 1
            self._files, self._by, self._sig = files, by, tuple(sig)
            self.version += 1
            return self._by

    @staticmethod
    def _parse(p: Path) -> list[Line]:
        out = []
        for x in read_day(p):
            at = _ts(x.get("as_of"))
            if not x.get("report") or at is None:
                continue
            out.append(Line(str(x["report"]), str(x.get("fields") or ""), at, str(x.get("asked_at") or ""),
                            str(x.get("outcome") or ""), tuple(x.get("measures") or ()), str(x.get("evidence") or ""),
                            0))
        return out

    def of(self, report: str, fields: str, as_of: datetime) -> Line | None:
        """What the store says about a report as it read with these fields, as of a time: the answer asked last among
        those that rest on nothing later than as_of. None when there is none (the rules answer then)."""
        best = None
        for x in self.get().get(report, ()):
            if x.fields == fields and x.outcome in ANSWERED and x.as_of <= as_of and (best is None or x.n > best.n):
                best = x
        return best

    def signature(self) -> str | None:
        """Names the lines read, for a cache of something computed from them: the same for a copy of the folder
        elsewhere. None when there is no store."""
        self.get()
        with self._lock:
            if not self._sig:
                return None
            what = [(Path(name).name, size) for name, size, _ in self._sig]
        return hashlib.sha256(json.dumps(what).encode()).hexdigest()[:12]

    def on(self) -> bool:
        """Is there a store with at least one line?"""
        return bool(self.get())

    def reset(self) -> None:
        with self._lock:
            self._files, self._by, self._sig, self._checked = {}, {}, (), float("-inf")
            self.version += 1


STORE = Store()      # the one official.link reads

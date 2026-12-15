"""Event membership: which served story belongs to which event, as the event-clustering task decided it.

The file is `event-membership-v1` (gzip JSONL, written by `python -m trade_risk_event_clustering.membership`): a meta
line, then one line per mention of a served story with its BGE `cluster_id` and `mention_index` (0 = the article's
primary mention). It is read with the standard library; no Parquet or producer code runs in the API.

`API_EVENT_MEMBERSHIP_PATH` names either the file itself (a fixed local pair) or a grouping root published by the
event pipeline, whose `CURRENT.json` (`event-grouping-pointer-v1`) names the file under
`exports["event-membership-v1"]` with its SHA-256. The pointer's change is the reload signal.

What is served (`Store.get`):

- no path, or no readable version yet: no membership (`status` "missing" or "invalid"); every story is its own event;
- a valid version: it (`status` "ok");
- a later version that cannot be read, fails its hash, or matches none of the served stories: refused, and the last
  known good one stays (`status` "stale", with the error).

Rules are never a fallback: stories without a mention are single-story events (v2/storylines.py).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

log = logging.getLogger(__name__)

SCHEMA = "event-membership-v1"
POINTER_SCHEMA = "event-grouping-pointer-v1"
EXPORT = "event-membership-v1"
ROW_KEYS = ("story_id", "scope", "cluster_id", "mention_id", "mention_index")
STORE_SCHEMA = STORE_EXPORT = "event-store-v1"   # the event pipeline's persistent events, beside the membership in the pointer
HISTORY_SHOWN = 5


class MembershipError(ValueError):
    """A membership file or pointer that must not be served."""


def ids_sha256(ids) -> str:
    """The story-set fingerprint the exporter writes into meta.stories.ids_sha256."""
    return hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


@dataclass(frozen=True)
class EventStore:
    """Persistent events (event-store-v1, written by the grouping pipeline): a stable id for each current cluster,
    its lifecycle, its members outside the current window and its related events."""

    meta: dict
    events: dict[str, dict]                    # event id -> its "event" row
    by_cluster: dict[tuple[str, str], str]     # (scope, snapshot cluster id) -> event id
    history: dict[str, list[dict]]             # event id -> its members outside the window, newest first
    sha256: str

    def describe(self) -> dict:
        return {"schema": self.meta.get("schema"), "sha256": self.sha256, "as_of": self.meta.get("as_of"),
                "events": len(self.events)}


def read_store(path: Path | str, expected_sha256: str | None = None) -> EventStore:
    p = Path(path)
    try:
        digest = _sha256(p)
        if expected_sha256 and digest != expected_sha256:
            raise MembershipError(f"{p}: sha256 {digest[:12]} does not match the published {expected_sha256[:12]}")
        with gzip.open(p, "rt", encoding="utf-8") as fh:
            lines = [json.loads(x) for x in fh if x.strip()]
    except (OSError, EOFError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise MembershipError(f"{p}: unreadable ({type(exc).__name__}: {exc})") from exc
    if not lines or "meta" not in lines[0] or lines[0]["meta"].get("schema") != STORE_SCHEMA:
        raise MembershipError(f"{p}: not an {STORE_SCHEMA} file")
    events, by_cluster, history = {}, {}, {}
    for r in lines[1:]:
        if r.get("kind") == "event" and r.get("event_id"):
            events[r["event_id"]] = r
            if r.get("snapshot_cluster_id"):
                by_cluster[(r.get("scope"), r["snapshot_cluster_id"])] = r["event_id"]
        elif r.get("kind") == "member" and r.get("event_id") and r.get("in_window") is False:
            history.setdefault(r["event_id"], []).append(r)
    for ms in history.values():
        ms.sort(key=lambda m: str(m.get("crawl_time") or m.get("date") or ""), reverse=True)
    return EventStore(meta=lines[0]["meta"], events=events, by_cluster=by_cluster, history=history, sha256=digest)


@dataclass(frozen=True)
class Membership:
    meta: dict
    by_story: dict[str, tuple[dict, ...]]      # story id -> its mentions, mention_index order
    file: str
    sha256: str
    revision: str | None = None                # the grouping revision, when read through a pointer
    events: EventStore | None = None           # the persistent events of the same pointer, when it has them

    @property
    def story_ids(self) -> frozenset[str]:
        return frozenset(self.by_story)

    def describe(self) -> dict:
        runs = self.meta.get("runs") or {}
        return {"schema": self.meta.get("schema"), "sha256": self.sha256, "revision": self.revision,
                "created_at": self.meta.get("created_at"), "stories_ids_sha256": (self.meta.get("stories") or {}).get("ids_sha256"),
                "runs": {s: {k: r.get(k) for k in ("run_id", "method", "model_version", "complete_window", "window")}
                         for s, r in runs.items()},
                "largest": (self.meta.get("guards") or {}).get("largest", []),
                "event_store": self.events.describe() if self.events else None}


def read(path: Path | str, expected_sha256: str | None = None, revision: str | None = None) -> Membership:
    p = Path(path)
    try:
        digest = _sha256(p)
        if expected_sha256 and digest != expected_sha256:
            raise MembershipError(f"{p}: sha256 {digest[:12]} does not match the published {expected_sha256[:12]}")
        op = gzip.open if p.suffix == ".gz" else open
        with op(p, "rt", encoding="utf-8") as fh:
            lines = [json.loads(x) for x in fh if x.strip()]
    except (OSError, EOFError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise MembershipError(f"{p}: unreadable ({type(exc).__name__}: {exc})") from exc
    if not lines or "meta" not in lines[0] or lines[0]["meta"].get("schema") != SCHEMA:
        raise MembershipError(f"{p}: not an {SCHEMA} file")
    by: dict[str, list[dict]] = {}
    seen: set[str] = set()
    for r in lines[1:]:
        if any(r.get(k) in (None, "") for k in ROW_KEYS) or not isinstance(r["mention_index"], int):
            raise MembershipError(f"{p}: a row lacks {ROW_KEYS}")
        if r["mention_id"] in seen:
            raise MembershipError(f"{p}: duplicate mention {r['mention_id']}")
        seen.add(r["mention_id"])
        by.setdefault(r["story_id"], []).append(r)
    return Membership(meta=lines[0]["meta"], file=str(p), sha256=digest, revision=revision,
                      by_story={s: tuple(sorted(ms, key=lambda m: (m["mention_index"], m["mention_id"])))
                                for s, ms in by.items()})


def store_export(root: Path | str) -> tuple[Path, str] | None:
    """The event-store-v1 file a grouping root's current revision publishes, with its sha256; None when it has none."""
    p = Path(root).expanduser()
    try:
        c = json.loads((p / "CURRENT.json").read_text())
    except (OSError, json.JSONDecodeError):
        return None
    exp = (c.get("exports") or {}).get(STORE_EXPORT)
    if not exp or not exp.get("file") or not exp.get("sha256"):
        return None
    f = (p / exp["file"]).resolve()
    return (f, exp["sha256"]) if f.is_relative_to(p.resolve()) else None


def resolve(path: Path | str) -> tuple[Path, str | None, str | None, Path]:
    """(membership file, expected sha256, revision, the file whose change means a new version)."""
    p = Path(path).expanduser()
    if not p.is_dir():
        return p, None, None, p
    cur = p / "CURRENT.json"
    try:
        c = json.loads(cur.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise MembershipError(f"{cur}: unreadable pointer ({type(exc).__name__})") from exc
    if c.get("schema") != POINTER_SCHEMA:
        raise MembershipError(f"{cur}: schema {c.get('schema')!r}, expected {POINTER_SCHEMA!r}")
    exp = (c.get("exports") or {}).get(EXPORT)
    if not exp or not exp.get("file") or not exp.get("sha256"):
        raise MembershipError(f"{cur}: revision {c.get('revision')} exports no {EXPORT}")
    f = (p / exp["file"]).resolve()
    if not f.is_relative_to(p.resolve()):
        raise MembershipError(f"{cur}: export path leaves the grouping root")
    return f, exp["sha256"], c.get("revision"), cur


def _signature(p: Path) -> tuple | None:
    try:
        st = p.stat()
    except OSError:
        return None
    return (str(p), st.st_mtime_ns, st.st_size)


@dataclass
class Store:
    """The membership being served: thread-safe, reloaded when the file or pointer changes, last known good kept."""

    path: str | None = None
    check_s: float = 20.0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _good: Membership | None = None
    _error: str | None = None
    _sig: tuple | None = None
    _checked: float = float("-inf")
    _pinned: bool = False
    _events: EventStore | None = None          # the last good event store

    @classmethod
    def from_env(cls) -> Store:
        return cls(path=os.environ.get("API_EVENT_MEMBERSHIP_PATH") or None,
                   check_s=float(os.environ.get("API_EVENT_MEMBERSHIP_CHECK_S", "20")))

    def pin(self, m: Membership | None) -> None:
        """Serve this membership and stop looking at the path (tests, offline tools)."""
        with self._lock:
            self._good, self._error, self._pinned, self._sig = m, None, True, None

    def reset(self) -> None:
        with self._lock:
            self._good = self._error = self._sig = self._events = None
            self._checked, self._pinned = float("-inf"), False
            self.path = os.environ.get("API_EVENT_MEMBERSHIP_PATH") or None

    def get(self, served_ids=None) -> tuple[Membership | None, dict]:
        """The membership and its status. `served_ids`: a new version must name at least one of them."""
        with self._lock:
            if not self._pinned and self.path:
                now = time.monotonic()
                if now - self._checked >= self.check_s:
                    self._checked = now
                    self._refresh(served_ids)
            return self._good, self._status()

    def _refresh(self, served_ids) -> None:
        try:
            f, sha, rev, signal = resolve(self.path)
        except MembershipError as exc:
            self._reject(str(exc), None)
            return
        sig = (_signature(signal), str(f))
        if sig == self._sig:
            return
        if sig[0] is None:
            self._reject(f"{signal}: not found", None)
            return
        try:
            m = read(f, sha, rev)
            if served_ids is not None and m.by_story and not (m.story_ids & frozenset(served_ids)):
                raise MembershipError(f"{f}: names none of the {len(served_ids)} served stories (another feed?)")
        except MembershipError as exc:
            self._reject(str(exc), sig)
            return
        self._good, self._error, self._sig = replace(m, events=self._event_store()), None, sig
        log.info("event membership %s (revision %s, %d stories)", m.sha256[:12], rev, len(m.by_story))

    def _event_store(self) -> EventStore | None:
        """The event store of the pointer's revision; the last good one when this revision has none or a bad one."""
        exp = store_export(self.path) if self.path and Path(self.path).expanduser().is_dir() else None
        if exp:
            try:
                self._events = read_store(*exp)
            except MembershipError as exc:
                log.warning("event store refused: %s%s", exc, "; keeping the last good one" if self._events else "")
        return self._events

    def _reject(self, error: str, sig) -> None:
        if error != self._error:
            log.warning("event membership refused: %s%s", error, "; keeping the last good version" if self._good else "")
        self._error, self._sig = error, sig

    def _status(self) -> dict:
        if self._good is not None:
            return {"status": "stale" if self._error else "ok", "error": self._error, **self._good.describe()}
        if self._error:
            return {"status": "invalid", "error": self._error}
        return {"status": "missing", "error": None if self.path or self._pinned else "API_EVENT_MEMBERSHIP_PATH is not set"}


STORE = Store.from_env()

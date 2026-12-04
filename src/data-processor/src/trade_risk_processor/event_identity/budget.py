"""Concurrent-safe hard USD budget of one scope (one provider of one reference version).

Append-only ledger <root>/ledger/<scope>.jsonl. Before a request leaves, its worst case is written as a `reserve` row;
when it ends, a `settle` row with the same rid replaces it by what it cost. spent() = settled + open reservations, so
threads can never pass the limit together, and a crash leaves the reservation in place: on the next start an orphan is
charged at its worst case (the request may have been processed). One process per scope (flock; released by the kernel
when the process dies, so no stale lock file)."""

import fcntl
import json
import os
import threading
import time
import uuid
from pathlib import Path


class Exhausted(Exception):
    pass


class Budget:
    def __init__(self, root: Path, scope: str, limit_usd: float):
        self.path = Path(root) / "ledger" / f"{scope}.jsonl"
        self.scope, self.limit = scope, float(limit_usd)
        self._mu = threading.Lock()
        self._settled, self._open, self._fd = 0.0, {}, None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path.with_suffix(".lock"), os.O_CREAT | os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            raise SystemExit(f"budget scope {self.scope} is in use by another process") from None
        self._fd = fd
        self._load()
        return self

    def __exit__(self, *exc):
        if self._fd is not None:
            fcntl.flock(self._fd, fcntl.LOCK_UN)
            os.close(self._fd)
            self._fd = None
        return False

    def _load(self) -> None:
        self._settled, self._open = 0.0, {}
        for r in rows(self.path):
            if r["event"] == "reserve":
                self._open[r["rid"]] = r["usd"]
            else:
                self._open.pop(r["rid"], None)
                self._settled += r["usd"]
        for rid, usd in list(self._open.items()):
            self._write({"event": "settle", "rid": rid, "usd": usd, "kind": "orphan_worst_case"})
            self._open.pop(rid)
            self._settled += usd

    def _write(self, row: dict) -> None:
        line = json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "scope": self.scope, **row},
                          ensure_ascii=False)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())

    def spent(self) -> float:
        with self._mu:
            return round(self._settled + sum(self._open.values()), 6)

    def reserve(self, worst: float, **meta) -> str:
        with self._mu:
            if self._fd is None:
                raise RuntimeError("budget is not open")
            if self._settled + sum(self._open.values()) + worst > self.limit + 1e-9:
                raise Exhausted(f"{self.scope}: {self._settled + sum(self._open.values()):.4f} of {self.limit:.2f} used, "
                                f"a request may cost {worst:.4f}")
            rid = uuid.uuid4().hex
            self._write({"event": "reserve", "rid": rid, "usd": round(worst, 6), **meta})
            self._open[rid] = worst
            return rid

    def settle(self, rid: str, usd: float, **meta) -> None:
        with self._mu:
            self._write({"event": "settle", "rid": rid, "usd": round(usd, 6), **meta})
            self._open.pop(rid)
            self._settled += usd


def rows(path: Path) -> list[dict]:
    """Ledger rows; a torn last line (killed mid-write) is ignored: its reserve row, if any, is an orphan."""
    out = []
    if Path(path).exists():
        for line in Path(path).read_text().splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out

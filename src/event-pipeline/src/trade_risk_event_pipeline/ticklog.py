"""One line per tick, appended, and the lock that keeps ticks from overlapping."""

import contextlib
import fcntl
import json
import os
from pathlib import Path


def append(path: Path, rec: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def tail(path: Path, n: int = 50) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines()[-n:]:
        with contextlib.suppress(ValueError):
            out.append(json.loads(line))
    return out


def consecutive_failures(recs: list[dict]) -> int:
    """Failed ticks at the end of the log. A skip does not break the run of failures: nothing was tried."""
    n = 0
    for r in reversed(recs):
        if r.get("status") in ("failed", "partial"):
            n += 1
        elif r.get("status") == "skipped":
            continue
        else:
            break
    return n


@contextlib.contextmanager
def lock(path: Path):
    """Exclusive, non-blocking: yields True when this process holds it, False when another tick runs. The operating
    system drops it when the process ends, however it ends, so a crash cannot leave a stale lock."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            fh.seek(0)
            fh.truncate()
            fh.write(f"{os.getpid()}\n")
            fh.flush()
            yield True
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)

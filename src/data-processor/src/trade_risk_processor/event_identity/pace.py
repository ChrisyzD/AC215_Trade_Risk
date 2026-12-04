"""A provider's requests per minute, shared by every stage and process that uses the quota (state in one locked file).

Requests are spaced before they are sent; a 429 moves the next slot for everybody (Retry-After, else doubling)."""

import fcntl
import json
import os
import time
from pathlib import Path


class Pace:
    def __init__(self, path: Path, rpm: float, now=time.time, tpm: float | None = None, chars_per_token: float = 4.0):
        self.path, self.gap, self.now, self.streak = Path(path), 60.0 / rpm, now, 0
        self.tpm, self.cpt = tpm, chars_per_token

    def _edit(self, fn) -> float:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            raw = os.read(fd, 4096)
            try:
                nxt = float(json.loads(raw)["next"]) if raw else 0.0
            except (ValueError, KeyError):
                nxt = 0.0
            slot, nxt = fn(nxt)
            os.lseek(fd, 0, os.SEEK_SET)
            os.ftruncate(fd, 0)
            os.write(fd, json.dumps({"next": nxt}).encode())
            return slot
        finally:
            os.close(fd)

    def take(self, chars: int = 0) -> float:
        """Reserve the next slot; returns how long to wait for it. The slot is as long as the request's share of the requests
        or of the input tokens a minute, whichever is longer."""
        t = self.now()
        gap = max(self.gap, chars / self.cpt / self.tpm * 60.0) if self.tpm else self.gap
        slot = self._edit(lambda nxt: (max(t, nxt), max(t, nxt) + gap))
        return max(0.0, slot - t)

    def ok(self) -> None:
        self.streak = 0

    def throttled(self, retry_after: float | None = None) -> float:
        self.streak += 1
        d = retry_after if retry_after else min(30.0 * 2 ** (self.streak - 1), 300.0)
        t = self.now()
        self._edit(lambda nxt: (0.0, max(nxt, t + d)))
        return d

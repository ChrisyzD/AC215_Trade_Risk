"""Announced against decided (step 6 of docs/official-verification/PLAN_V2.md): for a measure that is decided or in
force, what the news had announced beside what the decision set, read from `landed.jsonl` in the forecast folder
(API_FORECAST_DIR), which forecast-live writes (forecast.land, official.landings). Nothing here writes or links: a
line is computed once, three days after the decision, and served as it was written.

`of(view)` gives a measure's line, or None: no folder, no line yet, or nothing was announced that the decision can be
put beside. Its `text` is the sentence for the card ("Announced 25% from 22 July 2026; decided 25% and 37.5% from 22
July 2026."); `announced` and `decided` hold the parts. `of_measure(m, as_of)` does the same for a measure as the
record holds it (`GET /v2/official`).

**Point in time.** A line is given only to a view at or after the time it was written (`computed_at`): a page read as
of an earlier time (a saved sample, a report checked as of its own day) does not see what was announced beside a
decision that came later.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime
from pathlib import Path

from trade_risk_api import config
from trade_risk_api.v2 import forecast, official


class Landed:
    """landed.jsonl by measure id. Thread-safe; looked at no more often than FORECAST_CHECK_S and read again only when
    the file changed (it only grows)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by: dict[str, dict] = {}
        self._sig: tuple | None = None
        self._checked = float("-inf")

    def get(self) -> dict[str, dict]:
        with self._lock:
            now = time.monotonic()
            if now - self._checked < config.FORECAST_CHECK_S:
                return self._by
            self._checked = now
            p = Path(config.FORECAST_DIR) / "landed.jsonl" if config.FORECAST_DIR else None
            try:
                st = p.stat() if p else None
            except OSError:
                st = None
            sig = (str(p), st.st_size, st.st_mtime_ns) if st else None
            if sig != self._sig:
                self._sig = sig
                self._by = {x["measure_id"]: x for x in forecast._jsonl(p)} if sig else {}
            return self._by

    def reset(self) -> None:
        with self._lock:
            self._by, self._sig, self._checked = {}, None, float("-inf")


LANDED = Landed()


FIELDS = ("text", "announced", "decided", "decided_at", "computed_at")


def _line(ids: tuple[str, ...], as_of: datetime | None) -> dict | None:
    by = LANDED.get()
    for mid in ids:
        x = by.get(mid)
        if not x or not x.get("announced"):
            continue
        written = official.ts(x.get("computed_at") or x.get("decided_at"))
        if as_of is not None and written is not None and written > as_of:
            continue                    # not yet written at the time the measure is read
        return {k: x.get(k) for k in FIELDS}
    return None


def of(v: official.View) -> dict | None:
    """The measure's line, under its id or one it had before (aliases), as of the view's time; None when there is
    none to show then."""
    return _line((v.id, *(v.m.get("aliases") or [])), v.as_of)


def of_measure(m: dict, as_of: datetime | str | None) -> dict | None:
    """The same for a measure as the record holds it (measures.json), read at `as_of` (the record's own time)."""
    return _line((m["measure_id"], *(m.get("aliases") or [])), official.ts(as_of) if as_of is not None else None)

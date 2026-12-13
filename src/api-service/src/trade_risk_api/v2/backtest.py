"""The backtest of the rates on the measures page, as GET /v2/track-record/backtest serves it.

`seed/backtest.json` is written by scripts/backtest.py (its docstring is the method): every Monday from January 2025,
each measure then in process, the rate the page would have shown from the counts known that day, and whether the
measure was in force in time. The live forecasts (forecast-live, /v2/track-record/news) start coming due in January
2027; until they do, this is the record of how such rates turn out. Nothing here computes: the file is read once and
served, with its list of measures paged."""

from __future__ import annotations

import json
import threading
from pathlib import Path

from trade_risk_api import config

HIDDEN = ("what_if_wider",)      # measured for docs/evaluation/README.md, not a rule of the app: left off the page


class File:
    """The backtest served (config.BACKTEST_PATH), read once; None where there is none."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: dict | None = None
        self._read = False

    def get(self) -> dict | None:
        with self._lock:
            if not self._read:
                p = Path(config.BACKTEST_PATH)
                self._data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
                self._read = True
            return self._data

    def reset(self) -> None:
        with self._lock:
            self._data, self._read = None, False


FILE = File()


def public(d: dict | None, came: bool | None = None, group: str | None = None, limit: int = 12, offset: int = 0) -> dict:
    """The file as the page reads it: the scores of both windows, then its measures, newest start first (the ones
    not in force after them, the last forecast first), filtered by outcome (`came`) and legal basis and paged.
    `source` is "none" where no file is served."""
    if d is None:
        return {"source": "none", "windows": [], "measures": [], "total": 0, "limit": limit, "offset": offset}
    rows = [m for m in d.get("measures") or []
            if (came is None or m["came_true"] == came) and (group is None or m["group"] == group)]
    rows.sort(key=lambda m: (m["in_force_at"] is not None, m["in_force_at"] or m["last"]), reverse=True)
    out = {k: v for k, v in d.items() if k not in ("measures", "windows")}
    return {"source": "seed", **out,
            "windows": [{k: v for k, v in w.items() if k not in HIDDEN} for w in d.get("windows") or []],
            "groups": sorted({m["group"] for m in d.get("measures") or []}),
            "measures": rows[offset:offset + limit], "total": len(rows), "limit": limit, "offset": offset}

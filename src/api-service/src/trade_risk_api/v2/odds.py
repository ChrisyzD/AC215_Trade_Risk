"""Where a storyline's reports say it stands: the stage ladder and the stage two reports confirm.

A policy storyline's reports climb a ladder, rumor -> proposal -> passed -> in_force. A stage counts as confirmed
when two reports carry it (layer 3 reads the stage of each article on its own, and one article can be wrong). The
card shows that stage when no official measure is linked (stories.py), the live strip says when a batch moved it
(live.py), and the news model reads it among its signals (news_model.py).

This module once also held the one-week odds of a storyline's next stage (a hazard model fitted on a month of 2024
GDELT, seed/odds.json). The card stopped showing them in step 3 of docs/official-verification/PLAN.md, and step 7
removed the model, its training script and its file; what is left is what the modules above still read.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime

LADDER = {"rumor": 0, "threatened": 0, "proposal": 1, "passed": 2, "in_force": 3}


def _t(s: dict) -> datetime:
    """When a report was seen (its crawl time)."""
    return datetime.fromisoformat(str(s["crawl_time"]).replace("Z", "+00:00"))


def _date(v: str | None) -> date | None:
    """A date a report states (its first ten characters), or None when there is none to read."""
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def confirmed(reports: list[dict]) -> int | None:
    """The highest stage two reports carry; with fewer than two reports at any stage, the highest one."""
    c = Counter(LADDER[r["stage"]] for r in reports if r.get("stage") in LADDER)
    if not c:
        return None
    two = [k for k, n in c.items() if n >= 2]
    return max(two) if two else (max(c) if sum(c.values()) < 2 else min(c))

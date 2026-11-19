"""Odds that a storyline moves to its next stage before the user's decision: a first, light attempt.

A policy storyline climbs a ladder, rumor -> proposal -> passed -> in_force, and can be suspended or lifted. Each day,
from the reports seen so far, a discrete-time hazard model gives h = P(the storyline confirms a higher stage tomorrow);
over a horizon of H days with today's signals held, P(by then) = 1 - (1 - h)^H, so it answers any lead time. Like a
prediction market it moves with each new report and can jump: a stated effective date, a burst of reports, a first
report of the next stage.

A stage counts as confirmed when two reports carry it (layer 3 reads the stage of each article on its own, and one
article can be wrong). The features and the model are in this file so training (scripts/odds_train.py, on ~1 month of
2024 GDELT; 2025 is the team's sealed period) and serving cannot drift apart. The fitted coefficients live in
seed/odds.json.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from trade_risk_api import config

LADDER = {"rumor": 0, "threatened": 0, "proposal": 1, "passed": 2, "in_force": 3}
REVERSED = {"suspended_or_lifted", "resolved"}
NEXT = {0: "proposal", 1: "passed", 2: "in_force"}
INSTRUMENT = {"import_barrier": "tariff", "trade_defence": "tariff", "export_barrier": "export_curb",
              "trade_agreement": "deal", "sanctions": "sanctions"}
MAJOR = ("US", "EU", "CN")
DEFAULT_PATH = config.SERVICE_DIR / "seed" / "odds.json"


def _t(s: dict) -> datetime:
    return datetime.fromisoformat(str(s["crawl_time"]).replace("Z", "+00:00"))


def _date(v: str | None) -> date | None:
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


@dataclass
class State:
    """A storyline as seen at time `t`: its confirmed stage and the signals of its reports so far."""

    stage: int | None
    x: dict[str, float]


def state(reports: list[dict], t: datetime) -> State:
    seen = sorted((r for r in reports if _t(r) <= t), key=_t)
    pol = [r for r in seen if r.get("category") == "policy"]
    st = confirmed(pol)
    if st is None or st >= 3:
        return State(st, {})
    day = timedelta(days=1)
    last = [r for r in pol if t - _t(r) <= day]
    prev = [r for r in pol if day < t - _t(r) <= 2 * day]
    at = [r for r in pol if LADDER.get(r.get("stage") or "") == st]
    instr = Counter(INSTRUMENT.get(r.get("instrument") or "", "other") for r in pol).most_common(1)[0][0]
    imp = Counter(c for r in pol for c in (r.get("implementers") or [])).most_common(1)
    imp = imp[0][0] if imp else ""
    dirs = Counter(r.get("direction") for r in pol)
    eff = [d for r in pol if (d := _date(r.get("effective_date")))]
    x = {
        f"stage_{st}": 1.0,
        f"instr_{instr}": 1.0,
        f"imp_{imp if imp in MAJOR else 'other'}": 1.0,
        "liberalising": float(dirs["liberalising"] > dirs["restrictive"]),
        "log_reports": math.log1p(len(pol)),
        "log_last24h": math.log1p(len(last)),
        "growth": math.log1p(len(last)) - math.log1p(len(prev)),
        "log_sources": math.log1p(len({r["source"] for r in pol})),
        "log_days_open": math.log1p((t - _t(pol[0])).total_seconds() / 86400),
        "log_days_at_stage": math.log1p((t - _t(at[0])).total_seconds() / 86400) if at else 0.0,
        "higher_claimed": float(any(LADDER.get(r.get("stage") or "", -1) > st for r in pol)),
        "date_stated": float(bool(eff)),
        "date_within_14d": float(any(t.date() < d <= t.date() + timedelta(days=14) for d in eff)),
        "date_passed": float(any(d <= t.date() for d in eff)),
    }
    return State(st, x)


def advanced(reports: list[dict], t: datetime, until: datetime, stage: int) -> bool:
    """Did the storyline confirm a stage above `stage` in (t, until]? Judged on all reports up to `until`."""
    later = [r for r in reports if _t(r) <= until and r.get("category") == "policy"]
    c = Counter(LADDER[r["stage"]] for r in later if r.get("stage") in LADDER and LADDER[r["stage"]] > stage
                and _t(r) > t)
    before = Counter(LADDER[r["stage"]] for r in later if r.get("stage") in LADDER and LADDER[r["stage"]] > stage
                     and _t(r) <= t)
    return any(c[k] + before[k] >= 2 and c[k] >= 1 for k in c)


# --- the fitted model -----------------------------------------------------------------------------------------------

@dataclass
class Model:
    coef: dict[str, float]
    intercept: float
    base: dict[str, float]          # daily hazard by stage, the baseline
    meta: dict

    @classmethod
    def load(cls, path: Path | str | None = None) -> Model | None:
        p = Path(path or DEFAULT_PATH)
        if not p.exists():
            return None
        d = json.loads(p.read_text())
        return cls(coef=d["coef"], intercept=d["intercept"], base=d["base"], meta=d.get("meta", {}))

    def hazard(self, s: State) -> float:
        z = self.intercept + sum(self.coef.get(k, 0.0) * v for k, v in s.x.items())
        return 1 / (1 + math.exp(-z))

    def by(self, s: State, days: int) -> float:
        return 1 - (1 - self.hazard(s)) ** max(days, 1)

    def odds(self, reports: list[dict], t: datetime, days: int) -> dict | None:
        """P(next stage within `days`), now and a day ago, and what moved it. None when there is no ladder to climb
        (a disruption, a stage not read, or already in force)."""
        s = state(reports, t)
        if s.stage is None or not s.x:
            return None
        then = state(reports, t - timedelta(days=1))
        p = self.by(s, days)
        p0 = self.by(then, days) if then.stage == s.stage and then.x else None
        moved = sorted(((k, self.coef.get(k, 0.0) * (v - then.x.get(k, 0.0))) for k, v in s.x.items()),
                       key=lambda kv: -abs(kv[1]))
        return {"next": NEXT[s.stage], "stage": [k for k, v in LADDER.items() if v == s.stage and k != "threatened"][0],
                "days": days, "p": round(p, 3), "p_day_ago": round(p0, 3) if p0 is not None else None,
                "base": round(1 - (1 - self.base.get(str(s.stage), 0.0)) ** max(days, 1), 3),
                "drivers": [k for k, d in moved[:3] if abs(d) > 0.05]}

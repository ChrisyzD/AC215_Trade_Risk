"""How likely a storyline is to move to its next stage within a week, said as a comparison that was checked.

A policy storyline climbs a ladder, rumor -> proposal -> passed -> in_force, and can be suspended or lifted. Each day,
from the reports seen so far, a discrete-time hazard model gives h = P(the storyline confirms a higher stage tomorrow);
over H days with today's signals held, P(by then) = 1 - (1 - h)^H. It moves with each new report: a stated effective
date, a burst of reports, a first report of the next stage.

What the user is told is not that number. A month of data holds too few advances to check a percentage (about 1 in
90 storylines moves in a week), and nothing in it can check a horizon longer than a week. What the data does support
is an ordering, so the answer has three parts, each of which can be traced:

- a band: how the storyline compares with the usual rate for its stage (`BANDS`, on p / base);
- what happened: of the storylines rated in that band by a model that had not seen them, how many did move within
  the week (`track`, written by scripts/odds_train.py);
- why: the signals that push this storyline above or below a typical one at its stage, each with the fact behind it
  (`factors`).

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
HORIZON = 7   # days: the horizon the bands were checked at
# p / base: (lowest ratio, band). The cuts are round numbers fixed before the track record was computed.
BANDS = ((3.0, "much_more"), (1.5, "more"), (2 / 3, "usual"), (0.0, "less"))
# Signals as the user reads them: each groups the model's features that say one thing.
FACTORS = {
    "coverage": ("log_last24h", "growth"),
    "breadth": ("log_reports", "log_sources"),
    "date": ("date_stated", "date_within_14d", "date_passed"),
    "claimed": ("higher_claimed",),
    "age": ("log_days_at_stage", "log_days_open"),
}
FACTOR_MIN = 1.25   # a factor is named when it multiplies the daily odds by at least this, either way


def band(ratio: float) -> str:
    return next(b for lo, b in BANDS if ratio >= lo)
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
    facts: dict | None = None    # the counts and dates behind the signals, for the reader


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
    claims = [r for r in pol if LADDER.get(r.get("stage") or "", -1) > st]
    facts = {"reports": len(pol), "sources": len({r["source"] for r in pol}), "last24h": len(last), "prev24h": len(prev),
             "days_at_stage": round((t - _t(at[0])).total_seconds() / 86400, 1) if at else None,
             "effective_date": min(eff).isoformat() if eff else None,
             "claims_next": len(claims), "claim": claims[-1].get("title") if claims else None}
    return State(st, x, facts)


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
    typical: dict | None = None     # stage -> the average signals of a storyline at that stage (training rows)
    track: dict | None = None       # band -> {"n", "moved"}: what storylines rated in that band went on to do

    @classmethod
    def load(cls, path: Path | str | None = None) -> Model | None:
        p = Path(path or DEFAULT_PATH)
        if not p.exists():
            return None
        d = json.loads(p.read_text())
        return cls(coef=d["coef"], intercept=d["intercept"], base=d["base"], meta=d.get("meta", {}),
                   typical=d.get("typical"), track=d.get("track"))

    def hazard(self, s: State) -> float:
        z = self.intercept + sum(self.coef.get(k, 0.0) * v for k, v in s.x.items())
        return 1 / (1 + math.exp(-z))

    def by(self, s: State, days: int) -> float:
        return 1 - (1 - self.hazard(s)) ** max(days, 1)

    def rating(self, s: State) -> tuple[float, float, str]:
        """P(next stage within HORIZON days), the usual for the stage, and the band the comparison falls in."""
        p = self.by(s, HORIZON)
        base = 1 - (1 - self.base.get(str(s.stage), 0.0)) ** HORIZON
        return p, base, band(p / base if base else 1.0)

    def factors(self, s: State) -> list[dict]:
        """What sets this storyline apart from a typical one at its stage: for each signal, how much it multiplies
        the daily odds (exp of its share of the model's score), largest first."""
        typ = (self.typical or {}).get(str(s.stage))
        if not typ:
            return []
        out = []
        for name, keys in FACTORS.items():
            z = sum(self.coef.get(k, 0.0) * (s.x.get(k, 0.0) - typ.get(k, 0.0)) for k in keys)
            m = math.exp(z)
            if m >= FACTOR_MIN or m <= 1 / FACTOR_MIN:
                out.append({"factor": name, "multiple": round(m, 2), "up": m > 1})
        return sorted(out, key=lambda f: -abs(math.log(f["multiple"])))[:3]

    def odds(self, reports: list[dict], t: datetime, days: int = HORIZON) -> dict | None:
        """How a storyline compares with the usual for its stage, now and a day ago, what the comparison rests on and
        why. None when there is no ladder to climb (a disruption, a stage not read, or already in force). `days` is
        kept for callers that pass the user's horizon; the answer is for HORIZON days, the only horizon checked."""
        s = state(reports, t)
        if s.stage is None or not s.x:
            return None
        then = state(reports, t - timedelta(days=1))
        p, base, b = self.rating(s)
        before = self.rating(then) if then.stage == s.stage and then.x else None
        tr = (self.track or {}).get(b)
        return {"next": NEXT[s.stage], "stage": [k for k, v in LADDER.items() if v == s.stage and k != "threatened"][0],
                "days": HORIZON, "p": round(p, 3), "base": round(base, 3), "ratio": round(p / base, 1) if base else None,
                "band": b, "band_day_ago": before[2] if before else None,
                "p_day_ago": round(before[0], 3) if before else None,
                "track": tr and {"n": tr["n"], "moved": tr["moved"]},
                "usual": (self.track or {}).get("all"),
                "factors": self.factors(s), "facts": s.facts}

"""The news model (step 6 of docs/official-verification/PLAN.md): for each question, a logistic regression on what the
news and the official record show when a forecast is issued.

This file holds the features and the fitted model's arithmetic, so that training (scripts/forecast_train.py, on the
backfilled history replayed by replay.py and on the record's own history) and serving cannot drift apart. No
probability from it is shown. Q1's weights order the user's reported-only news (user_measures.py, the fitted file in
seed/news_model.json); a question's model replaces its base rate only once it has beaten it on the sealed test weeks
(forecast_train.py says how that is judged), and until then forecast.py prices every question from
seed/base_rates.json.

`features` gives one forecast's signals:

- the news, for a storyline at any stage: how many reports and sources, the last day's reports and their growth, how
  long the storyline has run and has stood at its stage, whether a report claims a later stage, whether the reports
  state a date (one within two weeks, one already passed) or a duty rate, and the stage, kind and direction the
  reports give;
- the window, for the questions asked over several;
- Q2, from the official record as it stood then: the measure's legal basis, whether it is decided, whether a start
  is set within the window or after it, the days to that start, and whether its text has an in-transit clause; for
  an antidumping or countervailing case, the steps it has taken (`case_steps`), for each window;
- Q3: whether the announcement is linked to an official measure and how far that has got, the days to the announced
  date, the announced rate.

`reads` says which of them each question's model is fitted on. They were chosen on the weeks before the test period
(PLAN.md, step 6), where the news holds few independent decisions:

- Q1 reads the stage the reports give, whether they state a rate, their direction and the window. The kind of
  measure and the volume and age of the news added nothing on decisions the fit had not seen.
- Q2 has a model for antidumping and countervailing cases only (`ONLY`), on the case's steps: they are most of the
  record's history, and their steps follow a calendar set by law. Every other measure keeps its base rate, as do
  the news signals: on the measures in the news they made the forecasts worse.
- Q3 would read the stage, the direction, the link to the record and the announcement; it has no model so far.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from trade_risk_api.v2 import odds, official

KINDS = ("import_barrier", "export_barrier", "trade_defence", "sanctions", "trade_agreement")   # layer 3's instrument
BASES = {"s338": "presidential", "s122": "presidential", "ieepa": "presidential", "other": "presidential"}
STAGES = {0: "rumor", 1: "proposal", 2: "passed", 3: "in_force"}
P_MIN, P_MAX = 0.01, 0.99            # as forecast.py: no forecast says never or certain
IN_TRANSIT = timedelta(days=60)      # an in-transit clause ends within this of the start it belongs to
# an AD/CVD case's steps, as the record's documents name them (registry official/documents.py)
PRELIMINARY = re.compile(r"preliminary (?:affirmative|negative)|commerce preliminary", re.I)
ITC_FINAL = "itc final vote: affirmative"
_NEWS = ("rate_stated", "liberalising")
_Q3 = ("linked", "decided", "log_days_to_announced", "log_rate", "date_announced")
ONLY = {"q2": "basis_adcvd"}         # a question whose model prices only the forecasts with this signal


def reads(question: str, key: str) -> bool:
    """Is this signal one the question's model is fitted on? (Module docstring.)"""
    if question == "q1":
        return key.startswith(("news_", "window_")) or key in _NEWS
    if question == "q2":
        return key.startswith("case_")
    return key.startswith("news_") or key in _NEWS or key in _Q3


def _days(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 86400


def news(us: list[dict], t: datetime) -> dict[str, float]:
    """The signals of a storyline's reports about a US measure seen by t, at any stage: a forecast is issued for a
    storyline its reports call in force too, until the record agrees."""
    seen = sorted((r for r in us if odds._t(r) <= t), key=odds._t)
    if not seen:
        return {}
    st = odds.confirmed(seen)
    day = timedelta(days=1)
    last = [r for r in seen if t - odds._t(r) <= day]
    prev = [r for r in seen if day < t - odds._t(r) <= 2 * day]
    at = [r for r in seen if st is not None and odds.LADDER.get(r.get("stage") or "") == st]
    dirs = [r.get("direction") for r in seen]
    eff = [d for r in seen if (d := odds._date(r.get("effective_date")))]
    return {
        f"news_{STAGES.get(st, 'no_stage')}": 1.0,
        "liberalising": float(dirs.count("liberalising") > dirs.count("restrictive")),
        "log_reports": math.log1p(len(seen)),
        "log_last24h": math.log1p(len(last)),
        "growth": math.log1p(len(last)) - math.log1p(len(prev)),
        "log_sources": math.log1p(len({r.get("source") for r in seen})),
        "log_days_open": math.log1p(max(0.0, _days(odds._t(seen[0]), t))),
        "log_days_at_stage": math.log1p(max(0.0, _days(odds._t(at[0]), t))) if at else 0.0,
        "higher_claimed": float(st is not None and any(odds.LADDER.get(r.get("stage") or "", -1) > st for r in seen)),
        "date_stated": float(bool(eff)),
        "date_within_14d": float(any(t.date() < d <= t.date() + timedelta(days=14) for d in eff)),
        "date_passed": float(any(d <= t.date() for d in eff)),
        "rate_stated": float(any(r.get("announced_rate") is not None for r in seen)),
    }


def case_steps(v: official.View) -> dict[str, bool]:
    """The steps an antidumping or countervailing case had taken, from its documents public at the view's time:
    Commerce's final determination (the case is decided), before that its preliminary determination (a notice that
    postpones one is no step), and the ITC's final vote for an order."""
    decided = v.stage == "passed"
    titles = [(d.get("stage"), d.get("title") or "") for d in v.docs]
    return {"decided": decided,
            "preliminary": not decided and any(st == "proposal" and PRELIMINARY.search(t) for st, t in titles),
            "itc_final": any(t.lower().startswith(ITC_FINAL) for _, t in titles)}


def features(us: list[dict], as_of: datetime, question: str, window_days: int | None, event: dict,
             m: dict | None = None) -> dict[str, float]:
    """One forecast's signals: the storyline's reports about a US measure (`us`), the question, its window and its
    frozen event definition (forecast.Question.event), and for a forecast on a linked measure the registry's measure
    (`m`), read only as it stood at as_of."""
    x = news(us, as_of)
    kind = event.get("instrument")
    x[f"kind_{kind if kind in KINDS else 'other'}"] = 1.0
    if window_days is not None:
        x[f"window_{window_days}"] = 1.0
    v = official.view(m, as_of) if m else None
    if question == "q2":
        start, by = official.ts(event.get("start_at_issue")), official.ts(event["by"])
        basis = event.get("instrument_official") or ""
        x[f"basis_{BASES.get(basis, basis)}"] = 1.0
        x["decided"] = float(event.get("stage") == "passed")
        x["start_in_window"] = float(start is not None and start <= by)
        x["start_after_window"] = float(start is not None and start > by)
        x["log_days_to_start"] = math.log1p(max(0.0, _days(as_of, start))) if start else 0.0
        # the record keeps the clause of the measure's latest schedule only: it is read when it belongs to the start
        # known at as_of (goods in transit are let in for some weeks after that start)
        transit = official.ts(m.get("in_transit_until")) if m else None
        x["in_transit"] = float(start is not None and transit is not None and start <= transit <= start + IN_TRANSIT)
        if basis == "adcvd" and v is not None:
            # one set per window: how soon an order follows a step differs between eight weeks and twelve
            x[f"case_w{window_days}"] = 1.0
            for step, taken in case_steps(v).items():
                x[f"case_{step}_w{window_days}"] = float(taken)
    if question in ("q3_date", "q3_rate"):
        x["linked"] = float(v is not None)
        x["decided"] = float(v is not None and v.stage != "proposal")
        day = odds._date(event.get("announced"))
        if question == "q3_date" and day:
            x["log_days_to_announced"] = math.log1p(max(0, (day - as_of.date()).days))
        if question == "q3_rate":
            x["log_rate"] = math.log1p(float(event.get("announced_rate") or 0.0))
            x["date_announced"] = float(day is not None)
    return x


@dataclass
class Model:
    """The fitted models, one per question: `questions[q] = {"coef": {feature: weight}, "intercept": float, ...}`, the
    weights on the features as `features` gives them. A question with no entry, or with `"fitted": false`, has no
    model (too few past cases). A model with `"only": signal` prices only the forecasts that have that signal."""

    version: str
    questions: dict[str, dict]
    meta: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path | str) -> Model | None:
        p = Path(path)
        if not p.exists():
            return None
        d = json.loads(p.read_text(encoding="utf-8"))
        return cls(version=d["version"], questions=d["questions"],
                   meta={k: v for k, v in d.items() if k not in ("version", "questions")})

    def p(self, question: str, x: dict[str, float]) -> float | None:
        """The probability for one forecast's features, within P_MIN and P_MAX; None when the question has no model,
        or its model does not price this forecast."""
        q = self.questions.get(question)
        if not q or not q.get("fitted", True) or (q.get("only") and not x.get(q["only"])):
            return None
        z = q["intercept"] + sum(w * x.get(k, 0.0) for k, w in q["coef"].items())
        return min(P_MAX, max(P_MIN, 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))))

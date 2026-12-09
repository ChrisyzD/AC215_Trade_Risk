"""Fit the news model (step 6 of docs/official-verification/PLAN.md) and score it against the baselines.

    uv run --with scikit-learn python scripts/forecast_train.py --stories FILE --record DIR [--work DIR] [--open-test]

`--stories` is the backfilled news (story rows as `processor stories` writes them, one stretch of whole weeks),
`--record` a `registry official-build` folder. scripts/forecast_step6.sh exports the first from the backfill and
calls this.

**Rows.** Every day of the stretch is replayed as the live path would have seen it (trade_risk_api.v2.replay): the
storylines of that day's feed, the questions forecast.questions asks of each, settled by settle.settle against the
record. One row is one forecast: a storyline (or a measure it is linked to) on one day, one question, one window. Its
features are news_model.features.

**The split is by the day a forecast is issued, and the dates are fixed here.** Forecasts issued from TEST_FROM to
TEST_TO are the sealed test period: the latest third or so of what the backfill's budget covers. Everything is fitted
on what came before TEST_FROM:

- the base rates (scripts/base_rates.py with `--until`): the baseline the model has to beat;
- the model, one logistic regression per question (news_model.Model), on the signals news_model.reads names, with
  the penalty in PENALTY. A question with fewer than MIN_UNITS units, or fewer than MIN_RARE decision events of
  either outcome, is not fitted, and its base rate stays.
  - Q1 and Q3 are fitted on the forecasts issued before the cut, each unit counting once whatever its number of rows.
  - Q2 is fitted on the official record's own history (base_rates.q2_history: every measure, every week since 2025,
    the cases the Q2 base rate counts), with the signals a forecast on that measure would have had that week. Only
    the weeks whose outcome was known before the cut are used, each counting once. Its model prices antidumping and
    countervailing cases only (news_model.ONLY); a forecast on any other measure keeps its base rate, and the scores
    of "the model" below are of the forecasts with the model in place.

**How the signals and the penalties were chosen** (2026-12-03, on the fitting weeks only; PLAN.md has the numbers).
The fitting weeks hold few independent decisions: every Q1 forecast that came true goes back to 8 official decisions,
every Q3 forecast that did not to 3 (5 and 1 on the record rebuilt 2026-12-09). So each candidate was read in the three views below, and a change was kept only
when it held in all of them. Choosing the penalty by cross-validation inside the fit was dropped: with so few
decisions it jumped between the strongest and the weakest value from one fold to the next.

**Validation** uses only the weeks before TEST_FROM, in three views, and is what a run prints by default:

- *in time*: the same split as the test, inside the fitting weeks: fitted before their last third (in whole weeks),
  scored on the rest;
- *rolling*: the last ROLLING blocks of BLOCK days, each scored by a fit on what came before it;
- *decisions held out*: every forecast of the fitting weeks, scored by a fit (base rates and model) that left out
  its whole decision event, in FOLDS groups of decision events. It asks the hardest question, whether the model
  says anything about a decision it has not seen, and it has no gain from one decision settling forecasts on both
  sides of a date.

The model file a run writes is fitted on every week before TEST_FROM.

**The test period is read only with `--open-test`.** Without it no day from TEST_FROM on is replayed, so no outcome of
the test period is computed, cached or printed. With it, the same fit is scored on the test period, and the opening
is recorded in `<work>/TEST_OPENED.jsonl`. It is meant to be run once, when the record has been rebuilt after the
test period's last forecast came due (it is refused before that, unless `--allow-not-due`); from then on the period
is used, and a later change to the features or the model needs new weeks.

**Scoring.** Brier score and log loss (probabilities clipped to 1% and 99%) of the model, the base rate and the fixed
baselines each forecast carries (Q2: trusting the official date; Q3: trusting the announcement).

- A *unit* is what a forecast is about when it is issued (replay.unit): the storyline's thread (replay.follow) for a
  forecast on news alone, the measure for a forecast on a linked measure. A score is the mean over units of each
  unit's mean loss, so a storyline forecast on thirty days counts as much as one forecast on three.
- A *decision event* joins the units one official decision settles: measures that share a document, and the threads
  settled by them. Intervals come from resampling decision events (BOOT times), not rows: one proclamation moves
  dozens of storylines at once.
- `new` units were not forecast before the cut. A thread or a measure also forecast before it has, in the fitting
  rows, its own earlier forecasts with outcomes that were only known later, which neither the model nor the base
  rates would have live; the scores on `all` units include them and flatter both. (Q2's base rate counts every
  measure of the record week by week, in the news or not, so a measure new to the news can still have its own
  earlier weeks in it. Q2's model does not: it is fitted only on outcomes known before the cut.)

**The rule, fixed before the test is opened** (`verdict`): a question's model replaces its base rate when, on the test
period's new units, its Brier score is lower in at least RULE_SHARE of the resamples and its log loss is not higher,
and on all the test period's units its Brier score is not higher. Q2's model must also, on all units, have a Brier
score not higher than trusting the official date (RULE_FIXED: the baseline a reader could use without any model).
Otherwise the base rate stays. The user confirmed the rule on 2026-12-09, and added Q2's last condition, before the
test period was opened.

**What this cannot show.** A forecast issued before the cut settles up to 13 weeks later, so the fitting rows' outcomes
include events after the cut (except for Q2's model). That is the same for the model and the base rates, so the
comparison between them is fair, but both know more of the period than they would live. A new unit can also be an
old story: news that stops for a week and resumes starts a new thread, and one decision can settle a thread on each
side of the cut. Leaving such units out would select on the outcome (only forecasts that came true have a decision),
so they are counted instead (`shared`: the new units whose decision event also holds a unit forecast before the
cut); the view with decisions held out is free of it. Outcomes rest on the linker and carry its errors. And the
signals were chosen on the same weeks the validation reads, so its numbers flatter the choice: the test period is
the only reading that does not.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import base_rates as B  # noqa: E402

from trade_risk_api.v2 import forecast, news_model, official, replay  # noqa: E402

TEST_FROM = date(2026, 8, 3)          # a Monday: forecasts issued from this day are the sealed test period
TEST_TO = date(2026, 9, 6)            # the backfill's last day
QUESTIONS = ("q1", "q2", "q3_date", "q3_rate")
FIXED = {"q2": "official_date", "q3_date": "as_announced", "q3_rate": "as_announced"}     # baselines beside the rate
RECORD = ("q2",)                      # the questions fitted on the record's history; the others, on the news replayed
# sklearn's C (a smaller one penalises more). Q1's is strong: all that came true goes back to a handful of decisions.
# Q2's hardly binds: a few weights on thousands of measure-weeks.
PENALTY = {"q1": 0.03, "q2": 1.0, "q3_date": 0.03, "q3_rate": 0.03}
FOLDS = 5                             # the groups of decision events held out in turn
BLOCK = timedelta(days=14)            # the rolling view's blocks ...
ROLLING = 4                           # ... and how many of them, back from the test period
ROLLING_MIN = timedelta(days=21)      # a block is scored only with at least this much news before it
MIN_UNITS = 30                        # a question is fitted on at least this many units ...
MIN_RARE = 5                          # ... and this many decision events of either outcome
BOOT = 1000
SEED = 6
RULE_SHARE = 0.95
RULE_UNITS = 20                       # the rule needs at least this many new units in the test period
RULE_FIXED = {"q2": "official_date"}  # ... and this question's model must not lose to this baseline on all units


def midnight(d: date) -> datetime:
    return datetime.combine(d, time(0), tzinfo=UTC)


def day(s: str) -> date:
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


# --- the forecasts as rows ------------------------------------------------------------------------------------------

def table(days: list[dict]) -> list[dict]:
    """One row per forecast of the replayed days."""
    rows = []
    for d in days:
        for c in d["cases"]:
            for q in c["questions"]:
                rows.append({"day": day(d["day"]), "full": d["full"], "thread": f"t{c['thread']}", "anchor": c["anchor"],
                             "question": q["question"], "window": q["window_days"], "measure_id": q["measure_id"],
                             "unit": replay.unit(c["thread"], q), "chain": q["chain"], "fixed": q["fixed"],
                             "outcome": q["outcome"], "y": q["y"], "settled_by": replay.settled_by(q), "x": q["x"],
                             "title": c["title"]})
    return rows


def record_rows(history: list[dict]) -> list[dict]:
    """The record's history (base_rates.q2_history) as rows for Q2's model: one per measure, week and window, with the
    signals a forecast on that measure would have had that week from the record alone (no news), and the outcome the
    base rate counts. `due` is when that outcome was known."""
    rows = []
    for h in history:
        m, v, t = h["measure"], h["view"], h["at"]
        for c in h["cases"]:
            event = {"kind": "q2", "measure_id": v.id, "instrument_official": v.instrument, "stage": v.stage,
                     "start_at_issue": forecast.iso(h["start"]), "by": forecast.iso(c["by"])}     # as forecast.questions
            rows.append({"day": t.date(), "due": c["due"], "question": "q2", "window": c["window"], "measure_id": v.id,
                         "unit": f"m:{v.id}", "y": c["y"], "settled_by": [],
                         "x": news_model.features([], t, "q2", c["window"], event, m)})
    return rows


def decision_events(rows: list[dict], data: dict) -> dict[str, str]:
    """Each unit's decision event: measures that share an official document are one event, and so is a thread with
    the measures its forecasts were settled by. Named by its first member, so the same on every run."""
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def join(a: str, b: str) -> None:
        a, b = find(a), find(b)
        if a != b:
            parent[max(a, b)] = min(a, b)

    docs: dict[str, str] = {}
    for m in data["measures"]:
        for e in m.get("timeline") or []:
            if e.get("source") != "derived" and e.get("doc_id"):
                join(f"m:{m['measure_id']}", docs.setdefault(e["doc_id"], f"m:{m['measure_id']}"))
    for r in rows:
        for mid in r["settled_by"]:
            join(r["unit"], f"m:{mid}")
    return {r["unit"]: find(r["unit"]) for r in rows}


def widen(rows: list[dict], col: str) -> None:
    """A longer window holds the shorter one: its probability is never lower (as forecast.questions prices them)."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        if r["window"] is not None and r.get(col) is not None:
            groups[r["day"], r["anchor"], r["question"], r["measure_id"]].append(r)
    for g in groups.values():
        best = 0.0
        for r in sorted(g, key=lambda r: r["window"]):
            best = r[col] = max(best, r[col])


def price(rows: list[dict], rates: forecast.BaseRates, model: news_model.Model | None) -> None:
    """Each row's probabilities: the base rate (`base`), the forecast with the model in place (`model`: the model's
    where it prices the forecast, `by_model`, else the base rate) and the fixed baseline the row carries."""
    for r in rows:
        got = rates.estimate(r["chain"])
        r["base"] = got[0] if got else None
        p = model.p(r["question"], r["x"]) if model else None
        r["by_model"] = p is not None
        r["model"] = p if p is not None else r["base"]
        name = FIXED.get(r["question"])
        if name:
            r[name] = r["fixed"].get(name)
    widen(rows, "base")
    widen(rows, "model")


# --- fitting --------------------------------------------------------------------------------------------------------

def _weights(rows: list[dict]) -> list[float]:
    n = Counter(r["unit"] for r in rows)
    return [1.0 / n[r["unit"]] for r in rows]          # each unit counts once


def _fit(rows: list[dict], question: str, C: float, by_unit: bool = True) -> dict:
    """A logistic regression on the question's signals (news_model.reads), standardised, returned as weights on the
    signals as they are. Each unit counts once, or each row."""
    from sklearn.linear_model import LogisticRegression

    keys = sorted({k for r in rows for k in r["x"] if news_model.reads(question, k)})
    cols = [[r["x"].get(k, 0.0) for r in rows] for k in keys]
    mean = [sum(c) / len(c) for c in cols]
    scale = [math.sqrt(sum((v - m) ** 2 for v in c) / len(c)) or 1.0 for c, m in zip(cols, mean)]
    X = [[(r["x"].get(k, 0.0) - m) / s for k, m, s in zip(keys, mean, scale)] for r in rows]
    lr = LogisticRegression(C=C, max_iter=5000).fit(X, [r["y"] for r in rows],
                                                    sample_weight=_weights(rows) if by_unit else None)
    std = [float(b) for b in lr.coef_[0]]
    return {"coef": {k: b / s for k, b, s in zip(keys, std, scale)},
            "intercept": float(lr.intercept_[0]) - sum(b * m / s for b, m, s in zip(std, mean, scale)),
            "standardised": dict(zip(keys, std))}


def _fold(event: str) -> int:
    return int(hashlib.sha256(event.encode()).hexdigest(), 16) % FOLDS


def fit_question(question: str, rows: list[dict], events: dict[str, str]) -> dict:
    """One question's model from its fitting rows, or why there is none."""
    units = {r["unit"] for r in rows}
    seen = {y: {events[r["unit"]] for r in rows if r["y"] == y} for y in (0, 1)}
    on_record = question in RECORD
    info = {"rows": len(rows), "units": len(units), "events": len({events[u] for u in units}),
            "events_happened": len(seen[1]), "events_did_not": len(seen[0]),
            "fitted_on": "the record's history, each measure-week once" if on_record else
                         "the news replayed, each unit once"}
    only = news_model.ONLY.get(question)
    if only:
        info["only"] = only
    if len(units) < MIN_UNITS or min(len(seen[0]), len(seen[1])) < MIN_RARE:
        return {"fitted": False, **info,
                "reason": f"too few past cases: {len(units)} units, {len(seen[1])} decision events that happened and "
                          f"{len(seen[0])} that did not (at least {MIN_UNITS} units and {MIN_RARE} of each)"}
    C = PENALTY[question]
    return {"fitted": True, **info, "C": C, **_fit(rows, question, C, by_unit=not on_record)}


class Past(NamedTuple):
    """What a run fits and scores on: the record, the replayed days and their forecasts (`rows`), the record's history
    (`history`) and its rows for Q2's model (`cases`), and every unit's decision event."""

    record: dict
    name: str
    days: list[dict]
    rows: list[dict]
    history: list[dict]
    cases: list[dict]
    events: dict[str, str]


def past(days: list[dict], data: dict, name: str, history: list[dict] | None = None) -> Past:
    """`history` is the record's before the test period, whatever days are given: Q2's model never reads a later week."""
    history = B.q2_history(data, midnight(TEST_FROM)) if history is None else history
    rows, cases = table(days), record_rows(history)
    return Past(data, name, days, rows, history, cases, decision_events(rows + cases, data))


def fit(d: Past, cut: date, skip: frozenset[str] = frozenset()) -> tuple[dict, news_model.Model]:
    """The base rates and the model from what came before `cut`: the forecasts issued before it and, for Q2's model,
    the record's weeks whose outcome was known before it. `skip` names decision events left out of both."""
    until = midnight(cut)
    rates = B.build(d.record, [(d.name, [])], until=until, replayed={d.name: d.days}, history=d.history,
                    skip=(lambda unit: d.events.get(unit) in skip) if skip else None)
    news = [r for r in d.rows if r["day"] < cut and r["full"] and r["y"] is not None and d.events[r["unit"]] not in skip]
    cases = [r for r in d.cases if r["due"] <= until and d.events[r["unit"]] not in skip]
    fitted = {}
    for q in QUESTIONS:
        only = news_model.ONLY.get(q)
        rows = [r for r in (cases if q in RECORD else news) if r["question"] == q and (not only or r["x"].get(only))]
        fitted[q] = fit_question(q, rows, d.events)
    digest = hashlib.sha256(json.dumps(fitted, sort_keys=True).encode()).hexdigest()[:8]
    first = min((r["day"] for r in news), default=None)
    model = news_model.Model(version=f"{cut - timedelta(days=1):%Y%m%d}-{digest}", questions=fitted,
                             meta={"fitted_before": cut.isoformat(), "fitted_from": first and first.isoformat(),
                                   "base_rates": rates["version"], "code": replay.code_version()})
    return rates, model


# --- scoring --------------------------------------------------------------------------------------------------------

def _clip(p: float) -> float:
    return min(forecast.P_MAX, max(forecast.P_MIN, p))


def compare(rows: list[dict], cols: list[str], events: dict[str, str]) -> dict | None:
    """The columns' scores on these rows, each unit counting once; the model against the base rate with an interval
    from resampled decision events."""
    if not rows:
        return None
    per: dict[str, dict] = {}
    for r in rows:
        u = per.setdefault(r["unit"], {"n": 0, "y": 0.0, **{f"b_{c}": 0.0 for c in cols}, **{f"l_{c}": 0.0 for c in cols}})
        u["n"] += 1
        u["y"] += r["y"]
        for c in cols:
            u[f"b_{c}"] += (r[c] - r["y"]) ** 2
            u[f"l_{c}"] -= math.log(_clip(r[c]) if r["y"] else 1 - _clip(r[c]))
    by_event: dict[str, list[dict]] = defaultdict(list)
    for unit, u in per.items():
        by_event[events[unit]].append({k: v / u["n"] for k, v in u.items() if k != "n"})
    groups = [{k: sum(u[k] for u in us) for k in us[0]} | {"units": len(us)} for _, us in sorted(by_event.items())]

    def mean(gs: list[dict], k: str) -> float:
        return sum(g[k] for g in gs) / sum(g["units"] for g in gs)

    out = {"rows": len(rows), "units": len(per), "events": len(groups), "rate": round(mean(groups, "y"), 4),
           "brier": {c: round(mean(groups, f"b_{c}"), 4) for c in cols},
           "log_loss": {c: round(mean(groups, f"l_{c}"), 4) for c in cols}}
    if "model" in cols and "base" in cols:
        rnd = random.Random(SEED)
        diffs = []
        for _ in range(BOOT):
            gs = rnd.choices(groups, k=len(groups))
            diffs.append(mean(gs, "b_model") - mean(gs, "b_base"))
        diffs.sort()
        out["model_minus_base"] = {"brier": round(mean(groups, "b_model") - mean(groups, "b_base"), 4),
                                   "low": round(diffs[int(0.05 * BOOT)], 4), "high": round(diffs[int(0.95 * BOOT) - 1], 4),
                                   "model_better_share": round(sum(d < 0 for d in diffs) / BOOT, 3)}
    return out


def verdict(new: dict | None, every: dict | None, fixed: str | None = None) -> dict:
    """The rule (module docstring): does a question's model replace its base rate, on these scores? `fixed`: a
    baseline the model must also not lose to on all units (RULE_FIXED)."""
    if not new or "model_minus_base" not in new:
        return {"use_model": False, "why": "no model was fitted" if new else "no new units to score"}
    if new["units"] < RULE_UNITS:
        return {"use_model": False, "why": f"only {new['units']} new units (the rule needs {RULE_UNITS})"}
    d = new["model_minus_base"]
    checks = {f"lower Brier score on new units in {RULE_SHARE:.0%} of resamples": d["model_better_share"] >= RULE_SHARE,
              "log loss not higher on new units": new["log_loss"]["model"] <= new["log_loss"]["base"],
              "Brier score not higher on all units": every["brier"]["model"] <= every["brier"]["base"]}
    if fixed:
        checks[f"Brier score not higher than the {NAMES[fixed]}'s on all units"] = \
            every["brier"]["model"] <= every["brier"][fixed]
    failed = [k for k, ok in checks.items() if not ok]
    return {"use_model": not failed, "why": "every condition holds" if not failed else "not met: " + "; ".join(failed)}


def priced(d: Past, rates_doc: dict, model: news_model.Model, start: date, end: date,
           held: frozenset[str] | None = None) -> list[dict]:
    """The forecasts issued from `start` to `end` (copies), each with its probabilities (`price`), whether its unit is
    `new` (not forecast before `start`) and, when new, whether it shares its decision event with an earlier unit.
    `held`: only the forecasts of these decision events, on days with a full feed."""
    known = {r["thread"] for r in d.rows if r["day"] < start} | {f"m:{r['measure_id']}" for r in d.rows
                                                                 if r["day"] < start and r["measure_id"]}
    before = {d.events[u] for u in known if u in d.events}       # the decision events of what was forecast before
    rows = [dict(r) for r in d.rows if start <= r["day"] <= end
            and (held is None or (r["full"] and d.events[r["unit"]] in held))]
    price(rows, forecast.BaseRates(version=rates_doc["version"], cells=rates_doc["cells"]), model)
    for r in rows:
        r["new"] = r["unit"] not in known
        r["shared"] = r["new"] and d.events[r["unit"]] in before
    return rows


def summary(rows: list[dict], events: dict[str, str]) -> dict:
    """Priced forecasts scored for each question, on all units and on the new ones. A question has a `model` column
    when a model priced any of its forecasts."""
    out = {}
    for q in QUESTIONS:
        mine = [r for r in rows if r["question"] == q]
        ok = [r for r in mine if r["y"] is not None and r["base"] is not None]
        cols = (["model"] if any(r["by_model"] for r in ok) else []) + ["base"] + ([FIXED[q]] if q in FIXED else [])
        every = compare(ok, cols, events)
        fresh = [r for r in ok if r["new"]]
        new = compare(fresh, cols, events)
        out[q] = {"forecasts": len(mine), "outcomes": dict(Counter(r["outcome"] for r in mine)),
                  "no_base_rate": sum(r["y"] is not None and r["base"] is None for r in mine),
                  "all": every, "new": new, "verdict": verdict(new, every, RULE_FIXED.get(q)),
                  "units_by_model": len({r["unit"] for r in ok if r["by_model"]}),
                  "shared": len({r["unit"] for r in fresh if r["shared"]}),
                  "by_window": {str(w): compare([r for r in ok if r["window"] == w], cols, events)
                                for w in sorted({r["window"] for r in ok if r["window"] is not None})}}
    return out


def in_time(d: Past, rates: dict, model: news_model.Model, start: date, end: date) -> dict:
    """One fit scored on the forecasts issued from `start` to `end`: the validation in time, and the test."""
    return {"from": start.isoformat(), "to": end.isoformat(), "base_rates": rates["version"], "model": model.version,
            "fitted_before": model.meta["fitted_before"], "questions": summary(priced(d, rates, model, start, end), d.events)}


def rolling(d: Past, first: date) -> dict | None:
    """The last ROLLING blocks before the test period, each scored by a fit on what came before it; None when the news
    starts too late for any."""
    starts = [s for k in range(ROLLING, 0, -1) if (s := TEST_FROM - k * BLOCK) - first >= ROLLING_MIN]
    if not starts:
        return None
    rows = []
    for s in starts:
        rates, model = fit(d, s)
        rows += priced(d, rates, model, s, s + BLOCK - timedelta(days=1))
    return {"from": starts[0].isoformat(), "to": (TEST_FROM - timedelta(days=1)).isoformat(),
            "blocks": [s.isoformat() for s in starts], "questions": summary(rows, d.events)}


def held_out(d: Past, first: date) -> dict:
    """Every forecast before the test period, scored by a fit that left its decision event out."""
    last = TEST_FROM - timedelta(days=1)
    rows = []
    for i in range(FOLDS):
        held = frozenset(e for e in set(d.events.values()) if _fold(e) == i)
        rates, model = fit(d, TEST_FROM, held)
        rows += priced(d, rates, model, first, last, held)
    return {"from": first.isoformat(), "to": last.isoformat(), "folds": FOLDS, "questions": summary(rows, d.events)}


# --- the report -----------------------------------------------------------------------------------------------------

NAMES = {"model": "model", "base": "base rate", "official_date": "official date", "as_announced": "as announced"}
STEPS = (("under investigation, no preliminary determination", ()), ("preliminary determination made", ("preliminary",)),
         ("decided (Commerce's final determination)", ("decided",)),
         ("decided, and the ITC's final vote for an order", ("decided", "itc_final")))


def lines(title: str, intro: str, s: dict, parts: tuple[str, ...] = ("all", "new")) -> list[str]:
    out = [f"## {title}: forecasts issued {s['from']} to {s['to']}", "", intro, "",
           "| Question | Units | Forecasts | Decision events | Came true | Brier score | Log loss | Model − base rate "
           "(Brier; 90% interval) | Model better in |", "|---|---|---|---|---|---|---|---|---|"]
    for q in QUESTIONS:
        t = s["questions"][q]
        for part in parts:
            c = t[part]
            if not c:
                out.append(f"| {q} | {part} 0 | | | | | | | |")
                continue
            d = c.get("model_minus_base")
            out.append(f"| {q} | {part} {c['units']} | {c['rows']} | {c['events']} | {c['rate']:.0%} | "
                       + ", ".join(f"{NAMES[k]} {v:.3f}" for k, v in c["brier"].items()) + " | "
                       + ", ".join(f"{NAMES[k]} {v:.3f}" for k, v in c["log_loss"].items()) + " | "
                       + (f"{d['brier']:+.4f} ({d['low']:+.4f} to {d['high']:+.4f}) | {d['model_better_share']:.0%} |"
                          if d else "no model | |"))
    return out + [""]


def notes(s: dict, model: news_model.Model) -> list[str]:
    """Per question: what was fitted, what the rule says on these scores, and what was left out of them."""
    out = []
    for q in QUESTIONS:
        t, f = s["questions"][q], model.questions[q]
        left = {k: v for k, v in t["outcomes"].items() if k in ("not_due", "void")}
        note = f"; not scored: {left}" if left else ""
        note += f"; {t['no_base_rate']} with no base rate" if t["no_base_rate"] else ""
        note += f"; new units sharing a decision event with an earlier one: {t['shared']}" if t["shared"] else ""
        if f["fitted"] and f.get("only") and t["all"]:
            note += f"; the model prices {t['units_by_model']} of the {t['all']['units']} units, the rest keep the base rate"
        out.append(f"- **{q}**: " + (f"model fitted on {f['units']} units, {f['events_happened']} decision events that "
                                     f"happened and {f['events_did_not']} that did not ({f['fitted_on']}; C = {f['C']})"
                                     if f["fitted"] else f"no model ({f['reason']})")
                   + f". By the rule: {'the model' if t['verdict']['use_model'] else 'the base rate'} "
                     f"({t['verdict']['why']}){note}.")
    return out + [""]


def weights(model: news_model.Model) -> list[str]:
    out = ["## The fitted weights", "", "On standardised signals, largest first.", ""]
    for q in QUESTIONS:
        f = model.questions[q]
        if f["fitted"]:
            top = sorted(f["standardised"].items(), key=lambda kv: -abs(kv[1]))[:10]
            out.append(f"- **{q}**: " + ", ".join(f"{k} {v:+.2f}" for k, v in top if abs(v) >= 0.005))
    f = model.questions["q2"]
    if f["fitted"] and f.get("only") == "basis_adcvd":
        out += ["", "What Q2's model says of an antidumping or countervailing case, by the steps it has taken:", "",
                "| The case | " + " | ".join(f"In force within {w // 7} weeks" for w in forecast.WINDOWS["q2"]) + " |",
                "|---|" + "---|" * len(forecast.WINDOWS["q2"])]
        for label, steps in STEPS:
            ps = [model.p("q2", {"basis_adcvd": 1.0, f"case_w{w}": 1.0, **{f"case_{k}_w{w}": 1.0 for k in steps}})
                  for w in forecast.WINDOWS["q2"]]
            out.append(f"| {label} | " + " | ".join(f"{p:.0%}" for p in ps) + " |")
    return out + [""]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--stories", required=True, type=Path, help="the backfilled story rows, one stretch (JSONL)")
    ap.add_argument("--record", required=True, type=Path, help="a registry official-build folder (measures.json)")
    ap.add_argument("--work", type=Path, help="where the replay cache and the results go (default: beside --stories)")
    ap.add_argument("--open-test", action="store_true",
                    help=f"also score the sealed test period ({TEST_FROM} to {TEST_TO}); recorded in TEST_OPENED.jsonl")
    ap.add_argument("--allow-not-due", action="store_true",
                    help="open the test period although the record was built before its last forecast comes due")
    ap.add_argument("--workers", type=int, default=8, help="processes replaying the days")
    a = ap.parse_args(argv)
    work = a.work or a.stories.parent
    work.mkdir(parents=True, exist_ok=True)
    data = B.load_record(a.record)
    last_due = replay.end_of(TEST_TO) + timedelta(days=max(forecast.WINDOWS["q2"])) + forecast.Q2_GRACE
    if a.open_test and official.ts(data["as_of"]) < last_due and not a.allow_not_due:
        sys.exit(f"the record was built {data['as_of'][:16]}, before the test period's last forecast comes due "
                 f"({last_due:%Y-%m-%d %H:%M} UTC): rebuild it after that (registry official-pull --build), or pass "
                 f"--allow-not-due to open the test period without the forecasts not yet due")
    last = TEST_TO if a.open_test else TEST_FROM - timedelta(days=1)
    stories = [r for r in forecast._jsonl(a.stories) if "meta" not in r and replay.day_of(r) <= last]
    seen = sorted({replay.day_of(r) for r in stories})
    if not seen or seen[0] + timedelta(days=13) >= TEST_FROM:
        sys.exit(f"{a.stories}: at least two weeks before {TEST_FROM} are needed to fit and validate")
    days = replay.run(stories, data, last=last, cache=work / "replay", workers=a.workers)
    name = a.stories.name
    d = past([x for x in days if day(x["day"]) < TEST_FROM], data, name)
    end = TEST_FROM - timedelta(days=1)

    weeks = (TEST_FROM - seen[0]).days // 7
    valid_from = TEST_FROM - timedelta(weeks=max(1, round(weeks / 3)))
    v_rates, v_model = fit(d, valid_from)
    valid = in_time(d, v_rates, v_model, valid_from, end)
    rolled = rolling(d, seen[0])
    full = next(day(x["day"]) for x in d.days if x["full"])          # the first day whose feed has all its days
    held = held_out(d, full)

    rates, model = fit(d, TEST_FROM)
    doc = {"version": model.version, "questions": model.questions, **model.meta, "stories": name,
           "stories_days": [f"{seen[0]:%Y%m%d}", f"{min(seen[-1], end):%Y%m%d}"],
           "record_as_of": data["as_of"], "test_period": [TEST_FROM.isoformat(), TEST_TO.isoformat()]}
    (work / "news_model.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    (work / "base_rates_fit.json").write_text(json.dumps(rates, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    report = {"written_at": forecast.iso(datetime.now(UTC)), "stories": name, "record_as_of": data["as_of"],
              "code": replay.code_version(), "test_period": doc["test_period"], "validation": valid,
              "validation_rolling": rolled, "validation_held_out": held,
              "fit": {q: {k: v for k, v in f.items() if k not in ("coef", "standardised")}
                      for q, f in model.questions.items()}, "test": None}
    opened = work / "TEST_OPENED.jsonl"
    text = [f"# The news model against the baselines ({name}, record as of {data['as_of'][:10]})", "",
            "\"Model\" is the forecast with the model in place: the model's where it prices the forecast, else the base "
            "rate. A unit is a storyline or a measure and counts once; intervals resample decision events.", ""]
    text += lines("Validation in time", f"Base rates `{valid['base_rates']}` and model `{valid['model']}`, both fitted "
                  f"on what came before {valid['fitted_before']}.", valid)
    text += notes(valid, v_model)
    if rolled:
        text += lines("Validation, rolling", f"{len(rolled['blocks'])} blocks of {BLOCK.days} days "
                      f"(from {', '.join(rolled['blocks'])}), each scored by base rates and a model fitted on what came "
                      "before it. New: not forecast before its block.", rolled)
    text += lines("Validation, decisions held out", f"Every forecast of the fitting weeks, scored by base rates and a "
                  f"model fitted without its decision event ({FOLDS} groups of decision events, each left out in turn).",
                  held, parts=("all",))
    if a.open_test:
        t = past(days, data, name, d.history)
        test = in_time(t, rates, model, TEST_FROM, TEST_TO)
        report["test"] = test
        with opened.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"opened_at": report["written_at"], "stories": name, "record_as_of": data["as_of"],
                                 "code": report["code"], "model": model.version, "base_rates": rates["version"],
                                 "verdicts": {q: x["verdict"] for q, x in test["questions"].items()}}) + "\n")
        text += lines("The test period", f"Base rates `{test['base_rates']}` and model `{test['model']}`, both fitted "
                      f"on what came before {test['fitted_before']}.", test)
        text += notes(test, model)
    else:
        text += [f"## The test period ({TEST_FROM} to {TEST_TO}) is sealed", "",
                 "Not replayed and not scored in this run; `--open-test` scores it.", ""]
    times = len(forecast._jsonl(opened))
    if times:
        text += [f"The test period has been opened {times} time(s): `{opened}`.", ""]
    text += weights(model)
    (work / "report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    (work / "report.md").write_text("\n".join(text), encoding="utf-8")
    print("\n".join(text))
    print(f"written: {work / 'report.md'}, report.json, news_model.json, base_rates_fit.json")


if __name__ == "__main__":
    main(sys.argv[1:])

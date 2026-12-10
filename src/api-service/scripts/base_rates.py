"""Base rates for the three questions (step 3 of docs/official-verification/PLAN.md), written to seed/base_rates.json.

    uv run python scripts/base_rates.py --record DIR [--stories FILE ...] [--until TIME] [--out seed/base_rates.json]

The forecasts of trade_risk_api.v2.forecast are priced from these counts until step 6's news model beats them. Every
count is of past cases replayed through the same code the live path runs, so a rate means what a forecast means:

- **Q2 (official to collected)**, from the official record (`--record`, a `registry official-build` folder): every
  measure, every week from 2025 on while it was proposed or decided but not in force, seen as it stood that week
  (official.view, with the start as then known), asked whether it was in force by 8 and 12 weeks later. By legal basis
  (Section 232, 301, AD/CVD, export controls, Section 201, other presidential actions), stage, and whether a start was
  set within the window, after it, or not at all.
- **Q1 (news to official) and Q3 (landing as announced)**, from news (`--stories`, files of story rows as
  `processor stories` writes them; each file is one stretch of days), replayed day by day as the live path would have
  seen it (replay.run: the feed of the last API_LIVE_DAYS days, baselines/rules_v2.build): for each storyline about a US
  measure on the day it first appears (replay.follow), the questions forecast.questions asks, settled by
  settle.settle against the record. By layer 3's instrument (Q1) and by whether the storyline was linked to an
  official measure (Q3). Only questions due by the record's build are counted.

`--until TIME` counts only the cases a forecast issued before that time would be: the measure-weeks and the news days
before it, each settled by the record as it is now. Step 6 uses it to count the rates on the weeks before a test
period (scripts/forecast_train.py); a case issued before TIME can still settle after it.

Also, for reading: per legal basis, the days from proposal to decision and from decision to start, and the share of
first-announced starts that held.

A cell is `{"k": happened, "n": cases, "measures": distinct measures or storylines}`; forecast.BaseRates shrinks each
toward its parent. The Q1 and Q3 rates rest on the linker (official.link), so they carry its errors (its precision and
recall: tests/eval/links/README.md), as the live forecasts' settlement does.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from trade_risk_api.v2 import forecast, official, replay, settle

SERVICE = Path(__file__).resolve().parents[1]
SINCE = datetime(2025, 1, 6, 12, tzinfo=UTC)          # the first Monday of the record, at noon


def load_record(folder: Path) -> dict:
    return official.prepare(json.loads((folder / "measures.json").read_text(encoding="utf-8")))


class Cells:
    def __init__(self) -> None:
        self.k: Counter = Counter()
        self.n: Counter = Counter()
        self.who: dict[str, set] = defaultdict(set)

    def add(self, keys: list[str], y: int, who: str) -> None:
        for key in keys:
            self.n[key] += 1
            self.k[key] += y
            self.who[key].add(who)

    def out(self) -> dict:
        return {key: {"k": self.k[key], "n": self.n[key], "measures": len(self.who[key])} for key in sorted(self.n)}


# --- Q2: the official record's history ------------------------------------------------------------------------------

def q2_history(data: dict, until: datetime | None = None) -> list[dict]:
    """Every measure, every week from 2025 on (before `until`) while it was proposed or decided but not in force, as
    it stood that week (`view`), with its cases: for each window, whether it was in force by then, as settlement
    settles it. A window not yet due by the record's build, or that the record cannot settle, is left out."""
    built = official.ts(data["as_of"])
    last = min(built, until - timedelta(seconds=1)) if until else built
    out = []
    for m in data["measures"]:
        first = official.ts(m.get("first_seen_at"))
        if first is None:
            continue
        t = max(SINCE, SINCE + timedelta(weeks=max(0, (first - SINCE).days // 7)))
        while t <= last:
            v = official.view(m, t)
            if v is not None and not v.ended and v.stage in ("proposal", "passed"):
                start = v.effective_at()
                cases = []
                for w in forecast.WINDOWS["q2"]:
                    by = t + timedelta(days=w)
                    if by + forecast.Q2_GRACE > built:
                        continue
                    y, _ = settle.q2_outcome(m, by, by + forecast.Q2_GRACE)     # as settlement settles it
                    if y is None:
                        continue
                    sched = "none" if start is None else "due" if start <= by else "later"
                    cases.append({"window": w, "by": by, "due": by + forecast.Q2_GRACE, "y": y,
                                  "chain": forecast.chain("q2", group=forecast.group(m["instrument"]), stage=v.stage,
                                                          sched=sched, window=w)})
                out.append({"measure": m, "view": v, "at": t, "start": start, "cases": cases})
            t += timedelta(weeks=1)
    return out


def q2_cells(data: dict, cells: Cells, until: datetime | None = None, history: list[dict] | None = None,
             skip=None) -> dict:
    """Count the record's history (`history`: q2_history already made, and reaching at least to `until`), leaving out
    the measures `skip` names (as units, "m:<id>")."""
    weeks = 0
    for h in history if history is not None else q2_history(data, until):
        mid = h["measure"]["measure_id"]
        if (until and h["at"] >= until) or (skip and skip(f"m:{mid}")):
            continue
        weeks += 1
        for c in h["cases"]:
            cells.add(c["chain"], c["y"], mid)
    return {"measure_weeks": weeks}


def record_stats(data: dict) -> dict:
    """Per legal basis: days from proposal to decision and from decision to start; the share of first-announced
    starts that held (the start finally in force within a day of the first one announced)."""
    days: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    held: dict[str, list[int]] = defaultdict(list)
    for m in data["measures"]:
        g = forecast.group(m["instrument"])
        prop, passed = official.ts(m.get("proposed_at")), official.ts(m.get("passed_at"))
        final = official.ts(m.get("in_force_at"))
        if prop and passed and passed >= prop:
            days[g]["proposal_to_decision"].append((passed - prop).total_seconds() / 86400)
        if passed and final and final >= passed - timedelta(days=1):
            days[g]["decision_to_start"].append(max(0.0, (final - passed).total_seconds() / 86400))
        hist = [h for h in m.get("schedule") or [] if h.get("effective_at")]
        if hist and m["instrument"] != "adcvd" and official.ts(hist[0]["effective_at"]) <= official.ts(data["as_of"]):
            first = official.ts(hist[0]["effective_at"])
            held[g].append(int(bool(final and final <= first + timedelta(days=1))))

    def summary(xs: list[float]) -> dict:
        xs = sorted(xs)
        if not xs:
            return {"n": 0}
        q = statistics.quantiles(xs, n=4) if len(xs) >= 2 else [xs[0]] * 3
        return {"n": len(xs), "median": round(statistics.median(xs), 1), "p25": round(q[0], 1), "p75": round(q[2], 1)}

    return {"days": {g: {k: summary(v) for k, v in d.items()} for g, d in sorted(days.items())},
            "first_start_held": {g: {"k": sum(v), "n": len(v)} for g, v in sorted(held.items())}}


# --- Q1 and Q3: news replayed --------------------------------------------------------------------------------------

def news_cells(rows: list[dict], data: dict, cells: Cells, name: str, cases: list | None = None,
               until: datetime | None = None, days: list[dict] | None = None, workers: int = 1, skip=None) -> dict:
    """Count the Q1 and Q3 cases of one stretch of story rows; `days` is the stretch already replayed (replay.run).
    `skip` names the units (replay.unit) whose cases are left out."""
    if days is None:
        days = replay.run(rows, data, last=(until - timedelta(seconds=1)).date() if until else None, workers=workers)
    used, storylines, issued, settled = [], 0, 0, 0
    for day in days:
        if until and official.ts(day["as_of"]) >= until:
            continue
        used.append(day["day"])
        for c in day["cases"]:
            if not c["first"]:
                continue           # a storyline is counted once, on the day it is first about a US measure
            storylines += 1
            for q in c["questions"]:
                if q["question"] == "q2":
                    continue
                if skip and skip(replay.unit(c["thread"], q)):
                    continue
                issued += 1
                if q["y"] is None:               # not yet due by the record's build, or void
                    continue
                settled += 1
                cells.add(q["chain"], q["y"], f"{name}:{c['anchor']}")
                if cases is not None:
                    cases.append({"file": name, "anchor": c["anchor"], "question": q["question"],
                                  "window_days": q["window_days"], "cell": q["chain"][0], "issued_at": day["as_of"],
                                  "due": q["due"], "y": q["y"],
                                  "event": {k: v for k, v in q["event"].items() if k != "storyline"},
                                  "measure": q["measure_id"], "evidence": q["evidence"], "title": c["title"]})
    return {"file": name, "days": used, "storylines": storylines, "questions": issued, "settled": settled}


def build(data: dict, stretches: list[tuple[str, list[dict]]], until: datetime | None = None,
          cases: list | None = None, replayed: dict[str, list[dict]] | None = None, workers: int = 1,
          history: list[dict] | None = None, skip=None) -> dict:
    """The base-rates file's content: the cells counted from the record and from each stretch of news (name, rows),
    all of them or only the cases issued before `until`. `replayed` gives stretches already replayed, by name, and
    `history` the record's (q2_history). `skip` leaves out the units it names (replay.unit): step 6 counts the rates
    without the decisions it holds out."""
    cells = Cells()
    q2 = q2_cells(data, cells, until, history, skip)
    news = [news_cells(rows, data, cells, name, cases, until, (replayed or {}).get(name), workers, skip)
            for name, rows in stretches]
    out = cells.out()
    digest = hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest()[:8]
    stamp = until - timedelta(seconds=1) if until else official.ts(data["as_of"])
    return {"version": f"{stamp:%Y%m%d}-{digest}", "built_at": forecast.iso(datetime.now(UTC)),
            "until": forecast.iso(until), "record_as_of": data["as_of"], "record_built_at": data.get("built_at"),
            "sources": {"record": {"measures": len(data["measures"]), **q2}, "news": news},
            "note": "Q1 and Q3 rest on the linker (official.link) and on the news stretches listed; Q2 on the official "
                    "record from 2025 on. scripts/base_rates.py says how each count is made.",
            "record_stats": record_stats(data), "cells": out}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--record", required=True, type=Path, help="a registry official-build folder (measures.json)")
    ap.add_argument("--stories", nargs="*", default=[], type=Path, help="story-row JSONL files, one per stretch")
    ap.add_argument("--until", help="count only the cases issued before this time (ISO)")
    ap.add_argument("--out", type=Path, default=SERVICE / "seed" / "base_rates.json")
    ap.add_argument("--cases", type=Path, help="also write every Q1 and Q3 case counted, with its evidence (JSONL)")
    ap.add_argument("--workers", type=int, default=4, help="processes replaying the news days")
    a = ap.parse_args()
    data = load_record(a.record)
    if not any("schedule" in m for m in data["measures"]):
        sys.exit("this build has no schedule history: rebuild it with the current measure-registry")
    cases = [] if a.cases else None
    stretches = [(p.name, [r for r in forecast._jsonl(p) if "meta" not in r]) for p in a.stories]   # .jsonl or .gz
    doc = build(data, stretches, official.ts(a.until), cases, workers=a.workers)
    if a.cases:
        a.cases.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases), encoding="utf-8")
    a.out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(a.out), "version": doc["version"], "until": doc["until"], "cells": len(doc["cells"]),
                      "q2": doc["sources"]["record"],
                      "news": [{k: v for k, v in x.items() if k != "days"} for x in doc["sources"]["news"]]}, indent=1))


if __name__ == "__main__":
    main()

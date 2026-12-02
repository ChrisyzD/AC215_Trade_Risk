"""Base rates for the three questions (step 3 of docs/official-verification/PLAN.md), written to seed/base_rates.json.

    uv run python scripts/base_rates.py --record DIR [--stories FILE ...] [--out seed/base_rates.json]

The forecasts of trade_risk_api.v2.forecast are priced from these counts until step 6's news model beats them. Every
count is of past cases replayed through the same code the live path runs, so a rate means what a forecast means:

- **Q2 (official to collected)**, from the official record (`--record`, a `registry official-build` folder): every
  measure, every week from 2025 on while it was proposed or decided but not in force, seen as it stood that week
  (official.view, with the start as then known), asked whether it was in force by 8 and 12 weeks later. By legal basis
  (Section 232, 301, AD/CVD, export controls, Section 201, other presidential actions), stage, and whether a start was
  set within the window, after it, or not at all.
- **Q1 (news to official) and Q3 (landing as announced)**, from news (`--stories`, files of story rows as
  `processor stories` writes them; each file is one stretch of days): each day, the storylines grouped from the reports
  seen by its end (storylines.build), and for each storyline about a US measure on the day it first appears, the
  questions forecast.questions asks, settled by settle.settle against the record. By layer 3's instrument (Q1) and by
  whether the storyline was linked to an official measure (Q3). Only questions due by the record's build are counted.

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
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

from trade_risk_api.v2 import forecast, official, settle, storylines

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

def q2_cells(data: dict, cells: Cells) -> dict:
    built = official.ts(data["as_of"])
    weeks = 0
    for m in data["measures"]:
        first = official.ts(m.get("first_seen_at"))
        if first is None:
            continue
        t = max(SINCE, SINCE + timedelta(weeks=max(0, (first - SINCE).days // 7)))
        while t <= built:
            v = official.view(m, t)
            if v is not None and not v.ended and v.stage in ("proposal", "passed"):
                start = v.effective_at()
                for w in forecast.WINDOWS["q2"]:
                    by = t + timedelta(days=w)
                    if by + forecast.Q2_GRACE > built:
                        continue
                    y, _ = settle.q2_outcome(m, by, by + forecast.Q2_GRACE)     # as settlement settles it
                    if y is None:
                        continue
                    sched = "none" if start is None else "due" if start <= by else "later"
                    cells.add(forecast.chain("q2", group=forecast.group(m["instrument"]), stage=v.stage, sched=sched,
                                             window=w), y, m["measure_id"])
                weeks += 1
            t += timedelta(weeks=1)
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

def news_cells(rows: list[dict], data: dict, cells: Cells, name: str, cases: list | None = None) -> dict:
    built = official.ts(data["as_of"])
    rows = sorted(rows, key=lambda r: str(r["crawl_time"]))
    days = sorted({official.ts(r["crawl_time"]).date() for r in rows})
    seen: set[str] = set()
    issued = settled = 0
    for d in days:
        as_of = datetime.combine(d, time(23, 59, 59), tzinfo=UTC)
        lines = storylines.build([r for r in rows if official.ts(r["crawl_time"]) <= as_of])
        for evs in lines.lines:
            reps = sorted((m for i in evs for m in lines.events[i].members), key=lambda m: str(m["crawl_time"]))
            us = [r for r in reps if official.about_us(r)]
            anchor = reps[0]["id"]
            if not us or anchor in seen or official.ts(us[-1]["crawl_time"]).date() != d:
                continue
            seen.add(anchor)       # a storyline is counted once, on the day it is first about a US measure
            for q in forecast.questions(reps, data, as_of, anchor=anchor):
                if q.question == "q2":
                    continue
                issued += 1
                if q.due > built:
                    continue
                f = {"question": q.question, "issued_at": forecast.iso(q.issued_at), "due": forecast.iso(q.due),
                     "event": q.event}
                got = settle.settle(f, data, built, forecast.snapshot(reps) if q.event.get("storyline") else None)
                if got["y"] is None:
                    continue
                settled += 1
                cells.add(q.chain, got["y"], f"{name}:{anchor}")
                if cases is not None:
                    cases.append({"file": name, "anchor": anchor, "question": q.question, "window_days": q.window_days,
                                  "cell": q.chain[0], "issued_at": f["issued_at"], "due": f["due"], "y": got["y"],
                                  "event": {k: v for k, v in q.event.items() if k != "storyline"},
                                  "measure": (q.measure or {}).get("measure_id"), "evidence": got["evidence"],
                                  "titles": [r["title"] for r in us[:3]]})
    return {"file": name, "days": [f"{d:%Y%m%d}" for d in days], "storylines": len(seen), "questions": issued,
            "settled": settled}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--record", required=True, type=Path, help="a registry official-build folder (measures.json)")
    ap.add_argument("--stories", nargs="*", default=[], type=Path, help="story-row JSONL files, one per stretch")
    ap.add_argument("--out", type=Path, default=SERVICE / "seed" / "base_rates.json")
    ap.add_argument("--cases", type=Path, help="also write every Q1 and Q3 case counted, with its evidence (JSONL)")
    a = ap.parse_args()
    data = load_record(a.record)
    if not any("schedule" in m for m in data["measures"]):
        sys.exit("this build has no schedule history: rebuild it with the current measure-registry")
    cells = Cells()
    q2 = q2_cells(data, cells)
    news, cases = [], ([] if a.cases else None)
    for p in a.stories:
        rows = forecast._jsonl(p)              # .jsonl or .jsonl.gz (the seed)
        news.append(news_cells([r for r in rows if "meta" not in r], data, cells, p.name, cases))
    if a.cases:
        a.cases.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases), encoding="utf-8")
    out = cells.out()
    digest = hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest()[:8]
    built = official.ts(data["as_of"])
    doc = {"version": f"{built:%Y%m%d}-{digest}", "built_at": forecast.iso(datetime.now(UTC)),
           "record_as_of": data["as_of"], "record_built_at": data.get("built_at"),
           "sources": {"record": {"measures": len(data["measures"]), **q2}, "news": news},
           "note": "Q1 and Q3 rest on the linker (official.link) and on the news stretches listed; Q2 on the official "
                   "record from 2025 on. scripts/base_rates.py says how each count is made.",
           "record_stats": record_stats(data), "cells": out}
    a.out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(a.out), "version": doc["version"], "cells": len(out), "q2": q2,
                      "news": [{k: v for k, v in x.items() if k != "days"} for x in news]}, indent=1))


if __name__ == "__main__":
    main()

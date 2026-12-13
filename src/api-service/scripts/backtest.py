"""A walk-forward backtest of the one probability the pages show: Q2, "in force within 8 / 12 weeks"
(docs/evaluation/README.md), written to seed/backtest.json.

    uv run python scripts/backtest.py --record DIR [--out seed/backtest.json] [--rows FILE]

The live forecasts start coming due in January 2027, so until then nothing settled can be shown for the rates on the
measures page. This replays the official record instead. Every Monday from the record's first week (2025-01-06) to
the last one whose window has closed, for every measure then proposed or decided and not in force:

- **Asked as the app asks it** (forecast.q2 on official.view: the measure as it stood that Monday, with the start
  known then).
- **Priced as the app prices it** (BaseRates.estimate on the same cells, shrunk the same way), from counts made as
  scripts/base_rates.py makes them, but only of the measure-weeks whose own answer was known by that Monday (their
  window and the settlement's week of grace over). No forecast rests on anything later than its own day. The rates
  served today (seed/base_rates.json) rest on all of these weeks; a forecast here rests on fewer.
- **Shown as the app shows it** (forecast.shown): with a rate only where the measure's own cell rests on at least
  Q2_ENOUGH past measures. The headline counts the forecasts shown with a rate; the others are counted beside them.
- **Settled as the live path settles it** (settle.q2_outcome): in force by the date, as the record stood a week later.

Beside the forecasts, three things anyone could say without the counts: one rate for every measure (the share of all
past measure-weeks that were in force in time, counted the same walk-forward way), trusting the official date (yes
when a start inside the window is on record, else no), and never.

Weekly forecasts of one measure overlap, so every interval resamples measures, and each score is given twice: over
forecasts (what a reader of the page meets) and with each measure counting once.

What this is not: a record of forecasts frozen when issued. It is the record as built today, read as of each past
Monday by each document's own publication time; which documents make up one measure was decided with everything in
hand. And the cells, the shrinkage and the threshold were chosen in December 2026 knowing this history; only the
counts are walk-forward.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import statistics
import sys
from collections import defaultdict
from datetime import UTC, datetime
from itertools import groupby
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import base_rates as B  # noqa: E402

from trade_risk_api.v2 import forecast, official, track  # noqa: E402

SERVICE = Path(__file__).resolve().parents[1]
BOOT, SEED = 2000, 20261213
LIKELY = 0.66                 # "Likely" or more on the cards' word scale (forecast.SCALE)
COLUMNS = {                   # what the forecasts are set beside: its name on the page, and what it says
    "overall": ("One rate for every measure",
                "The share of all past measure-weeks that were in force in time, whatever the measure or its step."),
    "official_date": ("Trust the official date",
                      "Yes when a start date inside the window is on record, no otherwise."),
    "never": ("Never", "No measure comes into force in time."),
}
PERIODS = (("2025, first half", "2025-01-01", "2025-07-01"), ("2025, second half", "2025-07-01", "2026-01-01"),
           ("2026, first half", "2026-01-01", "2026-07-01"), ("2026, second half", "2026-07-01", "2027-01-01"))


# --- the forecasts --------------------------------------------------------------------------------------------------

class Running:
    """The base-rate cells as they stood at a time: the cases settled by then, counted as base_rates.q2_cells counts
    them. Times must be asked in order."""

    def __init__(self, hist: list[dict]) -> None:
        self.pending = sorted(((c["due"], c["chain"], c["y"], h["measure"]["measure_id"])
                               for h in hist for c in h["cases"]), key=lambda x: x[0])
        self.i = 0
        self.cells = B.Cells()

    def at(self, t: datetime) -> forecast.BaseRates:
        while self.i < len(self.pending) and self.pending[self.i][0] <= t:
            _, chain, y, mid = self.pending[self.i]
            self.cells.add(chain, y, mid)
            self.i += 1
        return forecast.BaseRates(version="walk-forward", cells=self.cells.out())


def forecasts(hist: list[dict]) -> list[dict]:
    """One row per forecast the app would have made and the record can settle: the measure, the Monday, the window,
    what was said (`p`, and `shown`: with a rate on the page), the three columns beside it, and the answer `y`."""
    run = Running(hist)
    rows = []
    for t, week in groupby(sorted(hist, key=lambda h: h["at"]), key=lambda h: h["at"]):
        rates = run.at(t)
        for h in week:
            answers = {c["window"]: c["y"] for c in h["cases"]}
            for q in forecast.q2(h["view"], t):
                w = q.window_days
                if w not in answers:
                    continue                    # not settled by the record's build, or the record cannot say
                pub = forecast.shown(q.price(rates), rates)
                g, stage, sched = q.chain[0].split("|")[1:4]
                every = rates.cells.get(q.chain[-1])
                wider = widened(q.chain, rates)
                rows.append({
                    "measure_id": h["measure"]["measure_id"], "group": g, "stage": stage, "sched": sched, "at": t,
                    "window": w, "y": answers[w], "p": q.p, "shown": bool(pub["enough"]) and q.p is not None,
                    "m": pub["m"] or 0, "official_date": q.baselines["official_date"], "never": 0.0,
                    "overall": (every["k"] + 1) / (every["n"] + 2) if every else None,
                    "wider": wider[0] if wider else None, "wider_cell": wider[1] if wider else None})
    return rows


def widened(chain: list[str], rates: forecast.BaseRates) -> tuple[float, str] | None:
    """A rule the app does not have, measured beside its own (`what_if`): where the measure's own cell rests on too
    few past measures, the rate of the first wider cell of its chain that rests on enough (the same step whatever the
    legal basis, then the same stage, then every measure), priced from that cell up."""
    for i, key in enumerate(chain):
        if (rates.cells.get(key) or {}).get("measures", 0) >= forecast.Q2_ENOUGH:
            got = rates.estimate(chain[i:])
            return (got[0], key) if got else None
    return None


# --- scores ---------------------------------------------------------------------------------------------------------

def _clip(p: float) -> float:
    return min(forecast.P_MAX, max(forecast.P_MIN, p))


def _auc(pairs: list[tuple[float, int]]) -> float | None:
    """The chance that a forecast that came true was given more than one that did not (ties count half)."""
    pos = sum(y for _, y in pairs)
    neg = len(pairs) - pos
    if not pos or not neg:
        return None
    rank_sum, i, ordered = 0.0, 0, sorted(pairs)
    while i < len(ordered):
        j = i
        while j < len(ordered) and ordered[j][0] == ordered[i][0]:
            j += 1
        rank_sum += (i + j + 1) / 2 * sum(y for _, y in ordered[i:j])       # mean rank of the tie, 1-based
        i = j
    return round((rank_sum - pos * (pos + 1) / 2) / (pos * neg), 3)


def column(rows: list[dict], col: str) -> dict:
    """One column's scores on these rows: by the cards' probability ranges how many came true (track._scores, so the
    page reads a backtest as it reads the live record), Brier score, log loss, and both again with each measure
    counting once."""
    given = [(r[col], r["y"]) for r in rows]
    per: dict[str, list[float]] = defaultdict(lambda: [0, 0.0, 0.0])
    for r in rows:
        u = per[r["measure_id"]]
        u[0] += 1
        u[1] += (r[col] - r["y"]) ** 2
        u[2] -= math.log(_clip(r[col]) if r["y"] else 1 - _clip(r[col]))
    out = track._scores([(p, y, True) for p, y in given])
    return {**out, "log_loss": round(sum(u[2] for u in per.values()) / len(rows), 4), "auc": _auc(given),
            "per_measure": {"brier": round(statistics.fmean(u[1] / u[0] for u in per.values()), 4),
                            "log_loss": round(statistics.fmean(u[2] / u[0] for u in per.values()), 4)}}


def against(rows: list[dict], col: str) -> dict:
    """The forecasts' Brier score minus a column's (negative: the forecasts are better), with a 90% interval from
    measures resampled, over forecasts and with each measure counting once; and the skill, 1 - ours / theirs."""
    per: dict[str, list[float]] = defaultdict(lambda: [0, 0.0, 0.0])
    for r in rows:
        u = per[r["measure_id"]]
        u[0] += 1
        u[1] += (r["p"] - r["y"]) ** 2
        u[2] += (r[col] - r["y"]) ** 2
    units = list(per.values())

    def pooled(us: list[list[float]]) -> float:
        n = sum(u[0] for u in us)
        return (sum(u[1] for u in us) - sum(u[2] for u in us)) / n

    def each(us: list[list[float]]) -> float:
        return statistics.fmean((u[1] - u[2]) / u[0] for u in us)

    rnd = random.Random(SEED)
    draws = [rnd.choices(units, k=len(units)) for _ in range(BOOT)]
    out = {}
    for name, f in (("forecasts", pooled), ("per_measure", each)):
        diffs = sorted(f(d) for d in draws)
        out[name] = {"diff": round(f(units), 4), "low": round(diffs[int(0.05 * BOOT)], 4),
                     "high": round(diffs[int(0.95 * BOOT) - 1], 4),
                     "better_share": round(sum(d < 0 for d in diffs) / BOOT, 3)}
    ours, theirs = sum(u[1] for u in units), sum(u[2] for u in units)
    return {"name": col, **out, "skill": round(1 - ours / theirs, 3) if theirs else None}


def part(rows: list[dict]) -> dict:
    """Counts and the forecasts' own Brier score beside the one-rate column's, for a slice of the rows."""
    if not rows:
        return {"forecasts": 0, "measures": 0, "came_true": 0}
    ours = sum((r["p"] - r["y"]) ** 2 for r in rows) / len(rows)
    one = sum((r["overall"] - r["y"]) ** 2 for r in rows) / len(rows)
    return {"forecasts": len(rows), "measures": len({r["measure_id"] for r in rows}),
            "came_true": sum(r["y"] for r in rows), "brier": round(ours, 4), "brier_overall": round(one, 4),
            "said": round(sum(r["p"] for r in rows) / len(rows), 4)}


def window(rows: list[dict], w: int) -> dict:
    """Everything about one window: the forecasts shown with a rate (scored, beside the columns, by legal basis and by
    half-year), and the ones the page gave no rate for."""
    mine = [r for r in rows if r["window"] == w]
    shown = [r for r in mine if r["shown"]]
    rest = [r for r in mine if not r["shown"]]
    priced = [r for r in mine if r["p"] is not None and r["overall"] is not None]
    out = {"window_days": w, "weeks": w // 7, "forecasts": len(mine), "measures": len({r["measure_id"] for r in mine}),
           "came_true": sum(r["y"] for r in mine),
           "shown": {"forecasts": len(shown), "measures": len({r["measure_id"] for r in shown}),
                     "came_true": sum(r["y"] for r in shown)},
           "not_shown": {"forecasts": len(rest), "measures": len({r["measure_id"] for r in rest}),
                         "came_true": sum(r["y"] for r in rest)}}
    if shown:
        out["shown"].update(
            forecast=column(shown, "p"),
            baselines=[{"name": c, "label": COLUMNS[c][0], "about": COLUMNS[c][1], **column(shown, c)} for c in COLUMNS],
            against=[against(shown, c) for c in COLUMNS],
            by_group=[{"group": g, "label": forecast.Q2_KIND.get(g, g), **part([r for r in shown if r["group"] == g])}
                      for g in sorted({r["group"] for r in shown})],
            by_period=[{"label": label, **part([r for r in shown if lo <= r["at"].date().isoformat() < hi])}
                       for label, lo, hi in PERIODS])
    if priced:              # every forecast forecast-live would have issued with a price, shown with a rate or not
        out["priced"] = {"forecasts": len(priced), "measures": len({r["measure_id"] for r in priced}),
                         "came_true": sum(r["y"] for r in priced), "forecast": column(priced, "p"),
                         "against": [against(priced, c) for c in COLUMNS]}
    wide = [{**r, "p": r["wider"]} for r in mine if r["wider"] is not None]
    if wide:                # not the app's rule: a wider cell's rate where the measure's own cell is too thin
        gained = [r for r in wide if not r["shown"]]
        out["what_if_wider"] = {
            "forecasts": len(wide), "measures": len({r["measure_id"] for r in wide}),
            "came_true": sum(r["y"] for r in wide), "forecast": column(wide, "p"),
            "against": [against(wide, c) for c in COLUMNS],
            "gained": {"forecasts": len(gained), "measures": len({r["measure_id"] for r in gained}),
                       "came_true": sum(r["y"] for r in gained), "forecast": column(gained, "p") if gained else None,
                       "by_cell": [{"cell": c, "step": forecast.q2_step(c), **part([r for r in gained if r["wider_cell"] == c])}
                                   for c in sorted({r["wider_cell"] for r in gained})]}}
    return out


# --- measure by measure ---------------------------------------------------------------------------------------------

def measures(data: dict, rows: list[dict], w: int) -> tuple[dict, list[dict]]:
    """Each measure the page would have carried a forecast for, on the `w`-day question: its first and last Monday in
    process, when it came into force, what the page said the first Monday the answer was yes (`said`: the rate, or
    None where it gave none) and the first Monday it said "likely" or more (`likely_at`). And over them: of the
    measures that came into force, how many had a rate that Monday and how many were said likely before their start,
    and how long before; of the measures ever said likely, how many were in force within the window, later, or not
    by the record's build."""
    by: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if r["window"] == w:
            by[r["measure_id"]].append(r)
    built = official.ts(data["as_of"])
    out, came, with_rate, leads, likely = [], 0, 0, [], {"measures": 0, "in_window": 0, "later": 0, "not_in_force": 0}
    for mid, rs in by.items():
        rs.sort(key=lambda r: r["at"])
        m = data["by_id"][mid]
        v = official.view(m, built)
        start = v.effective_at() if v and v.stage == "in_force" else None
        yes = next((r for r in rs if r["y"]), None)
        flag = next((r for r in rs if r["shown"] and r["p"] >= LIKELY), None)
        out.append({"measure_id": mid, "title": m.get("title"), "group": rs[0]["group"],
                    "label": forecast.Q2_KIND.get(rs[0]["group"], rs[0]["group"]), "first": forecast.iso(rs[0]["at"]),
                    "last": forecast.iso(rs[-1]["at"]), "forecasts": len(rs), "in_force_at": forecast.iso(start),
                    "came_true": bool(yes), "said_at": forecast.iso(yes["at"]) if yes else None,
                    "said": round(yes["p"], 3) if yes and yes["shown"] else None,
                    "said_last": round(rs[-1]["p"], 3) if rs[-1]["shown"] else None,
                    "likely_at": forecast.iso(flag["at"]) if flag else None})
        if yes:
            came += 1
            with_rate += yes["shown"]
            if flag and start and start > flag["at"]:
                leads.append((start - flag["at"]).total_seconds() / 86400)
        if flag:
            likely["measures"] += 1
            likely["in_window" if flag["y"] else "later" if start and start > flag["at"] else "not_in_force"] += 1
    summary = {"window_days": w, "measures": len(out), "came_into_force": came, "with_rate": with_rate,
               "likely_before_start": len(leads), "lead_days": _quartiles(leads), "likely": likely}
    return summary, out


def _quartiles(xs: list[float]) -> dict:
    xs = sorted(xs)
    if not xs:
        return {"n": 0}
    q = statistics.quantiles(xs, n=4) if len(xs) >= 2 else [xs[0]] * 3
    return {"n": len(xs), "median": round(statistics.median(xs), 1), "p25": round(q[0], 1), "p75": round(q[2], 1)}


def notice(data: dict) -> list[dict]:
    """How long a measure was in the record before it came into force, by legal basis: days from its first official
    document to its start, for every measure that started in the record's period (2025 on) and after its first
    document. `ahead`: how many were in the record at least 7, 30 and 60 days before."""
    built = official.ts(data["as_of"])
    days: dict[str, list[float]] = defaultdict(list)
    same: dict[str, int] = defaultdict(int)
    for m in data["measures"]:
        v = official.view(m, built)
        first = official.ts(m.get("first_seen_at"))
        if v is None or v.stage != "in_force" or first is None or (start := v.effective_at()) is None:
            continue
        if start < B.SINCE:
            continue                       # in force before the record begins: an order under review, not a new one
        g = forecast.group(m["instrument"])
        if start <= first:
            same[g] += 1
        else:
            days[g].append((start - first).total_seconds() / 86400)
    out = []
    for g in sorted(set(days) | set(same)):
        xs = days[g]
        out.append({"group": g, "label": forecast.Q2_KIND.get(g, g), "started": len(xs) + same[g],
                    "no_notice": same[g], **_quartiles(xs),
                    "ahead": {str(d): sum(x >= d for x in xs) for d in (7, 30, 60)}})
    return out


# --- the file -------------------------------------------------------------------------------------------------------

def build(data: dict) -> tuple[dict, list[dict]]:
    hist = B.q2_history(data)
    rows = forecasts(hist)
    times = sorted({r["at"] for r in rows})
    windows = [window(rows, w) for w in forecast.WINDOWS["q2"]]
    summary, each = measures(data, rows, forecast.WINDOWS["q2"][0])
    body = {"windows": windows, "early": summary, "notice": notice(data), "measures": each}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:8]
    out = {"version": f"{official.ts(data['as_of']):%Y%m%d}-{digest}", "built_at": forecast.iso(datetime.now(UTC)),
           "record_as_of": data["as_of"], "record_built_at": data.get("built_at"),
           "record_measures": len(data["measures"]), "first": forecast.iso(times[0]) if times else None,
           "last": forecast.iso(times[-1]) if times else None, "mondays": len(times),
           "enough": forecast.Q2_ENOUGH, "likely": LIKELY, "grace_days": forecast.Q2_GRACE.days,
           "resamples": BOOT, **body}
    return out, rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--record", type=Path, required=True, help="a registry official-build folder (measures.json)")
    ap.add_argument("--out", type=Path, default=SERVICE / "seed" / "backtest.json")
    ap.add_argument("--rows", type=Path, help="also write every forecast, one JSON line each")
    a = ap.parse_args(argv)
    out, rows = build(B.load_record(a.record))
    a.out.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    if a.rows:
        with a.rows.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps({**r, "at": forecast.iso(r["at"])}) + "\n")
    for w in out["windows"]:
        s = w["shown"]
        print(f"{w['weeks']} weeks: {w['forecasts']:,} forecasts on {w['measures']} measures; shown with a rate "
              f"{s['forecasts']:,} on {s['measures']}", file=sys.stderr)
        if "forecast" in s:
            print(f"  Brier {s['forecast']['brier']}  " + "  ".join(
                f"{b['name']} {b['brier']}" for b in s["baselines"]), file=sys.stderr)
    print(f"wrote {a.out} ({out['version']})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

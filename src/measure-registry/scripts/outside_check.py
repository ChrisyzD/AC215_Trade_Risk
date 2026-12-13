"""The official record against two public tariff trackers nobody on the project wrote (docs/evaluation/README.md).

    uv run python scripts/outside_check.py --record DIR [--json FILE] [--markdown]

The record is built by rules from primary sources, and every other check of it reads those same documents. This one
does not: `tests/eval/outside/key.jsonl` lists what Reed Smith's tariff tracker and the Tax Foundation's tracker say
about each US tariff action since January 2025 (`pages.json`: the pages, their dates, the day they were read), each
row with a short quote from the page and the measure of ours it was matched to by hand. Four kinds of row:

- `start`: an action in effect, with the day the trackers say it started. The record agrees when its measure's start
  falls on that day in US Eastern time (or on `alt_date`, where the two trackers differ). `end`, where a tracker gives
  one, is compared the same way with the day the record ended the measure. `part_of`: the trackers date a part of
  something the record holds as one measure with one start; counted as held, never as a date that agrees.
- `suspended`: an action the tracker says is not in effect. The record agrees when it does not show it in force.
- `decision`: a decision with no start yet. The record agrees on the day it was decided, and on showing no start.
- `opened`: an investigation. The record agrees when its first document is dated on or before the tracker's day.

A rate agrees when every rate the trackers name is among the measure's: the rules' own (`rates`, and `rates_shared`
from documents it shares with other measures), or, counted apart, a model's reading shown beside them (`read`).

The key is fixed: a row is added or corrected only from the pages, never to fit a build. The matching to measure ids
is ours, and a wrong match would show as a disagreement, not hide one.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

EVAL = Path(__file__).resolve().parents[1] / "tests" / "eval" / "outside"
EASTERN = ZoneInfo("America/New_York")


def day(stamp: str | None) -> str | None:
    """A record time as a calendar day in US Eastern time: the day CBP and the trackers count by."""
    return datetime.fromisoformat(stamp).astimezone(EASTERN).date().isoformat() if stamp else None


def load_key(folder: Path = EVAL) -> tuple[list[dict], dict]:
    rows = [json.loads(line) for line in (folder / "key.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    return rows, json.loads((folder / "pages.json").read_text(encoding="utf-8"))


def find(measures: list[dict], measure_id: str) -> dict | None:
    return next((m for m in measures if m["measure_id"] == measure_id or measure_id in (m.get("aliases") or [])), None)


def read_rates(m: dict) -> set[float]:
    """The rates a model read in the measure's documents and the pages show beside the rules' (readings.block)."""
    block = ((m.get("read") or {}).get("rates") or {})
    return {float(x["rate"]) for k in ("added", "agrees") for x in block.get(k) or [] if isinstance(x, dict)} | \
        {float(x) for k in ("added", "agrees") for x in block.get(k) or [] if isinstance(x, (int, float))}


def check(row: dict, measures: list[dict]) -> dict:
    """One key row against the record: what the record holds for it, and whether each thing the trackers state
    agrees (`None`: the trackers state none, or the row is a part of a measure and has no date of its own)."""
    ms = [find(measures, i) for i in [row["measure_id"], *(row.get("also") or [])]]
    out = {"id": row["id"], "kind": row["kind"], "action": row["action"], "basis": row["basis"],
           "tracker": row["date"], "tracker_end": row.get("end"), "measure_id": row["measure_id"],
           "held": all(m is not None for m in ms), "part_of": bool(row.get("part_of")), "note": row.get("note"),
           "pages": [s["page"] for s in row["sources"]], "record": None, "record_end": None,
           "date_agrees": None, "end_agrees": None, "rate_agrees": None, "rate_shown": None}
    if not out["held"]:
        return out
    m = ms[0]
    days = {row["date"], row.get("alt_date")} - {None}
    if row["kind"] == "start":
        starts = [day(x.get("effective_at")) if x["stage"] == "in_force" else None for x in ms]
        out["record"] = starts[0]
        if not row.get("part_of"):
            out["date_agrees"] = all(s in days for s in starts)
        if row.get("end"):
            out["record_end"] = day(m.get("ended_at"))
            out["end_agrees"] = out["record_end"] == row["end"]
        want = {float(r) for r in row.get("rates") or []}
        if want:
            rules = {float(r) for x in ms for r in (x.get("rates") or []) + (x.get("rates_shared") or [])}
            out["rate_agrees"] = want <= rules
            out["rate_shown"] = want <= rules | {r for x in ms for r in read_rates(x)}
    elif row["kind"] == "suspended":
        out["record"] = f"in force since {day(m.get('effective_at'))}" if m["stage"] == "in_force" and \
            m.get("status") != "ended" else m["stage"]
        out["date_agrees"] = not (m["stage"] == "in_force" and m.get("status") != "ended")
    elif row["kind"] == "decision":
        out["record"] = day(m.get("passed_at"))
        out["date_agrees"] = out["record"] in days and m["stage"] == "passed"
    else:                                        # opened: the first document's own day, on or before the tracker's
        first = min((e.get("date") or "" for e in m.get("timeline") or [] if e.get("source") != "derived"), default="")
        out["record"] = first or None
        out["date_agrees"] = bool(first) and first <= row["date"]
    return out


def run(record: dict, rows: list[dict]) -> dict:
    checked = [check(r, record["measures"]) for r in rows]

    def tally(kind: str, field: str = "date_agrees") -> dict:
        xs = [c for c in checked if c["kind"] == kind and c[field] is not None]
        return {"agree": sum(bool(c[field]) for c in xs), "of": len(xs),
                "differ": [c["id"] for c in xs if not c[field]]}

    starts = [c for c in checked if c["kind"] == "start"]
    return {"record_built_at": record.get("built_at"), "rows": len(checked),
            "held": {"agree": sum(c["held"] for c in checked), "of": len(checked),
                     "differ": [c["id"] for c in checked if not c["held"]]},
            "actions": len([c for c in checked if c["kind"] in ("start", "suspended")]),
            "parts": [c["id"] for c in starts if c["part_of"]],
            "start": tally("start"), "end": tally("start", "end_agrees"), "suspended": tally("suspended"),
            "rate": tally("start", "rate_agrees"), "rate_shown": tally("start", "rate_shown"),
            "decision": tally("decision"), "opened": tally("opened"), "checked": checked}


def markdown(result: dict, pages: dict) -> str:
    def mark(x) -> str:
        return "" if x is None else "yes" if x else "**no**"

    lines = ["| Action | Legal basis | Trackers | Record | Start agrees | End agrees | Rate (rules) | Rate (shown) | Pages |",
             "|---|---|---|---|---|---|---|---|---|"]
    for c in result["checked"]:
        if c["kind"] not in ("start", "suspended"):
            continue
        said = c["tracker"] + (f" to {c['tracker_end']}" if c["tracker_end"] else "")
        if c["kind"] == "suspended":
            said = f"suspended since {c['tracker']}"
        ours = (c["record"] or "no start") + (f" to {c['record_end']}" if c["record_end"] else "")
        agrees = "part of a measure" if c["part_of"] else mark(c["date_agrees"])
        lines.append(f"| {c['action']} | {c['basis']} | {said} | {ours} | {agrees} | {mark(c['end_agrees'])} | "
                     f"{mark(c['rate_agrees'])} | {mark(c['rate_shown'])} | {', '.join(pages[p]['name'].split(',')[0] for p in c['pages'])} |")
    lines += ["", "| Decision or investigation | Legal basis | Kind | Trackers | Record | Agrees |", "|---|---|---|---|---|---|"]
    for c in result["checked"]:
        if c["kind"] in ("decision", "opened"):
            kind = "decided, no start yet" if c["kind"] == "decision" else "investigation opened"
            lines.append(f"| {c['action']} | {c['basis']} | {kind} | {c['tracker']} | {c['record']} | {mark(c['date_agrees'])} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--record", type=Path, required=True, help="a registry official-build folder (measures.json)")
    ap.add_argument("--json", type=Path, help="write the result here")
    ap.add_argument("--markdown", action="store_true", help="print the two tables as Markdown")
    a = ap.parse_args(argv)
    rows, pages = load_key()
    result = run(json.loads((a.record / "measures.json").read_text(encoding="utf-8")), rows)
    if a.json:
        a.json.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    if a.markdown:
        print(markdown(result, pages))
    for name in ("held", "start", "end", "suspended", "rate", "rate_shown", "decision", "opened"):
        t = result[name]
        print(f"{name:11} {t['agree']:>2} of {t['of']:<2} {'differ: ' + ', '.join(t['differ']) if t['differ'] else ''}",
              file=sys.stderr)
    print(f"parts of a measure the record holds as one: {', '.join(result['parts'])}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

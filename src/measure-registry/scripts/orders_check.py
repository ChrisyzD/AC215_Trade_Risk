"""Each duty case in force against its own order (docs/evaluation/README.md, section 7).

    uv run python scripts/orders_check.py --record DIR [--json FILE] [--show]

The two public trackers of `outside_check.py` do not list antidumping and countervailing cases, which are three
quarters of the record. This check stays inside the record and asks of every case it shows in force two things its
own documents answer:

- **The order notice.** Commerce puts a case's duties in force by an order it publishes in the Federal Register. Where
  the case holds that notice (a document of its own at stage `in_force`), its start must be the day the notice was
  published.
- **A model's reading.** `official-read` had a model read each document for its dates. Where the case's start is a
  date the model read as effective in one of the case's documents, the two readings agree (`read.dates`: `agrees`
  holds the dates the rules and the model both read). The reading is the check and never an input: no rule reads a
  model value.

A case shown in force with neither has no order in the record: its start came from somewhere else. Before the rules
of 2026-12-13 that was another country's order, read from the ITC's record of the whole investigation.

Exit code 1 when a case with an order notice starts on another day (`--strict`), so a build can be held to it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def start_day(m: dict) -> str | None:
    """The day a case's duties start. An order is in force from the day it is published, so the UTC day is the day."""
    return (m.get("effective_at") or "")[:10] or None


def order_days(m: dict, published: dict[str, str]) -> set[str]:
    """The days the case's own order notices were published in the Federal Register."""
    return {published[e["doc_id"]] for e in m.get("timeline") or []
            if e.get("source") == "federal_register" and e.get("stage") == "in_force" and published.get(e.get("doc_id"))}


def read_starts(m: dict) -> set[str]:
    """The dates a model read as effective in the case's documents: those the rules hold too ('effective 2026-01-07'
    in `agrees`), and those it alone read (`added`, `held`)."""
    block = ((m.get("read") or {}).get("dates") or {})
    both = {x.split()[1] for x in block.get("agrees") or [] if isinstance(x, str) and x.startswith("effective ")}
    return both | {x["date"] for k in ("added", "held") for x in block.get(k) or []
                   if isinstance(x, dict) and x.get("kind") == "effective" and x.get("date")}


def run(measures: list[dict], published: dict[str, str]) -> dict:
    """Every duty case in force: its start, its order notices' days and whether a model read the same start."""
    cases = []
    for m in measures:
        if m.get("instrument") != "adcvd" or m.get("stage") != "in_force":
            continue
        start, days = start_day(m), order_days(m, published)
        cases.append({"measure_id": m["measure_id"], "title": m.get("title"), "start": start, "order_days": sorted(days),
                      "on_order_day": (start in days) if days else None, "read_agrees": start in read_starts(m)})
    noticed = [c for c in cases if c["order_days"]]
    return {"in_force": len(cases),
            "order": {"of": len(noticed), "agree": sum(c["on_order_day"] for c in noticed),
                      "differ": [c["measure_id"] for c in noticed if not c["on_order_day"]]},
            "read": {"of": len(cases), "agree": sum(c["read_agrees"] for c in cases),
                     "differ": [c["measure_id"] for c in cases if not c["read_agrees"]]},
            "no_order_notice": [c["measure_id"] for c in cases if not c["order_days"]],
            "cases": cases}


def published_days(record: Path) -> dict[str, str]:
    """doc_id -> the day it was published, for the build's Federal Register documents."""
    import pyarrow.parquet as pq

    rows = pq.read_table(record / "documents.parquet", columns=["doc_id", "source", "published_on"]).to_pylist()
    return {r["doc_id"]: str(r["published_on"])[:10] for r in rows if r["source"] == "federal_register" and r["published_on"]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--record", type=Path, required=True,
                    help="a registry official-build folder (measures.json, documents.parquet)")
    ap.add_argument("--json", type=Path, help="write the result here")
    ap.add_argument("--show", action="store_true", help="list the cases that differ")
    ap.add_argument("--strict", action="store_true", help="exit 1 when a case with an order notice starts on another day")
    a = ap.parse_args(argv)
    measures = json.loads((a.record / "measures.json").read_text(encoding="utf-8"))["measures"]
    result = run(measures, published_days(a.record))
    if a.json:
        a.json.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    o, r = result["order"], result["read"]
    print(f"duty cases in force                              {result['in_force']}")
    print(f"start on the day their own order was published   {o['agree']} of {o['of']}")
    print(f"start is a date a model read as effective        {r['agree']} of {r['of']}")
    print(f"in force with no order notice of their own       {len(result['no_order_notice'])}")
    if a.show:
        by_id = {c["measure_id"]: c for c in result["cases"]}
        for name, ids in (("another day than the order's", o["differ"]), ("no order notice", result["no_order_notice"])):
            for i in ids:
                c = by_id[i]
                print(f"  {name}: {i}  {c['title']}  start {c['start']}  order {', '.join(c['order_days']) or 'none'}",
                      file=sys.stderr)
    return 1 if a.strict and o["differ"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

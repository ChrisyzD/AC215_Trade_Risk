"""Check the duty rates the rules read, measure by measure (docs/official-verification/KNOWN_ISSUES.md, issue 1).

    uv run python scripts/rates_check.py --record DIR [--data DIR] [--show] [--write FILE]

DIR holds a built `measures.json` (`registry official-build`: the official folder, or its `as-of-<time>/`). --data is
the official folder whose `raw/` and `readings/` the record was built from (default: the registry's own). Nothing is
written but --write's file, and no model is called.

Every rate a measure shows from its own documents is checked: the rates of its timeline entries that no other measure
shares (the API's `View.rates`) and the three highest of its `rates` (Explore's chip). A value is

- **right (model)** when the model's cached reading (reading-v4, readings.py) of one of the documents that give it
  reads it as set, proposed or conditional. Its rates had precision 1.00 on the sealed test. The reading is the check
  and never an input: no rule reads a model value;
- else what the hand check of 2026-12-10 found (tests/eval/rates/verdicts.jsonl: right, not a rate, another rate),
  for the 161 values the record of that day showed;
- else **unchecked**: printed with its words, to be read by hand and added to the verdicts file (`by: "hand"`).

Then the bars the rule was held to (the plan of 2026-12-12), against the audit of 2026-12-10:

1. no antidumping or countervailing case shows a rule-read rate;
2. none of the 53 values that are not rates remains;
3. wrong values are at most 10% of the values shown (61% on 2026-12-10), a value read by hand since included, and
   none is left unchecked;
4. at least 54 of the 60 right values on other measures stay; each one lost is listed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from trade_risk_registry.official import documents, readings, sources
from trade_risk_registry.official import reading as rd

VERDICTS = Path(__file__).resolve().parents[1] / "tests" / "eval" / "rates" / "verdicts.jsonl"
RIGHT_STATUS = {"sets", "proposes", "conditional"}
AUDIT = "2026-12-10"                      # the day of the audit's verdicts; a later one is a value read by hand since
WRONG_SHARE, RIGHT_KEPT = 0.10, 54


def shown(m: dict) -> dict[float, list[str]]:
    """Value -> the documents that give it, for every rate the measure shows from its own documents."""
    own: dict[float, list[str]] = defaultdict(list)
    for e in m.get("timeline") or []:
        if e.get("source") == "derived" or e.get("shared"):
            continue
        for r in e.get("rates") or []:
            if e["doc_id"] not in own[float(r)]:
                own[float(r)].append(e["doc_id"])
    for r in [float(r) for r in m.get("rates") or []][:3]:
        if r not in own:
            own[r] = list(dict.fromkeys(e["doc_id"] for e in m.get("timeline") or []
                                        if r in [float(x) for x in e.get("rates") or []]))
    return dict(own)


def contexts(text: str, v: float, n: int = 2) -> list[str]:
    t = re.sub(r"\s+", " ", text or "")
    g = f"{v:g}"
    num = g.replace(".", r"\.") + ("0*" if "." in g else r"(?:\.0+)?")       # 0.8 is written 0.80; 1 never matches 10
    return [t[max(0, m.start() - 200):m.end() + 80]
            for m in list(re.finditer(rf"(?<![\d.,]){num}(?![\d])\s*(?:percent\b|per\s+cent\b|%)", t, re.I))[:n]]


def check(record: Path, data: Path) -> dict:
    raw = data / "raw"
    docs = {d["doc_id"]: d for d in documents.load(raw, None, sources.SINCE)}
    store, attached = readings.Store(data), documents.attachments(raw)
    measures = json.loads((record / "measures.json").read_text(encoding="utf-8"))["measures"]
    hand = {(v["measure_id"], float(v["value"])): v for v in map(json.loads, VERDICTS.read_text().splitlines())}
    audit = {k: v for k, v in hand.items() if v["checked"] == AUDIT}     # the 161 values of the audit itself
    model: dict[str, set[float] | None] = {}

    def model_rates(doc_id: str) -> set[float] | None:
        """The rates the model reads in the document as set, proposed or conditional; None when it is not read."""
        if doc_id not in model:
            row = docs.get(doc_id)
            doc = readings.prepare(row, raw, attached.get(doc_id, [])) if row else None
            r = readings.reading_of(store, doc) if doc is not None else None
            model[doc_id] = None if r is None else {v["rate"] for v in r["values"]["rates"]
                                                    if v.get("status") in RIGHT_STATUS}
        return model[doc_id]

    rows = []
    for m in measures:
        for v, ids in sorted(shown(m).items()):
            read = [model_rates(d) for d in ids]
            old = hand.get((m["measure_id"], v))
            if any(r is not None and v in r for r in read):
                verdict, by = "right", "model"
            elif old is not None:
                verdict, by = old["verdict"], old["by"] if old["by"] == "hand" else "model, 2026-12-10"
            else:
                verdict, by = "unchecked", ""
            row = {"measure_id": m["measure_id"], "instrument": m["instrument"], "title": m["title"], "value": v,
                   "verdict": verdict, "by": by, "docs": ids, "docs_read": sum(r is not None for r in read)}
            if verdict == "unchecked":
                d = docs.get(ids[0]) if ids else None
                text = " ".join(filter(None, [d.get("title") or "", d.get("abstract") or "", rd.body_text(d, raw)])) if d else ""
                row["words"] = contexts(text, v)
            rows.append(row)
    now = {(r["measure_id"], r["value"]) for r in rows}
    adcvd = {m["measure_id"] for m in measures if m["instrument"] == "adcvd"}
    cases = sorted(m["measure_id"] for m in measures if m["instrument"] == "adcvd" and (
        m.get("rates") or m.get("rates_shared") or any(e.get("rates") for e in m.get("timeline") or [])))
    kept = lambda want, other: [k for k, v in audit.items()                                             # noqa: E731
                                if v["verdict"] in want and (k[0] not in adcvd) == other and k in now]
    lost = sorted(k for k, v in audit.items() if v["verdict"] == "right" and k[0] not in adcvd and k not in now)
    n = Counter(r["verdict"] for r in rows)
    wrong = n["not a rate"] + n["another rate"]
    by_measure = defaultdict(list)
    for r in rows:
        by_measure[r["measure_id"]].append(r["verdict"] in ("not a rate", "another rate"))
    bars = {
        "1. no AD/CVD case shows a rule-read rate": not cases,
        "2. none of the values that are not rates remains": n["not a rate"] == 0,
        f"3. wrong values at most {WRONG_SHARE:.0%} of those shown, none unchecked":
            bool(rows) and wrong <= WRONG_SHARE * len(rows) and n["unchecked"] == 0,
        f"4. at least {RIGHT_KEPT} of the right values on other measures stay": len(kept({"right"}, True)) >= RIGHT_KEPT,
    }
    return {"rows": rows, "bars": bars, "counts": {
        "values": len(rows), "measures": len(by_measure), **{k: n[k] for k in ("right", "not a rate", "another rate", "unchecked")},
        "wrong_share": round(wrong / len(rows), 3) if rows else None,
        "measures_with_a_wrong_value": sum(any(v) for v in by_measure.values()),
        "measures_all_wrong": sum(all(v) for v in by_measure.values()),
        "adcvd_cases_with_a_rule_rate": len(cases),
        "of_the_audit": {"wrong_left": len(kept({"not a rate", "another rate"}, True)) + len(kept({"not a rate", "another rate"}, False)),
                         "wrong": sum(v["verdict"] != "right" for v in audit.values()),
                         "right_kept_other": len(kept({"right"}, True)),
                         "right_other": sum(v["verdict"] == "right" and k[0] not in adcvd for k, v in audit.items()),
                         "right_lost_other": [list(k) for k in lost]}}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--record", type=Path, required=True, help="the folder holding the built measures.json")
    ap.add_argument("--data", type=Path, default=None, help="the official folder with raw/ and readings/")
    ap.add_argument("--show", action="store_true", help="list every wrong and unchecked value")
    ap.add_argument("--write", type=Path, default=None, help="write every value with its verdict, as JSON lines")
    a = ap.parse_args()
    res = check(a.record, sources.out_dir(a.data))
    print(json.dumps(res["counts"], indent=1))
    if a.show:
        for r in res["rows"]:
            if r["verdict"] != "right":
                print(f"  {r['verdict']:<12} {r['value']:>7g}  {r['measure_id']}  {r['docs'][:2]}")
                for w in r.get("words") or []:
                    print(f"      … {w}")
    if a.write:
        a.write.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in res["rows"]), encoding="utf-8")
    for name, ok in res["bars"].items():
        print(("met     " if ok else "NOT MET ") + name)
    sys.exit(0 if all(res["bars"].values()) else 1)


if __name__ == "__main__":
    main()

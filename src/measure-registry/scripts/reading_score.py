"""The scoring of docs/official-verification/PLAN_READING.md: a reading and the rules against the final labels.

    uv run python scripts/reading_score.py --dir DIR [--variant v4] [--show]     # the development documents
    uv run python scripts/reading_score.py --dir DIR --variant v4 --open-test    # the test documents, once

DIR is the labelling folder (scripts/reading_labels.py); DIR/final/ holds one label per document. A reading is the
cached answer of `reading_pilot.py run` (tests/eval/reading/pilot/docs/<id>.<variant>.json), its checked values only.
This script calls no model and only reads the official archive.

What is scored is what two labels of a test document were compared on (reading_labels.values): whether the action is
on all partners, the countries it falls on and those it exempts, six-digit codes by the role of their list (a long
list's codes are read from the text between its first and last code, for a label and for a reading alike), a rate's
number, and a date's day with its kind. Two more are given for information and are no part of the adoption rule: a
date's day whatever its kind (`days`), and a rate's number with its status (`rates_status`; the rules read none).

For each field, summed over the documents: the values a side gave that the label has (right), gave and the label has
not (extra), and did not give (missed); precision and recall come from the sums. `all_partners` is one yes or no a
document, so its two figures are the share of documents read alike. The rules are scored on every document of the
set and again on the documents the reading covers: the second is the pair the plan's adoption rule compares
(precision at least 0.95, for dates 0.90; recall at least 10 points above the rules').

The test documents are scored only with --open-test; each opening is added to DIR/TEST_OPENED.jsonl.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

import reading_labels as rl
import reading_pilot as rp

RULE = rl.FIELDS                                        # the fields the adoption rule is applied to
EXTRA = ["days", "rates_status"]
PRECISION, GAIN = Fraction(95, 100), Fraction(10, 100)
# dates: 0.90, the user's decision of 2026-12-09, taken on the development set's numbers before the test was opened
PRECISION_OF = {"dates": Fraction(90, 100)}


def of_label(label: dict, text: str) -> dict[str, set]:
    v = rl.values(label, text)
    return {**v, "days": {d["date"] for d in label.get("dates") or []},
            "rates_status": {f"{float(r['rate_percent']):g} {r.get('status')}" for r in label.get("rates") or []}}


def of_reading(kept: dict, text: str) -> dict[str, set]:
    """A reading's checked values in a label's terms. A rate the reader only saw mentioned is not a rate it gives."""
    return of_label({**kept, "goods_lists": kept.get("goods") or [],
                     "countries": [{**c, "country": str(c.get("country")).upper()} for c in kept.get("countries") or []],
                     "rates": [r for r in kept.get("rates") or [] if r.get("status") != "mentions"]}, text)


def of_rules(row: dict) -> dict[str, set | None]:
    r = rp.rules_values(row)
    return {"all_partners": {r["all_partners"]}, "subject": r["countries"], "exempt_countries": set(),
            "covered": r["covered"], "exempt": r["exempt"], "removed": r["removed"], "rates": r["rates"],
            "dates": {f"{k} {d}" for k, d in r["dates"]}, "days": {d for _, d in r["dates"]}, "rates_status": None}


def tally(label: dict[str, set], side: dict[str, set | None]) -> dict[str, tuple[int, int, int]]:
    """Field -> (right, extra, missed) for one document; a field the side does not read is left out."""
    return {f: (len(label[f] & side[f]), len(side[f] - label[f]), len(label[f] - side[f]))
            for f in (*RULE, *EXTRA) if side.get(f) is not None}


def table(tallies: list[dict[str, tuple[int, int, int]]]) -> dict[str, dict]:
    tot: dict[str, Counter] = defaultdict(Counter)
    for t in tallies:
        for f, (right, extra, missed) in t.items():
            tot[f].update(right=right, extra=extra, missed=missed, documents=bool(right + missed))
    out = {}
    for f in (*RULE, *EXTRA):
        if f in tot:
            t = tot[f]
            given, there = t["right"] + t["extra"], t["right"] + t["missed"]
            out[f] = {"labelled": there, "in_documents": t["documents"], "right": t["right"], "extra": t["extra"],
                      "missed": t["missed"], "precision": round(t["right"] / given, 3) if given else None,
                      "recall": round(t["right"] / there, 3) if there else None}
    return out


def _ratio(a: int, b: int) -> Fraction | None:
    return Fraction(a, b) if b else None


def adoption(reading: dict[str, dict], rules: dict[str, dict]) -> dict[str, dict]:
    """The plan's rule, field by field, on the documents both were scored on: precision at least the field's bar
    (0.95; dates 0.90) and recall at least 10 points above the rules'. Compared on the counts, not on rounded
    figures, so that a recall exactly 10 points above passes."""
    out = {}
    for f in RULE:
        m, r = reading.get(f) or {}, rules.get(f) or {}
        p = _ratio(m.get("right", 0), m.get("right", 0) + m.get("extra", 0))
        rec = _ratio(m.get("right", 0), m.get("right", 0) + m.get("missed", 0))
        base = _ratio(r.get("right", 0), r.get("right", 0) + r.get("missed", 0)) or Fraction(0)
        bar = PRECISION_OF.get(f, PRECISION)
        out[f] = {"precision": m.get("precision"), "recall": m.get("recall"), "rules_recall": r.get("recall"),
                  "precision_needed": float(bar), "recall_needed": round(float(base + GAIN), 3),
                  "meets": p is not None and rec is not None and p >= bar and rec >= base + GAIN}
    return out


def show(doc_id: str, name: str, label: dict[str, set], side: dict[str, set | None]) -> None:
    for f in ("all_partners", "subject", "exempt_countries", "covered", "exempt", "removed", "rates", "dates"):
        if side.get(f) is not None and label[f] != side[f]:
            extra, missed = sorted(side[f] - label[f], key=str), sorted(label[f] - side[f], key=str)
            rl.log(f"  {doc_id[:48]} {name} {f}: extra {len(extra)} {extra[:8]} missed {len(missed)} {missed[:8]}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", required=True, help="the labelling folder")
    ap.add_argument("--variant", default="v4", help="the reading to score: the name its answers are kept under")
    ap.add_argument("--open-test", action="store_true", help="score the test documents instead: once")
    ap.add_argument("--show", action="store_true", help="development documents: print what differs")
    a = ap.parse_args()
    folder = Path(a.dir).resolve()
    which = "test" if a.open_test else "dev"
    if a.open_test:
        if a.show:
            sys.exit("--show is for the development documents")
        with (folder / "TEST_OPENED.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "variant": a.variant}) + "\n")
    by = rp.rows()
    rules_all, rules_same, reading, strata, unlabelled, unread = [], [], [], defaultdict(lambda: defaultdict(list)), [], []
    for m in rl.manifest_of(folder).values():
        if m["set"] != which:
            continue
        final = rl.load(folder / "final" / f"{Path(m['file']).stem}.json")
        if final is None:
            unlabelled.append(m["doc_id"])
            continue
        text = rl.text_of(folder, m)
        L = of_label(final, text)
        R = of_rules(by[m["doc_id"]])
        rules_all.append(tally(L, R))
        strata[m["stratum"]]["rules"].append(rules_all[-1])
        got = rl.load(rp.OUT / "docs" / f"{rp.safe(m['doc_id'])}.{a.variant}.json")
        if got is None or got.get("failed_parts"):
            unread.append(m["doc_id"])
            continue
        V = of_reading(got["kept"], text)
        reading.append(tally(L, V))
        rules_same.append(rules_all[-1])
        strata[m["stratum"]][a.variant].append(reading[-1])
        if a.show:
            show(m["doc_id"], a.variant, L, V)
            show(m["doc_id"], "rules", L, R)
    out = {"set": which, "variant": a.variant, "documents": len(rules_all), "read": len(reading),
           "not_read": sorted(unread), "no_final_label": sorted(unlabelled),
           "rules": table(rules_all), a.variant: table(reading), "rules_on_the_documents_read": table(rules_same),
           "adoption_rule": adoption(table(reading), table(rules_same)),
           "by_stratum": {s: {name: table(ts) for name, ts in sides.items()} for s, sides in sorted(strata.items())}}
    (folder / f"score.{which}.{a.variant}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    brief = {k: v for k, v in out.items() if k not in ("by_stratum", "not_read")}
    print(json.dumps({**brief, "not_read": len(unread)}, indent=1))


if __name__ == "__main__":
    main()

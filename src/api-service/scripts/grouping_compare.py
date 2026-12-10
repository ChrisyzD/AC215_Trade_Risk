"""Compare the BGE grouping (v2/storylines.py) with the archived rule grouping (baselines/rules_v2.py) on one story set.

    uv run python scripts/grouping_compare.py --stories STORIES.jsonl.gz --membership MEMBERSHIP.jsonl.gz [--out FILE]

Offline and free: no model or network call. Reports, per method and category: events, storylines, the largest
storylines, single-report storylines; for BGE also coverage, multi-event articles, events reachable only through a
secondary membership (the shortlist keeps one card per primary storyline, so such an event never leads a card), and
the storylines of the largest events. Agreement between the two partitions is the pair F1 of same-event and
same-storyline decisions over story pairs.
"""

from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter
from itertools import combinations
from pathlib import Path

from trade_risk_api.baselines import rules_v2
from trade_risk_api.v2 import membership, storylines


def load(p: str) -> list[dict]:
    op = gzip.open if p.endswith(".gz") else open
    with op(p, "rt", encoding="utf-8") as fh:
        return [r for r in (json.loads(x) for x in fh if x.strip()) if "meta" not in r]


def pairs(groups: dict[str, int], ids: list[str]) -> set[tuple[str, str]]:
    by: dict[int, list[str]] = {}
    for i in ids:
        by.setdefault(groups[i], []).append(i)
    return {p for g in by.values() for p in combinations(sorted(g), 2)}


def f1(a: set, b: set) -> dict:
    tp = len(a & b)
    p, r = (tp / len(b) if b else 1.0), (tp / len(a) if a else 1.0)
    return {"pairs_rules": len(a), "pairs_bge": len(b), "shared": tp, "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0}


def describe(L, rows: list[dict], cat: str) -> dict:
    ids = {s["id"] for s in rows if s["category"] == cat}
    lines = [li for li in range(len(L.lines)) if any(m["id"] in ids for i in L.lines[li] for m in L.events[i].members)]
    size = {li: len({m["id"] for i in L.lines[li] for m in L.events[i].members if m["id"] in ids}) for li in lines}
    top = sorted(lines, key=lambda li: -size[li])[:5]
    return {"events": sum(1 for e in L.events if any(m["id"] in ids for m in e.members)), "storylines": len(lines),
            "single_report_storylines": sum(1 for li in lines if size[li] == 1),
            "largest_storylines": [{"stories": size[li], "events": len(L.lines[li]),
                                    "title": L.summary(li)["events"][0]["title"]} for li in top]}


def compare(rows: list[dict], m: membership.Membership) -> dict:
    R = rules_v2.build(rows)
    B = storylines.build(rows, m)
    out: dict = {"stories": len(rows), "grouping": B.grouping, "by_category": {}}
    r_event = {x["id"]: i for i, e in enumerate(R.events) for x in e.members}
    b_event = {sid: evs[0] for sid, evs in B.events_of.items()}
    for cat in sorted({s["category"] for s in rows}):
        ids = [s["id"] for s in rows if s["category"] == cat]
        secondary_only = [e for e in B.events if e.source == "bge" and e.scope == cat and not e.primary_ids]
        out["by_category"][cat] = {
            "rules": describe(R, rows, cat), "bge": describe(B, rows, cat),
            "secondary_only_events": {"n": len(secondary_only),
                                      "stories": sum(len(e.all_members) for e in secondary_only),
                                      "examples": [{"event": e.id, "stories": len(e.all_members),
                                                    "title": e.all_members[0]["title"]} for e in secondary_only[:5]]},
            "multi_event_storylines": Counter(len(set(B.storylines_of[i])) for i in ids),
            "agreement_primary_event": f1(pairs(r_event, ids), pairs(b_event, ids)),
            "agreement_storyline": f1(pairs(R.of_story, ids), pairs(B.of_story, ids))}
    big = sorted((e for e in B.events if e.source == "bge"), key=lambda e: -len(e.all_members))[:6]
    out["largest_events"] = [{"event": e.id, "scope": e.scope, "stories": len(e.all_members), "primary": len(e.primary_ids),
                              "stage": e.stage, "storyline_stories": B.summary(B.of_story[e.representative["id"]])["reports"],
                              "title": e.representative["title"]} for e in big]
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--stories", required=True)
    p.add_argument("--membership", required=True)
    p.add_argument("--out")
    a = p.parse_args()
    res = compare(load(a.stories), membership.read(a.membership))
    text = json.dumps(res, indent=1, default=str)
    if a.out:
        Path(a.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()

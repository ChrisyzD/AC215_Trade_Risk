"""How well the cheap recall step finds what the teacher calls relevant (docs/matching/SPEC.md, Evaluation).

Reads the relevance tuner's labelled (user, story) pairs (src/relevance-tuner/work, not in git). Pairs were sampled
three ways: `overlap` (picked by an overlap rule much like v0's, so it flatters v0), `near_miss`, and `random`. Only
the random stratum is an unbiased sample of all (user, story) pairs, so it gives the headline numbers:

- recall: share of teacher direct/indirect pairs that pass;
- pass rate: share of all pairs that pass (how many stories per user reach the model; lower is cheaper);
- precision: share of passing pairs the teacher calls relevant.

Days 09-21..25 are for designing rules (dev); 09-26..27 (the tuner's test days) are reported, not tuned on.

    uv run python scripts/recall_eval.py [--rule v0|v1 ...]
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from trade_risk_api.v2 import stories

WORK = Path(__file__).resolve().parents[2] / "relevance-tuner" / "work"
TEST_DAYS = {"20260926", "20260927"}


def jsonl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def story_row(e: dict) -> dict:
    """The tuner's event as the api's stories export carries it (see trade_risk_tuning.cli.cmd_export)."""
    return {**e, "countries": sorted(set(e["implementers"]) | set(e["affected"]) | set(e["disruption_countries"])),
            "stage": e["stage"] or e.get("disruption_status")}


def v0(p: dict, e: dict) -> bool:
    u = stories.User(role=p["role"], home=p["home"], origins=p["partners"],
                     goods=[(g["label"], g["hs"]) for g in p["goods"]], text=p["text"])
    return stories.overlap(u, story_row(e)) >= 2


def v1(p: dict, e: dict) -> bool:
    from trade_risk_api.v2 import matching

    return matching.recall(matching.Profile.from_tuner(p), story_row(e)) is not None


RULES = {"v0": v0, "v1": v1}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rule", nargs="+", default=list(RULES))
    a = ap.parse_args()
    labels = {x["pair_id"]: x for x in jsonl(WORK / "labels.jsonl")}
    profiles = {x["id"]: x for x in jsonl(WORK / "profiles.jsonl") + jsonl(WORK / "profiles_chain.jsonl")}
    events = {x["id"]: x for x in jsonl(WORK / "events.jsonl")}
    pairs = [p for p in jsonl(WORK / "pairs.jsonl") + jsonl(WORK / "pairs_chain.jsonl") if p["id"] in labels]
    print(f"{len(pairs)} labelled pairs, {len(profiles)} users, {len(events)} stories\n")
    print(f"{'rule':5} {'days':5} {'stratum':8} {'n':>5} {'rel':>4} {'recall':>7} {'direct':>7} {'indir':>6} "
          f"{'pass':>6} {'prec':>6}")
    for name in a.rule:
        f = RULES[name]
        cells: dict[tuple, list] = defaultdict(list)
        for p in pairs:
            e = events[p["event_id"]]
            rel = labels[p["id"]]["relevance"]
            hit = f(profiles[p["profile_id"]], e)
            days = "test" if e["day"] in TEST_DAYS else "dev"
            stratum = "random" if p["reason"] == "random" else "all"
            cells[(days, "all")].append((rel, hit))
            if stratum == "random":
                cells[(days, "random")].append((rel, hit))
                cells[(days, f"r:{e['category'][:6]}")].append((rel, hit))
        for (days, stratum), xs in sorted(cells.items(), key=lambda kv: (kv[0][0] != "dev", len(kv[0][1]), kv[0][1])):
            rel = [h for r, h in xs if r != "none"]
            d = [h for r, h in xs if r == "direct"]
            i = [h for r, h in xs if r == "indirect"]
            passed = [r for r, h in xs if h]
            pct = lambda v: f"{100 * sum(v) / len(v):5.1f}%" if v else "    -"  # noqa: E731
            prec = f"{100 * sum(r != 'none' for r in passed) / len(passed):5.1f}%" if passed else "    -"
            print(f"{name:5} {days:5} {stratum:8} {len(xs):5} {len(rel):4} {pct(rel):>7} {pct(d):>7} {pct(i):>6} "
                  f"{pct([h for _, h in xs]):>6} {prec:>6}")
        print()


if __name__ == "__main__":
    main()

"""What the training reference offers the encoder: the gate before any fine-tuning, and the pairs themselves. Train only."""

from collections import Counter, defaultdict

import pandas as pd

MIN_PAIRS, MIN_EVENTS = 300, 60
USABLE = ("agreed", "adjudicated")


def events(ref: list[dict]) -> dict[str, list[str]]:
    g = defaultdict(list)
    for r in ref:
        if r["validity"] == "valid" and r["status"] in USABLE:
            g[r["reference_event_id"]].append(r["mention_id"])
    return {k: sorted(v) for k, v in g.items()}


def positives(ref: list[dict], article: dict[str, str], per_event: int = 10) -> list[tuple[str, str, str]]:
    """(a, b, event): pairs of one event from different articles, at most `per_event` an event, spread over its mentions."""
    out = []
    for e, ms in sorted(events(ref).items()):
        ps = [(a, b) for i, a in enumerate(ms) for b in ms[i + 1:] if article[a] != article[b]]
        use: Counter = Counter()
        for _ in range(min(per_event, len(ps))):
            p = min(ps, key=lambda x: (use[x[0]] + use[x[1]], x))
            ps.remove(p)
            use.update(p)
            out.append((*p, e))
    return out


def hard_negatives(ref: list[dict], pairs: pd.DataFrame) -> list[tuple[str, str, str]]:
    """(a, b, relation): judged RELATED_EVENT or SAME_TOPIC by everyone, in different settled events. Never an UNCERTAIN or
    contested pair."""
    ev = {m: e for e, ms in events(ref).items() for m in ms}
    P = pairs[pairs["decision"].eq("DIFFERENT") & pairs["relation"].isin(["RELATED_EVENT", "SAME_TOPIC"])]
    votes = [column for column in P if column.startswith("vote_")]
    if votes:
        if len(votes) < 2:
            return []
        P = P[P[votes].eq(P["relation"], axis=0).fillna(False).all(axis=1)]
    return [(a, b, r) for a, b, r in zip(P["mention_a"], P["mention_b"], P["relation"])
            if a in ev and b in ev and ev[a] != ev[b]]


def report(ref: list[dict], pairs: pd.DataFrame, article: dict[str, str], batch: int = 32) -> dict:
    g = events(ref)
    multi = {e: ms for e, ms in g.items() if len({article[m] for m in ms}) > 1}
    allpos = [(a, b) for ms in multi.values() for i, a in enumerate(ms) for b in ms[i + 1:] if article[a] != article[b]]
    pos, neg = positives(ref, article), hard_negatives(ref, pairs)
    per = Counter(e for *_, e in pos)
    n = len(pos)
    clash = sum(v * (v - 1) for v in per.values()) / (n * (n - 1)) if n > 1 else 0.0
    contested = int(pairs["decision"].eq("CONTESTED").sum())
    return {"mentions": len(ref), "usable_mentions": sum(len(v) for v in g.values()),
            "excluded": dict(Counter(r["validity"] if r["validity"] != "valid" else r["status"] for r in ref
                                     if r["validity"] != "valid" or r["status"] not in USABLE)),
            "events": len(g), "multi_article_events": len(multi), "cross_article_positive_pairs": len(allpos),
            "training_positive_pairs_capped": n, "events_in_positives": len(per),
            "hard_negatives": dict(Counter(r for *_, r in neg)), "contested_pairs_not_used": contested,
            "expected_false_negatives_per_random_batch": round(clash * batch * (batch - 1), 3),
            "event_size_distribution": {str(k): v for k, v in sorted(Counter(len(v) for v in g.values()).items())},
            "largest_events": sorted((len(v) for v in g.values()), reverse=True)[:10],
            "gate": {"min_pairs": MIN_PAIRS, "min_multi_article_events": MIN_EVENTS,
                     "passed": len(allpos) >= MIN_PAIRS and len(multi) >= MIN_EVENTS}}

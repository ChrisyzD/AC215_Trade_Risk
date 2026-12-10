"""Score the storyline grouping against hand-made labels: which reports are the same event, and which belong to one
storyline (the same event or another stage of it).

    uv run python scripts/storylines_eval.py [--stories FILE --gold FILE] [--errors]

The labels (tests/eval/storylines/gold_*.jsonl) were made by reading every story of the set and grouping them under
the event-identity guidelines (docs/event-protocol on feat/event-dataset: same actor, action and stage, object and
occurrence is the same event; another stage, a response or a reaction on the same concrete thread is related),
without looking at this module's output. They are one annotator's reading (an LLM, not Gemini), not human-verified;
rows marked `uncertain` are the ones to spot-check.

Two levels, each with pairwise precision, recall and F1 and B-cubed F1:
- event: predicted events (storylines.Event) against the labelled events;
- storyline: predicted storylines (connected RELATED_EVENT components) against the labelled storylines.
Pairwise counts every pair of stories put together; a singleton has no pair. B-cubed counts every story, singletons
included. `--errors` lists the pairs wrongly merged and wrongly split.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from trade_risk_api.baselines import rules_v2 as storylines  # method switch: milestone 5 integration

EVAL = Path(__file__).resolve().parents[1] / "tests" / "eval" / "storylines"


def read(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def pairs(n: int) -> int:
    return n * (n - 1) // 2


def pairwise(pred: dict, gold: dict) -> dict:
    """Precision, recall and F1 over the pairs of items each clustering puts together."""
    items = pred.keys() & gold.keys()
    joint = Counter((pred[i], gold[i]) for i in items)
    tp = sum(pairs(n) for n in joint.values())
    n_pred = sum(pairs(n) for n in Counter(pred[i] for i in items).values())
    n_gold = sum(pairs(n) for n in Counter(gold[i] for i in items).values())
    p, r = (tp / n_pred if n_pred else 1.0), (tp / n_gold if n_gold else 1.0)
    return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0, "tp": tp,
            "pred_pairs": n_pred, "gold_pairs": n_gold}


def bcubed(pred: dict, gold: dict) -> dict:
    items = pred.keys() & gold.keys()
    joint = Counter((pred[i], gold[i]) for i in items)
    ps, gs = Counter(pred[i] for i in items), Counter(gold[i] for i in items)
    if not items:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    p = sum(joint[(pred[i], gold[i])] / ps[pred[i]] for i in items) / len(items)
    r = sum(joint[(pred[i], gold[i])] / gs[gold[i]] for i in items) / len(items)
    return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0}


def predicted(rows: list[dict]) -> tuple[dict, dict]:
    """story id -> predicted event id, and story id -> predicted storyline index."""
    sl = storylines.build(rows)
    event = {m["id"]: e.id for e in sl.events for m in e.members}
    return event, dict(sl.of_story)


def errors(pred: dict, gold: dict, titles: dict) -> dict:
    ids = sorted(pred.keys() & gold.keys())
    merged, split = [], []
    for a in range(len(ids)):
        for b in range(a + 1, len(ids)):
            i, j = ids[a], ids[b]
            if pred[i] == pred[j] and gold[i] != gold[j]:
                merged.append((titles[i], titles[j]))
            elif pred[i] != pred[j] and gold[i] == gold[j]:
                split.append((titles[i], titles[j]))
    return {"wrongly_merged": merged, "wrongly_split": split}


def groups(c: dict) -> dict:
    g = defaultdict(list)
    for i, lab in c.items():
        g[lab].append(i)
    return g


def score(rows: list[dict], gold_rows: list[dict]) -> dict:
    gold = {g["id"]: g for g in gold_rows}
    rows = [r for r in rows if r["id"] in gold]
    ev, sl = predicted(rows)
    sure = {i for i, g in gold.items() if not g["uncertain"]}
    out = {"stories": len(rows), "uncertain": len(gold) - len(sure)}
    for level, pred, key in (("event", ev, "event"), ("storyline", sl, "storyline")):
        g_all = {i: g[key] for i, g in gold.items()}
        g_sure = {i: v for i, v in g_all.items() if i in sure}
        out[level] = {
            "predicted_groups": len(set(pred.values())), "labelled_groups": len(set(g_all.values())),
            "largest_predicted": max(len(v) for v in groups(pred).values()),
            "largest_labelled": max(len(v) for v in groups(g_all).values()),
            "all": {"pairwise": pairwise(pred, g_all), "bcubed": bcubed(pred, g_all)},
            "without_uncertain": {"pairwise": pairwise(pred, g_sure), "bcubed": bcubed(pred, g_sure)}}
    return out | {"_pred": (ev, sl), "_gold": gold}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stories", type=Path, default=EVAL / "stories_20260901_0000_0145.jsonl")
    ap.add_argument("--gold", type=Path, default=EVAL / "gold_20260901_0000_0145.jsonl")
    ap.add_argument("--errors", action="store_true", help="list the pairs wrongly merged and wrongly split")
    a = ap.parse_args(argv)
    rows, gold_rows = read(a.stories), read(a.gold)
    r = score(rows, gold_rows)
    (ev, sl), gold = r.pop("_pred"), r.pop("_gold")

    def rnd(x):
        return {k: rnd(v) for k, v in x.items()} if isinstance(x, dict) else round(x, 3) if isinstance(x, float) else x
    print(json.dumps(rnd(r), indent=1))
    if a.errors:
        titles = {x["id"]: x["title"][:80] for x in rows}
        for level, pred, key in (("event", ev, "event"), ("storyline", sl, "storyline")):
            e = errors(pred, {i: g[key] for i, g in gold.items()}, titles)
            print(f"\n== {level}: {len(e['wrongly_merged'])} pairs wrongly merged, {len(e['wrongly_split'])} wrongly split")
            for name in ("wrongly_merged", "wrongly_split"):
                for x, y in e[name][:400]:
                    print(f"  {name}: {x}  ||  {y}")


if __name__ == "__main__":
    main()

"""Clustering, end-to-end and retrieval metrics (EVALUATION_PROTOCOL_v1, sections 4-5). Pure functions, no I/O.

A clustering is a dict item -> cluster label. Labels are compared only for equality.
"""

import math
import random
from collections import Counter, defaultdict
from collections.abc import Callable, Hashable, Iterable


def _prf(tp: float, n_pred: float, n_gold: float) -> dict:
    p = tp / n_pred if n_pred else 1.0
    r = tp / n_gold if n_gold else 1.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": p, "recall": r, "f1": f}


def groups(c: dict) -> dict[Hashable, list]:
    g = defaultdict(list)
    for item, lab in c.items():
        g[lab].append(item)
    return dict(g)


def _n_pairs(n: int) -> int:
    return n * (n - 1) // 2


def pairwise(pred: dict, gold: dict) -> dict:
    """Pairwise precision/recall/F1 over the items both clusterings hold. Singletons contribute no pair."""
    items = pred.keys() & gold.keys()
    p = {i: pred[i] for i in items}
    g = {i: gold[i] for i in items}
    joint = Counter((p[i], g[i]) for i in items)
    tp = sum(_n_pairs(n) for n in joint.values())
    n_pred = sum(_n_pairs(len(v)) for v in groups(p).values())
    n_gold = sum(_n_pairs(len(v)) for v in groups(g).values())
    return {**_prf(tp, n_pred, n_gold), "tp": tp, "pred_pairs": n_pred, "gold_pairs": n_gold}


def bcubed(pred: dict, gold: dict, items: Iterable | None = None) -> dict:
    """B-cubed over the items both clusterings hold (or over `items`, a subset, for the non-singleton variant)."""
    common = pred.keys() & gold.keys()
    joint = Counter((pred[i], gold[i]) for i in common)
    ps = Counter(pred[i] for i in common)
    gs = Counter(gold[i] for i in common)
    sel = [i for i in (common if items is None else set(items) & common)]
    if not sel:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0, "n": 0}
    p = sum(joint[(pred[i], gold[i])] / ps[pred[i]] for i in sel) / len(sel)
    r = sum(joint[(pred[i], gold[i])] / gs[gold[i]] for i in sel) / len(sel)
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": p, "recall": r, "f1": f, "n": len(sel)}


def ari(pred: dict, gold: dict) -> float | None:
    items = list(pred.keys() & gold.keys())
    n = len(items)
    if n < 2:
        return None
    joint = Counter((pred[i], gold[i]) for i in items)
    a = sum(_n_pairs(v) for v in Counter(pred[i] for i in items).values())
    b = sum(_n_pairs(v) for v in Counter(gold[i] for i in items).values())
    idx = sum(_n_pairs(v) for v in joint.values())
    total = _n_pairs(n)
    expected = a * b / total
    mx = (a + b) / 2
    if mx == expected:
        return 1.0 if idx == expected else 0.0
    return (idx - expected) / (mx - expected)


def diagnostics(pred: dict, gold: dict) -> dict:
    """Over-merging and over-splitting (section 4a), singleton rates and the non-singleton B-cubed variant."""
    items = pred.keys() & gold.keys()
    p = groups({i: pred[i] for i in items})
    g = groups({i: gold[i] for i in items})
    impure = {lab: m for lab, m in p.items() if len({gold[i] for i in m}) >= 2}
    split = {lab: m for lab, m in g.items() if len({pred[i] for i in m}) >= 2}
    frag = [len({pred[i] for i in m}) for m in g.values()]
    top = sorted(p.values(), key=len, reverse=True)[:5]

    def purity(m: list) -> float:
        return Counter(gold[i] for i in m).most_common(1)[0][1] / len(m)

    multi = [i for m in g.values() if len(m) >= 2 for i in m]
    return {
        "n_items": len(items), "pred_clusters": len(p), "gold_events": len(g),
        "over_merge": {"impure_pred_clusters": len(impure),
                       "largest_impure_size": max((len(m) for m in impure.values()), default=0),
                       "top5_largest_precision": (sum(purity(m) * len(m) for m in top) / sum(len(m) for m in top))
                       if top else None},
        "over_split": {"gold_events_split": len(split),
                       "mean_fragments_per_gold_event": sum(frag) / len(frag) if frag else None},
        "singleton_rate": {"pred": sum(len(m) == 1 for m in p.values()) / len(p) if p else None,
                           "gold": sum(len(m) == 1 for m in g.values()) / len(g) if g else None},
        "bcubed_non_singleton": bcubed(pred, gold, items=multi),
    }


def clustering_scores(pred: dict, gold: dict) -> dict:
    return {"n": len(pred.keys() & gold.keys()), "pairwise": pairwise(pred, gold), "bcubed": bcubed(pred, gold),
            "ari": ari(pred, gold), "diagnostics": diagnostics(pred, gold)}


# ---------------------------------------------------------------- end-to-end (section 4b)


def end_to_end(pred: dict, gold: dict, twin: dict) -> dict:
    """E1, E2 and E3 for different mention populations.

    pred: predicted mention -> predicted cluster; gold: reference mention -> reference event; twin: predicted mention
    -> its matched reference mention (one-to-one). Unmatched predicted mentions are spurious, unmatched reference
    mentions are missed.
    """
    back = {r: p for p, r in twin.items()}
    pg, gg = groups(pred), groups(gold)
    # E1: one item per matched pair, twinless mentions as singletons in the other clustering
    P1, G1 = {}, {}
    for p, lab in pred.items():
        key = ("pair", p, twin[p]) if p in twin else ("pred", p)
        P1[key] = ("c", lab)
        G1[key] = ("e", gold[twin[p]]) if p in twin else ("spurious", p)
    for r, lab in gold.items():
        if r not in back:
            P1[("gold", r)] = ("missed", r)
            G1[("gold", r)] = ("e", lab)
    e1 = bcubed(P1, G1)
    # E2: strict B-cubed
    prec = []
    for p, lab in pred.items():
        if p not in twin:
            prec.append(0.0)
            continue
        ev = gold[twin[p]]
        prec.append(sum(1 for q in pg[lab] if q in twin and gold[twin[q]] == ev) / len(pg[lab]))
    rec = []
    for r, ev in gold.items():
        if r not in back:
            rec.append(0.0)
            continue
        lab = pred[back[r]]
        rec.append(sum(1 for s in gg[ev] if s in back and pred[back[s]] == lab) / len(gg[ev]))
    e2p = sum(prec) / len(prec) if prec else 1.0
    e2r = sum(rec) / len(rec) if rec else 1.0
    e2 = {"precision": e2p, "recall": e2r, "f1": 2 * e2p * e2r / (e2p + e2r) if e2p + e2r else 0.0}
    # E3: pairwise end-to-end
    n_pred = sum(_n_pairs(len(m)) for m in pg.values())
    n_gold = sum(_n_pairs(len(m)) for m in gg.values())
    tp = 0
    for m in pg.values():
        ms = [q for q in m if q in twin]
        for i in range(len(ms)):
            for j in range(i + 1, len(ms)):
                tp += gold[twin[ms[i]]] == gold[twin[ms[j]]]
    e3 = {**_prf(tp, n_pred, n_gold), "tp": tp, "pred_pairs": n_pred, "gold_pairs": n_gold}
    return {"E1": e1, "E2": e2, "E3": e3, "n_pred": len(pred), "n_gold": len(gold), "n_matched": len(twin),
            "n_spurious": len(pred) - len(twin), "n_missed": len(gold) - len(back)}


# ---------------------------------------------------------------- retrieval (section 5)


def retrieval(order: list, sim: Callable[[Hashable, Hashable], float], gold: dict, visible: Callable,
              ks: tuple[int, ...] = (5, 10, 20), hard: dict | None = None) -> dict:
    """Candidate recall over a stream.

    order: items in stream order; visible(q, c): may c be in q's index; gold: item -> event (SAME_EVENT positives);
    hard: optional (q, c) -> "RELATED_EVENT" | "SAME_TOPIC" for the discrimination diagnostics.
    Warm queries have at least one visible positive; the others are cold-start.
    """
    warm, cold = [], 0
    rec = {k: 0 for k in ks}
    allrec = {k: 0 for k in ks}
    rr = []
    above_related = above_topic = n_rel = n_top = 0
    for qi, q in enumerate(order):
        cands = [c for c in order if c != q and visible(q, c)]
        pos = {c for c in cands if gold.get(c) is not None and gold.get(c) == gold.get(q)}
        if not pos:
            cold += 1
            continue
        ranked = sorted(cands, key=lambda c: (-sim(q, c), str(c)))
        warm.append(q)
        ranks = [i for i, c in enumerate(ranked, 1) if c in pos]
        rr.append(1.0 / ranks[0])
        for k in ks:
            rec[k] += ranks[0] <= k
            allrec[k] += ranks[-1] <= k
        if hard:
            best_pos = ranks[0]
            rel = [i for i, c in enumerate(ranked, 1) if hard.get((q, c)) == "RELATED_EVENT"]
            top = [i for i, c in enumerate(ranked, 1) if hard.get((q, c)) == "SAME_TOPIC"]
            if rel:
                n_rel += 1
                above_related += best_pos < rel[0]
            if top:
                n_top += 1
                above_topic += best_pos < top[0]
    n = len(warm)
    out = {"queries": len(order), "warm": n, "cold_start": cold,
           **{f"recall@{k}": rec[k] / n if n else None for k in ks},
           **{f"all_recall@{k}": allrec[k] / n if n else None for k in ks},
           "mrr": sum(rr) / n if n else None}
    if hard:
        out["same_above_related"] = {"n": n_rel, "share": above_related / n_rel if n_rel else None}
        out["same_above_topic"] = {"n": n_top, "share": above_topic / n_top if n_top else None}
    return out


# ---------------------------------------------------------------- bootstrap


def bootstrap(units: list, stat: Callable[[list], float | None], n: int = 1000, seed: int = 215,
              alpha: float = 0.05) -> dict:
    """Percentile CI of stat(resampled units). Units are resampled with replacement; a duplicated unit keeps its
    items' labels, so its copies agree with each other (the usual duplicated-unit convention)."""
    rng = random.Random(seed)
    vals = []
    for _ in range(n):
        s = [units[rng.randrange(len(units))] for _ in units]
        v = stat(s)
        if v is not None and not math.isnan(v):
            vals.append(v)
    if not vals:
        return {"lo": None, "hi": None, "n": 0}
    vals.sort()
    lo = vals[int(alpha / 2 * (len(vals) - 1))]
    hi = vals[int((1 - alpha / 2) * (len(vals) - 1))]
    return {"lo": lo, "hi": hi, "n": len(vals)}

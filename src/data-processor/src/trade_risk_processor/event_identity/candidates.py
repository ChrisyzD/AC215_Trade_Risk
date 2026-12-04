"""Candidate pairs for identity judging. No BGE, no clustering output, no similarity from an evaluated method.

Per mention, over every other mention of the cohort (no date window), each signal lists its top neighbours. A pair is a
candidate if either side lists it under any signal; it is judged once, with the later mention (stream order) as anchor.
- lex_word: TF-IDF of word uni- and bigrams of description and title; char: TF-IDF of character 4-grams of the
  description; entity: Jaccard of names and figures; block: same layer-3 implementer and instrument, best lex_word first;
  embed: an optional non-BGE encoder's cosine.
- mandatory, never ranked, capped or dropped: same article, near-identical titles, pairs an annotator's catalogue pass
  put in one group, and pairs added by closure, the coverage audit or reconciliation.
The soft cap applies to one mention's own ranked list only; every pair it drops is written with its provenance."""

import math
import re
from collections import Counter, defaultdict

import pandas as pd

from trade_risk_processor.event_identity import config as cfg
from trade_risk_processor.event_reference import r2
from trade_risk_processor.layer1_eval.rules import clean_title, dedupe_key

SOFT = ("lex_word", "char", "entity", "block", "embed")


def _tfidf(docs: list[Counter]) -> list[dict]:
    df, n = Counter(t for c in docs for t in c), len(docs)
    out = []
    for c in docs:
        v = {t: k * (math.log((1 + n) / (1 + df[t])) + 1) for t, k in c.items() if df[t] > 1 or n < 50}
        nn = math.sqrt(sum(x * x for x in v.values())) or 1.0
        out.append({t: x / nn for t, x in v.items()})
    return out


def _topk(vecs: list[dict], k: int, max_df: int) -> list[list[tuple[int, float]]]:
    """Top-k cosine neighbours by inverted index; terms in more than max_df documents do not open a candidate."""
    post = defaultdict(list)
    for i, v in enumerate(vecs):
        for t, x in v.items():
            post[t].append((i, x))
    out = []
    for i, v in enumerate(vecs):
        s = defaultdict(float)
        for t, x in v.items():
            if len(post[t]) <= max_df:
                for j, y in post[t]:
                    if j != i:
                        s[j] += x * y
        out.append(sorted(s.items(), key=lambda z: (-z[1], z[0]))[:k])
    return out


def _words(m: dict) -> Counter:
    w = r2._words(f"{m['description']} {m['title']}")
    return Counter(w + [f"{a} {b}" for a, b in zip(w, w[1:])])


def _chars(m: dict) -> Counter:
    s = re.sub(r"[^a-z0-9]+", " ", m["description"].lower()).strip()
    return Counter(s[i:i + 4] for i in range(max(1, len(s) - 3)))


def _disruption_keys(m: dict) -> list[tuple]:
    """Block keys of a Disruption mention (chokepoint, place, country+type); none for a policy mention."""
    if m.get("event_type") != "disruption":
        return []
    keys = []
    if m.get("chokepoint") not in (None, "", "none"):
        keys.append(("chokepoint", m["chokepoint"]))
    place = re.sub(r"[^a-z0-9]+", " ", (m.get("place") or "").lower()).strip()
    if place:
        keys.append(("place", place))
    keys += [("country_type", c, m.get("disruption_type")) for c in (m.get("countries") or []) if m.get("disruption_type")]
    return keys


def signals(M: list[dict], embed=None) -> dict[str, list[list[tuple[int, float]]]]:
    """signal -> per mention, its ranked (neighbour index, score) list."""
    c, n = cfg.CANDIDATES, len(M)
    out = {"lex_word": _topk(_tfidf([_words(m) for m in M]), c["lex_word"], max(50, n // 4)),
           "char": _topk(_tfidf([_chars(m) for m in M]), c["char"], max(50, n // 4))}
    ent = [r2._entities(m) for m in M]
    inv = defaultdict(list)
    for i, e in enumerate(ent):
        for x in e:
            inv[x].append(i)
    rows = []
    for i, e in enumerate(ent):
        hits = Counter(j for x in e if len(inv[x]) <= max(50, n // 5) for j in inv[x] if j != i)
        sc = [(j, round(len(e & ent[j]) / len(e | ent[j]), 6)) for j in hits]
        rows.append(sorted(sc, key=lambda z: (-z[1], z[0]))[:c["entity"]])
    out["entity"] = rows
    wide = _topk(_tfidf([_words(m) for m in M]), n, max(50, n // 2))
    blk = defaultdict(list)
    for i, m in enumerate(M):
        for imp in m["l3_implementers"]:
            if m["l3_instrument"]:
                blk[(imp, m["l3_instrument"])].append(i)
    for i, m in enumerate(M):            # Disruption mentions: same chokepoint, same place, or same country and type
        for k in _disruption_keys(m):
            blk[k].append(i)
    mates = [{j for imp in m["l3_implementers"] for j in blk.get((imp, m["l3_instrument"]), ()) if j != i}
             | {j for k in _disruption_keys(m) for j in blk.get(k, ()) if j != i} for i, m in enumerate(M)]
    out["block"] = [[(j, s) for j, s in wide[i] if j in mates[i]][:c["block"]] for i in range(n)]
    if embed is not None:
        import numpy as np
        S = np.asarray(embed) @ np.asarray(embed).T
        np.fill_diagonal(S, -1)
        out["embed"] = [[(int(j), float(S[i, j])) for j in np.argsort(-S[i], kind="stable")[:c["embed"]]]
                        for i in range(n)]
    return out


def mandatory(M: list[dict], extra: dict[str, list[tuple[str, str]]] | None = None) -> dict[tuple[int, int], set[str]]:
    pos = {m["id"]: i for i, m in enumerate(M)}
    out = defaultdict(set)

    def add(i, j, why):
        if i != j:
            out[(min(i, j), max(i, j))].add(why)
    by_art, by_title = defaultdict(list), defaultdict(list)
    for i, m in enumerate(M):
        by_art[m["article_id"]].append(i)
        k = dedupe_key(clean_title(m["title"]))
        if len(k.split()) >= 4:
            by_title[k].append(i)
    for groups, why in ((by_art, "same_article"), (by_title, "same_title")):
        for g in groups.values():
            for x in range(len(g)):
                for y in range(x + 1, len(g)):
                    add(g[x], g[y], why)
    for why, pairs in (extra or {}).items():
        for a, b in pairs:
            add(pos[a], pos[b], why)
    return out


def build(M: list[dict], embed=None, extra: dict | None = None) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """(candidate pairs, dropped pairs, report). Pairs: anchor (later), candidate (earlier), signals, mandatory, best
    reciprocal-rank score. Deterministic."""
    sig = signals(M, embed)
    got: dict[tuple[int, int], dict] = {}
    dropped = []
    for i in range(len(M)):
        fused, why = defaultdict(float), defaultdict(list)
        for s in SOFT:
            for rank, (j, _) in enumerate(sig.get(s, [[]] * len(M))[i], 1):
                fused[j] += 1 / (10 + rank)
                why[j].append(f"{s}@{rank}")
        order = sorted(fused, key=lambda j: (-fused[j], j))
        for r, j in enumerate(order):
            key = (min(i, j), max(i, j))
            if r >= cfg.CANDIDATES["soft_cap"]:
                dropped.append({"mention": M[i]["id"], "other": M[j]["id"], "signals": ";".join(why[j]), "rank": r + 1})
                continue
            g = got.setdefault(key, {"signals": set(), "score": 0.0})
            g["signals"] |= set(why[j])
            g["score"] = max(g["score"], fused[j])
    man = mandatory(M, extra)
    rows = []
    for (i, j) in sorted(set(got) | set(man)):
        g = got.get((i, j), {"signals": set(), "score": 0.0})
        rows.append({"anchor": M[j]["id"], "candidate": M[i]["id"], "signals": ";".join(sorted(g["signals"])),
                     "mandatory": ";".join(sorted(man.get((i, j), ()))), "score": round(g["score"], 6),
                     "cross_day": M[i]["day"] != M[j]["day"], "cross_partition": M[i]["partition"] != M[j]["partition"]})
    C = pd.DataFrame(rows, columns=["anchor", "candidate", "signals", "mandatory", "score", "cross_day",
                                    "cross_partition"])
    keep = {(min(a, b), max(a, b)) for a, b in zip(C["anchor"], C["candidate"])}
    D = pd.DataFrame(dropped, columns=["mention", "other", "signals", "rank"])
    D["kept_by_other_side"] = [(min(a, b), max(a, b)) in keep for a, b in zip(D["mention"], D["other"])]
    per = C.groupby("anchor").size()
    rep = {"mentions": len(M), "pairs": len(C), "all_pairs": len(M) * (len(M) - 1) // 2,
           "mandatory_pairs": int(C["mandatory"].ne("").sum()), "cross_day_pairs": int(C["cross_day"].sum()),
           "soft_dropped": len(D), "soft_dropped_both_sides": int((~D["kept_by_other_side"]).sum()) if len(D) else 0,
           "signals": {s: int(C["signals"].str.contains(s + "@").sum()) for s in SOFT},
           "embed_available": embed is not None, "per_anchor": {"median": float(per.median()) if len(per) else 0,
                                                               "max": int(per.max()) if len(per) else 0}}
    return C, D, rep


def audit_sample(M: list[dict], C: pd.DataFrame, n_anchors: int, n_random: int, n_next: int, seed: str,
                 partitions=("validation", "test"), only: set[str] | None = None) -> pd.DataFrame:
    """Coverage audit: pairs that are NOT candidates, for a seeded sample of anchors: the next best by lexical score
    (hard) and uniform random others (a rate estimate). Half of the anchors are stratified to have cross-day candidates."""
    from trade_risk_processor.event_identity.cohort import order
    have = {(min(a, b), max(a, b)) for a, b in zip(C["anchor"], C["candidate"])}
    xday = set(C.loc[C["cross_day"], "anchor"])
    pool = sorted((m["id"] for m in M if m["partition"] in partitions and (only is None or m["id"] in only)), key=lambda i: order(f"audit:{seed}", i))
    hard = [i for i in pool if i in xday][:n_anchors // 2]
    pick = hard + [i for i in pool if i not in hard][:n_anchors - len(hard)]
    pos = {m["id"]: i for i, m in enumerate(M)}
    wide = _topk(_tfidf([_words(m) for m in M]), len(M), len(M))
    rows, done = [], set()
    for a in pick:
        i, ids = pos[a], []
        for j, _ in wide[i]:
            b = M[j]["id"]
            if (min(a, b), max(a, b)) not in have:
                ids.append((b, "next_lexical"))
            if len(ids) >= n_next:
                break
        seen = {b for b, _ in ids}
        rnd = [m["id"] for m in sorted(M, key=lambda m: order(f"audit:{seed}:{a}", m["id"]))
               if m["id"] != a and m["id"] not in seen and (min(a, m["id"]), max(a, m["id"])) not in have][:n_random]
        ids += [(b, "random") for b in rnd]
        for b, kind in ids:
            if (min(a, b), max(a, b)) not in done:        # the audited mention is the request's anchor, so one
                done.add((min(a, b), max(a, b)))          # request holds 25 of its pairs
                rows.append({"anchor": a, "candidate": b, "audited": a, "kind": kind})
    return pd.DataFrame(rows, columns=["anchor", "candidate", "audited", "kind"])

"""Mention matching within an article (EVALUATION_PROTOCOL_v1, section 3): predicted vs reference mentions.

Deterministic and lexical, so the encoder under test cannot bias it:
- candidate pair: the two mentions share a supporting chunk, or their descriptions' content-word token F1 >= tau_desc;
- score = 0.5 * Jaccard(supporting chunks) + 0.5 * description token F1;
- one-to-one assignment maximising the summed score (exhaustive over the article's few mentions);
- a match when score >= tau_match; tau_low <= score < tau_match goes to human adjudication (and is not a match).
"""

import re
from functools import lru_cache

# Provisional, chosen on development (protocol section 3) and recorded in every score report. On the Development
# pilot (extract-v2 run 6e7729 vs reference R1 3b1aac, 25 articles) every assigned pair scored >= 0.618 and every
# candidate pair left unassigned <= 0.341 (two developments citing the same chunk), so any tau_match in (0.341, 0.618]
# gives the same matching; 0.4 keeps a margin above shared-chunk pairs. Re-check before the Task 7 freeze.
# ambiguity (an addition to the protocol, reporting only): a match with a rival candidate scoring within this margin
# is listed for human adjudication; the matching itself is unchanged. On the pilot it flags one wrong twin (article
# 96be03463d894a56: the shared chunks outweigh the description).
TAU = {"desc": 0.2, "match": 0.4, "low": 0.25, "ambiguity": 0.2}

_STOP = frozenset("""a an the of to in on for and or with by from at as is are was were be been being that this these
those it its into over under than then their there they them he she his her we our you your i not no will would
could should may might can has have had do does did said says say also after before about against between during
which who whom whose what when where while per via up out more most other such new""".split())
_TOKEN = re.compile(r"[A-Za-z][A-Za-z\-']*|\d+(?:[.,]\d+)*%?")


def content_tokens(text: str | None) -> list[str]:
    """Lower-cased content words; numbers and named actors count (only stop words are dropped)."""
    return [t.lower().strip("-'") for t in _TOKEN.findall(text or "") if t.lower() not in _STOP]


def token_f1(a: str | None, b: str | None) -> float:
    ta, tb = content_tokens(a), content_tokens(b)
    if not ta or not tb:
        return 0.0
    ca, cb = {}, {}
    for t in ta:
        ca[t] = ca.get(t, 0) + 1
    for t in tb:
        cb[t] = cb.get(t, 0) + 1
    common = sum(min(n, cb.get(t, 0)) for t, n in ca.items())
    if not common:
        return 0.0
    p, r = common / len(ta), common / len(tb)
    return 2 * p * r / (p + r)


def jaccard(a, b) -> float:
    a, b = set(() if a is None else a), set(() if b is None else b)
    return len(a & b) / len(a | b) if a | b else 0.0


def pair_score(pm: dict, rm: dict, tau: dict = TAU) -> float | None:
    """Score of a candidate pair, None when it is not a candidate."""
    j = jaccard(pm["chunks"], rm["chunks"])
    f = token_f1(pm["description"], rm["description"])
    if j == 0 and f < tau["desc"]:
        return None
    return 0.5 * j + 0.5 * f


def _assign(score: list[list[float | None]]) -> list[tuple[int, int]]:
    """One-to-one assignment maximising the summed score over candidate pairs (bitmask DP over the reference side,
    exhaustive; ties broken by the lowest indices). Articles hold a handful of mentions."""
    n = len(score)
    m = len(score[0]) if n else 0

    @lru_cache(maxsize=None)
    def best(i: int, used: int) -> tuple[float, tuple]:
        if i == n:
            return 0.0, ()
        top = best(i + 1, used)          # predicted mention i unmatched
        for j in range(m):
            s = score[i][j]
            if s is None or used >> j & 1:
                continue
            v, rest = best(i + 1, used | 1 << j)
            if v + s > top[0] + 1e-12:
                top = (v + s, ((i, j),) + rest)
        return top

    return list(best(0, 0)[1])


def match_article(pred: list[dict], ref: list[dict], tau: dict = TAU) -> dict:
    """pred/ref: mentions of ONE article, each {"id", "description", "chunks"}. Returns the matches (score >=
    tau_match), the adjudication pairs (assigned with tau_low <= score < tau_match), and every candidate score."""
    S = [[pair_score(p, r, tau) for r in ref] for p in pred]
    cand = [{"pred": pred[i]["id"], "ref": ref[j]["id"], "score": S[i][j]}
            for i in range(len(pred)) for j in range(len(ref)) if S[i][j] is not None]
    matches, adjudicate, ambiguous = [], [], []
    for i, j in (_assign(S) if pred and ref else []):
        row = {"pred": pred[i]["id"], "ref": ref[j]["id"], "score": S[i][j]}
        if S[i][j] >= tau["match"]:
            matches.append(row)
            # a rival candidate close to the assigned score: the lexical match may have picked the wrong twin
            rivals = [(pred[k]["id"], ref[j]["id"], S[k][j]) for k in range(len(pred))
                      if k != i and S[k][j] is not None]
            rivals += [(pred[i]["id"], ref[k]["id"], S[i][k]) for k in range(len(ref))
                       if k != j and S[i][k] is not None]
            close = [r for r in rivals if r[2] >= S[i][j] - tau["ambiguity"]]
            if close:
                ambiguous.append({**row, "rivals": [{"pred": a, "ref": b, "score": s} for a, b, s in close]})
        elif S[i][j] >= tau["low"]:
            adjudicate.append(row)
    return {"matches": matches, "adjudicate": adjudicate, "ambiguous": ambiguous, "candidates": cand}

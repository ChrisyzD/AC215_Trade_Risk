"""From pair judgments to one globally consistent event per mention. Pure functions.

Only SAME_EVENT joins mentions. Contradictions are never resolved by transitive closure: they are found, grouped into cases
and decided on full evidence by the adjudicator; what stays undecided is kept apart and marked `unresolved`."""

from collections import Counter, defaultdict

from trade_risk_processor.event_identity import config as cfg
from trade_risk_processor.event_reference import r2


def key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a < b else (b, a)


def _components(nodes, edges) -> list[list[str]]:
    root = {n: n for n in nodes}

    def find(x):
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x
    for a, b in edges:
        ra, rb = find(a), find(b)
        if ra != rb:
            root[max(ra, rb)] = min(ra, rb)
    out = defaultdict(list)
    for n in nodes:
        out[find(n)].append(n)
    return [sorted(v) for _, v in sorted(out.items())]


# ---------------------------------------------------------------- one annotator


def own_clusters(ids: list[str], judged: dict[tuple, str]) -> tuple[dict, dict, list]:
    """One annotator's clusters by constrained merging (event_reference.r2.cluster)."""
    pairs = {k: {"relation": v, "status": "silver", "note": ""} for k, v in judged.items()}
    return r2.cluster(ids, pairs)


def closure_pairs(ids: list[str], judged: dict[tuple, str]) -> list[tuple[str, str]]:
    """Pairs inside this annotator's clusters that it never judged."""
    root, _, _ = own_clusters(ids, judged)
    return r2.unjudged_inside(root, {k: 1 for k in judged})


# ---------------------------------------------------------------- consensus


def consensus(judged: dict[str, dict[tuple, str]], expected: dict[tuple, set[str]]) -> dict[tuple, dict]:
    """pair -> {decision: SAME | DIFFERENT | CONTESTED, relation, votes, why}. `expected`: the annotators that had to judge
    the pair; a missing answer is CONTESTED, never dropped. An answer nobody expected (closure) still counts."""
    out = {}
    for p in sorted(set(expected) | {k for j in judged.values() for k in j}):
        votes = {n: j[p] for n, j in judged.items() if p in j}
        missing = sorted(expected.get(p, set()) - set(votes))
        v = set(votes.values())
        if missing:
            d, why = "CONTESTED", "missing:" + ",".join(missing)
        elif v == {"SAME_EVENT"}:
            d, why = "SAME", ""
        elif "UNCERTAIN" in v:
            d, why = "CONTESTED", "uncertain"
        elif "SAME_EVENT" in v:
            d, why = "CONTESTED", "disagreement"
        else:
            d, why = "DIFFERENT", ""
        rel = "SAME_EVENT" if d == "SAME" else max(v, key=lambda x: r2.CLOSENESS.get(x, 0)) if d == "DIFFERENT" else None
        out[p] = {"decision": d, "relation": rel, "votes": votes, "why": why, "n_expected": len(expected.get(p, votes))}
    return out


def contradictions(ids: list[str], pairs: dict[tuple, dict]) -> list[dict]:
    """Violated triangles: a SAME b, b SAME c, and a, c judged otherwise."""
    nb = defaultdict(set)
    for (a, b), p in pairs.items():
        if p["decision"] == "SAME":
            nb[a].add(b)
            nb[b].add(a)
    out = []
    for b in ids:
        n = sorted(nb[b])
        for i in range(len(n)):
            for j in range(i + 1, len(n)):
                p = pairs.get(key(n[i], n[j]))
                if p and p["decision"] != "SAME":
                    out.append({"pivot": b, "a": n[i], "c": n[j], "decision": p["decision"]})
    return out


def units(ids: list[str], pairs: dict[tuple, dict]) -> list[list[str]]:
    """Undisputed groups, independent of order: SAME components without any judged non-SAME pair inside. In a component that
    has one, every pivot of a violated triangle stands alone; if a conflict is still left, all its mentions do."""
    same = [k for k, p in pairs.items() if p["decision"] == "SAME"]
    pivots = {c["pivot"] for c in contradictions(ids, pairs)}
    bad = {k for k, p in pairs.items() if p["decision"] != "SAME"}

    def clash(g):
        s = set(g)
        return any(a in s and b in s for a, b in bad) if len(g) > 2 or bad else False
    out = []
    for comp in _components(ids, same):
        if len(comp) == 1 or not clash(comp):
            out.append(comp)
            continue
        rest = [m for m in comp if m not in pivots]
        out += [[m] for m in comp if m in pivots]
        s = set(rest)
        for g in _components(rest, [k for k in same if k[0] in s and k[1] in s]):
            out += [g] if len(g) == 1 or not clash(g) else [[m] for m in g]
    return sorted(out)


def cases(ids: list[str], pairs: dict[tuple, dict]) -> tuple[list[list[str]], list[dict]]:
    """(units, adjudication cases). A case is a connected set of units joined by contested or blocked SAME pairs."""
    U = units(ids, pairs)
    of = {m: i for i, u in enumerate(U) for m in u}
    edges = defaultdict(list)
    for (a, b), p in pairs.items():
        if of[a] != of[b] and p["decision"] in ("CONTESTED", "SAME"):
            edges[(min(of[a], of[b]), max(of[a], of[b]))].append((a, b))

    def split(nodes, es, strict):
        out = []
        for c in _components([str(n) for n in nodes], [(str(a), str(b)) for a, b in es]):
            c = sorted(int(x) for x in c)
            if len(c) > cfg.MAX_UNITS_PER_ADJUDICATION and not strict:     # drop links that are only 'uncertain'
                s = set(c)
                hard = [e for e in es if e[0] in s and e[1] in s
                        and any(pairs[key(*p)]["why"] != "uncertain" for p in edges[e])]
                out += split(c, hard, True)
            else:
                out.append(c)
        return out
    out = []
    for c in split(range(len(U)), list(edges), False):
        if len(c) < 2:
            continue
        s = set(c)
        ps = sorted(p for e, v in edges.items() if e[0] in s and e[1] in s for p in v)
        out.append({"units": c, "pairs": ps, "oversize": len(c) > cfg.MAX_UNITS_PER_ADJUDICATION})
    return U, out


def assign(U: list[list[str]], case_list: list[dict], answers: dict[int, dict]) -> tuple[dict, dict, list[dict]]:
    """mention -> event members root index, mention -> status, unresolved list. `answers`: case index -> {groups: lists of unit
    indices, uncertain: unit indices}."""
    group_of, status, unresolved = {}, {}, []
    n = 0
    in_case = {u: i for i, c in enumerate(case_list) for u in c["units"]}
    for i, u in enumerate(U):
        if i not in in_case:
            for m in u:
                group_of[m], status[m] = n, "agreed"
            n += 1
    for i, c in enumerate(case_list):
        ans = None if c["oversize"] else answers.get(i)
        if ans is None:
            unresolved.append({"case": i, "units": [U[x] for x in c["units"]],
                               "why": "oversize" if c["oversize"] else "no valid adjudication"})
            for x in c["units"]:
                for m in U[x]:
                    group_of[m], status[m] = n, "unresolved"
                n += 1
            continue
        for g in ans["groups"]:
            for x in g:
                for m in U[x]:
                    group_of[m] = n
                    status[m] = "ambiguous" if x in ans["uncertain"] else "adjudicated"
            n += 1
    return group_of, status, unresolved


def check(ids: list[str], group_of: dict, status: dict, pairs: dict[tuple, dict]) -> list[str]:
    """Hard errors of the final table (empty = publishable)."""
    e = []
    if set(group_of) != set(ids) or set(status) != set(ids):
        e.append(f"{len(set(ids) - set(group_of))} mentions without an event, {len(set(group_of) - set(ids))} unknown")
        return e
    ok = {"adjudicated", "ambiguous"}
    for (a, b), p in pairs.items():
        together = group_of[a] == group_of[b]
        if p["decision"] == "DIFFERENT" and together and not (status[a] in ok or status[b] in ok):
            e.append(f"{a} and {b} are judged different but share an event without adjudication")
        if p["decision"] == "SAME" and not together and not ({status[a], status[b]} & (ok | {"unresolved"})):
            e.append(f"{a} and {b} are judged the same but are split without adjudication")
        if p["decision"] == "CONTESTED" and together and status[a] == status[b] == "agreed":
            e.append(f"{a} and {b} are contested but share an agreed event")
    return e


def overrides(group_of: dict, pairs: dict[tuple, dict]) -> list[tuple[str, str]]:
    return sorted(k for k, p in pairs.items() if p["decision"] == "DIFFERENT" and group_of[k[0]] == group_of[k[1]])


def unjudged(group_of: dict, pairs: dict[tuple, dict]) -> int:
    g = defaultdict(list)
    for m, x in group_of.items():
        g[x].append(m)
    return sum(1 for v in g.values() for i in range(len(v)) for j in range(i + 1, len(v)) if key(v[i], v[j]) not in pairs)


# ---------------------------------------------------------------- agreement


def bcubed(a: dict, b: dict) -> dict:
    """B-cubed of clustering a against b over identical keys."""
    if set(a) != set(b):
        raise ValueError("clusterings over different mentions")
    joint, ps, gs = Counter((a[i], b[i]) for i in a), Counter(a.values()), Counter(b.values())
    n = len(a)
    if not n:
        return {"precision": None, "recall": None, "f1": None}
    p = sum(joint[(a[i], b[i])] / ps[a[i]] for i in a) / n
    r = sum(joint[(a[i], b[i])] / gs[b[i]] for i in a) / n
    return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0}


def agreement(x: dict[tuple, str], y: dict[tuple, str]) -> dict:
    """Two annotators on the pairs both judged: confusion, kappa on SAME vs not, and positive agreement."""
    both = sorted(set(x) & set(y))
    conf = Counter((x[k], y[k]) for k in both)
    n = len(both)
    a = sum(v for (i, j), v in conf.items() if i == j == "SAME_EVENT")
    xs = sum(v for (i, _), v in conf.items() if i == "SAME_EVENT")
    ys = sum(v for (_, j), v in conf.items() if j == "SAME_EVENT")
    po = (n - xs - ys + 2 * a) / n if n else None
    pe = (xs * ys + (n - xs) * (n - ys)) / n ** 2 if n else None
    return {"pairs": n, "same_x": xs, "same_y": ys, "same_both": a,
            "positive_agreement": 2 * a / (xs + ys) if xs + ys else None,
            "kappa_same": (po - pe) / (1 - pe) if n and pe != 1 else None,
            "label_agreement": sum(v for (i, j), v in conf.items() if i == j) / n if n else None,
            "confusion": {f"{i}|{j}": v for (i, j), v in sorted(conf.items())}}

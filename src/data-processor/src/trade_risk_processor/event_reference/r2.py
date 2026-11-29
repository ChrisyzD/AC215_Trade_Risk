"""R2: independent reference event identity over R1's mentions.

1. Candidates, deterministic: TF-IDF (word unigrams and bigrams of description, evidence quote and title) cosine plus
   entity_weight x Jaccard of capitalised names and figures in the description. Mentions of the same article and of
   articles in the same strong duplicate component (protocol metadata) are always candidates (judged, never assumed
   the same event). No student output, encoder or student cluster is used.
2. Judging: one request per anchor and batch of candidates (labels C1..Cn); the model labels every candidate
   SAME_EVENT / RELATED_EVENT / SAME_TOPIC / UNRELATED / UNCERTAIN. A batch cut off by max_output_tokens is split in
   two and judged again. Exhaustive mode (development): every mention against every other, N(N-1) directed decisions.
   Candidates mode (locked): top-k candidates, then closure verification (below).
3. Combining, over every expected pair (never only the answered ones): both sides SAME -> SAME_EVENT; one side SAME and
   the other not -> UNCERTAIN (direction conflict); any UNCERTAIN -> UNCERTAIN; otherwise the closer label (RELATED >
   SAME_TOPIC > UNRELATED). An expected pair without any valid decision -> UNCERTAIN with status "unresolved" and an
   adjudication row: a missing judgement is never dropped silently.
4. Clustering, constrained: a SAME_EVENT pair merges two clusters only if no judged cross pair between them is
   anything but SAME_EVENT (UNCERTAIN and unresolved block). A refused merge goes to the adjudication queue and its
   mentions get status "uncertain". In candidates mode, pairs inside a cluster that were never judged are judged in
   up to closure_rounds extra rounds before the clustering is final; any left are reported.
"""

import hashlib
import math
import re
import time
from collections import Counter

import pandas as pd

from trade_risk_processor.event_reference import client as cl
from trade_risk_processor.event_reference import config as cfg
from trade_risk_processor.event_reference import prompts, validate

STOP = frozenset("""a an the and or of to in on for with by at from as is are was were be been has have had it its this
that these those their his her they them he she we our will would could may might after before over under into than
also said says per about amid against between new more most other such""".split())
CLOSENESS = {"SAME_EVENT": 4, "RELATED_EVENT": 3, "SAME_TOPIC": 2, "UNRELATED": 1}


# ---------------------------------------------------------------- candidates


def _words(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9][a-z0-9'\-]*", s.lower()) if w not in STOP and len(w) > 1]


def _terms(m: dict) -> Counter:
    w = _words(f"{m['description']} {m['evidence_quote']} {m['title']}")
    return Counter(w + [f"{a} {b}" for a, b in zip(w, w[1:])])


def _entities(m: dict) -> set[str]:
    d = m["description"]
    names = {t.lower() for t in re.findall(r"\b[A-Z][A-Za-z\-]+(?:\s+[A-Z][A-Za-z\-]+)*", d)}
    figures = set(re.findall(r"\d[\d.,]*\s*(?:%|percent|billion|million|bn|tons?)?", d))
    return names | {f.strip() for f in figures}


def similarity(M: list[dict]) -> dict[tuple[str, str], float]:
    """Symmetric score for every pair of mention ids."""
    tf = [_terms(m) for m in M]
    df = Counter(t for c in tf for t in c)
    n = len(M)
    vec = []
    for c in tf:
        v = {t: k * (math.log((1 + n) / (1 + df[t])) + 1) for t, k in c.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vec.append({t: x / norm for t, x in v.items()})
    ent = [_entities(m) for m in M]
    out = {}
    for i in range(n):
        for j in range(i + 1, n):
            a, b = vec[i], vec[j]
            cos = sum(x * b[t] for t, x in a.items() if t in b)
            jac = len(ent[i] & ent[j]) / len(ent[i] | ent[j]) if ent[i] | ent[j] else 0.0
            s = round(cos + cfg.R2["entity_weight"] * jac, 6)
            out[(M[i]["id"], M[j]["id"])] = out[(M[j]["id"], M[i]["id"])] = s
    return out


def candidates(M: list[dict], dup: dict[str, str], mode: str, k: int) -> pd.DataFrame:
    """Ranked candidates of every anchor (R2_CANDIDATES minus `judged`): all others ranked by score, ties by id;
    `forced` = same article or same duplicate component; `selected` = judged in this mode."""
    sim = similarity(M)
    rows = []
    for m in M:
        others = sorted((o for o in M if o["id"] != m["id"]), key=lambda o: (-sim[(m["id"], o["id"])], o["id"]))
        for r, o in enumerate(others, 1):
            forced = o["article_id"] == m["article_id"] or (dup.get(o["article_id"]) is not None and
                                                           dup.get(o["article_id"]) == dup.get(m["article_id"]))
            rows.append({"anchor": m["id"], "candidate": o["id"], "score": sim[(m["id"], o["id"])], "rank": r,
                         "forced": forced, "judged": mode == "exhaustive" or r <= k or forced})
    return pd.DataFrame(rows, columns=["anchor", "candidate", "score", "rank", "forced", "judged"])


# ---------------------------------------------------------------- judging


def body(anchor: dict, cands: list[dict], system: str, settings: dict, extra: str = "") -> dict:
    labelled = [(f"C{i + 1}", c) for i, c in enumerate(cands)]
    return {"model": settings["model"], "system": system, "contents": prompts.r2_render(anchor, labelled) + extra,
            "config": {"response_mime_type": "application/json", "response_json_schema": prompts.R2_SCHEMA,
                       "thinking_level": settings["thinking_level"],
                       "max_output_tokens": settings["max_output_tokens"]["r2"], "seed": settings["seed"]}}


def judge(anchor: dict, cands: list[dict], client, cache, budget, settings: dict, system: str,
          sleep=time.sleep) -> dict:
    """{status: ok | truncated | invalid_output | budget_stopped | api_error | offline, decisions: [(candidate id,
    relation, reason)], calls, key}."""
    price = cfg.PRICING[settings["model"]]
    labels = [f"C{i + 1}" for i in range(len(cands))]
    calls, extra = [], ""
    for rnd in range(settings["validation_retries"] + 1):
        rec = cl.call(client, body(anchor, cands, system, settings, extra), cache, budget, price, settings,
                      cfg.BUDGET, {"stage": "r2", "item": anchor["id"], "round": rnd}, sleep=sleep)
        if rec["status"] != "ok":
            calls.append(cl.call_row("r2", anchor["id"], rnd, rec, [], price))
            return {"status": rec["status"], "decisions": [], "calls": calls, "key": rec["key"]}
        resp = rec["response"]
        fr = resp.get("finish_reason")
        if fr in cl.TERMINAL:
            calls.append(cl.call_row("r2", anchor["id"], rnd, rec, [f"{cl.TERMINAL[fr]} (finish_reason {fr})"],
                                     price))
            return {"status": "truncated" if fr == "MAX_TOKENS" else "invalid_output", "decisions": [],
                    "calls": calls, "key": rec["key"]}
        x, errors = validate.parse(cl.response_text(resp))
        if x is not None:
            errors, _ = validate.r2(x, labels)
        calls.append(cl.call_row("r2", anchor["id"], rnd, rec, errors, price))
        if not errors:
            by = {d["candidate"]: d for d in x["decisions"]}
            dec = [(c["id"], by[lab]["relation"], by[lab].get("reason")) for lab, c in zip(labels, cands)]
            return {"status": "ok", "decisions": dec, "calls": calls, "key": rec["key"]}
        extra = prompts.feedback(errors)
    return {"status": "invalid_output", "decisions": [], "calls": calls, "key": calls[-1]["request_key"]}


def judge_all(work: list[tuple[str, list[str]]], byid: dict, client, cache, budget, settings: dict, system: str,
              sleep=time.sleep) -> dict:
    """Judge (anchor, candidate ids) batches; truncated batches are split in two (down to single candidates).
    {directed: {(a, c): relation}, reasons, keys, calls, failed: [(a, c, status)], unfinished: [anchor], splits}."""
    out = {"directed": {}, "reasons": {}, "keys": {}, "calls": [], "failed": [], "unfinished": [], "splits": 0}
    queue = list(work)
    while queue:
        a, ids = queue.pop(0)
        res = judge(byid[a], [byid[c] for c in ids], client, cache, budget, settings, system, sleep=sleep)
        out["calls"] += res["calls"]
        if res["status"] == "ok":
            for cid, rel, why in res["decisions"]:
                out["directed"][(a, cid)], out["reasons"][(a, cid)], out["keys"][(a, cid)] = rel, why, res["key"]
        elif res["status"] == "truncated" and len(ids) > 1:
            h = len(ids) // 2
            queue[:0] = [(a, ids[:h]), (a, ids[h:])]
            out["splits"] += 1
        elif res["status"] in ("truncated", "invalid_output"):
            for c in ids:
                out["keys"][(a, c)] = res["key"]
                out["failed"].append((a, c, res["status"]))
        else:
            out["unfinished"].append(a)
    return out


# ---------------------------------------------------------------- combining and clustering


def combine(directed: dict[tuple[str, str], str], expected: set[tuple[str, str]] | None = None
            ) -> dict[tuple[str, str], dict]:
    """Unordered pair (a < b) -> {relation, status, note}, for every pair in `expected` (directed pairs that were
    sent) and every answered one. A pair with no valid decision is UNCERTAIN / unresolved, never omitted."""
    expected = set(expected or set()) | set(directed)
    out = {}
    for a, b in sorted({tuple(sorted(p)) for p in expected}):
        ab, ba = directed.get((a, b)), directed.get((b, a))
        got = [x for x in (ab, ba) if x is not None]
        miss = [f"{x}->{y}" for x, y in ((a, b), (b, a)) if (x, y) in expected and directed.get((x, y)) is None]
        note = f"a->b:{ab or '-'};b->a:{ba or '-'}" + (f";missing:{','.join(miss)}" if miss else "")
        if not got:
            out[(a, b)] = {"relation": "UNCERTAIN", "status": "unresolved", "note": note + ";no_valid_decision"}
        elif "UNCERTAIN" in got:
            out[(a, b)] = {"relation": "UNCERTAIN", "status": "uncertain", "note": note}
        elif len(got) == 2 and ab != ba and "SAME_EVENT" in got:
            out[(a, b)] = {"relation": "UNCERTAIN", "status": "uncertain", "note": note + ";direction_conflict"}
        elif len(got) == 2 and ab != ba:
            out[(a, b)] = {"relation": max(got, key=CLOSENESS.get), "status": "silver",
                           "note": note + ";directions_differ"}
        else:
            out[(a, b)] = {"relation": got[0], "status": "silver", "note": note}
    return out


def cluster(ids: list[str], pairs: dict[tuple[str, str], dict]) -> tuple[dict[str, str], dict[str, str], list]:
    """(mention -> cluster root, mention -> status silver|uncertain, adjudication rows). Constrained merging only."""
    root = {i: i for i in ids}
    members = {i: [i] for i in ids}
    status = {i: "silver" for i in ids}
    queue = []

    def find(x):
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x

    for (a, b), p in sorted(pairs.items()):
        if p["relation"] != "SAME_EVENT":
            continue
        ra, rb = find(a), find(b)
        if ra == rb:
            continue
        bad = [(x, y, pairs[tuple(sorted((x, y)))]["relation"]) for x in members[ra] for y in members[rb]
               if tuple(sorted((x, y))) in pairs and pairs[tuple(sorted((x, y)))]["relation"] != "SAME_EVENT"]
        if bad:
            for x in members[ra] + members[rb]:
                status[x] = "uncertain"
            queue.append({"kind": "blocked_merge", "mention_a": a, "mention_b": b,
                          "detail": "SAME_EVENT pair would merge clusters containing " +
                                    "; ".join(f"{x}~{y}={r}" for x, y, r in bad[:5])})
            continue
        keep, drop = sorted((ra, rb))
        root[drop] = keep
        members[keep] += members.pop(drop)
    for (a, b), p in sorted(pairs.items()):
        if p["status"] == "unresolved":
            queue.append({"kind": "missing_decision", "mention_a": a, "mention_b": b, "detail": p["note"]})
        elif p["relation"] == "UNCERTAIN":
            kind = "direction_conflict" if "direction_conflict" in p["note"] else "uncertain_pair"
            queue.append({"kind": kind, "mention_a": a, "mention_b": b, "detail": p["note"]})
    return {i: find(i) for i in ids}, status, queue


def unjudged_inside(rootmap: dict[str, str], pairs: dict[tuple[str, str], dict]) -> list[tuple[str, str]]:
    """Pairs in the same cluster that no request ever covered (only possible in candidates mode)."""
    groups = {}
    for i, r in rootmap.items():
        groups.setdefault(r, []).append(i)
    out = []
    for g in groups.values():
        g = sorted(g)
        out += [(x, y) for i, x in enumerate(g) for y in g[i + 1:] if (x, y) not in pairs]
    return out


def coverage(expected: set[tuple[str, str]], directed: dict, pairs: dict, n: int, mode: str) -> dict:
    """Expected versus observed relation coverage."""
    und = {tuple(sorted(p)) for p in expected}
    both = sum(1 for a, b in und if (a, b) in directed and (b, a) in directed)
    none = sum(1 for p in und if pairs[p]["status"] == "unresolved")
    return {"mentions": n, "mode": mode,
            "expected_directed": len(expected), "all_directed_n_n_minus_1": n * (n - 1),
            "exhaustive_complete_plan": mode != "exhaustive" or len(expected) == n * (n - 1),
            "decided_directed": sum(1 for p in expected if p in directed),
            "missing_directed": sum(1 for p in expected if p not in directed),
            "expected_pairs": len(und), "pairs_both_directions": both,
            "pairs_one_direction": len(und) - both - none, "pairs_unresolved": none}


def event_id(member_ids: list[str]) -> str:
    return "refev-" + hashlib.sha256("|".join(sorted(member_ids)).encode()).hexdigest()[:16]


def recall_diagnostics(C: pd.DataFrame, pairs: dict[tuple[str, str], dict], ks) -> dict:
    """Share of final SAME_EVENT (and RELATED_EVENT) pairs a top-k candidate list would have retrieved, either side
    or forced. Meaningful in exhaustive mode, where every pair was judged."""
    rank = {(r.anchor, r.candidate): (r.rank, r.forced) for r in C.itertuples()}
    out = {}
    for rel in ("SAME_EVENT", "RELATED_EVENT"):
        ps = [p for p, v in pairs.items() if v["relation"] == rel]
        res = {"pairs": len(ps)}
        for k in ks:
            hit = sum(1 for a, b in ps if any(rank.get(x, (10 ** 9, False))[0] <= k or rank.get(x, (0, False))[1]
                                              for x in ((a, b), (b, a))))
            res[f"recall@{k}"] = round(hit / len(ps), 4) if ps else None
        out[rel] = res
    return out

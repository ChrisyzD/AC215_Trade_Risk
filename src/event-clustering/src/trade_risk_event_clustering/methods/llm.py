"""LLM: no encoder. Batches in stream order against a registry of the open clusters, so it scales past one request.

Every answer is made total: a missing or repeated id is asked for once more (by the caller's `ask`, which gets the errors), and
what is still missing becomes its own cluster and is counted. No embedding or lexical retrieval is involved."""

from trade_risk_event_clustering import cluster


def check(ans: dict, batch: list[str], open_keys: set[str]) -> list[str]:
    rows = ans.get("assignments") if isinstance(ans, dict) else None
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        return ["assignments must be a list of objects"]
    if any(not isinstance(r.get("mention_id"), str) for r in rows):
        return ["every assignment needs a string mention id"]
    got = [r["mention_id"] for r in rows]
    e = [f"missing mentions: {', '.join(sorted(set(batch) - set(got)))}"] if set(batch) - set(got) else []
    e += [f"unknown mentions: {', '.join(sorted(str(g) for g in set(got) - set(batch)))}"] if set(got) - set(batch) else []
    e += ["a mention is assigned twice"] if len(got) != len(set(got)) else []
    bad = sorted({str(r.get("cluster")) for r in rows if str(r.get("cluster")) not in open_keys
                  and not str(r.get("cluster")).startswith("NEW")})
    return e + ([f"unknown clusters: {', '.join(bad)} (use an open key or NEW1, NEW2, ...)"] if bad else [])


def run(M: list[dict], config: dict, ask) -> tuple[dict[str, str], dict]:
    """ask(batch, registry, errors) -> {"assignments": [{mention_id, cluster}]}. registry: [(key, [member mentions])]."""
    art = [m["article_id"] for m in M]
    order = cluster.stream_order([m["crawl_time"] for m in M], art, [m["mention_index"] for m in M])
    lab, members, st = {}, {}, {"requests": 0, "repairs": 0, "repaired_to_singleton": 0, "same_article_splits": 0}
    for s in range(0, len(order), config["batch"]):
        ix = order[s:s + config["batch"]]
        ids = {M[i]["mention_id"]: i for i in ix}
        reg = [(f"E{n}", c) for n, c in enumerate(members, 1)]
        keys, errs, rows = {k: c for k, c in reg}, [], []
        for attempt in range(2):
            st["requests"] += 1
            st["repairs"] += attempt
            ans = ask([M[i] for i in ix], [(k, [M[j] for j in members[c]]) for k, c in reg], errs)
            errs = check(ans, list(ids), set(keys)) if ans is not None else ["no answer"]
            rows = ans["assignments"] if isinstance(ans, dict) and isinstance(ans.get("assignments"), list) else []
            if not errs:
                break
        seen, new = set(), {}
        for r in rows:
            if not isinstance(r, dict) or not isinstance(r.get("mention_id"), str):
                continue
            m, k = r.get("mention_id"), str(r.get("cluster"))
            if m not in ids or m in seen or not (k in keys or k.startswith("NEW")):
                continue
            seen.add(m)
            c = keys[k] if k in keys else new.setdefault(k, ids[m])
            if config.get("same_article", False) and any(art[j] == art[ids[m]] for j in members.get(c, [])):
                c = ids[m]
                st["same_article_splits"] += 1
            lab[ids[m]] = c
            members.setdefault(c, []).append(ids[m])
        for m in sorted(set(ids) - seen):
            st["repaired_to_singleton"] += 1
            lab[ids[m]] = ids[m]
            members.setdefault(ids[m], []).append(ids[m])
    return cluster.names([m["mention_id"] for m in M], [lab[i] for i in range(len(M))]), st

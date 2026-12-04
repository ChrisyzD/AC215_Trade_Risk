"""BGE Hybrid and Fine-tuned BGE Hybrid: the encoder retrieves, a judge decides the uncertain band.

Online, in stream order: best eligible cosine >= accept_hi joins; no candidate >= reject_lo starts a cluster; between them the
judge labels up to max_clusters candidate clusters, and SAME_EVENT joins the closest. An unusable answer starts a cluster and
is counted, so every mention always ends in exactly one cluster."""

from collections import Counter

from trade_risk_event_clustering import cluster

MAX_CHUNK_CHARS, MAX_CHUNKS = 700, 2


def block(m: dict) -> list[str]:
    out = [f"  article: {m['title']} | source: {m['source']} | first_seen: {m['crawl_time']} | "
           f"page_date: {m.get('page_date') or 'unknown'}", f"  description: {m['description']}",
           f"  modality={m['modality']} | event_date={m.get('event_date') or 'not stated'} | "
           f"effective_date={m.get('effective_date') or 'not stated'}"]
    return out + [f"  evidence: {e[:MAX_CHUNK_CHARS]}" for e in m["evidence"][:MAX_CHUNKS]]


def render(q: dict, cands: list[tuple[str, list[dict]]]) -> str:
    out = ["NEW mention:"] + block(q) + ["", "CANDIDATE events:"]
    for label, ms in cands:
        out.append(f"{label}:")
        for m in ms:
            out += block(m)
    return "\n".join(out) + "\n"


def run(M: list[dict], X, config: dict, judge) -> tuple[dict[str, str], dict]:
    """judge(prompt, labels) -> {label: relation} or None. Returns (mention id -> cluster id, statistics)."""
    S, ids, art = X @ X.T, [m["mention_id"] for m in M], [m["article_id"] for m in M]
    order = cluster.stream_order([m["crawl_time"] for m in M], art, [m["mention_index"] for m in M])
    lab, members, routes, related = {}, {}, Counter(), []
    for pos, i in enumerate(order):
        top = sorted(order[:pos], key=lambda j: (-float(S[i, j]), ids[j]))[:config["k"]]
        el = [j for j in top if not (config["same_article"] and any(art[m] == art[i] for m in members[lab[j]]))]
        choice = None
        if el and float(S[i, el[0]]) >= config["accept_hi"]:
            choice, route = lab[el[0]], "auto_accept"
        else:
            band = [j for j in el if float(S[i, j]) >= config["reject_lo"]]
            route = "judge" if band else "auto_new"
            if band:
                cands = []
                for n, c in enumerate(list(dict.fromkeys(lab[j] for j in band))[:config["max_clusters"]], 1):
                    ms = sorted(members[c], key=lambda m: (-float(S[i, m]), ids[m]))[:config["members_shown"]]
                    cands.append((f"C{n}", c, [M[m] for m in ms], max(float(S[i, m]) for m in members[c])))
                ans = judge(render(M[i], [(lbl, ms) for lbl, _, ms, _ in cands]), [c[0] for c in cands])
                if ans is None:
                    routes["judge_unusable"] += 1
                else:
                    same = sorted(((s, c) for lbl, c, _, s in cands if ans[lbl] == "SAME_EVENT"), key=lambda t: -t[0])
                    choice = same[0][1] if same else None
                    related += [(ids[i], c) for lbl, c, _, _ in cands if ans[lbl] == "RELATED_EVENT"]
        routes[route] += 1
        if choice is None:
            choice = i
            members[choice] = []
        lab[i] = choice
        members[choice].append(i)
    out = cluster.names(ids, [lab[i] for i in range(len(M))])
    return out, {"routes": dict(routes), "judge_share": routes["judge"] / len(M) if M else 0.0, "related": len(related)}

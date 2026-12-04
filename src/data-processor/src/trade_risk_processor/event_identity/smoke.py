"""The paid smoke test's population and its report. Anchors are picked by label-independent heuristics from validation
mentions of S1 (already inspected articles): nothing from train-locked or test articles is read or annotated."""

import json
from pathlib import Path

from trade_risk_processor.event_identity import candidates, cohort, mentions, reconcile, reference
from trade_risk_processor.event_identity import config as cfg

PER_KIND = 5


def select(M: list[dict]) -> tuple[list[str], dict[str, list[str]]]:
    """(pool ids, kind -> anchor ids). Pool: S1 validation mentions (two dates)."""
    P = [m for m in M if m["in_s1"] and m["partition"] == "validation"]
    sig = candidates.signals(P)["lex_word"]
    top = {m["id"]: (sig[i][0] if sig[i] else (None, 0.0)) for i, m in enumerate(P)}
    n_art = {}
    for m in P:
        n_art[m["article_id"]] = n_art.get(m["article_id"], 0) + 1

    def ranked(f, key):
        return sorted((m for m in P if f(m)), key=key)
    kinds = {
        "near_wording_other_source": ranked(lambda m: top[m["id"]][0] is not None and P[top[m["id"]][0]]["article_id"]
                                            != m["article_id"], lambda m: (-top[m["id"]][1], m["id"])),
        "cross_day_neighbour": ranked(lambda m: top[m["id"]][0] is not None and P[top[m["id"]][0]]["day"] != m["day"],
                                      lambda m: (-top[m["id"]][1], m["id"])),
        "lifecycle_wording": ranked(lambda m: m["modality"] in ("planned", "announced", "speculative")
                                    and top[m["id"]][1] >= .2, lambda m: (-top[m["id"]][1], m["id"])),
        "multi_event_article": ranked(lambda m: n_art[m["article_id"]] >= 3, lambda m: cohort.order("smoke", m["id"])),
        "isolated": ranked(lambda m: True, lambda m: (top[m["id"]][1], m["id"])),
        "seeded_random": ranked(lambda m: True, lambda m: cohort.order("smoke-random", m["id"])),
    }
    taken, out = set(), {}
    for k, ms in kinds.items():
        out[k] = [m["id"] for m in ms if m["id"] not in taken][:PER_KIND]
        taken |= set(out[k])
    return [m["id"] for m in P], out


def plan(annotators: dict, adjudicators: list[str], tag: str = "smoke", root: Path | None = None) -> dict:
    root = Path(root or cfg.ROOT)
    M, lk = mentions.load(root)
    ids, kinds = select(M)
    return reference.make_plan(tag, ids, sorted(a for v in kinds.values() for a in v), annotators, adjudicators, 0.2,
                               json.dumps({"purpose": "engineering smoke test, not a reference", "kinds": kinds},
                                          sort_keys=True), root, lk, {"anchors": 6, "next": 15, "random": 10})


def report(tag: str = "smoke", root: Path | None = None) -> dict:
    root = Path(root or cfg.ROOT)
    s, H = reference.state(tag, root), reference.home(tag, root)
    kinds = json.loads(s["plan"]["note"])["kinds"]
    of = {a: k for k, v in kinds.items() for a in v}
    from trade_risk_processor.event_identity import budget as bmod
    out = {"annotators": {}}
    for a, r in s["ann"].items():
        rows = bmod.rows(H / "ledger" / f"{a}.jsonl")
        st = [x for x in rows if x["event"] == "settle"]
        ok = [x for x in st if x.get("kind") == "observed"]
        lat = sorted(json.loads(f.read_text())["latency_ms"] for f in (H / "cache" / a / "responses").glob("*.json"))
        tot = {k: sum((x["usage"] or {}).get(k) or 0 for x in ok) for k in ("prompt_tokens", "cached_tokens",
                                                                            "output_tokens", "thinking_tokens")}
        out["annotators"][a] = {
            "model": s["plan"]["providers"][a]["model"], "attempts": len(st), "answered": len(ok),
            "success_rate": round(len(ok) / len(st), 4) if st else None,
            "re_asked": sum(1 for x in rows if x["event"] == "reserve" and x.get("round", 0) > 0),
            "failed_items": len(r["failed"]), "tokens": tot, "usd_ledger": round(sum(x["usd"] for x in st), 4),
            "usd_per_answer": round(sum(x["usd"] for x in ok) / len(ok), 5) if ok else None,
            "latency_ms": {"p50": lat[len(lat) // 2], "p95": lat[int(len(lat) * .95)]} if lat else None,
            "pairs": len(r["rel"]), "validity": {v: sum(x == v for x in r["validity"].values()) for v in
                                                 ("VALID", "AMBIGUOUS", "INVALID")},
            "closure": r["closure_rounds"]}
    n = list(s["ann"])
    if len(n) == 2:
        x, y = (s["ann"][k]["rel"] for k in n)
        out["agreement"] = reconcile.agreement(x, y)
        by_kind = {}
        for k in kinds:
            f = lambda d: {p: v for p, v in d.items() if k in (of.get(p[0]), of.get(p[1]))}  # noqa: E731
            g = reconcile.agreement(f(x), f(y))
            by_kind[k] = {q: g[q] for q in ("pairs", "same_x", "same_y", "same_both", "label_agreement")}
        out["agreement_by_kind"] = by_kind
    out["coverage"] = reference.coverage(tag, root)
    out["cases"] = {"total": len(s["cases"]), "oversize": sum(c["oversize"] for c in s["cases"]),
                    "triangles": len(reconcile.contradictions(s["ids"], s["pairs"]))}
    return out

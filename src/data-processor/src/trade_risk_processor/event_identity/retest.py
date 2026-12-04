"""Targeted retest of a guideline revision on pairs of an earlier run: every SAME/not-SAME disagreement, every pair both called
SAME_EVENT, and a seeded control of pairs both called RELATED_EVENT. Same mentions, new prompts, no closure."""

import json
from collections import Counter
from pathlib import Path

import pandas as pd

from trade_risk_processor import runs
from trade_risk_processor.event_identity import cohort, mentions, reconcile, reference
from trade_risk_processor.event_identity import config as cfg


def old_pairs(tag: str, root: Path, names=("opus", "grok"), folder: str = "runs_v2") -> pd.DataFrame:
    d, m = runs.current(reference.home(tag, root) / folder)
    runs.check(d, m)
    P = pd.read_parquet(d / "pairs.parquet")
    a, b = (P[f"vote_{n}"] for n in names)
    P["kind"] = None
    P.loc[a.eq("SAME_EVENT") ^ b.eq("SAME_EVENT"), "kind"] = "disagreement"
    P.loc[a.eq("SAME_EVENT") & b.eq("SAME_EVENT"), "kind"] = "both_same"
    P.loc[a.eq("RELATED_EVENT") & b.eq("RELATED_EVENT"), "kind"] = "both_related"
    return P


def plan(old: str, tag: str, annotators: dict, n_related: int = 40, root: Path | None = None) -> dict:
    root = Path(root or cfg.ROOT)
    P = old_pairs(old, root)
    rel = P[P["kind"].eq("both_related")]
    key = [cohort.order("retest", f"{a}|{b}") for a, b in zip(rel["mention_a"], rel["mention_b"])]
    rel = rel.assign(o=key).sort_values("o").head(n_related)
    S = pd.concat([P[P["kind"].isin(["disagreement", "both_same"])], rel], ignore_index=True)
    todo, rows = {(a, b) for a, b in zip(S["mention_a"], S["mention_b"])}, []
    while todo:                                            # few requests: the mention in most pairs is the anchor
        n = Counter(x for k in todo for x in k)
        a = min(n, key=lambda x: (-n[x], x))
        mine = sorted(k for k in todo if a in k)
        rows += [(a, k[0] if k[1] == a else k[1]) for k in mine]
        todo -= set(mine)
    C = pd.DataFrame(rows, columns=["anchor", "candidate"]).assign(signals="", mandatory="retest", score=0.0,
                                                                  cross_day=False, cross_partition=False)
    M, lk = mentions.load(root)
    ids = {x for r in rows for x in r}
    if any(m["partition"] != "validation" for m in M if m["id"] in ids):
        raise SystemExit("the retest may only read validation mentions")
    p = reference.make_plan(tag, [m["id"] for m in M if m["id"] in ids], sorted({a for a, _ in rows}), annotators, [], 0.0,
                            json.dumps({"retest_of": old, "kinds": Counter(S["kind"])}, sort_keys=True), root, lk)
    if runs.current(reference.home(tag, root) / "candidates") is None:
        empty = pd.DataFrame(columns=["anchor", "candidate", "audited", "kind"])
        cohort._publish(reference.home(tag, root) / "candidates", {"candidates.parquet": (C, None),
                                                                   "audit.parquet": (empty, None)},
                        {"stage": "candidates", "input_fingerprint": p["plan_sha256"], "report": {"pairs": len(C)}})
    return p


def judge(tag: str, name: str, root: Path, live: bool, b, transport=None, client=None) -> dict:
    p = reference.load_plan(tag, root)
    eng = reference.make_engine(p, name, root, live, b, client=client, transport=transport,
                                settings={"workers": 3})
    return reference.annotate(p, name, reference.get_mentions(p, root), reference.candidate_table(tag, root), eng, rounds=0)


def report(old: str, tag: str, root: Path | None = None) -> dict:
    root = Path(root or cfg.ROOT)
    P = old_pairs(old, root)
    names = list(reference.load_plan(tag, root)["annotators"])
    new = {n: judge(tag, n, root, False, reference.NoBudget()) for n in names}
    if any(r["failed"] for r in new.values()):
        raise SystemExit("the retest is not complete")
    kind = {(a, b): k for a, b, k in zip(P["mention_a"], P["mention_b"], P["kind"])}
    votes = {n: {(a, b): v for a, b, v in zip(P["mention_a"], P["mention_b"], P[f"vote_{n}"])} for n in names}
    keys = sorted(set(new[names[0]]["rel"]) & set(new[names[1]]["rel"]))
    out = {"pairs": len(keys), "by_kind": {}}
    for k in ("disagreement", "both_same", "both_related"):
        ks = [x for x in keys if kind[x] == k]
        out["by_kind"][k] = {"pairs": len(ks), "now": dict(Counter(
            "both_same" if (a := new[names[0]]["rel"][x]) == (b := new[names[1]]["rel"][x]) == "SAME_EVENT" else
            f"only_{names[0]}_same" if a == "SAME_EVENT" else f"only_{names[1]}_same" if b == "SAME_EVENT" else "neither_same"
            for x in ks))}
    old_x, old_y = ({k: votes[n][k] for k in keys if votes[n][k]} for n in names)
    out["before_on_these_pairs"] = reconcile.agreement(old_x, old_y)
    out["after_on_these_pairs"] = reconcile.agreement(*({k: new[n]["rel"][k] for k in keys} for n in names))
    out["triangles"] = {n: len(reconcile.contradictions(sorted({m for k in keys for m in k}), reconcile.consensus(
        {n: new[n]["rel"]}, {k: {n} for k in keys}))) for n in names}
    return out

"""Execution amendment A1 of reference v2: who judges which frozen candidate pairs. Build and replay offline.

The amendment changes annotator scope per partition, caps and publication rules only. Population, mentions, splits,
guideline v1.2, prompts and the frozen candidate universe stay as in plan.json, which is never edited. Response cache keys
do not depend on the plan or the amendment, so `workload` shows exactly which request bodies are already answered.

  build    write a hashed amendment file (to --out; activation is a separate, approved step)
  workload replay the amended scope against the existing caches: cached / remaining base requests per provider
"""
import argparse
import hashlib
import json
import math
from pathlib import Path

from trade_risk_processor.event_identity import providers, reference

TRAIN_SALT = "ms4-v3-train-audit-20261201"          # predeclared in the master plan, section 20.2
TEST_SALT = "ms4-v3-test-audit-20261201"


def _h(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def ids_sha(ids) -> str:
    return _h("\n".join(sorted(ids)))


def train_sample(M, share: float):
    arts = sorted({m["article_id"] for m in M if m["partition"] == "train"})
    pick = sorted(arts, key=lambda a: _h(f"{TRAIN_SALT}:{a}"))[:math.ceil(share * len(arts))]
    return sorted(pick), sorted(m["id"] for m in M if m["partition"] == "train" and m["article_id"] in set(pick))


def test_blocks(M, n_blocks: int):
    first = {}
    for m in M:
        if m["partition"] == "test":
            first[m["article_id"]] = min(first.get(m["article_id"], m["crawl_time"]), m["crawl_time"])
    arts = sorted(first, key=lambda a: (first[a], a))
    bounds = [math.floor(j * len(arts) / 10) for j in range(11)]
    order = sorted(range(10), key=lambda b: _h(f"{TEST_SALT}:{b}"))
    chosen = order[:n_blocks]
    pick = {a for b in chosen for a in arts[bounds[b]:bounds[b + 1]]}
    return chosen, sorted(m["id"] for m in M if m["partition"] == "test" and m["article_id"] in pick)


def build(plan, M, option: str, train_share: float, n_blocks: int) -> dict:
    tr_articles, tr_mentions = train_sample(M, train_share)
    blocks, te_mentions = test_blocks(M, n_blocks)
    if option == "S":            # Opus fast: v2 roles; Grok's test first pass inside test only
        scope = {"grok": {"test": "within"}}
        caps, why = {}, "Opus sustains throughput on the Harvard plan; Grok quota-bound. Grok test first pass within test."
    else:                        # R: Opus throttled; Grok primary within each split, Opus audits and verifies
        scope = {"grok": {"validation": "all", "train": "all", "test": "within"},
                 "opus": {"validation": "all", "train": {"anchor_articles": tr_articles}, "test": {"mentions": te_mentions}}}
        caps, why = {"grok": {"cap_usd": 160.0}, "opus": {"cap_usd": 240.0}}, \
            "Opus throttled; Grok primary within splits, Opus representative audit plus cross on Grok SAME/UNCERTAIN."
    a = {"amendment_id": f"A1-{option}", "parent_plan_sha256": plan["plan_sha256"], "rationale": why,
         "annotators": caps, "scope": scope,
         "samples": {"train_audit": {"salt": TRAIN_SALT, "share": train_share, "articles": len(tr_articles),
                                     "mentions": len(tr_mentions), "mention_ids_sha256": ids_sha(tr_mentions)},
                     "test_blocks": {"salt": TEST_SALT, "blocks": blocks, "mentions": len(te_mentions),
                                     "mention_ids_sha256": ids_sha(te_mentions)}},
         "publication": {"validation": "dual_full",
                         "train": "SAME needs two votes (cross); single-annotator DIFFERENT is silver; training view "
                                  "uses dual-agreed or adjudicated edges only; gate 300 positive pairs / 60 events unchanged",
                         "test": "full silver with one assignment per mention; independently verified tier = predeclared "
                                 "test block mentions only, scored apart; cross-split overlap report pending"}}
    a["amendment_sha256"] = reference.amendment_sha(a)
    return a


def workload(plan, M, C, root):
    by = {m["id"]: m for m in M}
    out = {}
    for name in plan["annotators"]:
        e = reference.make_engine(plan, name, root, False, reference.NoBudget())
        out[name] = {}
        for part in reference.PARTS:
            pairs = [(a, c) for a, c in zip(C.anchor, C.candidate)
                     if by[a]["partition"] == part and reference.in_scope(plan, name, by[c], by[a])]
            used = {a for a, _ in pairs}
            lone = [a for a in plan["anchors"] if by[a]["partition"] == part and a not in used
                    and reference.in_scope(plan, name, by[a], by[a])]
            items = reference.pair_items(M, pairs, lone, "pair")
            cached = 0
            for it in items:
                keys = [e.key(providers.body(p, it["system"], it["contents"], it["schema"]), p) for p in [e.p, *e.alts]]
                cached += any((e.cache.root / f"{k}.json").is_file() for k in keys)
            out[name][part] = {"requests": len(items), "cached_keys": cached, "remaining": len(items) - cached,
                               "pairs": len(pairs), "anchors": len(used | set(lone))}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("build", "workload"))
    ap.add_argument("--root", required=True, type=Path)
    ap.add_argument("--option", choices=("S", "R"), default="R")
    ap.add_argument("--train-share", type=float, default=0.2)
    ap.add_argument("--test-blocks", type=int, default=2)
    ap.add_argument("--out", type=Path, help="where build writes the amendment (never activated here)")
    ap.add_argument("--amendment", type=Path, help="workload under this amendment file (default: the plan as is)")
    o = ap.parse_args()
    plan = reference.load_plan("v2", o.root)
    M = reference.get_mentions(plan, o.root)
    if o.command == "build":
        a = build(plan, M, o.option, o.train_share, o.test_blocks)
        o.out.parent.mkdir(parents=True, exist_ok=True)
        o.out.write_text(json.dumps(a, indent=1, sort_keys=True))
        print(json.dumps({k: a[k] for k in ("amendment_id", "amendment_sha256", "samples", "annotators")}, indent=1))
        return
    if o.amendment:
        plan = reference.apply_amendment(plan, reference.read_amendment(o.amendment))
    print(json.dumps(workload(plan, M, reference.candidate_table("v2", o.root), o.root), indent=1))


if __name__ == "__main__":
    main()

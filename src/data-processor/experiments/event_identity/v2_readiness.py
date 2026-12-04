"""Read-only v2 progress, or explicitly publish and export completed validation QC."""
import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

from trade_risk_processor import runs
from trade_risk_processor.event_identity import providers, qa, reconcile, reference
from trade_risk_processor.event_identity.budget import rows


def base_items(plan, M, C, name, part):
    by = {m["id"]: m for m in M}
    pairs = [(a, b) for a, b in zip(C.anchor, C.candidate)
             if by[a]["partition"] == part and reference.in_scope(plan, name, by[b], by[a])]
    used = {a for a, _ in pairs}
    lone = [a for a in plan["anchors"] if by[a]["partition"] == part and a not in used
            and reference.in_scope(plan, name, by[a], by[a])]
    return reference.pair_items(M, pairs, lone, "pair")


def tally(e, items, sealed=False):
    summary = Counter()
    for item in items:
        if sealed:
            keys = [e.key(providers.body(p, item["system"], item["contents"], item["schema"]), p)
                    for p in [e.p, *e.alts]]
            present = any((e.cache.root / f"{key}.json").is_file() for key in keys)
            summary["cached_keys" if present else "remaining"] += 1
            continue
        status = {result["status"] for result in e.item(item)}
        if status == {"ok"}:
            summary["cached_completed"] += 1
        else:
            summary["remaining"] += 1
            summary["terminal_failures"] += int(not status.issubset({"ok", "offline"}))
    common = {"total": len(items), "remaining": summary["remaining"]}
    return common | ({"cached_keys": summary["cached_keys"], "completed_validated": None, "terminal_failures": None}
                     if sealed else {"cached_completed": summary["cached_completed"],
                                     "terminal_failures": summary["terminal_failures"]})


def progress(root):
    plan = reference.load_plan("v2", root)
    M = reference.get_mentions(plan, root)
    C = reference.candidate_table("v2", root)
    home = reference.home("v2", root)
    by = {m["id"]: m for m in M}
    out = {}
    for name in plan["annotators"]:
        e = reference.make_engine(plan, name, root, False, reference.NoBudget())
        ledger = rows(home / "ledger" / f"{name}.jsonl")
        reserves = {r["rid"]: r for r in ledger if r["event"] == "reserve"}
        limit_attempts = Counter()
        for r in ledger:
            reservation = reserves.get(r["rid"], {})
            key = reservation.get("item", "")
            if key.startswith("pair:") and r["event"] == "settle" and r.get("status") == 429:
                mid = key.removeprefix("pair:").split("#", 1)[0]
                limit_attempts[by[mid]["partition"]] += 1
        out[name] = {"catalog": tally(e, reference.catalog_items(M))}
        for part in reference.PARTS:
            out[name][part] = tally(e, base_items(plan, M, C, name, part), part == "test") | {
                "http_429_attempts_mixed_ledger": limit_attempts[part]}
    train = sorted(m["id"] for m in M if m["partition"] == "train")
    articles = {by[m]["article_id"] for m in train[:450]}
    sample = {m for m in train if by[m]["article_id"] in articles}
    grok = {m["id"] for m in M if m["partition"] == "train" and reference.in_scope(plan, "grok", m, m)}
    out["train_subset_proposal"] = {
        "train_mentions": len(train), "grok_train_scope_mentions": len(grok),
        "grok_train_scope_articles": len({m.split(":", 1)[0] for m in grok}),
        "proposal_mentions": len(sample), "proposal_articles": len(articles), "proposal_grok_scope_mentions": len(grok & sample),
        "proposal_mention_ids_sha256": hashlib.sha256("\n".join(sorted(sample)).encode()).hexdigest(),
        "proposal_total_opus_base_requests_in_existing_queue": sum(
            i["anchor"] in sample for i in base_items(plan, M, C, "opus", "train")),
        "proposal_selection": "first 450 train mention IDs in current alphabetical base request order, finishing the last article"}
    return out


def validation(root, publish=False, allow_unresolved=False):
    s = reference.state("v2", root, "validation")
    result = {"partition": "validation", "plan_sha256": s["plan"]["plan_sha256"],
              "unfinished_annotation_or_cross_items": s["unfinished"]}
    if s["unfinished"]:
        stream = {m["id"]: j for j, m in enumerate(s["M"])}
        result["partial_snapshot_diagnostics"] = {"dispute_cases": len(s["cases"]), "first_closure_batches": {}}
        for name, ann in s["ann"].items():
            missing = reconcile.closure_pairs(s["ids"], ann["rel"])
            ordered = [(a, b) if stream[a] > stream[b] else (b, a) for a, b in missing]
            result["partial_snapshot_diagnostics"]["first_closure_batches"][name] = len(
                reference.pair_items(s["M"], ordered, [], "closure1"))
        return result
    items = reference.adjudication_items(s["M"], s["U"], s["cases"], {a: r["why"] for a, r in s["ann"].items()})
    e = reference.make_engine(s["plan"], "adjudicator", root, False, reference.NoBudget())
    counts = tally(e, items)
    chars = sum(len(i["system"]) + len(i["contents"]) for i in items if e.item(i)[0]["status"] != "ok")
    result |= {"adjudication": counts, "cases": len(s["cases"]), "oversize_manual_cases": len(s["cases"]) - len(items),
               "remaining_input_chars": chars, "approx_input_tokens": math.ceil(chars / 3.6)}
    if publish:
        if counts["remaining"]:
            raise SystemExit("adjudication is pending")
        if result["oversize_manual_cases"] and not allow_unresolved:
            raise SystemExit("oversize cases need review or an explicit unresolved disposition")
        ref = reference.publish("v2", root, part="validation", allow_unresolved=allow_unresolved)
        packet = reference.home("v2", root) / f"qa_validation_{ref['run_id'][-6:]}"
        if not (packet / "answers.csv").exists():
            qa.export("v2", "validation", root)
        run, manifest = runs.current(reference.out_dir("v2", root, "validation"))
        runs.check(run, manifest)
        result |= {"reference_run": ref["run_id"], "review_packet": str(packet)}
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=("progress", "validation", "publish-validation"))
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--allow-unresolved", action="store_true", help="publish with disclosed unresolved cases")
    opt = p.parse_args()
    result = progress(opt.root) if opt.command == "progress" else validation(
        opt.root, opt.command == "publish-validation", opt.allow_unresolved)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

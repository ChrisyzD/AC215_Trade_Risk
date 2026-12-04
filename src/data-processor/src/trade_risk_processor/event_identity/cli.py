"""event-identity: python -m trade_risk_processor.event_identity.cli <command>. Paid commands need --live and a capped plan."""

import argparse
import json
import sys
from pathlib import Path

from trade_risk_processor.event_identity import cohort, extract, mentions, reference, supervise
from trade_risk_processor.event_identity import config as cfg


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="event-identity")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("freeze-cohort")
    p = sub.add_parser("extract")
    p.add_argument("--live", action="store_true")
    sub.add_parser("freeze-mentions")
    for c in ("catalog", "annotate", "cross", "adjudicate", "supervise"):
        p = sub.add_parser(c)
        p.add_argument("--tag", required=True)
        p.add_argument("--provider", help="annotator")
        p.add_argument("--transport")
        p.add_argument("--part", choices=reference.PARTS)
        p.add_argument("--live", action="store_true")
        p.add_argument("--workers", type=int)
        p.add_argument("--freezer", action="store_true", help="supervise: this process freezes the candidates")
        p.add_argument("--hours", type=float, default=30.0)
        p.add_argument("--parts", help="supervise: comma list of partitions to annotate (default all)")
    for c in ("freeze-candidates", "workload", "publish", "status", "coverage"):
        p = sub.add_parser(c)
        p.add_argument("--tag", required=True)
        p.add_argument("--part", choices=reference.PARTS)
    a = ap.parse_args(argv)
    root = Path(cfg.ROOT)
    if a.cmd == "freeze-cohort":
        out = cohort.freeze()["counts"]
    elif a.cmd == "extract":
        out = extract.run(live=a.live)
    elif a.cmd == "freeze-mentions":
        out = mentions.freeze()["stats"] | {"passages_run": mentions.freeze_passages()["run_id"]}
    elif a.cmd == "freeze-candidates":
        out = reference.freeze_candidates(a.tag)["report"]
    elif a.cmd == "workload":
        out = reference.workload(a.tag)
    elif a.cmd == "publish":
        out = reference.publish(a.tag, part=a.part)["stats"]
    elif a.cmd == "coverage":
        out = reference.coverage(a.tag, root, a.part)
    elif a.cmd == "status":
        out = supervise.status(a.tag, root)
    elif a.cmd == "supervise":
        out = supervise.run(a.tag, a.provider, root, transport=a.transport, workers=a.workers, freezer=a.freezer,
                            hours=a.hours, parts=tuple(a.parts.split(",")) if a.parts else None)
    else:
        plan, st = reference.load_plan(a.tag), {"workers": a.workers} if a.workers else None
        if a.cmd == "adjudicate":
            if a.live:
                with reference.Budget(reference.home(a.tag), "adjudicator", plan["adjudication_cap_usd"]) as b:
                    r = reference.adjudicate(a.tag, root, True, b, settings=st, part=a.part, transport=a.transport)
            else:
                r = reference.adjudicate(a.tag, root, False, part=a.part)
            out = {k: r[k] for k in ("cases", "oversize", "complete", "stop_reason", "failed")}
        else:
            if a.provider not in plan["annotators"]:
                raise SystemExit(f"{a.provider} is not an annotator of {a.tag}")

            def go(b):
                eng = reference.make_engine(plan, a.provider, root, a.live, b, settings=st, transport=a.transport)
                M = reference.get_mentions(plan)
                if a.cmd == "catalog":
                    r = eng.run(reference.catalog_items(reference.catalog_mentions(plan, M)), "catalog", handle_signals=a.live)
                    return {k: r[k] for k in ("complete", "stop_reason", "failed")}
                C = reference.candidate_table(a.tag, root)
                if a.cmd == "cross":
                    base = reference.replay(plan, M, C, root, a.part)
                    if bad := {x: len(r["failed"]) for x, r in base.items() if r["failed"]}:
                        raise SystemExit(f"annotate is not complete: {bad}")
                    r = reference.cross(plan, a.provider, M, base, eng, a.part)
                    return {k: r[k] for k in ("complete", "stop_reason", "failed", "cross")}
                r = reference.annotate(plan, a.provider, M, C, eng, signals=a.live, part=a.part)
                return {k: r[k] for k in ("complete", "stop_reason", "failed", "closure_rounds", "closure_left")} | {
                    "pairs_judged": len(r["rel"])}
            if a.live:
                with reference.scope_budget(plan, a.provider, root) as b:
                    out = go(b)
            else:
                out = go(reference.NoBudget())
    print(json.dumps(out, indent=1, default=str))
    if isinstance(out, dict) and out.get("complete") is False:
        sys.exit(3)


if __name__ == "__main__":
    main()

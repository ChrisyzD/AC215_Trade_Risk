"""Reference annotation with Gemini 4 Argon on Vertex AI (Task 2C).

python -m trade_risk_processor.event_reference.cli plan [--ids pilot|development|A,B] [--count-tokens] [--dump DIR]
    offline estimate of R1 and R2 (with --count-tokens: exact input tokens from the free CountTokens API)
python -m trade_risk_processor.event_reference.cli r1 --live [--ids pilot] [--scope pilot-25] [--max-new-requests N]
python -m trade_risk_processor.event_reference.cli r2 --live --r1-run RUN_ID [--mode exhaustive|candidates]
    paid stages; R2 charges the same budget scope as its R1 run
python -m trade_risk_processor.event_reference.cli export-review --r1-run ID --r2-run ID [--n 8 --n-random 3 | --ids A,B]
python -m trade_risk_processor.event_reference.cli check-corrections --export EXPORT_ID
python -m trade_risk_processor.event_reference.cli status [--scope pilot-25]

Without --live, r1 and r2 run offline: answers come from the response cache only and nothing is sent.
--partition locked_evaluation is refused until config.FREEZE holds the approved freeze fingerprint.
"""

import argparse
import json
import logging
import sys
from pathlib import Path

from trade_risk_processor import config as proc
from trade_risk_processor import runs
from trade_risk_processor.event_reference import config as cfg
from trade_risk_processor.event_reference import inputs, review, run


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="event-reference", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["plan", "r1", "r2", "export-review", "check-corrections", "status"])
    ap.add_argument("--data-dir", type=Path, default=proc.DATA_DIR)
    ap.add_argument("--ids", default="pilot")
    ap.add_argument("--partition", default="development", choices=list(cfg.PARTITIONS))
    ap.add_argument("--scope", default="pilot-25")
    ap.add_argument("--live", action="store_true", help="send requests (paid)")
    ap.add_argument("--r1-run")
    ap.add_argument("--r2-run")
    ap.add_argument("--mode", choices=["exhaustive", "candidates"])
    ap.add_argument("--max-new-requests", type=int)
    ap.add_argument("--count-tokens", action="store_true", help="plan: CountTokens API (free; needs credentials)")
    ap.add_argument("--dump", type=Path)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--n-random", type=int, default=3, help="export-review: seeded random packets among the n")
    ap.add_argument("--export")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ok = True
    if a.command == "plan":
        p1 = run.plan_r1(a.data_dir, a.ids, dump=a.dump, partition=a.partition, scope=a.scope,
                         count_client=run.make_client() if a.count_tokens else None)
        mode = a.mode or cfg.R2["mode"][a.partition]
        out = {"r1": {k: v for k, v in p1.items() if k != "article_ids"},
               "r2": {kind: run.plan_r2(round(p1["articles"] * cfg.ESTIMATE["mentions_per_article"][kind]), mode)
                      for kind in ("expected", "conservative")}}
    elif a.command == "r1":
        res = run.run_r1(a.data_dir, a.ids, allow_live=a.live, partition=a.partition, scope=a.scope,
                         max_new_requests=a.max_new_requests)
        out = {k: v for k, v in res.items() if k != "manifest"} | (
            {"stats": res["manifest"]["stats"]} if res.get("manifest") else {})
        ok = res["published"] or res["kept"]
    elif a.command == "r2":
        res = run.run_r2(a.data_dir, a.r1_run, allow_live=a.live, mode=a.mode, partition=a.partition)
        out = {k: v for k, v in res.items() if k != "manifest"} | (
            {"stats": res["manifest"]["stats"]} if res.get("manifest") else {})
        ok = res["published"] or res["kept"]
    elif a.command == "export-review":
        ids = None if a.ids == "pilot" else [x for x in a.ids.split(",") if x]
        out = review.export(a.data_dir, a.r1_run, a.r2_run, a.partition, ids=ids, n=a.n, n_random=a.n_random)
    elif a.command == "check-corrections":
        d = run.root(a.data_dir) / "review" / a.export
        index = json.loads((d / "index.json").read_text())
        errs = review.validate_corrections(d / "corrections.proposed.jsonl", index)
        out, ok = {"export": a.export, "errors": errs}, not errs
    else:
        b = run.budget_for(a.data_dir, a.scope, cfg.SCOPES[a.scope]["partition"], live=False)
        out = {"budget": {"scope": b.scope, "limit_usd": cfg.SCOPES[a.scope]["limit_usd"], "spent_usd": b.spent(),
                          "spent_by_stage": b.spent_by("stage"), "locked": b.lock.exists()},
               "runs": {s: runs.history(run.root(a.data_dir) / "development" / s) for s in ("r1", "r2")},
               "freeze": {"current": inputs.freeze_fingerprint(), "approved": cfg.FREEZE}}
    print(json.dumps(out, indent=2, default=str))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

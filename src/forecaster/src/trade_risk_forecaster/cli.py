"""forecaster CLI."""

from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import date
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="forecaster")
    sub = p.add_subparsers(dest="cmd", required=True)

    cp = sub.add_parser("cutoff-probe", help="measure a Gemini model's knowledge cutoff (PLAN 3.4)")
    cp.add_argument("--model", default="gemini-3.5-flash-lite")
    cp.add_argument("--start", default="2021-01-01")
    cp.add_argument("--end", default="2026-09-30")
    cp.add_argument("--per-block", type=int, default=16, help="questions per two-month block (PLAN: up to 8 a month)")
    cp.add_argument("--out", type=Path, default=Path("/tmp/trade-risk-cutoff-probe"),
                    help="raw answers go here; keep it outside the repo")

    h1 = sub.add_parser("h1", help="does news lead the Federal Register? (PLAN 5, H1) on GDELT GKG in BigQuery")
    h1.add_argument("--registry", type=Path, default=Path("../measure-registry/data/registry"))
    h1.add_argument("--out", type=Path, default=Path("data/h1"))
    h1.add_argument("--cap-usd", type=float, default=5.0, help="refuse to run if the dry-run estimate is above this")
    h1.add_argument("--dry-run", action="store_true", help="estimate bytes and cost only")

    registry_default = Path(os.environ.get("FORECASTER_REGISTRY_DIR", "../measure-registry/data/registry"))
    data_default = Path(os.environ.get("FORECASTER_DATA_DIR", "data"))
    pa = sub.add_parser("train-path-a", help="path (a) v0: fit the hazard model on development, score on validation")
    pa.add_argument("--registry", type=Path, default=registry_default)
    pa.add_argument("--out", type=Path, default=None, help="run folder (default: <data>/path_a/<UTC timestamp>)")
    pa.add_argument("--c", type=float, default=0.5, help="inverse L2 strength of the logistic regression")
    pa.add_argument("--wandb", choices=["online", "offline"], default=None,
                    help="log to Weights & Biases (online needs WANDB_API_KEY in the environment)")

    ex = sub.add_parser("experiment", help="A/B search for path (a): rolling-origin folds, fixed promotion rule")
    ex.add_argument("--track", choices=["301", "adcvd", "all"], default="all")
    ex.add_argument("--log-dir", type=Path, default=None, help="default: <data>/experiments/<track>")

    ap = sub.add_parser("export-app", help="AD/CVD cases with weekly out-of-fold forecasts, for the web app (/v2)")
    ap.add_argument("--out", type=Path, default=data_default / "app" / "measures.json.gz",
                    help="JSON file; gzipped when the name ends in .gz")

    args = p.parse_args(argv)
    if args.cmd == "cutoff-probe":
        from trade_risk_forecaster import cutoff_probe

        summary = cutoff_probe.run(args.model, date.fromisoformat(args.start), date.fromisoformat(args.end),
                                   args.per_block, args.out)
        print(json.dumps(summary, indent=1))
    elif args.cmd == "h1":
        from trade_risk_forecaster import h1 as h1_mod

        summary = h1_mod.run(args.registry, args.out, cap_usd=args.cap_usd, dry_run=args.dry_run)
        print(json.dumps({k: v for k, v in summary.items() if k not in ("episodes", "episode_spec")}, indent=1))
        if summary.get("ran"):
            print(h1_mod.table(summary).to_string(index=False))
    elif args.cmd == "train-path-a":
        from datetime import UTC, datetime

        from trade_risk_forecaster import path_a

        out = args.out or data_default / "path_a" / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        m = path_a.run(args.registry, out, c=args.c, wandb_mode=args.wandb)
        print(json.dumps({"out": str(out), "hazard_training": m["hazard_training"],
                          "validation": {k: v for k, v in m["validation"].items() if k != "calibration_hazard"}},
                         indent=1))
    elif args.cmd == "experiment":
        import pandas as pd

        from trade_risk_forecaster import experiments, tracks

        panel = tracks.load(args.track)
        log_dir = args.log_dir or data_default / "experiments" / args.track
        res = experiments.search(panel, args.track, log_dir)
        pd.set_option("display.width", 250)
        pd.set_option("display.max_columns", 20)
        pd.set_option("display.max_colwidth", 60)
        t = experiments.table(res["history"])
        t.insert(0, "round", [r["round"] for r in res["history"]])
        print(t.to_string(index=False))
        print("champion:", res["champion"])
        print("seed (best, not promoted):", res.get("seed"))
    elif args.cmd == "export-app":
        from trade_risk_forecaster import app_export

        print(json.dumps(app_export.build(args.out), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

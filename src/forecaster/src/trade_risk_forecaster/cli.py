"""forecaster CLI."""

from __future__ import annotations

import argparse
import json
import logging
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

    args = p.parse_args(argv)
    if args.cmd == "cutoff-probe":
        from trade_risk_forecaster import cutoff_probe

        summary = cutoff_probe.run(args.model, date.fromisoformat(args.start), date.fromisoformat(args.end),
                                   args.per_block, args.out)
        print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

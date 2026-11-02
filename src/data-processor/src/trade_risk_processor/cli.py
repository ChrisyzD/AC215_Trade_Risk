"""Entry point: uv run processor layer1 START END [--allow-missing]

START and END are whole UTC days in the collector's window format, YYYYMMDD000000 and YYYYMMDD234500. Every day in
between is processed in order, one output folder per day. To process a week again after a backfill, start at its
Monday."""

import argparse
import json
import logging
import re

from trade_risk_processor import steps


def _ts(s: str) -> str:
    if not re.fullmatch(r"\d{14}", s):
        raise argparse.ArgumentTypeError(f"expected YYYYMMDDHHMMSS, got {s!r}")
    return s


def main() -> None:
    p = argparse.ArgumentParser(description="Layer 1: keep the collected articles worth sending to Jev, by UTC day.")
    sub = p.add_subparsers(dest="step", required=True)
    s = sub.add_parser("layer1", help="clean Parquet -> each day's articles that pass layer 1")
    s.add_argument("start", type=_ts)
    s.add_argument("end", type=_ts)
    s.add_argument("--allow-missing", action="store_true",
                   help="process days with batches GDELT never published; the manifest lists them")
    args = p.parse_args()
    first, last = steps.day_batches("20000101")[0][8:], steps.day_batches("20000101")[-1][8:]
    if not (args.start.endswith(first) and args.end.endswith(last)):
        p.error(f"only whole days are processed: START must end in {first} and END in {last}")
    if args.start > args.end:
        p.error(f"START {args.start} is after END {args.end}")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    manifests = steps.run(args.start[:8], args.end[:8], args.allow_missing)
    print(json.dumps([{"day": m["day"], "week_start": m["week_start"], "batches": len(m["inputs"]),
                       "missing": len(m["missing"]), "stories": m["stories"],
                       "kept": m["outputs"]["articles.parquet"]["rows"], "out": str(steps.day_dir(m["day"]))}
                      for m in manifests], indent=2))


if __name__ == "__main__":
    main()

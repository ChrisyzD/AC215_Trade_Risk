"""Entry point: uv run processor layer1 START END [--allow-missing]
             uv run processor layer2 START END [--allow-unscored] [--plan]

START and END are whole UTC days in the collector's window format, YYYYMMDD000000 and YYYYMMDD234500. Every day in
between is processed in order: each gets a new immutable run (<day>/runs/<run_id>/) selected by <day>/CURRENT.json,
unless its selected run was made on the same inputs and settings. To process a week again after a backfill, start at its
Monday. layer2 reads layer 1's days and asks Jev (TYPESAFE_API_KEY); --plan prints the calls and cost it would make."""

import argparse
import json
import logging
import re

from trade_risk_processor import runs, steps, steps_layer2


def _ts(s: str) -> str:
    if not re.fullmatch(r"\d{14}", s):
        raise argparse.ArgumentTypeError(f"expected YYYYMMDDHHMMSS, got {s!r}")
    return s


def main() -> None:
    p = argparse.ArgumentParser(description="The news filter by UTC day: layer 1 (rules), then layer 2 (Jev).")
    sub = p.add_subparsers(dest="step", required=True)
    s = sub.add_parser("layer1", help="clean Parquet -> each day's articles that pass layer 1")
    s.add_argument("start", type=_ts)
    s.add_argument("end", type=_ts)
    s.add_argument("--allow-missing", action="store_true",
                   help="process days with batches GDELT never published; the manifest lists them")
    s = sub.add_parser("layer2", help="each day's layer-1 articles -> Jev's score and keep decision for every one")
    s.add_argument("start", type=_ts)
    s.add_argument("end", type=_ts)
    s.add_argument("--allow-unscored", action="store_true",
                   help="process a day even if some articles still have no Jev score: they are kept, marked "
                        "scored=false, and counted in the manifest")
    s.add_argument("--plan", action="store_true", help="print the Jev calls and cost a run would need; call nothing")
    args = p.parse_args()
    first, last = steps.day_batches("20000101")[0][8:], steps.day_batches("20000101")[-1][8:]
    if not (args.start.endswith(first) and args.end.endswith(last)):
        p.error(f"only whole days are processed: START must end in {first} and END in {last}")
    if args.start > args.end:
        p.error(f"START {args.start} is after END {args.end}")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for name in ("httpx", "httpx2", "typesafe_sdk"):   # one INFO line per Jev request otherwise (~8,300 a day)
        logging.getLogger(name).setLevel(logging.WARNING)
    if args.step == "layer2":
        if args.plan:
            print(json.dumps(steps_layer2.plan(args.start[:8], args.end[:8]), indent=2))
            return
        manifests = steps_layer2.run(args.start[:8], args.end[:8], args.allow_unscored)
        print(json.dumps([{"day": m["day"], "week_start": m["week_start"], **m["counts"],
                           "new_calls": m["jev"]["new_calls"], "new_usd": m["jev"]["new_usd"],
                           "run_id": m["run_id"], "layer1_run_id": m["layer1"]["run_id"],
                           "out": str(runs.run_dir(steps_layer2.day_dir(m["day"]), m["run_id"]))}
                          for m in manifests], indent=2))
        return
    manifests = steps.run(args.start[:8], args.end[:8], args.allow_missing)
    print(json.dumps([{"day": m["day"], "week_start": m["week_start"], "batches": len(m["inputs"]),
                       "missing": len(m["missing"]), "stories": m["stories"],
                       "kept": m["outputs"]["articles.parquet"]["rows"], "run_id": m["run_id"],
                       "out": str(runs.run_dir(steps.day_dir(m["day"]), m["run_id"]))}
                      for m in manifests], indent=2))


if __name__ == "__main__":
    main()

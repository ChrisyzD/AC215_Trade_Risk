"""Entry point: uv run processor layer1 START END [--allow-missing]
             uv run processor layer2 START END [--allow-unscored] [--plan]
             uv run processor layer3 START END [--allow-unjudged] [--plan]

START and END are whole UTC days in the collector's window format, YYYYMMDD000000 and YYYYMMDD234500. Every day in
between is processed in order: each gets a new immutable run (<day>/runs/<run_id>/) selected by <day>/CURRENT.json,
unless its selected run was made on the same inputs and settings. To process a week again after a backfill, start at its
Monday. layer2 reads layer 1's days and asks Jev (TYPESAFE_API_KEY); layer3 reads layer 2's days, fetches each kept
article's text and asks Gemini (GOOGLE_CLOUD_PROJECT with Application Default Credentials, or GEMINI_API_KEY). --plan
prints the calls and cost a run would make, and calls nothing.

             uv run processor live [--through TS] [--watch SECONDS] [--allow-missing]

The day in progress, up to its newest batch, through all three layers, and the stories the app reads (live.py)."""

import argparse
import json
import logging
import re

from trade_risk_processor import live, runs, steps, steps_layer2, steps_layer3


def _ts(s: str) -> str:
    if not re.fullmatch(r"\d{14}", s):
        raise argparse.ArgumentTypeError(f"expected YYYYMMDDHHMMSS, got {s!r}")
    return s


def main() -> None:
    p = argparse.ArgumentParser(description="The news filter by UTC day: layer 1 (rules), layer 2 (Jev), layer 3 "
                                            "(Gemini on the full text).")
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
    s = sub.add_parser("layer3", help="each day's layer-2 kept articles -> full text, Gemini's label and tags")
    s.add_argument("start", type=_ts)
    s.add_argument("end", type=_ts)
    s.add_argument("--allow-unjudged", action="store_true",
                   help="publish a day even if some articles still have no Gemini answer: their rows have "
                        "judge_status failed and no label, and the manifest counts them")
    s.add_argument("--plan", action="store_true",
                   help="print the URLs to fetch, the Gemini calls and the cost a run would need; fetch and call nothing")
    s = sub.add_parser("live", help="the day in progress up to its newest batch -> layers 1, 2, 3 and the app's stories")
    s.add_argument("--through", type=_ts, help="the batch to stop at (default: the newest on disk)")
    s.add_argument("--watch", type=float, metavar="SECONDS", help="stay up and run again whenever a newer batch is on disk")
    s.add_argument("--allow-missing", action="store_true",
                   help="go on when an earlier batch of the week is not on disk (GDELT never published it)")
    args = p.parse_args()
    if args.step == "live":
        _logging()
        if args.watch:
            live.watch(args.watch, args.allow_missing)
            return
        print(json.dumps(live.run(args.through, args.allow_missing), indent=2))
        return
    first, last = steps.day_batches("20000101")[0][8:], steps.day_batches("20000101")[-1][8:]
    if not (args.start.endswith(first) and args.end.endswith(last)):
        p.error(f"only whole days are processed: START must end in {first} and END in {last}")
    if args.start > args.end:
        p.error(f"START {args.start} is after END {args.end}")

    _logging()
    if args.step == "layer3":
        if args.plan:
            print(json.dumps(steps_layer3.plan(args.start[:8], args.end[:8]), indent=2))
            return
        manifests = steps_layer3.run(args.start[:8], args.end[:8], args.allow_unjudged)
        print(json.dumps([{"day": m["day"], "week_start": m["week_start"], **{k: m["counts"][k] for k in (
                              "articles", "judged", "unjudged", "blocked", "invalid", "relevant")},
                           "by_label": m["counts"]["by_label"], "full_text": m["fetch"]["full_text"],
                           "new_calls": m["llm"]["new_calls"], "new_usd": m["llm"]["new_usd"],
                           "run_id": m["run_id"], "layer2_run_id": m["layer2"]["run_id"],
                           "out": str(runs.run_dir(steps_layer3.day_dir(m["day"]), m["run_id"]))}
                          for m in manifests], indent=2))
        return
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


def _logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for name in ("httpx", "httpx2", "typesafe_sdk", "google_genai", "google.auth", "trafilatura", "htmldate",
                 "courlan", "urllib3"):   # one INFO line per request otherwise (~8,300 Jev calls a day)
        logging.getLogger(name).setLevel(logging.WARNING)


if __name__ == "__main__":
    main()

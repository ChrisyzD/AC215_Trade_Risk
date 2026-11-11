"""python -m trade_risk_processor.event_data.cli build [--gold-dir DIR] [--out-dir DIR]
python -m trade_risk_processor.event_data.cli fulltext [--select pilot|ids] [--limit N] [--ids A,B] [--retry POLICY]
    [--offline]
python -m trade_risk_processor.event_data.cli extract [--select pilot|eligible|ids] [--ids A,B] [--dry-run [--dump DIR]]
    [--live] [--allow-large] [--allow-cost]

build: the offline event dataset from the committed gold files, into <out-dir>/runs/<run_id>/, selected in
<out-dir>/CURRENT.json (default: $PROCESSOR_DATA_DIR/events/event_gold). Local files only.

fulltext: fetch, extract, clean and chunk the selected articles of the selected dataset run into
$PROCESSOR_DATA_DIR/events/fulltext/runs/<run_id>/ (needs `uv sync --group fulltext`). Reads public web pages,
politely (robots.txt, per-host delay); never more than config.MAX_SELECTED articles without --allow-large.

extract: LLM event mentions of the selected eligible articles (the full-text run's cleaned text) into
$PROCESSOR_DATA_DIR/events/llm_extraction/runs/<run_id>/. --dry-run builds and checks every prompt and estimates
tokens and cost without any request. Without --live only cached responses are used; --live sends paid requests to
config.LLM["model"] (GEMINI_API_KEY, and `uv run --with google-genai`), within config.LLM_MAX_COST_USD unless
--allow-cost.
"""

import argparse
import json
import logging
from pathlib import Path

from trade_risk_processor import runs
from trade_risk_processor.event_data import build, config


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="python -m trade_risk_processor.event_data.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build the dataset and select the run")
    b.add_argument("--gold-dir", type=Path, default=config.GOLD_DIR)
    b.add_argument("--out-dir", type=Path, default=config.OUT_DIR)
    f = sub.add_parser("fulltext", help="fetch, extract and chunk selected articles into an extraction run")
    f.add_argument("--select", choices=["pilot", "ids"], default="pilot")
    f.add_argument("--limit", type=int, help="pilot only: this many articles (pilot_subset)")
    f.add_argument("--ids", help="comma-separated article ids, with --select ids")
    f.add_argument("--retry", choices=["transient", "failed", "none", "all"], default="transient",
                   help="which cached fetch results are fetched again (default: transient failures)")
    f.add_argument("--allow-large", action="store_true", help=f"allow more than {config.MAX_SELECTED} articles")
    f.add_argument("--offline", action="store_true", help="no HTTP requests: cached pages only, fail otherwise")
    x = sub.add_parser("extract", help="LLM event mentions of selected articles into an extraction run")
    x.add_argument("--select", choices=["pilot", "eligible", "ids"], default="pilot")
    x.add_argument("--ids", help="comma-separated article ids, with --select ids")
    x.add_argument("--dry-run", action="store_true", help="check prompts and estimate cost; no request, no run")
    x.add_argument("--dump", type=Path, help="with --dry-run: write the prompts to this folder")
    x.add_argument("--live", action="store_true", help="send paid requests for responses not in the cache")
    x.add_argument("--allow-large", action="store_true", help=f"allow more than {config.LLM_MAX_SELECTED} articles")
    x.add_argument("--allow-cost", action="store_true", help=f"allow an estimate above {config.LLM_MAX_COST_USD} USD")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.cmd == "build":
        m = build.build(args.gold_dir, args.out_dir)
        print(json.dumps({"run": str(runs.run_dir(args.out_dir, m["run_id"])), "checks": m["checks"],
                          "stats": m["stats"]}, indent=2, ensure_ascii=False, default=str))
        return
    if args.cmd == "extract":
        from trade_risk_processor.event_data import extractrun

        ids = args.ids.split(",") if args.ids else None
        if args.dry_run:
            out = extractrun.dry_run(args.select, ids, dump_dir=args.dump)
        else:
            m = extractrun.run(args.select, ids, allow_live=args.live, allow_large=args.allow_large,
                               allow_cost=args.allow_cost)
            out = {"run": str(runs.run_dir(config.LLM_OUT_DIR, m["run_id"])), "kept": m["kept"],
                   "cost_this_run_usd": m["cost_this_run_usd"], "stats": m["stats"]}
        print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
        return
    from trade_risk_processor.event_data import textrun

    m = textrun.run(args.select, args.limit, args.ids.split(",") if args.ids else None, args.retry, args.allow_large,
                    offline=args.offline)
    print(json.dumps({"run": str(runs.run_dir(config.TEXT_OUT_DIR, m["run_id"])), "kept": m["kept"],
                      "http_requests": m["http_requests"], "stats": m["stats"]}, indent=2, ensure_ascii=False,
                     default=str))


if __name__ == "__main__":
    main()

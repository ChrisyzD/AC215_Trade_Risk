"""python -m trade_risk_processor.event_data.cli build [--gold-dir DIR] [--out-dir DIR]
python -m trade_risk_processor.event_data.cli fulltext [--select pilot|ids] [--limit N] [--ids A,B] [--retry POLICY]
    [--offline]

build: the offline event dataset from the committed gold files, into <out-dir>/runs/<run_id>/, selected in
<out-dir>/CURRENT.json (default: $PROCESSOR_DATA_DIR/events/event_gold). Local files only.

fulltext: fetch, extract, clean and chunk the selected articles of the selected dataset run into
$PROCESSOR_DATA_DIR/events/fulltext/runs/<run_id>/ (needs `uv sync --group fulltext`). Reads public web pages,
politely (robots.txt, per-host delay); never more than config.MAX_SELECTED articles without --allow-large.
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
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.cmd == "build":
        m = build.build(args.gold_dir, args.out_dir)
        print(json.dumps({"run": str(runs.run_dir(args.out_dir, m["run_id"])), "checks": m["checks"],
                          "stats": m["stats"]}, indent=2, ensure_ascii=False, default=str))
        return
    from trade_risk_processor.event_data import textrun

    m = textrun.run(args.select, args.limit, args.ids.split(",") if args.ids else None, args.retry, args.allow_large,
                    offline=args.offline)
    print(json.dumps({"run": str(runs.run_dir(config.TEXT_OUT_DIR, m["run_id"])), "kept": m["kept"],
                      "http_requests": m["http_requests"], "stats": m["stats"]}, indent=2, ensure_ascii=False,
                     default=str))


if __name__ == "__main__":
    main()

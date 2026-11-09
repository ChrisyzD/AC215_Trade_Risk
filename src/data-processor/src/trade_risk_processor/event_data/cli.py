"""python -m trade_risk_processor.event_data.cli build [--gold-dir DIR] [--out-dir DIR]

Builds the offline event dataset from the committed gold files into <out-dir>/runs/<run_id>/ and selects it in
<out-dir>/CURRENT.json (default: $PROCESSOR_DATA_DIR/events/event_gold). Reads local files only: no network, no API.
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
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    m = build.build(args.gold_dir, args.out_dir)
    print(json.dumps({"run": str(runs.run_dir(args.out_dir, m["run_id"])), "checks": m["checks"],
                      "stats": m["stats"]}, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()

"""Evaluation protocol v1. Offline: no network, no model call.

python -m trade_risk_processor.event_protocol.cli plan      build every table in memory and print checks and stats
python -m trade_risk_processor.event_protocol.cli build     publish a run under $PROCESSOR_DATA_DIR/events/eval_protocol
                                                            (keeps the selected run when nothing changed)
python -m trade_risk_processor.event_protocol.cli verify [--run-id ID]
                                                            check a published run and rebuild it byte for byte
"""

import argparse
import json
import logging
import sys
from pathlib import Path

from trade_risk_processor import config as proc
from trade_risk_processor.event_protocol import build


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="event-protocol", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["plan", "build", "verify"])
    ap.add_argument("--data-dir", type=Path, default=proc.DATA_DIR)
    ap.add_argument("--run-id")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if a.command == "plan":
        r = build.make(a.data_dir)
        out = {"checks": r["checks"], "stats": r["stats"]}
        ok = all(r["checks"].values())
    elif a.command == "build":
        m, new = build.build(a.data_dir)
        out = {"run_id": m["run_id"], "new": new, "outputs": m["outputs"]}
        ok = True
    else:
        out = build.verify(a.data_dir, a.run_id)
        ok = out["checks_passed"] and all(out["rebuild_identical"].values()) and all(out["sources_pinned"].values())
    print(json.dumps(out, indent=2, default=str))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

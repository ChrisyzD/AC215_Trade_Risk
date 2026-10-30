"""Entry point: uv run processor {process START END | index START END | query START END TEXT [-k N]}

Every step names the snapshot by its window, so all three agree on which data version they use."""

import argparse
import json
import logging
import re

from trade_risk_processor.legacy_rag import process, steps


def _ts(s: str) -> str:
    if not re.fullmatch(r"\d{14}", s):
        raise argparse.ArgumentTypeError(f"expected YYYYMMDDHHMMSS, got {s!r}")
    return s


def main() -> None:
    p = argparse.ArgumentParser(description="Turn collected GKG batches into a searchable Chroma collection.")
    sub = p.add_subparsers(dest="step", required=True)
    for name, help_ in [("process", "clean Parquet -> trade docs + chunks"),
                        ("index", "embed chunks -> Chroma"),
                        ("query", "top-k chunks for a question")]:
        s = sub.add_parser(name, help=help_)
        s.add_argument("start", type=_ts)
        s.add_argument("end", type=_ts)
        if name == "query":
            s.add_argument("text")
            s.add_argument("-k", type=int, default=5)
    args = p.parse_args()
    if args.start > args.end:
        p.error(f"START {args.start} is after END {args.end}")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    snapshot = process.snapshot_id(args.start, args.end)
    if args.step == "process":
        result = steps.run_process(args.start, args.end)
    elif args.step == "index":
        result = steps.run_index(snapshot)
    else:
        result = steps.run_query(snapshot, args.text, args.k)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

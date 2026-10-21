"""Rebuild seed/events.jsonl from a local baseline run.

    uv run python scripts/build_seed.py \
        --alerts ../rag-baseline/data/baseline/alerts/2026-10-18/run1.json \
        --candidates ../rag-baseline/data/baseline/candidates.parquet

The inputs are gitignored and exist only where the baseline ran; the output is committed, so
nobody else needs them. A fixed --built-at keeps the output byte-identical across rebuilds.
"""

import argparse
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from trade_risk_api import seedbuild

HERE = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--alerts", type=Path,
                    default=HERE.parent / "rag-baseline/data/baseline/alerts/2026-10-18/run1.json")
    ap.add_argument("--candidates", type=Path,
                    default=HERE.parent / "rag-baseline/data/baseline/candidates.parquet")
    ap.add_argument("--out", type=Path, default=HERE / "seed/events.jsonl")
    ap.add_argument("--built-at", default=seedbuild.DEFAULT_BUILT_AT.isoformat())
    args = ap.parse_args()

    if not args.alerts.exists():
        print(f"baseline alerts not found: {args.alerts}\n"
              "Run the baseline first (src/rag-baseline: `baseline run`), or pass --alerts.", file=sys.stderr)
        return 1
    if not args.candidates.exists():
        print(f"note: {args.candidates} not found, evidence will have no titles", file=sys.stderr)

    events = seedbuild.build(args.alerts, args.candidates, datetime.fromisoformat(args.built_at))
    seedbuild.write_jsonl(events, args.out)
    kinds = Counter(e.provenance.kind for e in events)
    print(f"wrote {len(events)} events to {args.out} "
          f"({kinds['baseline']} from the baseline, {kinds['synthetic']} synthetic settled)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

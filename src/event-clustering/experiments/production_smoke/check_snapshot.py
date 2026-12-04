"""Independently check a published snapshot; optionally compare assignments with a host/container run."""

import argparse
import json
from pathlib import Path

import pandas as pd

from trade_risk_event_clustering import io, snapshot


def check(home: Path, compare: Path | None = None) -> dict:
    run, m = io.current(home)
    snapshot.validate(run, m)
    A = pd.read_parquet(run / "assignments.parquet")
    report = {"run": str(run), "mentions": len(A), "clusters": m["clusters"],
              "new_api_usd": m["cost"]["new_api_usd"], "complete_window": m["complete_window"],
              "runtime": m["runtime"], "source_sha256": m["source_sha256"]}
    if compare:
        other, _ = io.current(compare)
        B = pd.read_parquet(other / "assignments.parquet")
        if A.set_index("mention_id").cluster_id.to_dict() != B.set_index("mention_id").cluster_id.to_dict():
            raise ValueError("mention-to-cluster mappings differ")
        report["comparison_assignments_equal"] = True
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("home", type=Path)
    p.add_argument("--compare", type=Path)
    a = p.parse_args()
    print(json.dumps(check(a.home, a.compare), indent=2))


if __name__ == "__main__":
    main()

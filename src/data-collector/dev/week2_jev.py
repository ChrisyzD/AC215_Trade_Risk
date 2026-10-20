"""Frozen config (v3: rewritten questions + URL words) on the out-of-time week sample, run twice.

Nothing is tuned here. Run 2 is identical to run 1 and only measures how often Jev changes its answer.

    set -a; source ../../.env; set +a
    uv run python dev/week2_jev.py
Output: data/dev/gold2/jev_v3_run1.parquet, jev_v3_run2.parquet
"""

import asyncio
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from gold_jev_variants import Q_NEW, build, row, run  # noqa: E402
from week2_sample import names  # noqa: E402

DIR = Path("data/dev/gold2")


def main() -> None:
    S = pd.read_parquet(DIR / "sample.parquet")
    items = pd.DataFrame({"id": S["id"], "title": S["title"], "source": S["SourceCommonName"],
                          "url": S["DocumentIdentifier"],
                          "locations": [names(v, loc=True) for v in S["Locations"]],
                          "organizations": [names(v) for v in S["Organizations"]]})
    states = [build("v3", r) for _, r in items.iterrows()]
    for k in (1, 2):
        t0 = time.perf_counter()
        res = asyncio.run(run(states, Q_NEW, 50))
        out = pd.DataFrame([row(g, r, True) for g, r in zip(items["id"], res)])
        out.to_parquet(DIR / f"jev_v3_run{k}.parquet", index=False)
        print(f"run {k}: {len(out)} in {time.perf_counter() - t0:.0f}s, failed {int(out['error'].notna().sum())}")


if __name__ == "__main__":
    main()

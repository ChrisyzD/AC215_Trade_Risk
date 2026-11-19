"""Choose the 10 adjudication-queue rows for blind second review.

Deterministic (random.Random(215)) and independent of any prefilled suggestion: it reads only
data/registry/adjudication_queue.csv.

Allocation: the 4 largest reasons get 1 row each; the remaining 6 are spread over all reasons
in proportion to their row counts (largest-remainder method, ties broken by reason name).
Within each reason, rows are drawn with rng.sample over rows sorted by (document_number, reason).

Run from the repo root:  python3 src/measure-registry/adjudication/select_blind.py
"""

from __future__ import annotations

import math
import random
from fractions import Fraction
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
QUEUE = HERE.parent / "data" / "registry" / "adjudication_queue.csv"
SEED = 215
N_TOTAL = 10
N_GUARANTEED_REASONS = 4


def allocate(counts: pd.Series) -> dict[str, int]:
    counts = counts.sort_index()
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    quota = {reason: 0 for reason in counts.index}
    for reason, _ in ranked[:N_GUARANTEED_REASONS]:
        quota[reason] = 1
    remaining = N_TOTAL - sum(quota.values())
    total = counts.sum()
    shares = {r: Fraction(remaining * int(n), int(total)) for r, n in counts.items()}  # exact: no float ties
    for r, s in shares.items():
        quota[r] += math.floor(s)
    left = N_TOTAL - sum(quota.values())
    by_remainder = sorted(shares, key=lambda r: (-(shares[r] - math.floor(shares[r])), r))
    for r in by_remainder[:left]:
        quota[r] += 1
    for r in quota:  # never ask for more rows than a reason has
        quota[r] = min(quota[r], int(counts[r]))
    assert sum(quota.values()) == N_TOTAL, quota
    return quota


def select(queue: pd.DataFrame) -> pd.DataFrame:
    rng = random.Random(SEED)
    quota = allocate(queue["reason"].value_counts())
    picked = []
    for reason in sorted(quota):
        k = quota[reason]
        if k == 0:
            continue
        pool = queue[queue["reason"] == reason].sort_values(["document_number", "reason"])
        idx = rng.sample(list(pool.index), k)
        picked.extend(sorted(idx))
    return queue.loc[sorted(picked)]


def main() -> None:
    queue = pd.read_csv(QUEUE, dtype=str)
    chosen = select(queue)
    print(f"quota: {allocate(queue['reason'].value_counts())}")
    print(chosen[["candidate_id", "document_number", "publication_date", "reason"]].to_string())


if __name__ == "__main__":
    main()

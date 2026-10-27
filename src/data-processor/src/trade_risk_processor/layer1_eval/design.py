"""Which frame rows Jev is asked on, and with what inclusion probability.

Two strata, set by the baseline coarse rule (ours_rule | cqiao | disruption_kw) on the frame:
  coarse    every row the coarse rule keeps, pi = 1 (these are the rows Jev already sees in the cascade)
  dropped   a simple random sample of n of the N rows it drops, pi = n / N

No finer stratification: nothing measured yet says where in the dropped rows Jev positives concentrate, and equal
probabilities keep every weight the same within a stratum. Any layer-1 method is scored with these weights.
"""

import numpy as np
import pandas as pd

from trade_risk_processor.layer1_eval import rules


def draw(f: pd.DataFrame, n_dropped: int, seed: int) -> tuple[pd.DataFrame, dict]:
    """f: frame with rules.COMPONENT_COLUMNS, indexed by row_id."""
    keep = rules.coarse(f)
    dropped = keep.index[~keep]
    n = min(n_dropped, len(dropped))
    rng = np.random.default_rng(seed)
    sample = np.sort(rng.choice(dropped.to_numpy(), size=n, replace=False))
    D = pd.concat([
        pd.DataFrame({"row_id": keep.index[keep], "stratum": "coarse", "pi": 1.0}),
        pd.DataFrame({"row_id": sample, "stratum": "dropped", "pi": n / len(dropped)}),
    ], ignore_index=True)
    D["weight"] = 1.0 / D["pi"]
    info = {"kind": "design", "rows": len(D), "N_frame": len(f), "N_coarse": int(keep.sum()),
            "N_dropped": len(dropped), "n_dropped": n, "pi_dropped": n / len(dropped), "seed": seed,
            "strata": "coarse (pi=1) / dropped (simple random sample)"}
    return D, info

"""Layer-2 statistics on layer 1's pass set.

Recall-type quantities are ratios of weighted sums over the labelled rows, on one `layer1_eval.metrics.Positives`
whose positives are every row a statistic can touch (labelled rows that pass layer 1, plus every relevant English row
for the end-to-end denominator). Its bootstrap draws depend on those rows only, so every set and every threshold is
scored on the same replicates and differences are paired. Retention comes from a sample of the pass set, post-
stratified to the exact size of each region, with its own stratified draws.
"""

import numpy as np
import pandas as pd

from trade_risk_processor.layer1_eval import metrics as m1

Positives = m1.Positives
ci = m1.ci
cp_interval = m1.cp_interval


def _clean(s) -> np.ndarray:
    s = np.asarray(s, dtype=float)
    return np.where(np.isnan(s), -np.inf, s)


class Retention:
    """Kept share of one week's pass set at a threshold, from sampled rows with region, n_h and N_h. A region whose
    whole population is in the sample (n_h == N_h) is exact and is not resampled."""

    def __init__(self, S: pd.DataFrame, N: int, n_boot: int, seed: int):
        self.S = S.reset_index(drop=True)
        self.N = int(N)
        self.strata = []
        for region, g in self.S.groupby("region", sort=True):
            self.strata.append((region, g.index.to_numpy(), int(g["N_h"].iloc[0]), int(g["n_h"].iloc[0])))
        rng = np.random.default_rng(seed)
        self.draws = []
        for _ in range(n_boot):
            self.draws.append([idx if n == N_h else rng.choice(idx, size=len(idx)) for _, idx, N_h, n in self.strata])

    def kept(self, s, t: float) -> float:
        s = _clean(s)
        return float(sum(N_h * (s[idx] >= t).mean() for _, idx, N_h, _ in self.strata if len(idx)))

    def share(self, s, t: float) -> float:
        return self.kept(s, t) / self.N if self.N else float("nan")

    def se_share(self, s, t: float) -> float:
        """Sampling standard error of the share (finite-population corrected per region)."""
        s = _clean(s)
        var = 0.0
        for _, idx, N_h, n in self.strata:
            if not len(idx) or n == N_h:
                continue
            p = (s[idx] >= t).mean()
            var += (N_h / self.N) ** 2 * p * (1 - p) / n * (1 - n / N_h)
        return float(np.sqrt(var))

    def boot_kept(self, s, t) -> np.ndarray:
        """Kept count per replicate; t is one threshold or one per replicate (paired with a label draw)."""
        s = _clean(s)
        ts = np.broadcast_to(np.asarray(t, dtype=float), (len(self.draws),))
        out = np.empty(len(self.draws))
        for b, parts in enumerate(self.draws):
            out[b] = sum(N_h * (s[idx] >= ts[b]).mean() for (_, _, N_h, _), idx in zip(self.strata, parts) if len(idx))
        return out


def ratio(P: Positives, num: np.ndarray, den: np.ndarray, kept: np.ndarray) -> float:
    """sum(w · num · kept) / sum(w · den) over the positives."""
    d = (P.w * den).sum()
    return float((P.w * num * kept).sum() / d) if d else float("nan")


def boot_ratio(P: Positives, num: np.ndarray, den: np.ndarray, kept: np.ndarray) -> np.ndarray:
    out = np.empty(P.n_boot)
    for b, idx in enumerate(P.draws):
        w = P.w[idx]
        d = (w * den[idx]).sum()
        out[b] = (w * num[idx] * kept[idx]).sum() / d if d else np.nan
    return out


def total(P: Positives, mask: np.ndarray, kept: np.ndarray) -> float:
    return float((P.w * mask * kept).sum())


def boot_total(P: Positives, mask: np.ndarray, kept: np.ndarray) -> np.ndarray:
    return np.array([(P.w[idx] * mask[idx] * kept[idx]).sum() for idx in P.draws])


def threshold_at(P: Positives, mask: np.ndarray, s: np.ndarray, target: float) -> float:
    """Largest threshold whose recall over the masked positives is >= target."""
    return m1.threshold_for(np.asarray(s, float)[mask], P.w[mask], target)


def boot_thresholds(P: Positives, mask: np.ndarray, s: np.ndarray, target: float) -> np.ndarray:
    s = np.asarray(s, float)
    out = np.empty(P.n_boot)
    for b, idx in enumerate(P.draws):
        mm = mask[idx]
        out[b] = m1.threshold_for(s[idx][mm], P.w[idx][mm], target) if mm.any() else np.inf
    return out


def kept_at(s, t: float) -> np.ndarray:
    return _clean(s) >= t


def grid(s_rel: np.ndarray, extra=()) -> np.ndarray:
    """Thresholds a curve is drawn at: every distinct score among the relevant rows (where recall changes), the 0.01
    grid, and any extra points."""
    s = np.asarray(s_rel, float)
    pts = np.concatenate([s[~np.isnan(s)], np.round(np.arange(0, 1.0001, 0.01), 2), np.asarray(extra, float)])
    return np.unique(np.round(pts, 6))


# ----- thresholds at a retention budget -------------------------------------------------------------------------
# The kept share is a step function of the threshold. Candidates are every distinct score among the retention rows
# (plus +inf); each stratum's rows are binned to those candidates once, and a replicate only re-bins its resampled
# rows with bincount: no sort per draw.

def share_candidates(scores: list) -> np.ndarray:
    """Distinct cleaned scores over every retention part, plus +inf (where nothing is kept)."""
    parts = [_clean(s) for s in scores if len(s)]
    return np.unique(np.concatenate(parts + [np.array([np.inf])]))


def binned(C: np.ndarray, s) -> np.ndarray:
    """Index of each score in the candidate grid."""
    return np.searchsorted(C, _clean(s))


def kept_curve(C: np.ndarray, inv: np.ndarray, rows: np.ndarray, N_h: int) -> np.ndarray:
    """Kept count of a stratum at every candidate threshold (>=), from the rows' bins, scaled to the stratum size."""
    if not len(rows):
        return np.zeros(len(C))
    cnt = np.bincount(inv[rows], minlength=len(C))
    return N_h * cnt[::-1].cumsum()[::-1] / len(rows)


def share_threshold(C: np.ndarray, kept: np.ndarray, N: int, target: float) -> float:
    """Smallest candidate threshold whose kept share is <= target (always exists: +inf keeps nothing)."""
    ok = kept / N <= target + 1e-12
    return float(C[int(np.argmax(ok))])


def boot_ratio_at(P: Positives, num: np.ndarray, den: np.ndarray, s, ts: np.ndarray) -> np.ndarray:
    """Per replicate: sum(w · num · [s >= ts[b]]) / sum(w · den) on the label draw b, with its own threshold."""
    s = _clean(s)
    out = np.empty(P.n_boot)
    for b, idx in enumerate(P.draws):
        w = P.w[idx]
        d = (w * den[idx]).sum()
        out[b] = (w * num[idx] * (s[idx] >= ts[b])).sum() / d if d else np.nan
    return out

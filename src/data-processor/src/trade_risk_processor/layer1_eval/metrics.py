"""Recall of a layer-1 method against a reference set of positives, weighted; pass rate counted exactly.

A reference is a weighted, stratified sample with a positive flag: design rows with Jev score >= t_ref (weight
1/pi), or labelled rows with a relevance label (weight 1/(design pi x label pi)). Horvitz-Thompson:
  recall = sum(w * positive * kept) / sum(w * positive)
Only positives enter either sum, so the bootstrap only has to redraw them: resampling n_h design rows of stratum h with
replacement lands Binomial(n_h, k_h / n_h) times on its k_h positives, each uniformly. That is the full stratified
bootstrap, without materialising n_h indices per replicate. The draws depend on the positives only, never on a method,
so every method is scored on the same replicates and differences between two methods are paired.
"""

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

B = 1000
TARGETS = (0.99, 0.995)


@dataclass
class Positives:
    """Reference positives over one or more weeks. D: sampled rows with week, row_id, stratum, weight; positive: one
    flag per row of D. Strata are (week, stratum); each stratum's sample size is its number of rows in D."""

    D: pd.DataFrame
    positive: pd.Series
    n_boot: int = B
    seed: int = 0
    P: pd.DataFrame = field(init=False)
    draws: list = field(init=False)

    def __post_init__(self):
        pos = self.mask = np.asarray(self.positive, dtype=bool)
        self.P = self.D[pos].reset_index(drop=True)
        rng = np.random.default_rng(self.seed)
        strata = []
        for (w, s), g in self.D.groupby(["week", "stratum"], sort=True):
            idx = self.P.index[(self.P["week"] == w) & (self.P["stratum"] == s)].to_numpy()
            strata.append((len(g), idx))
        self.draws = []
        for _ in range(self.n_boot):
            parts = [rng.choice(idx, size=rng.binomial(n, len(idx) / n)) for n, idx in strata if len(idx)]
            self.draws.append(np.concatenate(parts) if parts else np.array([], dtype=int))
        self.w = self.P["weight"].to_numpy()

    def total(self, mask=None) -> float:
        return float(self.w[mask].sum() if mask is not None else self.w.sum())

    def recall(self, kept: np.ndarray, mask=None) -> float:
        m = np.ones(len(self.P), bool) if mask is None else mask
        den = (self.w * m).sum()
        return float((self.w * m * kept).sum() / den) if den else float("nan")

    def boot_recall(self, kept: np.ndarray, mask=None) -> np.ndarray:
        m = np.ones(len(self.P), bool) if mask is None else mask
        out = np.empty(self.n_boot)
        for b, idx in enumerate(self.draws):
            w, mm = self.w[idx], m[idx]
            den = (w * mm).sum()
            out[b] = (w * mm * kept[idx]).sum() / den if den else np.nan
        return out

    def boot_pass_at(self, s_pos: np.ndarray, frames: list[np.ndarray], target: float) -> np.ndarray:
        """Per replicate: total pass count at the largest threshold whose recall >= target."""
        out = np.empty(self.n_boot)
        for b, idx in enumerate(self.draws):
            out[b] = pass_count(frames, threshold_for(s_pos[idx], self.w[idx], target))
        return out


def ci(x: np.ndarray) -> list[float]:
    if np.isnan(x).all():                               # no positives in any replicate
        return [float("nan"), float("nan")]
    lo, hi = np.nanpercentile(x, [2.5, 97.5])
    return [float(lo), float(hi)]


def cp_upper_zero(n: int, alpha: float = 0.05) -> float:
    """One-sided Clopper-Pearson upper bound for a proportion with 0 successes in n trials: 1 - alpha^(1/n)."""
    return 1.0 if n == 0 else float(1 - alpha ** (1 / n))


def _binom_cdf(k: int, n: int, p: float) -> float:
    if p <= 0:
        return 1.0
    if p >= 1:
        return 1.0 if k >= n else 0.0
    lp, lq = math.log(p), math.log1p(-p)
    lc = [math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq for i in range(k + 1)]
    m = max(lc)
    return min(1.0, math.exp(m) * sum(math.exp(x - m) for x in lc))


def _solve(f, target: float) -> float:
    """p in [0, 1] with f(p) = target, f decreasing in p (bisection)."""
    lo, hi = 0.0, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) > target else (lo, mid)
    return (lo + hi) / 2


def cp_interval(k: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    """Two-sided Clopper-Pearson interval for a proportion with k successes in n trials."""
    if n == 0:
        return 0.0, 1.0
    lo = 0.0 if k == 0 else _solve(lambda p: _binom_cdf(k - 1, n, p), 1 - alpha / 2)   # P(X >= k) = alpha/2
    hi = 1.0 if k == n else _solve(lambda p: _binom_cdf(k, n, p), alpha / 2)
    return lo, hi


def threshold_for(s: np.ndarray, w: np.ndarray, target: float) -> float:
    """Largest t with sum(w[s >= t]) >= target * sum(w). NaN scores never pass."""
    s = np.where(np.isnan(s), -np.inf, s)
    order = np.argsort(-s, kind="stable")
    cum = np.cumsum(w[order])
    if not len(cum) or cum[-1] <= 0:
        return np.inf
    j = int(np.searchsorted(cum, target * cum[-1] - 1e-9))
    return float(s[order][min(j, len(s) - 1)])


def pass_count(frames: list[np.ndarray], t: float) -> int:
    """frames: each week's method scores, sorted ascending, NaN as -inf."""
    return int(sum(len(a) - np.searchsorted(a, t, side="left") for a in frames))


def curve(s_pos: np.ndarray, w: np.ndarray, frames: list[np.ndarray]) -> pd.DataFrame:
    """Pass count and recall at every threshold where recall changes (each distinct positive score)."""
    s = np.where(np.isnan(s_pos), -np.inf, s_pos)
    order = np.argsort(-s, kind="stable")
    ss, cum = s[order], np.cumsum(w[order]) / w.sum()
    last = np.r_[ss[1:] != ss[:-1], True]               # last row of each tie group carries the recall
    t = ss[last]
    return pd.DataFrame({"threshold": t, "recall": cum[last], "pass": [pass_count(frames, x) for x in t]})

"""Clustering over L2-normalised vectors: online (best or mean link, in stream order) and average-linkage. Pure functions.

A cluster label is the position of its first member. `same_article`: never put two mentions of one article together (a setting
chosen on validation, never a rule of one method)."""

from collections.abc import Sequence

import numpy as np


def stream_order(crawl_time: Sequence[str], article_id: Sequence[str], index: Sequence[int]) -> list[int]:
    return sorted(range(len(article_id)), key=lambda i: (crawl_time[i], article_id[i], index[i]))


def online(X: np.ndarray, order: Sequence[int], article_id: Sequence[str], threshold: float, link: str = "best", k: int = 10,
           same_article: bool = True) -> list[int]:
    """Each mention joins the cluster of its best earlier neighbour (best link) or of the best mean over its k neighbours (mean
    link) at or above the threshold, else it starts one. Returns a label per row."""
    if link not in ("best", "mean"):
        raise ValueError(link)
    S, lab, members = X @ X.T, {}, {}
    for pos, i in enumerate(order):
        top = sorted(order[:pos], key=lambda j: (-S[i, j], j))[:k]
        blocked = lambda c: same_article and any(article_id[m] == article_id[i] for m in members[c])  # noqa: E731
        choice, best = None, -2.0
        if link == "best":
            choice = next((lab[j] for j in top if not blocked(lab[j]) and S[i, j] >= threshold), None)
        else:
            for c in dict.fromkeys(lab[j] for j in top):
                v = float(np.mean([S[i, j] for j in top if lab[j] == c]))
                if not blocked(c) and v >= threshold and v > best:
                    choice, best = c, v
        if choice is None:
            choice = i
            members[choice] = []
        lab[i] = choice
        members[choice].append(i)
    return [lab[i] for i in range(len(article_id))]


def average_linkage(X: np.ndarray, article_id: Sequence[str], threshold: float, same_article: bool = False) -> list[int]:
    """Agglomerative, mean cosine between clusters, merged while the best is at or above the threshold."""
    n = len(article_id)
    S = (X @ X.T).astype(np.float64)
    np.fill_diagonal(S, -np.inf)
    if same_article:
        a = np.asarray(article_id)
        S[a[:, None] == a[None, :]] = -np.inf
    size, lab = np.ones(n), np.arange(n)
    while n > 1:
        i, j = divmod(int(np.argmax(S)), len(S))
        if not S[i, j] >= threshold:
            break
        i, j = min(i, j), max(i, j)
        blocked = np.isinf(S[i]) | np.isinf(S[j])
        row = (size[i] * np.where(np.isinf(S[i]), 0, S[i]) + size[j] * np.where(np.isinf(S[j]), 0, S[j])) / (size[i] + size[j])
        row[blocked] = -np.inf
        S[i], S[:, i] = row, row
        S[j], S[:, j] = -np.inf, -np.inf
        S[i, i] = -np.inf
        size[i] += size[j]
        lab[lab == j] = i
    return [int(x) for x in lab]


def names(ids: Sequence[str], labels: Sequence[int]) -> dict[str, str]:
    """mention id -> a cluster id that depends only on the members."""
    import hashlib
    g: dict[int, list[str]] = {}
    for m, c in zip(ids, labels, strict=True):
        g.setdefault(c, []).append(m)
    out = {}
    for ms in g.values():
        cid = "ev-" + hashlib.sha256("\n".join(sorted(ms)).encode()).hexdigest()[:12]
        out |= dict.fromkeys(ms, cid)
    return out

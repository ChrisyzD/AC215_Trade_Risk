"""As-of-aware retrieval.

``search`` takes ``as_of`` as a required argument and applies the point-in-time mask
*before* scoring. That ordering is the whole safety property: there is no code path that
scores a document which was not yet visible, and no default that lets a caller forget.
"""

import logging
from datetime import date, datetime
from functools import lru_cache

import numpy as np
import pandas as pd

from trade_risk_baseline import config, corpus, embed, pit

log = logging.getLogger(__name__)


class Index:
    """Candidates, their vectors, and the metadata needed to filter by time."""

    def __init__(self, candidates: pd.DataFrame, index: pd.DataFrame):
        merged = index.merge(
            candidates.drop(columns=["crawl_time"]), on="GKGRECORDID", how="inner"
        )
        self.meta = merged.drop(columns=["vector"]).reset_index(drop=True)
        self.matrix = np.vstack(merged["vector"].to_numpy()).astype("float32", copy=False) \
            if not merged.empty else np.zeros((0, config.EMBED_DIM), dtype="float32")

    def __len__(self) -> int:
        return len(self.meta)


@lru_cache(maxsize=1)
def default_index() -> Index:
    return Index(corpus.load(), embed.load())


def search(
    query: str,
    as_of: str | date | datetime,
    lookback_days: int = config.DEFAULT_LOOKBACK_DAYS,
    index: Index | None = None,
    top_k: int | None = None,
    query_vector: np.ndarray | None = None,
) -> pd.DataFrame:
    """Top-k documents visible at ``as_of``, most similar first.

    ``as_of`` has no default on purpose.
    """
    index = index if index is not None else default_index()
    top_k = top_k or config.TOP_K

    if len(index) == 0:
        return index.meta.assign(score=pd.Series(dtype="float32"))

    mask = pit.available_mask(index.meta, as_of, lookback_days).to_numpy()
    if not mask.any():
        log.warning("no documents visible at %s with %d-day lookback", as_of, lookback_days)
        return index.meta.iloc[:0].assign(score=pd.Series(dtype="float32"))

    vector = query_vector if query_vector is not None else embed.encode_query(query)
    scores = index.matrix[mask] @ vector

    rows = index.meta.loc[mask].copy()
    rows["score"] = scores
    rows = rows.sort_values("score", ascending=False, kind="stable").head(top_k)
    return rows.reset_index(drop=True)


def dedupe_for_prompt(hits: pd.DataFrame, limit: int | None = None) -> pd.DataFrame:
    """Drop repeat URLs, then cut to what fits in a prompt."""
    limit = limit or config.MAX_DOCS_IN_PROMPT
    return hits.drop_duplicates(subset=["DocumentIdentifier"], keep="first").head(limit)

"""Local embedding index. No API calls, so rebuilding costs nothing but time.

``bge-*-en-v1.5`` is asymmetric: queries carry an instruction prefix, documents do not.
Getting that backwards quietly degrades retrieval, so the two paths are separate functions.
Vectors are L2-normalised at encode time, which makes cosine similarity a plain dot product.
"""

import logging
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_baseline import config

log = logging.getLogger(__name__)

_model = None


def resolve_device(name: str | None = None) -> str:
    name = name or config.EMBED_DEVICE
    if name != "auto":
        return name
    try:
        import torch
    except ImportError:
        return "cpu"
    return "cuda" if torch.cuda.is_available() else "cpu"


def get_model():
    """Load the sentence-transformers model once per process."""
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer

        device = resolve_device()
        log.info("loading %s (revision=%s) on %s", config.EMBED_MODEL, config.EMBED_REVISION, device)
        _model = SentenceTransformer(
            config.EMBED_MODEL, revision=config.EMBED_REVISION, device=device
        )
    return _model


def encode_documents(texts: list[str]) -> np.ndarray:
    """Encode corpus cards. No instruction prefix -- that is the query side's job."""
    if not texts:
        return np.zeros((0, config.EMBED_DIM), dtype="float32")
    vectors = get_model().encode(
        texts,
        batch_size=config.EMBED_BATCH,
        normalize_embeddings=True,
        show_progress_bar=len(texts) > 2000,
        convert_to_numpy=True,
    )
    return np.asarray(vectors, dtype="float32")


def encode_query(text: str) -> np.ndarray:
    """Encode one query, with the model's retrieval instruction prefix."""
    vector = get_model().encode(
        config.QUERY_PREFIX + text, normalize_embeddings=True, convert_to_numpy=True
    )
    return np.asarray(vector, dtype="float32")


def build(candidates: pd.DataFrame, existing: pd.DataFrame | None = None) -> pd.DataFrame:
    """Embed every card not already in ``existing``; return the full index."""
    done = set(existing["GKGRECORDID"]) if existing is not None and not existing.empty else set()
    todo = candidates.loc[~candidates["GKGRECORDID"].isin(done)]
    log.info("index: %d cached, %d to encode", len(done), len(todo))

    if todo.empty:
        return existing if existing is not None else empty_index()

    vectors = encode_documents(todo["card"].tolist())
    fresh = pd.DataFrame({
        "GKGRECORDID": todo["GKGRECORDID"].to_numpy(),
        "crawl_time": todo["crawl_time"].to_numpy(),
        "vector": list(vectors),
    })
    if existing is None or existing.empty:
        return fresh.reset_index(drop=True)
    return pd.concat([existing, fresh], ignore_index=True)


def empty_index() -> pd.DataFrame:
    return pd.DataFrame({"GKGRECORDID": [], "crawl_time": [], "vector": []})


def save(index: pd.DataFrame, path: Path | None = None) -> Path:
    path = path or config.INDEX_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    index.to_parquet(path, index=False)
    return path


def load(path: Path | None = None) -> pd.DataFrame:
    path = path or config.INDEX_PATH
    if not path.exists():
        return empty_index()
    return pd.read_parquet(path)


def as_matrix(index: pd.DataFrame) -> np.ndarray:
    """The index's vectors as one contiguous (n, dim) float32 array."""
    if index.empty:
        return np.zeros((0, config.EMBED_DIM), dtype="float32")
    return np.vstack(index["vector"].to_numpy()).astype("float32", copy=False)

"""Text -> vectors. One wrapper so index and query always use the same model."""

import functools

from trade_risk_processor.legacy_rag import config


@functools.cache
def _model(name: str):
    from fastembed import TextEmbedding  # slow import; only steps that embed pay for it
    return TextEmbedding(model_name=name, cache_dir=config.MODEL_CACHE)


def embed(texts: list[str], model: str = config.EMBEDDING_MODEL) -> list[list[float]]:
    return [v.tolist() for v in _model(model).embed(texts, batch_size=config.EMBED_BATCH)]


def collection_name(snapshot: str, model: str = config.EMBEDDING_MODEL) -> str:
    """Chroma collection for one snapshot embedded with one model, e.g. gkg-...-all-minilm-l6-v2."""
    return f"{snapshot}-{model.rsplit('/', 1)[-1].lower()}"

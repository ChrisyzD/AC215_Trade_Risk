"""Pretrained and fine-tuned encoders (sentence-transformers; optional dependency group `encoder`)."""

import hashlib
import json
from pathlib import Path

BASE = {"name": "BAAI/bge-small-en-v1.5", "revision": "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"}
VARIANTS = ("desc", "desc_title")
MAX_LENGTH = 256


def text(m: dict, variant: str) -> str:
    if variant not in VARIANTS:
        raise ValueError(variant)
    return m["description"] if variant == "desc" else f"{m['description']} | {m['title']}"


def load(checkpoint: str | None = None, *, model_name: str | None = None, revision: str | None = None):
    """The pinned BGE-small, or a fine-tuned folder. No query prefix: mentions are compared with each other."""
    from sentence_transformers import SentenceTransformer
    m = SentenceTransformer(checkpoint, device="cpu") if checkpoint else \
        SentenceTransformer(model_name or BASE["name"], revision=revision or BASE["revision"], device="cpu")
    m.max_seq_length = MAX_LENGTH
    return m




def fingerprint(checkpoint: str | None) -> str:
    if not checkpoint:
        return f"{BASE['name']}@{BASE['revision']}"
    h = hashlib.sha256()
    root = Path(checkpoint)
    reports = {"metadata.json", "training.json", "bge.json", "finetuned_bge.json"}
    for f in sorted(root.rglob("*")):
        rel = f.relative_to(root).as_posix()
        if f.is_file() and rel not in reports:
            h.update(rel.encode() + b"\0")
            with f.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    h.update(block)
    return h.hexdigest()[:16]


def embed(model, M: list[dict], variant: str, batch: int = 64):
    return model.encode([text(m, variant) for m in M], batch_size=batch, normalize_embeddings=True, convert_to_numpy=True)


def save_vectors(path: Path, M: list[dict], X, info: dict) -> None:
    import numpy as np
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, ids=np.array([m["mention_id"] for m in M]), vectors=X.astype("float32"))
    from trade_risk_event_clustering.io import sha256

    path.with_suffix(".json").write_text(json.dumps(
        info | {"rows": len(M), "dim": int(X.shape[1]), "vectors_sha256": sha256(path)}, indent=1))

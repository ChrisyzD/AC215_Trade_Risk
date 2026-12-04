"""One text representation and one vector cache for pretrained and fine-tuned BGE.

`text` returns exactly what `encoder.text` returns (`desc`: the description; `desc_title`: "description | title"), so existing
vectors stay valid. The vector cache key covers the representation spec version, the encoder or checkpoint identity, the text
variant, the maximum length and a hash of every text, so a changed encoder, checkpoint or mention text can never reuse stale
vectors."""

import hashlib
import json
import time
from pathlib import Path

from trade_risk_event_clustering import encoder

SPEC_VERSION = "mention-text-v1"


def text(m: dict, variant: str) -> str:
    if variant not in encoder.VARIANTS:
        raise ValueError(variant)
    if variant == "desc_title" and not m.get("title"):
        raise ValueError(f"mention {m.get('mention_id')!r} has no title for variant desc_title")
    return encoder.text(m, variant)


def text_sha256(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def cache_key(identity: str, variant: str, M: list[dict], max_length: int = encoder.MAX_LENGTH) -> str:
    """Hash over spec version, encoder identity, variant, max length and the ordered (id, text hash) pairs."""
    body = [SPEC_VERSION, identity, variant, max_length, [[m["mention_id"], text_sha256(text(m, variant))] for m in M]]
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def vectors(model, M: list[dict], variant: str, identity: str, cache: Path | None = None, batch: int = 64, load=None, info: dict | None = None):
    """Normalised vectors for M. `identity` is `encoder.fingerprint(checkpoint)`; `model` may be None on a cache hit, or when `load` (a zero-argument model loader) is given."""
    import numpy as np
    key = cache_key(identity, variant, M)
    f = Path(cache) / f"{key}.npz" if cache else None
    if f and f.exists():
        z = np.load(f)
        if list(z["ids"]) == [m["mention_id"] for m in M]:
            if info is not None:
                meta = json.loads(f.with_suffix(".json").read_text()) if f.with_suffix(".json").exists() else {}
                info |= {"cache_hit": True, "seconds": 0.0, "key": key, "original_seconds": meta.get("embed_seconds")}
            return z["vectors"]
    if model is None and load is not None:
        model = load()                                   # loaded only on a cache miss
    if model is None:
        raise LookupError(f"no cached vectors for key {key[:12]} and no model given")
    t = time.time()
    X = encoder.embed(model, M, variant, batch)
    seconds = round(time.time() - t, 3)
    if info is not None:
        info |= {"cache_hit": False, "seconds": seconds, "key": key, "original_seconds": seconds}
    if f:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp.npz")
        np.savez(tmp, ids=np.array([m["mention_id"] for m in M]), vectors=X.astype("float32"))
        tmp.replace(f)
        f.with_suffix(".json").write_text(json.dumps({"spec_version": SPEC_VERSION, "encoder": identity, "variant": variant,
                                                      "rows": len(M), "key": key, "embed_seconds": seconds}, indent=1))
    return X

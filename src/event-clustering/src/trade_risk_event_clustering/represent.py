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


def store_path(cache: Path, identity: str, variant: str, max_length: int = encoder.MAX_LENGTH) -> Path:
    """The per-mention vector store of one (spec version, encoder identity, variant, max length)."""
    k = hashlib.sha256(json.dumps([SPEC_VERSION, identity, variant, max_length]).encode()).hexdigest()[:16]
    return Path(cache) / f"mentions-{k}.npz"


def _read_store(f: Path) -> dict:
    """text hash -> vector. A missing, unreadable or inconsistent store is an empty one: the texts are embedded again."""
    import numpy as np
    if not f.exists():
        return {}
    try:
        with np.load(f, allow_pickle=False) as z:
            hashes, X = [str(h) for h in z["hashes"]], z["vectors"]
        if X.ndim != 2 or len(hashes) != len(X) or len(set(hashes)) != len(hashes):
            return {}
        return dict(zip(hashes, X))
    except (OSError, ValueError, KeyError):
        return {}


def vectors(model, M: list[dict], variant: str, identity: str, cache: Path | None = None, batch: int = 64, load=None, info: dict | None = None):
    """Normalised vectors for M. `identity` is `encoder.fingerprint(checkpoint)`; `model` may be None when every vector is
    cached, or when `load` (a zero-argument model loader) is given.

    With a cache folder the vectors are kept per mention text (key: spec version, encoder identity, variant, max length,
    SHA-256 of the text), not per window. A window that moved by an hour embeds only the mentions it did not hold
    before; the whole-window key this replaces missed on every change and embedded every mention again. The store
    keeps exactly the current window's texts, so it does not grow. `info` records `cache_hit` (nothing embedded),
    `embedded` and `reused` counts, and the window `key` (provenance only)."""
    import numpy as np
    key = cache_key(identity, variant, M)
    texts = [text(m, variant) for m in M]
    hashes = [text_sha256(t) for t in texts]
    f = store_path(cache, identity, variant) if cache else None
    have = _read_store(f) if f else {}
    miss = [i for i, h in enumerate(hashes) if h not in have]
    seconds = 0.0
    if miss:
        if model is None and load is not None:
            model = load()                               # loaded only when something must be embedded
        if model is None:
            raise LookupError(f"no cached vectors for {len(miss)} of {len(M)} mentions (window key {key[:12]}) and no "
                              "model given")
        first = {}                                       # one embedding per distinct new text
        for i in miss:
            first.setdefault(hashes[i], i)
        t = time.time()
        Y = encoder.embed(model, [M[i] for i in first.values()], variant, batch).astype("float32")
        seconds = round(time.time() - t, 3)
        have = have | dict(zip(first, Y))
    X = np.stack([have[h] for h in hashes]).astype("float32") if M else np.zeros((0, 0), dtype="float32")
    if info is not None:
        info |= {"cache_hit": not miss, "seconds": seconds, "key": key, "original_seconds": seconds,
                 "embedded": len(miss), "reused": len(M) - len(miss), "store": str(f) if f else None}
    if f and (miss or len(have) != len(set(hashes))):
        keep = list(dict.fromkeys(hashes))               # exactly the current window's texts
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp.npz")
        np.savez(tmp, hashes=np.array(keep), vectors=np.stack([have[h] for h in keep]).astype("float32"))
        tmp.replace(f)
    return X

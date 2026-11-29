"""Embed the event-mention texts of embed_baseline's inputs with the rag-baseline image's local BGE-small (offline).

From the repository root (no network, no credentials, nothing written outside the inputs folder):

    docker run --rm --network none -e HF_HUB_OFFLINE=1 \
        -v "$PWD/data/dev/events/clustering/bge_small/inputs/<fingerprint>:/io" \
        -v "$PWD/src/data-processor/experiments/event_cluster:/x:ro" \
        --entrypoint python trade-risk/rag-baseline:local /x/bge_embed.py /io

Writes /io/embeddings.npz (one L2-normalised float32 matrix per text variant, rows in mentions.parquet order) and
/io/embeddings.json (model, snapshot, library versions, input and output hashes). Refuses to overwrite.
"""

import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_baseline import config, embed


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main(io: str) -> None:
    d = Path(io)
    if (d / "embeddings.npz").exists() or (d / "embeddings.json").exists():
        sys.exit("refused: embeddings already exist")
    info = json.loads((d / "inputs.json").read_text())
    T = pd.read_parquet(d / "mentions.parquet")
    if sha(d / "mentions.parquet") != info["mentions_sha256"]:
        sys.exit("mentions.parquet does not match inputs.json")
    t0 = time.perf_counter()
    model = embed.get_model()
    load_s = time.perf_counter() - t0
    mats, enc_s = {}, {}
    for v in info["variants"]:
        t1 = time.perf_counter()
        mats[v] = embed.encode_documents(T[f"text_{v}"].tolist())
        enc_s[v] = round(time.perf_counter() - t1, 4)
    np.savez(d / "embeddings.npz", **mats)
    snap = None
    try:
        snap = Path(model.model_card_data.base_model or "").name or None
    except Exception:
        pass
    import sentence_transformers
    import torch
    hub = Path(config.os.environ.get("HF_HOME", "/opt/hf")) / "hub"
    refs = hub / "models--BAAI--bge-small-en-v1.5" / "refs" / "main"
    out = {"model": config.EMBED_MODEL, "revision": config.EMBED_REVISION,
           "snapshot": refs.read_text().strip() if refs.exists() else snap,
           "dim": int(next(iter(mats.values())).shape[1]),
           "normalized": True, "query_prefix_used": False, "sentence_transformers": sentence_transformers.__version__,
           "torch": torch.__version__, "device": embed.resolve_device(), "rows": len(T),
           "variants": list(mats), "mentions_sha256": info["mentions_sha256"],
           "embeddings_sha256": sha(d / "embeddings.npz"),
           "timing_seconds": {"model_load": round(load_s, 4), "encode": enc_s}}
    (d / "embeddings.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out))


if __name__ == "__main__":
    main(sys.argv[1])

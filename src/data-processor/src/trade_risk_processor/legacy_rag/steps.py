"""The pipeline steps with their I/O: process (clean Parquet -> docs + chunks), index (chunks -> Chroma), query.

Each snapshot gets processed/<snapshot>/ with docs.parquet, chunks.parquet, manifest.json (inputs with hashes,
settings, outputs) and, after indexing, index.json. Those two JSON files are the data version record."""

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from trade_risk_processor.legacy_rag import config, embed, process

log = logging.getLogger(__name__)

# Only what build_docs uses: skipping wide columns like GCAM keeps memory low
INPUT_COLUMNS = ["GKGRECORDID", "DocumentIdentifier", "SourceCommonName", "V2Themes", "V2Locations",
                 "V2Organizations", "V2Tone", "title", "pub_time", "crawl_time", "batch_ts"]


def snapshot_dir(snapshot: str) -> Path:
    return config.PROCESSED_DIR / snapshot


def run_process(start: str, end: str) -> dict:
    """Build docs + chunks for every collected batch in [start, end]. Re-running overwrites the same snapshot."""
    snapshot = process.snapshot_id(start, end)
    inputs = sorted(p for p in config.CLEAN_DIR.glob("*.parquet") if start <= p.stem <= end)
    if not inputs:
        raise SystemExit(f"no clean batches in {config.CLEAN_DIR} between {start} and {end}; run the collector first")

    df = pd.concat([pd.read_parquet(p, columns=INPUT_COLUMNS) for p in inputs], ignore_index=True)
    docs = process.build_docs(df)
    chunks = process.chunk_docs(docs)
    log.info("%s: %d batches, %d articles -> %d trade docs -> %d chunks",
             snapshot, len(inputs), len(df), len(docs), len(chunks))

    out = snapshot_dir(snapshot)
    out.mkdir(parents=True, exist_ok=True)
    docs.to_parquet(out / "docs.parquet", index=False)
    chunks.to_parquet(out / "chunks.parquet", index=False)
    manifest = {
        "snapshot": snapshot,
        "window": {"start": start, "end": end},
        "created_at": _now(),
        "code_version": config.CODE_VERSION,
        "inputs": [{"file": str(p.relative_to(config.DATA_DIR)), "sha256": _sha256(p),
                    "rows": len(pd.read_parquet(p, columns=["GKGRECORDID"]))} for p in inputs],
        "settings": {"trade_themes": sorted(config.TRADE_THEMES), "chunk_words": config.CHUNK_WORDS,
                     "chunk_overlap": config.CHUNK_OVERLAP},
        "outputs": {name: {"rows": n, "sha256": _sha256(out / name)}
                    for name, n in [("docs.parquet", len(docs)), ("chunks.parquet", len(chunks))]},
    }
    _write_json(out / "manifest.json", manifest)
    return manifest


def run_index(snapshot: str) -> dict:
    """Embed the snapshot's chunks into its own Chroma collection. The collection is rebuilt on every run, so it
    always matches chunks.parquet exactly (no chunks left over from an earlier processing of the snapshot)."""
    out = snapshot_dir(snapshot)
    if not (out / "manifest.json").exists():
        raise SystemExit(f"no processed snapshot {snapshot} in {config.PROCESSED_DIR}; run the process step first")
    chunks = pd.read_parquet(out / "chunks.parquet")
    client, name = _client(), embed.collection_name(snapshot)
    if name in {c.name for c in client.list_collections()}:
        client.delete_collection(name)
    collection = client.create_collection(name, configuration={"hnsw": {"space": "cosine"}})

    for i in range(0, len(chunks), config.EMBED_BATCH):
        batch = chunks.iloc[i:i + config.EMBED_BATCH]
        collection.upsert(
            ids=batch["chunk_id"].tolist(),
            documents=batch["text"].tolist(),
            embeddings=embed.embed(batch["text"].tolist()),
            metadatas=[_metadata(r, snapshot) for r in batch.to_dict("records")],
        )
    log.info("indexed %d chunks into %s (collection now has %d)", len(chunks), collection.name, collection.count())

    index = {
        "snapshot": snapshot,
        "created_at": _now(),
        "code_version": config.CODE_VERSION,
        "collection": collection.name,
        "embedding_model": config.EMBEDDING_MODEL,
        "chunks": len(chunks),
        "manifest_sha256": _sha256(out / "manifest.json"),
    }
    _write_json(out / "index.json", index)
    return index


def run_query(snapshot: str, text: str, k: int) -> dict:
    """Top-k chunks for a question, nearest first. distance is cosine distance (0 = same direction)."""
    collection = _client().get_collection(embed.collection_name(snapshot))
    res = collection.query(query_embeddings=embed.embed([text]), n_results=k,
                           include=["documents", "metadatas", "distances"])
    hits = [{"rank": i + 1, "distance": round(dist, 4), "chunk_id": cid, "text": doc, **meta}
            for i, (cid, doc, meta, dist) in enumerate(zip(res["ids"][0], res["documents"][0],
                                                           res["metadatas"][0], res["distances"][0]))]
    return {"query": text, "collection": collection.name, "k": k, "results": hits}


def _client():
    import chromadb  # slow import; process does not need it
    return chromadb.HttpClient(host=config.CHROMA_HOST, port=config.CHROMA_PORT)


def _metadata(chunk: dict, snapshot: str) -> dict:
    """Chroma metadata values must be str / int / float / bool."""
    return {
        "snapshot": snapshot,
        "doc_id": chunk["doc_id"],
        "chunk_index": int(chunk["chunk_index"]),
        "url": chunk["url"],
        "source": chunk["source"] or "",
        "title": chunk["title"],
        "published": chunk["published"].isoformat(),
        "countries": chunk["countries"],
        "trade_themes": chunk["trade_themes"],
        "tone": float(chunk["tone"]),
    }


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write_json(p: Path, obj: dict) -> None:
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(p)

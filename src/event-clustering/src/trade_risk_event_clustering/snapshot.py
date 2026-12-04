"""Production snapshot tables and pre-publication validation. No research/reference imports."""

import hashlib
import json
import time
from pathlib import Path

import pandas as pd

from trade_risk_event_clustering import io

SCHEMA = "event-clustering-snapshot-v1"
ASSIGNMENTS = ("mention_id", "cluster_id", "event_key", "article_id", "story_id", "day", "event_type", "title",
               "source_name", "crawl_time", "description", "evidence", "supporting_chunk_ids", "extraction_run",
               "model", "prompt_version", "content_sha256", "mention_index", "modality", "event_date", "effective_date")
CLUSTERS = ("cluster_id", "n_mentions", "n_articles", "first_crawl_time", "last_crawl_time", "days",
            "representative_mention", "member_ids")
INPUTS = ("day", "status", "scope", "eligible_articles", "mentions", "article_status_json", "provenance_json")


def fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def tables(M: list[dict], predicted: dict, inputs: list[dict]) -> dict[str, pd.DataFrame]:
    ids = [m["mention_id"] for m in M]
    if len(set(ids)) != len(ids) or set(predicted) != set(ids):
        raise ValueError("predictions must assign every unique input mention exactly once")
    if any(not isinstance(v, str) or not v.strip() for v in predicted.values()):
        raise ValueError("empty or invalid cluster id")
    A = pd.DataFrame([{**m, "cluster_id": predicted[m["mention_id"]], "event_key": predicted[m["mention_id"]],
                       "story_id": m.get("gkg_record_id")} for m in M], columns=ASSIGNMENTS)
    rows = []
    for cid, g in A.groupby("cluster_id", sort=True):
        first = g.sort_values(["crawl_time", "article_id", "mention_index", "mention_id"], kind="stable").iloc[0]
        rows.append({"cluster_id": cid, "n_mentions": len(g), "n_articles": g.article_id.nunique(),
                     "first_crawl_time": g.crawl_time.min(), "last_crawl_time": g.crawl_time.max(),
                     "days": sorted(set(g.day)), "representative_mention": first.mention_id,
                     "member_ids": sorted(g.mention_id)})
    C = pd.DataFrame(rows, columns=CLUSTERS)
    I = pd.DataFrame([{**i, "article_status_json": json.dumps(i.get("article_status", {}), sort_keys=True),
                       "provenance_json": json.dumps(i, sort_keys=True)} for i in inputs], columns=INPUTS)
    return {"assignments.parquet": A, "clusters.parquet": C, "inputs.parquet": I}


def validate(folder: Path, m: dict) -> None:
    """Validate the serialized bytes and population before any CURRENT pointer is updated."""
    frames = {}
    for name, out in m["outputs"].items():
        if io.sha256(folder / name) != out["sha256"]:
            raise ValueError(f"{name}: hash mismatch before publication")
        frames[name] = pd.read_parquet(folder / name)
        if len(frames[name]) != out["rows"]:
            raise ValueError(f"{name}: row count mismatch before publication")
    A, C, I = (frames[n] for n in ("assignments.parquet", "clusters.parquet", "inputs.parquet"))
    if (not A.mention_id.is_unique or not C.cluster_id.is_unique or not I.day.is_unique
            or len(A) != m["n_mentions"] or len(C) != m["clusters"]):
        raise ValueError("snapshot population mismatch")
    if hashlib.sha256("\n".join(sorted(A.mention_id)).encode()).hexdigest() != m["mention_ids_sha256"]:
        raise ValueError("snapshot mention ids mismatch")
    if set(A.cluster_id) != set(C.cluster_id):
        raise ValueError("snapshot cluster ids mismatch")
    for c in C.itertuples():
        g = A[A.cluster_id.eq(c.cluster_id)]
        if set(c.member_ids) != set(g.mention_id) or c.n_mentions != len(g) or c.n_articles != g.article_id.nunique():
            raise ValueError("snapshot cluster membership mismatch")
    if list(I.day) != m["window"]["days"] or not set(A.day) <= set(I.day):
        raise ValueError("snapshot day coverage mismatch")


def publish(out: Path, files: dict[str, pd.DataFrame], manifest: dict, started=None) -> Path:
    publication_started = time.monotonic()

    def checked(folder, m):
        validate(folder, m)
        m["runtime"]["publication_validation_seconds"] = time.monotonic() - publication_started
        if started is not None:
            m["runtime"]["total_seconds"] = time.monotonic() - started
        m["runtime"]["timing_boundary"] = "through output serialization and validation; excludes final atomic selection"
        (folder / "manifest.json").write_text(json.dumps(m, indent=1, default=str) + "\n")

    return io.publish(out, files, {"schema": SCHEMA, **manifest}, validate=checked)

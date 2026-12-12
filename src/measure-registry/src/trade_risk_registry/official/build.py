"""Build the official tables from `<out>/raw/` (offline).

Writes, each file replaced whole and `manifest.json` last (the API reloads when the manifest changes):

- `documents.parquet`: one row per document, in scope or not (`instrument` is empty when out of scope)
- `measures.parquet`: one row per measure; `timeline` is a JSON string
- `measures.json`: the measures as the API serves them, with coverage and counts
- `manifest.json`: inputs, outputs (rows, SHA-256), counts, coverage, code version, build time, and how long after a
  deadline the agencies' notices appear against the grace the dates use (`print_delays`, `date_grace`)

With `as_of`, only what was public by then is used, and the tables go to `<out>/as-of-<time>/` instead, so a
point-in-time build never replaces the live one.

A model's readings (`<out>/readings/`, readings.py) are merged when the folder holds any: each measure gains `read`,
the model's values beside the rules', and the manifest `readings`. The build calls no model and needs no network;
with no readings its tables are what they were without the step.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from .. import config
from . import documents, measures, readings, sources

LIST_COLUMNS = ("instruments", "keys", "cites", "countries", "hs", "ch99", "hs_shared", "ch99_shared", "same_as",
                "target_countries", "hs_removed", "ch99_defined", "attachments",
                "rate_spans", "aliases", "doc_ids", "review_reasons")


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat(timespec="seconds")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


JSON_COLUMNS = ("effective_times", "events", "subs", "orders", "timeline", "sources", "schedule", "deadlines",
                "dates", "renumbers", "renumbered", "codes", "read")


def _frame(rows: list[dict]) -> pd.DataFrame:
    """One type per column: records and dicts (JSON_COLUMNS) become JSON strings, lists of plain values stay lists."""
    df = pd.DataFrame(rows)
    for c in df.columns:
        if c in JSON_COLUMNS:
            df[c] = [json.dumps(v, ensure_ascii=False, default=str) if isinstance(v, (list, dict)) else None
                     for v in df[c].tolist()]
        elif c in LIST_COLUMNS:
            df[c] = df[c].apply(lambda v: [str(i) for i in v] if isinstance(v, list) else [])
        elif c in ("rates", "rates_shared"):
            df[c] = df[c].apply(lambda v: [float(i) for i in v] if isinstance(v, list) else [])
    return df


def hts_first_release(raw: Path) -> tuple[dict[str, str], list[str]]:
    """Chapter 99 heading -> the earliest release snapshot that holds it; and the snapshots, oldest first."""
    snaps = []
    for p in (raw / "hts" / "ch99").glob("*.json"):
        snap = json.loads(p.read_text(encoding="utf-8"))
        start = snap.get("release_start") or ""
        key = f"{start[6:10]}-{start[0:2]}-{start[3:5]}" if len(start) == 10 else start
        snaps.append((key, snap["release"], {r["htsno"] for r in snap["rows"] if r.get("htsno")}))
    snaps.sort()
    first: dict[str, str] = {}
    for _, name, rows in snaps:
        for h in rows:
            first.setdefault(h, name)
    return first, [name for _, name, _ in snaps]


def coverage(raw: Path, docs: list[dict]) -> dict:
    by: dict[str, list[str]] = {}
    for d in docs:
        if d["available_at"]:
            by.setdefault(d["source"], []).append(d["available_at"])
    cov = {s: {"documents": len(v), "from": min(v)[:10], "to": max(v)[:10]} for s, v in sorted(by.items())}
    pulls = (raw / "pulls.jsonl").read_text(encoding="utf-8").splitlines() if (raw / "pulls.jsonl").exists() else []
    last = json.loads(pulls[-1]) if pulls else {}
    cov["last_pull"] = {"finished_at": last.get("finished_at"), "errors": last.get("errors", [])}
    ids = documents.latest_ids(raw)
    cov["usitc_snapshot"] = {"file": ids["file"], "source_date": ids.get("source_date")} if ids else None
    return cov


def _write(out_dir: Path, name: str, write) -> dict:
    path = out_dir / name
    tmp = path.with_name(path.name + ".tmp")
    write(tmp)
    tmp.replace(path)
    return {"path": name, "sha256": _sha(path), "bytes": path.stat().st_size}


def build(out: Path, as_of: datetime | None = None, since=sources.SINCE) -> dict:
    raw = out / "raw"
    built_at = datetime.now(UTC).replace(microsecond=0)
    t = as_of or built_at
    docs = documents.load(raw, as_of, since)
    first, snaps = hts_first_release(raw)
    read = readings.load(docs, raw, readings.Store(out))      # None: no readings, and nothing below changes
    rows, counts = measures.build(docs, t, first, read)
    target = out if as_of is None else out / f"as-of-{t:%Y%m%dT%H%M}"
    target.mkdir(parents=True, exist_ok=True)
    cov = coverage(raw, docs)
    counts = {"documents": len(docs), "documents_in_scope": sum(1 for d in docs if d["instrument"]),
              "documents_by_source": dict(sorted(Counter(d["source"] for d in docs).items())), **counts}
    meta = {"built_at": _iso(built_at), "as_of": _iso(t), "since": since.isoformat(),
            "code_version": config.code_version(), "coverage": cov, "hts_snapshots": snaps, "counts": counts}
    if read is not None:
        meta["readings"] = readings.summary(rows, read)
    outputs = [
        _write(target, "documents.parquet", lambda p: _frame(docs).to_parquet(p, index=False)),
        _write(target, "measures.parquet", lambda p: _frame(rows).to_parquet(p, index=False)),
        _write(target, "measures.json", lambda p: p.write_text(json.dumps({**meta, "measures": rows}, ensure_ascii=False,
                                                                           default=str), encoding="utf-8")),
    ]
    manifest = {**meta, "outputs": outputs,
                "inputs": {"raw": str(raw), "pulls": cov["last_pull"], "usitc": cov["usitc_snapshot"]},
                # how long after a deadline the agencies' notices appear, against the grace in use (measures.GRACE_DAYS)
                "date_grace": measures.GRACE_DAYS, "print_delays": measures.print_delays(rows, docs)}
    _write(target, "manifest.json", lambda p: p.write_text(json.dumps(manifest, indent=1, default=str), encoding="utf-8"))
    return manifest

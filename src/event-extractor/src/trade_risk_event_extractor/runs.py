"""Immutable runs of one day's output, shared by layer 1 and layer 2.

    <day dir>/runs/<run_id>/     a run's outputs and manifest.json, never changed once published
    <day dir>/CURRENT.json       the selected run: run_id, the manifest's SHA-256, updated_at

A run is written into runs/.<run_id>.partial/, checked (every output the manifest lists exists with its rows and
SHA-256), renamed to runs/<run_id>/, and only then selected by replacing CURRENT.json atomically. A run that fails at
any point leaves the published runs and CURRENT.json as they were; its partial folder is removed. Earlier runs stay on
disk, so any manifest that names a run_id can still be resolved.

Local disk only: os.replace is atomic within one file system.
"""

import hashlib
import json
import os
import secrets
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pyarrow.parquet as pq

CURRENT = "CURRENT.json"
MANIFEST = "manifest.json"


def new_run_id() -> str:
    """Sortable by start time and unique: 20261104T211808123456Z-3f9a1c."""
    return f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}-{secrets.token_hex(3)}"


def run_dir(day_dir: Path, run_id: str) -> Path:
    return day_dir / "runs" / run_id


def history(day_dir: Path) -> list[str]:
    """Every published run of the day, oldest first."""
    root = day_dir / "runs"
    return sorted(p.name for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")) if root.exists() else []


def current(day_dir: Path) -> tuple[Path, dict] | None:
    """The selected run's folder and manifest, or None when the day has no selected run. Refuses a CURRENT.json whose
    manifest no longer has the recorded hash: a published run is never changed."""
    p = day_dir / CURRENT
    if not p.exists():
        return None
    cur = json.loads(p.read_text())
    d = run_dir(day_dir, cur["run_id"])
    mpath = d / MANIFEST
    if not mpath.exists() or sha256(mpath) != cur["manifest_sha256"]:
        raise SystemExit(f"{p}: run {cur['run_id']}'s manifest is missing or changed since it was selected")
    return d, json.loads(mpath.read_text())


def legacy(day_dir: Path) -> bool:
    """Output of the layout before runs (<day>/manifest.json next to the data): never read, left on disk."""
    return (day_dir / MANIFEST).exists() and not (day_dir / CURRENT).exists()


def begin(day_dir: Path, run_id: str) -> Path:
    tmp = day_dir / "runs" / f".{run_id}.partial"
    tmp.mkdir(parents=True)
    return tmp


def discard(tmp: Path) -> None:
    shutil.rmtree(tmp, ignore_errors=True)


def publish(day_dir: Path, tmp: Path, manifest: dict) -> Path:
    """Write the manifest, check the run, publish it under runs/<run_id>/ and select it in CURRENT.json."""
    write_json(tmp / MANIFEST, manifest)
    check(tmp, manifest)
    final = run_dir(day_dir, manifest["run_id"])
    os.replace(tmp, final)
    write_json(day_dir / CURRENT, {"run_id": manifest["run_id"], "manifest_sha256": sha256(final / MANIFEST),
                                   "updated_at": now()})
    return final


def check(d: Path, manifest: dict) -> None:
    """Every output the manifest lists exists with its recorded rows and SHA-256."""
    for name, o in manifest["outputs"].items():
        p = d / name
        if not p.exists():
            raise SystemExit(f"run {manifest['run_id']}: {name} is missing")
        if sha256(p) != o["sha256"] or pq.ParquetFile(p).metadata.num_rows != o["rows"]:
            raise SystemExit(f"run {manifest['run_id']}: {name} does not match its manifest")


def valid(d: Path, manifest: dict) -> bool:
    try:
        check(d, manifest)
        return True
    except SystemExit:
        return False


def fingerprint(obj) -> str:
    """A short hash of what a run depends on, to tell whether a new run would only repeat the selected one."""
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:16]


_HASHES: dict[tuple, str] = {}


def sha256(p: Path) -> str:
    """Cached per file version within a process: a range of days hashes the week's early batches once."""
    st = p.stat()
    k = (str(p), st.st_size, st.st_mtime_ns)
    if k not in _HASHES:
        _HASHES[k] = hashlib.sha256(p.read_bytes()).hexdigest()
    return _HASHES[k]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_json(p: Path, obj: dict) -> None:
    """Atomic: a temp file in the same folder, flushed to disk, then renamed over p."""
    tmp = p.with_name(f".{p.name}.tmp")
    with tmp.open("w", encoding="utf-8") as f:
        f.write(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)

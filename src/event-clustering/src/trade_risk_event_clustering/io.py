"""Shared immutable-run/hash/vector I/O. No research dataset or label readers."""

import hashlib
import json
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(os.environ.get("CLUSTERING_DATA_DIR", "data"))


def sha256(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def source_sha256() -> str:
    """Hash package source so a dirty checkout or local image is identifiable."""
    root = Path(__file__).parent
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.py")):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def current(d: Path) -> tuple[Path, dict]:
    """The selected run of a folder with CURRENT.json, every output checked."""
    c = json.loads((Path(d) / "CURRENT.json").read_text())
    run = Path(d) / "runs" / c["run_id"]
    if sha256(run / "manifest.json") != c["manifest_sha256"]:
        raise SystemExit(f"{run}: manifest changed since it was selected")
    m = json.loads((run / "manifest.json").read_text())
    for n, o in m["outputs"].items():
        if sha256(run / n) != o["sha256"]:
            raise SystemExit(f"{run / n} does not match its manifest")
    return run, m


def git_state(path: Path | None = None) -> dict:
    """Commit and working-tree state of this package, or {"commit": None} outside a git checkout."""
    import subprocess
    here = str(path or Path(__file__).parent)
    try:
        run = lambda *a: subprocess.run(["git", "-C", here, *a], capture_output=True, text=True, check=True).stdout  # noqa: E731
        status = run("status", "--porcelain", "--", ".").splitlines()
        return {"commit": run("rev-parse", "HEAD").strip(), "dirty": bool(status), "changed_paths_in_package": len(status),
                "status_sha256": hashlib.sha256("\n".join(sorted(status)).encode()).hexdigest()}
    except (OSError, subprocess.CalledProcessError):
        return {"commit": None}


def ledger_spent(path: Path) -> float:
    """Recorded spend (USD) of every run that shares this ledger."""
    return sum(json.loads(x)["usd"] for x in Path(path).read_text().splitlines() if x.strip()) if Path(path).exists() else 0.0


def ledger_book(path: Path, entry: dict) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open("a") as f:
        f.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **entry}) + "\n")




def vectors(path: Path, ids: list[str]) -> np.ndarray:
    with np.load(path, allow_pickle=False) as z:
        stored_ids, X = z["ids"], z["vectors"]
    pos = {str(i): k for k, i in enumerate(stored_ids)}
    if X.ndim != 2 or len(pos) != len(stored_ids) or len(X) != len(stored_ids):
        raise SystemExit(f"{path}: vector rows and unique ids must correspond one-to-one")
    if miss := [i for i in ids if i not in pos]:
        raise SystemExit(f"{path}: no vector for {len(miss)} mentions, e.g. {miss[:2]}")
    X = X[[pos[i] for i in ids]]
    if not np.allclose(np.linalg.norm(X, axis=1), 1, atol=1e-3):
        raise SystemExit(f"{path}: vectors are not normalised")
    return X






def publish(out: Path, files: dict[str, pd.DataFrame], manifest: dict, validate=None) -> Path:
    """Write an immutable run and select it; an optional validator runs before publication.

    Research callers keep their existing behavior. A failed new run never replaces a successful CURRENT.
    """
    rid = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}-{secrets.token_hex(3)}"
    tmp = Path(out) / "runs" / f".{rid}.partial"
    tmp.mkdir(parents=True)
    try:
        for n, df in files.items():
            df.to_parquet(tmp / n, index=False, compression="zstd")
        m = {"run_id": rid, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "code_version": os.environ.get("CODE_VERSION", "dev"), **manifest,
             "outputs": {n: {"rows": len(df), "sha256": sha256(tmp / n)} for n, df in files.items()}}
        (tmp / "manifest.json").write_text(json.dumps(m, indent=1, default=str) + "\n")
        if validate is not None:
            validate(tmp, m)
    except BaseException:
        import shutil
        shutil.rmtree(tmp)  # only this function's newly created, unpublished partial run
        raise
    final = Path(out) / "runs" / rid
    os.replace(tmp, final)
    cur = Path(out) / f".CURRENT.{rid}.tmp"
    cur.write_text(json.dumps({"run_id": rid, "manifest_sha256": sha256(final / "manifest.json")}))
    os.replace(cur, Path(out) / "CURRENT.json")
    return final

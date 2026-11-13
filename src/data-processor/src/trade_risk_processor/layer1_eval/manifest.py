"""experiments/layer1/manifest.json: one entry per frozen file (sha256, size, rows, how it was made).

A file is frozen once it has an entry. Writers call `guard()` first, so nothing in the manifest is ever overwritten.
"""

import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from trade_risk_processor.layer1_eval import config

MANIFEST = config.EXP / "manifest.json"


def _read() -> dict:
    return json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}


def _rel(path: Path) -> str:
    return str(path.relative_to(config.data_dir()))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def git_sha() -> str:
    """The checkout's commit; in an image without git, the commit it was built from (CODE_VERSION)."""
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=config.SERVICE, check=True).stdout.strip()
    except Exception:
        return os.environ.get("CODE_VERSION") or "unknown"


def guard(path: Path) -> None:
    """Refuse to write a frozen file, or to replace an untracked one."""
    if _rel(path) in _read():
        raise SystemExit(f"{_rel(path)} is frozen (in {MANIFEST.name}); it is never rewritten")
    if path.exists():
        raise SystemExit(f"{path} exists but is not in {MANIFEST.name}: a run stopped half way? Delete it and rerun")


def register(path: Path, **info) -> dict:
    m = _read()
    entry = {"sha256": sha256(path), "bytes": path.stat().st_size, **info, "git_commit": git_sha(),
             "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    m[_rel(path)] = entry
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(dict(sorted(m.items())), indent=1) + "\n")
    return entry


def require(path: Path) -> None:
    """A file an evaluation reads must be frozen and the same size as when it was frozen (`verify` hashes it)."""
    e = _read().get(_rel(path))
    if e is None:
        raise SystemExit(f"{_rel(path)} is not frozen yet (not in {MANIFEST.name})")
    if not path.exists() or path.stat().st_size != e["bytes"]:
        raise SystemExit(f"{path} is missing or changed since it was frozen; run `layer1-eval verify`")


def verify() -> bool:
    ok = True
    for rel, e in _read().items():
        p = config.data_dir() / rel
        good = p.exists() and sha256(p) == e["sha256"]
        ok &= good
        print(f"{'ok     ' if good else 'CHANGED'} {rel}")
    return ok

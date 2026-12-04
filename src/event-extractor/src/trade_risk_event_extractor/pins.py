"""Pins: {day: {dir, run_id, manifest_sha256}}, one immutable run per day (e.g. disruption-v1's per-day extraction runs),
the form downstream consumers freeze on.

Canonical `dir`: relative to $PROCESSOR_DATA_DIR (events/l3_event/<day>/llm_extraction_disruption), as the processor's
readers resolve it. disruption-v1's pins.json (frozen, already consumed) wrote it relative to the repository root
(data/dev/events/...): read() accepts both conventions and absolute paths, and checks every pinned run.
"""

import json
from pathlib import Path

from trade_risk_event_extractor import config, runs


def resolve(d: str | Path, data_dir: Path | None = None) -> Path:
    """The folder a pin's dir names: absolute; else relative to data_dir ($PROCESSOR_DATA_DIR); else relative to the
    repository root (older pins)."""
    p = Path(d)
    if p.is_absolute():
        return p
    for base in (Path(data_dir or config.DATA_DIR), config.REPO_ROOT):
        if (base / p).is_dir():
            return base / p
    raise SystemExit(f"pinned dir {d} is neither under {data_dir or config.DATA_DIR} nor under {config.REPO_ROOT}")


def read(path: Path, data_dir: Path | None = None) -> dict[str, tuple[Path, dict]]:
    """{day: (run folder, manifest)} of a pins file; refused unless every run exists, its manifest hashes to the pinned
    value and its outputs match the manifest."""
    out = {}
    for day, p in json.loads(Path(path).read_text()).items():
        d = runs.run_dir(resolve(p["dir"], data_dir), p["run_id"])
        if not (d / runs.MANIFEST).exists():
            raise SystemExit(f"{day}: run {p['run_id']} not found in {d.parent}")
        if runs.sha256(d / runs.MANIFEST) != p["manifest_sha256"]:
            raise SystemExit(f"{day}: manifest of {p['run_id']} does not hash to the pinned value")
        m = json.loads((d / runs.MANIFEST).read_text())
        if not runs.valid(d, m):
            raise SystemExit(f"{day}: run {p['run_id']} does not match its manifest")
        out[day] = (d, m)
    return out


def write(path: Path, dirs: dict[str, Path], data_dir: Path | None = None) -> dict:
    """Pin the selected run of each {day: runs folder}, with canonical dirs; refuses to overwrite a pins file."""
    base = Path(data_dir or config.DATA_DIR).resolve()
    pins = {}
    for day, folder in sorted(dirs.items()):
        d, m = runs.current(Path(folder))
        pins[day] = {"dir": str(Path(folder).resolve().relative_to(base)), "run_id": m["run_id"],
                     "manifest_sha256": runs.sha256(d / runs.MANIFEST)}
    if Path(path).exists():
        raise SystemExit(f"{path} exists: pins are never overwritten")
    Path(path).write_text(json.dumps(pins, indent=1) + "\n")
    return pins

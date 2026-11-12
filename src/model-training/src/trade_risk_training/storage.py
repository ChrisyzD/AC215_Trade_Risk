"""Files that live either on local disk or in GCS (gs://bucket/path): the snapshot, a run's outputs, the registry.

Runs and registered models are immutable: a GCS object is created with if_generation_match=0, so it is never
overwritten; CURRENT.json is the one object that changes, and only with a generation precondition.
"""

import hashlib
import json
import shutil
from pathlib import Path

_CLIENT = None


def is_gcs(uri) -> bool:
    return str(uri).startswith("gs://")


def _split(uri: str) -> tuple[str, str]:
    bucket, _, name = uri[len("gs://"):].partition("/")
    return bucket, name


def client():
    global _CLIENT
    if _CLIENT is None:
        from google.cloud import storage
        _CLIENT = storage.Client()
    return _CLIENT


def _blob(uri: str):
    bucket, name = _split(uri)
    return client().bucket(bucket).blob(name)


def join(base, *parts) -> str:
    base = str(base).rstrip("/")
    return "/".join([base, *[str(p).strip("/") for p in parts]])


def exists(uri) -> bool:
    return _blob(str(uri)).exists() if is_gcs(uri) else Path(uri).exists()


def read_bytes(uri) -> bytes:
    return _blob(str(uri)).download_as_bytes() if is_gcs(uri) else Path(uri).read_bytes()


def read_json(uri):
    return json.loads(read_bytes(uri))


def write_bytes(uri, data: bytes, create_only: bool = True, if_generation_match: int | None = None) -> None:
    """Write one file. create_only refuses to replace an existing one (GCS: if_generation_match=0)."""
    if is_gcs(uri):
        gen = 0 if create_only else if_generation_match
        _blob(str(uri)).upload_from_string(data, if_generation_match=gen)
        return
    p = Path(uri)
    if create_only and p.exists():
        raise FileExistsError(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.tmp")
    tmp.write_bytes(data)
    tmp.replace(p)


def write_json(uri, obj, create_only: bool = True, if_generation_match: int | None = None) -> None:
    write_bytes(uri, (json.dumps(obj, indent=1, sort_keys=True, default=str) + "\n").encode(), create_only,
                if_generation_match)


def generation(uri) -> int | None:
    """The GCS generation of an object (None if it does not exist); local files have none."""
    if not is_gcs(uri):
        return None
    from google.api_core.exceptions import NotFound
    b = _blob(str(uri))
    try:
        b.reload()
    except NotFound:
        return None
    return b.generation


def upload_dir(local: Path, uri) -> None:
    """Copy a local folder to uri (a GCS prefix or a local folder), never replacing a file that is there."""
    for f in sorted(Path(local).rglob("*")):
        if f.is_file():
            write_bytes(join(uri, f.relative_to(local).as_posix()), f.read_bytes())


def fetch(uri, local: Path) -> Path:
    """A file at uri as a local path: copied into `local` when it is in GCS, else the path itself."""
    if not is_gcs(uri):
        return Path(uri)
    local = Path(local)
    local.parent.mkdir(parents=True, exist_ok=True)
    tmp = local.with_name(f".{local.name}.part")
    _blob(str(uri)).download_to_filename(str(tmp))
    tmp.replace(local)
    return local


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def copy_local(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)

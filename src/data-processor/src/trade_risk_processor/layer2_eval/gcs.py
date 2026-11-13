"""The few Cloud Storage operations the student's cloud build needs (`student-inputs --upload`, `student-snapshot --gcs`).

google-cloud-storage is in the `gcp` dependency group (uv sync --group gcp; the pipeline image has it) and is imported
only when a gs:// location is used. A location that is not gs:// is a local folder, so tests run the same code offline.
Uploads never replace an object (if_generation_match=0); downloads and uploads are checksummed by the client.
"""

import base64
import hashlib
import json
import shutil
from pathlib import Path


def is_gcs(uri: str) -> bool:
    return str(uri).startswith("gs://")


def join(base: str, *parts: str) -> str:
    out = str(base).rstrip("/")
    for p in parts:
        out += "/" + str(p).strip("/")
    return out


def _split(uri: str) -> tuple[str, str]:
    bucket, _, name = uri[len("gs://"):].partition("/")
    return bucket, name


def _client():
    from google.cloud import storage
    return storage.Client()


def _blob(uri: str):
    bucket, name = _split(uri)
    return _client().bucket(bucket).blob(name)


def md5_b64(path: Path) -> str:
    """The object md5 Cloud Storage reports (base64), for a local file."""
    h = hashlib.md5()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return base64.b64encode(h.digest()).decode()


def exists(uri: str) -> bool:
    if not is_gcs(uri):
        return Path(uri).exists()
    return _blob(uri).exists()


def stat(uri: str) -> dict | None:
    """Size and md5 of an object (None when it does not exist)."""
    if not is_gcs(uri):
        p = Path(uri)
        return {"size": p.stat().st_size, "md5": md5_b64(p)} if p.exists() else None
    b = _blob(uri)
    if not b.exists():
        return None
    b.reload()
    return {"size": b.size, "md5": b.md5_hash}


def read_json(uri: str) -> dict:
    if not is_gcs(uri):
        return json.loads(Path(uri).read_text())
    return json.loads(_blob(uri).download_as_bytes())


def upload(path: Path, uri: str) -> None:
    """Copy a local file to `uri`; refuses to replace an existing object."""
    if not is_gcs(uri):
        dest = Path(uri)
        if dest.exists():
            raise FileExistsError(f"{dest} exists; uploads never replace")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
        return
    _blob(uri).upload_from_filename(str(path), if_generation_match=0, checksum="md5")


def list_files(prefix: str) -> list[str]:
    """Names under `prefix`, relative to it."""
    if not is_gcs(prefix):
        base = Path(prefix)
        return sorted(str(p.relative_to(base)) for p in base.rglob("*") if p.is_file())
    bucket, name = _split(prefix)
    name = name.rstrip("/") + "/"
    return sorted(b.name[len(name):] for b in _client().list_blobs(bucket, prefix=name) if not b.name.endswith("/"))


def download_prefix(prefix: str, dest: Path) -> list[Path]:
    """Every object under `prefix` into `dest` at the same relative path."""
    out = []
    for rel in list_files(prefix):
        target = Path(dest) / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        src = join(prefix, rel)
        if is_gcs(src):
            _blob(src).download_to_filename(str(target), checksum="md5")
        else:
            shutil.copyfile(src, target)
        out.append(target)
    return out

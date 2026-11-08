"""All Disk I/O for the collector. Writes to local disk, or to GCS when COLLECTOR_GCS_BUCKET is set"""

import functools
import io
from pathlib import Path

import pandas as pd

from trade_risk_collector import config

def raw_path(ts:str) -> Path:
    return config.RAW_DIR / f"{ts}.gkg.csv.zip"

def clean_path(ts:str) -> Path:
    return config.CLEAN_DIR / f"{ts}.parquet"

def clean_exists(ts:str) -> bool:
    """A batch is done once its Parquet exists (it is always written last)."""
    if config.GCS_BUCKET:
        return _blob(_clean_key(ts)).exists()
    return clean_path(ts).exists()

def load_raw(ts:str) -> bytes | None:
    """Cached raw zip for ts, or None if we never downloaded it."""
    if config.GCS_BUCKET:
        b = _blob(_raw_key(ts))
        return b.download_as_bytes() if b.exists() else None
    p = raw_path(ts)
    return p.read_bytes() if p.exists() else None

def save_raw(ts:str,data:bytes) -> Path | str:
    if config.GCS_BUCKET:
        return _upload(_raw_key(ts),data,"application/zip")
    return _atomic_write(raw_path(ts),data)

def save_clean(ts:str,df:pd.DataFrame) -> int:
    """Write the batch Parquet (always last: it marks the batch done). Returns its size in bytes."""
    buf = io.BytesIO()
    df.to_parquet(buf,index=False)
    data = buf.getvalue()
    if config.GCS_BUCKET:
        _upload(_clean_key(ts),data,"application/vnd.apache.parquet")
    else:
        _atomic_write(clean_path(ts),data)
    return len(data)

def raw_uri(ts:str) -> str:
    return _uri(_raw_key(ts),raw_path(ts))

def clean_uri(ts:str) -> str:
    return _uri(_clean_key(ts),clean_path(ts))

def append_run(line:str) -> None:
    """One JSON line of a local-disk run's record (GCS runs use save_run_record)."""
    config.RUNS_LOG.parent.mkdir(parents=True,exist_ok=True)
    with config.RUNS_LOG.open("a",encoding="utf-8") as f:
        f.write(line + "\n")

def save_run_record(day:str,run_id:str,data:bytes) -> str:
    """Write one GCS run's JSONL record as a new object; an existing object is never replaced (if_generation_match=0).
    On HTTP 412 the existing object is read back: the same bytes mean a retried upload of this record had already
    succeeded; anything else raises FileExistsError. Raw and clean files keep _upload(), which overwrites."""
    from google.api_core.exceptions import PreconditionFailed
    from google.cloud.storage.retry import DEFAULT_RETRY
    key = f"{config.RUN_RECORDS_PREFIX}/{day}/{run_id}.jsonl"
    uri = f"gs://{config.GCS_BUCKET}/{key}"
    blob = _blob(key)
    try:
        blob.upload_from_string(data,content_type="application/x-ndjson",if_generation_match=0,
                                timeout=config.RUN_RECORD_UPLOAD_S,
                                retry=DEFAULT_RETRY.with_timeout(config.RUN_RECORD_UPLOAD_S))
    except PreconditionFailed:
        if blob.download_as_bytes() != data:
            raise FileExistsError(f"{uri} already exists with other content; not replaced")
    return uri


def _atomic_write(p:Path,data:bytes) -> Path:
    """Write to a temp file, then rename, so a crash never leaves a half-written file."""
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(p)
    return p

def _raw_key(ts:str) -> str:
    return f"{config.RAW_PREFIX}/{ts}.gkg.csv.zip"

def _clean_key(ts:str) -> str:
    return f"{config.CLEAN_PREFIX}/{ts}.parquet"

@functools.cache
def _bucket(name:str):
    # Imported here so local runs never touch GCP credentials
    from google.cloud import storage as gcs
    return gcs.Client().bucket(name)

def _blob(key:str):
    return _bucket(config.GCS_BUCKET).blob(key)

def _uri(key:str,p:Path) -> str:
    return f"gs://{config.GCS_BUCKET}/{key}" if config.GCS_BUCKET else str(p.resolve())

def _upload(key:str,data:bytes,content_type:str) -> str:
    """A GCS object only appears once its upload completes, so no temp file is needed."""
    from google.cloud.storage.retry import DEFAULT_RETRY
    # Same ts always gives the same bytes, so retrying an overwrite is safe
    _blob(key).upload_from_string(data,content_type=content_type,retry=DEFAULT_RETRY)
    return f"gs://{config.GCS_BUCKET}/{key}"

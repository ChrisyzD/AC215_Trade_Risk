"""All Disk I/O for the collector. Writes to local disk, or to GCS when COLLECTOR_GCS_BUCKET is set"""

import functools
import io
import json
import logging
from pathlib import Path

import pandas as pd

from trade_risk_collector import config

log = logging.getLogger(__name__)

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

def save_clean(ts:str,df:pd.DataFrame) -> Path | str:
    if config.GCS_BUCKET:
        buf = io.BytesIO()
        df.to_parquet(buf,index=False)
        return _upload(_clean_key(ts),buf.getvalue(),"application/vnd.apache.parquet")
    p = clean_path(ts)
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp = p.with_suffix(".tmp")
    df.to_parquet(tmp,index=False)
    tmp.replace(p)
    return p

def append_run(record:dict) -> None:
    """One JSON line per collector run: the manifest we debug from"""
    log.info("run %s",json.dumps(record,ensure_ascii=False)) # kept by Cloud Logging; local disk is ephemeral on Cloud Run
    config.RUNS_LOG.parent.mkdir(parents=True,exist_ok=True)
    with config.RUNS_LOG.open("a",encoding="utf-8") as f:
        f.write(json.dumps(record,ensure_ascii=False) + "\n")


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

def _upload(key:str,data:bytes,content_type:str) -> str:
    """A GCS object only appears once its upload completes, so no temp file is needed."""
    from google.cloud.storage.retry import DEFAULT_RETRY
    # Same ts always gives the same bytes, so retrying an overwrite is safe
    _blob(key).upload_from_string(data,content_type=content_type,retry=DEFAULT_RETRY)
    return f"gs://{config.GCS_BUCKET}/{key}"

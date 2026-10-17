"""All Disk I/O for the collector. Sway this file's internals for Google CLoud Storage later"""

import json
from pathlib import Path

import pandas as pd

from trade_risk_collector import config

def raw_path(ts:str) -> Path:
    return config.RAW_DIR / f"{ts}.gkg.csv.zip"

def clean_path(ts:str) -> Path:
    return config.CLEAN_DIR / f"{ts}.parquet"

def load_raw(ts:str) -> bytes | None:
    """Cached raw zip for ts, or None if we never downloaded it."""
    p = raw_path(ts)
    return p.read_bytes() if p.exists() else None

def save_raw(ts:str,data:bytes) -> Path:
    return _atomic_write(raw_path(ts),data)

def save_clean(ts:str,df:pd.DataFrame) -> Path:
    p = clean_path(ts)
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp = p.with_suffix(".tmp")
    df.to_parquet(tmp,index=False)
    tmp.replace(p)
    return p

def append_run(record:dict) -> None:
    """One JSON line per collector run: the manifest we debug from"""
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




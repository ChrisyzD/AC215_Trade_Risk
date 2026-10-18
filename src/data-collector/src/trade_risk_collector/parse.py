"""Turn a raw GKG zip into a clean DataFrame in pd"""
import io
import zipfile

import pandas as pd

from trade_risk_collector import config

TS_DTYPE = "datetime64[us, UTC]"  # fixed, so empty or all-null batches keep the same Parquet schema


def zip_ok(zip_bytes: bytes) -> bool:
    """True if zip_bytes is a readable zip with at least one member, every member decompressing with a matching CRC."""
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
            return bool(z.namelist()) and z.testzip() is None
    except Exception:  # BadZipFile, zlib.error, EOFError, ...: anything unreadable is corrupt
        return False


def parse_gkg(zip_bytes: bytes, ts:str) -> pd.DataFrame:
    """Unzip one gkg batch name the 27 columns and add title/pubtime/batch_Ts"""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        with z.open(z.namelist()[0]) as f:
            df = pd.read_csv(
                f,
                sep="\t",
                header=None,
                names=config.GKG_COLUMNS,
                quoting=3,
                dtype=str,
                encoding_errors="replace",
            )
    df["title"] = df["Extras"].str.extract(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>", expand=False)
    df["pub_time"] = pd.to_datetime(
        df["Extras"].str.extract(r"<PAGE_PRECISEPUBTIMESTAMP>(\d{14})<", expand=False),
        format=config.TS_FORMAT,
        utc=True,
    ).astype(TS_DTYPE)
    df["crawl_time"] = pd.to_datetime(df["DATE"], format=config.TS_FORMAT, utc=True).astype(TS_DTYPE)
    df["batch_ts"] = ts
    return df

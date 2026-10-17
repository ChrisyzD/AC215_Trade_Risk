"""Turn a raw GKG zip into a clean DataFrame in pd"""
import io
import zipfile

import pandas as pd

from trade_risk_collector import config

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
    )
    df["crawl_time"] = pd.to_datetime(df["DATE"], format=config.TS_FORMAT, utc=True)
    df["batch_ts"] = ts
    return df
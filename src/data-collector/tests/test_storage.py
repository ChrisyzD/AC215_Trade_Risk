import io

import pandas as pd

from trade_risk_collector import storage

TS = "20261016170000"
DF = pd.DataFrame({"title": ["Tariffs rise"], "batch_ts": [TS]})


def test_local_load_raw_missing():
    assert storage.load_raw(TS) is None


def test_local_raw_roundtrip(gkg_zip):
    assert storage.save_raw(TS, gkg_zip) == storage.raw_path(TS)
    assert storage.raw_uri(TS) == str(storage.raw_path(TS).resolve())
    assert storage.load_raw(TS) == gkg_zip


def test_local_clean():
    assert not storage.clean_exists(TS)
    assert storage.save_clean(TS, DF) == storage.clean_path(TS).stat().st_size
    assert storage.clean_exists(TS)
    pd.testing.assert_frame_equal(pd.read_parquet(storage.clean_path(TS)), DF)
    assert storage.clean_uri(TS) == str(storage.clean_path(TS).resolve())


def test_gcs_load_raw_missing(gcs):
    assert storage.load_raw(TS) is None


def test_gcs_raw_roundtrip(gcs, gkg_zip):
    assert storage.save_raw(TS, gkg_zip) == f"gs://test-bucket/raw/gkg/{TS}.gkg.csv.zip"
    assert storage.load_raw(TS) == gkg_zip
    assert not storage.raw_path(TS).exists()


def test_gcs_clean(gcs):
    assert not storage.clean_exists(TS)
    assert storage.save_clean(TS, DF) == len(gcs[f"clean/gkg/{TS}.parquet"])
    assert storage.clean_exists(TS)
    assert storage.clean_uri(TS) == f"gs://test-bucket/clean/gkg/{TS}.parquet"
    assert storage.raw_uri(TS) == f"gs://test-bucket/raw/gkg/{TS}.gkg.csv.zip"
    pd.testing.assert_frame_equal(pd.read_parquet(io.BytesIO(gcs[f"clean/gkg/{TS}.parquet"])), DF)
    assert not storage.clean_path(TS).exists()

import os

import pytest

from trade_risk_collector import config, storage

BUCKET = os.environ.get("COLLECTOR_TEST_BUCKET")


@pytest.mark.skipif(not BUCKET, reason="set COLLECTOR_TEST_BUCKET to run against a real bucket")
def test_real_gcs_raw_roundtrip(monkeypatch, gkg_zip):
    monkeypatch.setattr(config, "GCS_BUCKET", BUCKET)
    monkeypatch.setattr(config, "RAW_PREFIX", "test/raw/gkg")  # keep test objects out of real data
    ts = "19700101000000"
    storage.save_raw(ts, gkg_zip)
    try:
        assert storage.load_raw(ts) == gkg_zip
    finally:
        storage._blob(storage._raw_key(ts)).delete()

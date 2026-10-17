import json

import pytest

from trade_risk_collector import cli, config, gdelt, storage

TS = "20261016170000"


@pytest.fixture
def fetch(monkeypatch, gkg_zip) -> list:
    """Fake GDELT download; returns the list of requested timestamps."""
    calls = []

    def fake(ts, client):
        calls.append(ts)
        return gkg_zip

    monkeypatch.setattr(gdelt, "fetch_gkg", fake)
    return calls


def runs() -> list[dict]:
    return [json.loads(line) for line in config.RUNS_LOG.read_text().splitlines()]


def test_collect_ok(fetch):
    assert cli.collect(TS, None) == "ok"
    assert storage.load_raw(TS) is not None
    assert storage.clean_exists(TS)
    assert runs()[-1] | {"duration_s": 0} == {"ts": TS, "lookback": 0, "status": "ok", "n_articles": 1, "duration_s": 0}


def test_rerun_is_skipped(fetch):
    cli.collect(TS, None)
    assert cli.collect(TS, None) == "skipped"
    assert fetch == [TS]


def test_missing_batch(monkeypatch):
    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: None)
    assert cli.collect(TS, None) == "missing"
    assert not storage.clean_exists(TS)
    assert runs()[-1]["status"] == "missing"


def test_collect_ok_gcs(gcs, fetch):
    assert cli.collect(TS, None) == "ok"
    assert set(gcs) == {f"raw/gkg/{TS}.gkg.csv.zip", f"clean/gkg/{TS}.parquet"}


def test_gcs_clean_upload_failure_is_retried(gcs, fetch, monkeypatch):
    class BrokenBlob:
        def exists(self):
            return False

        def upload_from_string(self, *args, **kwargs):
            raise ConnectionError("upload failed")

    blob = storage._blob
    monkeypatch.setattr(storage, "_blob", lambda key: BrokenBlob() if key.endswith(".parquet") else blob(key))
    with pytest.raises(ConnectionError):
        cli.collect(TS, None)
    assert runs()[-1]["status"] == "error"
    assert not storage.clean_exists(TS)

    # Next run finishes the batch from the archived raw zip without downloading again
    monkeypatch.setattr(storage, "_blob", blob)
    assert cli.collect(TS, None) == "ok"
    assert storage.clean_exists(TS)
    assert fetch == [TS]

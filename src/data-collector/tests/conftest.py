import io
import signal
import zipfile

import pytest

from trade_risk_collector import config, metadata, storage


class FakeBlob:
    """Dict-backed stand-in for google.cloud.storage.Blob."""

    def __init__(self, store: dict, key: str):
        self.store, self.key = store, key

    def exists(self) -> bool:
        return self.key in self.store

    def download_as_bytes(self) -> bytes:
        return self.store[self.key]

    def upload_from_string(self, data: bytes, **kwargs) -> None:
        self.store[self.key] = data


@pytest.fixture(autouse=True)
def local_dirs(tmp_path, monkeypatch):
    # Never touch the real data dir or a real bucket
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw" / "gkg")
    monkeypatch.setattr(config, "CLEAN_DIR", tmp_path / "clean" / "gkg")
    monkeypatch.setattr(config, "RUNS_LOG", tmp_path / "runs.jsonl")
    monkeypatch.setattr(config, "GCS_BUCKET", None)
    monkeypatch.setattr(config, "DATABASE_URL", None)
    monkeypatch.setattr(config, "DEV_DATABASE", False)
    monkeypatch.delenv("CLOUD_RUN_EXECUTION", raising=False)
    metadata.start_run("ts")
    sigterm = signal.getsignal(signal.SIGTERM)  # main() installs its own handler
    yield tmp_path
    signal.signal(signal.SIGTERM, sigterm)
    metadata.start_run("ts")  # closes a test database connection


@pytest.fixture
def gcs(monkeypatch) -> dict:
    store = {}
    monkeypatch.setattr(config, "GCS_BUCKET", "test-bucket")
    monkeypatch.setattr(storage, "_blob", lambda key: FakeBlob(store, key))
    return store


@pytest.fixture
def gkg_zip() -> bytes:
    """A one-article GKG batch zip."""
    ts = "20261016170000"
    row = [""] * len(config.GKG_COLUMNS)
    row[0], row[1] = f"{ts}-0", ts
    row[-1] = f"<PAGE_TITLE>Tariffs rise</PAGE_TITLE><PAGE_PRECISEPUBTIMESTAMP>{ts}</PAGE_PRECISEPUBTIMESTAMP>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"{ts}.gkg.csv", "\t".join(row) + "\n")
    return buf.getvalue()

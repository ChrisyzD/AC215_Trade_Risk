import json

import pandas as pd
import pytest

from trade_risk_processor.legacy_rag import config, steps
from test_process import _row


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "CLEAN_DIR", tmp_path / "clean/gkg")
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path / "processed")
    (tmp_path / "clean/gkg").mkdir(parents=True)
    for ts in ["20260901001500", "20260901003000", "20260901004500"]:
        pd.DataFrame([_row(GKGRECORDID=f"{ts}-1", DocumentIdentifier=f"https://example.com/{ts}",
                          title=f"Story {ts}", batch_ts=ts)]) \
            .to_parquet(tmp_path / f"clean/gkg/{ts}.parquet")
    return tmp_path


def test_process_reads_only_the_window_and_writes_manifest(data_dir):
    m = steps.run_process("20260901001500", "20260901003000")
    out = data_dir / "processed/gkg-20260901001500-20260901003000"
    assert json.loads((out / "manifest.json").read_text()) == m
    assert [i["file"] for i in m["inputs"]] == ["clean/gkg/20260901001500.parquet", "clean/gkg/20260901003000.parquet"]
    assert all(len(i["sha256"]) == 64 and i["rows"] == 1 for i in m["inputs"])
    assert m["outputs"]["docs.parquet"]["rows"] == 2
    assert len(pd.read_parquet(out / "chunks.parquet")) == 2


def test_process_without_inputs_fails(data_dir):
    with pytest.raises(SystemExit, match="run the collector first"):
        steps.run_process("20260101000000", "20260101010000")


def test_index_requires_processed_snapshot(data_dir):
    with pytest.raises(SystemExit, match="run the process step first"):
        steps.run_index("gkg-20260901001500-20260901003000")


def test_index_upserts_and_records_version(data_dir, monkeypatch):
    class FakeCollection:
        name = "fake"
        def __init__(self): self.rows = {}
        def upsert(self, ids, documents, embeddings, metadatas):
            assert len(ids) == len(documents) == len(embeddings) == len(metadatas)
            assert all(isinstance(v, (str, int, float, bool)) for m in metadatas for v in m.values())
            self.rows.update(zip(ids, metadatas))
        def count(self): return len(self.rows)

    class FakeClient:
        def __init__(self): self.collections = {}
        def list_collections(self): return list(self.collections.values())
        def delete_collection(self, name): del self.collections[name]
        def create_collection(self, name, configuration):
            assert name not in self.collections
            self.collections[name] = FakeCollection()
            self.collections[name].name = name
            return self.collections[name]

    client = FakeClient()
    monkeypatch.setattr(steps, "_client", lambda: client)
    monkeypatch.setattr(steps.embed, "embed", lambda texts, model=None: [[0.0, 1.0]] * len(texts))

    steps.run_process("20260901001500", "20260901004500")
    idx = steps.run_index("gkg-20260901001500-20260901004500")
    coll = client.collections[idx["collection"]]
    assert coll.count() == 3 and idx["chunks"] == 3
    assert idx["embedding_model"] == config.EMBEDDING_MODEL
    assert {m["snapshot"] for m in coll.rows.values()} == {"gkg-20260901001500-20260901004500"}

    # Reprocessing with fewer docs and re-indexing leaves no stale chunks behind
    (data_dir / "clean/gkg/20260901004500.parquet").unlink()
    steps.run_process("20260901001500", "20260901004500")
    steps.run_index("gkg-20260901001500-20260901004500")
    assert client.collections[idx["collection"]].count() == 2

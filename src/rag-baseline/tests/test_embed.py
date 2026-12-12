import sys
import types

import numpy as np

from trade_risk_baseline import config, embed


def fake_encode(texts, **kw):
    """Deterministic unit vectors without loading a model."""
    rng = np.random.default_rng(len(texts))
    v = rng.normal(size=(len(texts), 4)).astype("float32")
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def test_vectors_are_unit_length(monkeypatch):
    from conftest import make_candidates
    monkeypatch.setattr(embed, "encode_documents", lambda texts: fake_encode(texts))
    candidates = make_candidates([{"crawl_time": "2026-10-10 00:00:00"} for _ in range(5)])
    index = embed.build(candidates)
    norms = np.linalg.norm(embed.as_matrix(index), axis=1)
    assert np.allclose(norms, 1.0, atol=1e-5)


def test_build_is_resumable_and_does_not_re_encode(monkeypatch):
    from conftest import make_candidates
    calls = []

    def counting(texts):
        calls.append(len(texts))
        return fake_encode(texts)

    monkeypatch.setattr(embed, "encode_documents", counting)
    candidates = make_candidates([{"crawl_time": "2026-10-10 00:00:00"} for _ in range(5)])

    first = embed.build(candidates)
    second = embed.build(candidates, first)

    assert calls == [5], "second build re-encoded documents it already had"
    assert len(second) == 5


def test_build_encodes_only_the_new_rows(monkeypatch):
    from conftest import make_candidates
    calls = []
    monkeypatch.setattr(embed, "encode_documents",
                        lambda texts: (calls.append(len(texts)), fake_encode(texts))[1])
    candidates = make_candidates([{"crawl_time": "2026-10-10 00:00:00"} for _ in range(3)])
    partial = embed.build(candidates.iloc[:2])
    embed.build(candidates, partial)
    assert calls == [2, 1]


def test_round_trip_through_parquet(monkeypatch, isolated_dirs):
    from conftest import make_candidates
    monkeypatch.setattr(embed, "encode_documents", lambda texts: fake_encode(texts))
    candidates = make_candidates([{"crawl_time": "2026-10-10 00:00:00"} for _ in range(4)])
    embed.save(embed.build(candidates))
    loaded = embed.load()
    assert len(loaded) == 4
    assert embed.as_matrix(loaded).shape == (4, 4)


def test_empty_input_is_handled():
    assert embed.encode_documents([]).shape == (0, config.EMBED_DIM)
    assert embed.as_matrix(embed.empty_index()).shape == (0, config.EMBED_DIM)


def test_resolve_device_honours_an_explicit_setting():
    assert embed.resolve_device("cpu") == "cpu"
    assert embed.resolve_device("cuda") == "cuda"


def test_resolve_device_auto_falls_back_to_cpu_without_torch(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)              # import torch raises ImportError
    assert embed.resolve_device("auto") == "cpu"


def test_resolve_device_auto_uses_cuda_when_torch_sees_it(monkeypatch):
    torch = types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: True))
    monkeypatch.setitem(sys.modules, "torch", torch)
    assert embed.resolve_device("auto") == "cuda"


class FakeModel:
    def __init__(self):
        self.calls = []

    def encode(self, texts, **kw):
        self.calls.append((texts, kw))
        return fake_encode(texts) if isinstance(texts, list) else fake_encode([texts])[0]


def test_documents_and_queries_are_encoded_on_their_own_side(monkeypatch):
    model = FakeModel()
    monkeypatch.setattr(embed, "_model", model)
    docs = embed.encode_documents(["card one", "card two"])
    query = embed.encode_query("steel tariffs")
    assert docs.shape == (2, 4) and docs.dtype == np.float32 and query.shape == (4,)
    (doc_texts, doc_kw), (query_text, query_kw) = model.calls
    assert doc_texts == ["card one", "card two"] and doc_kw["batch_size"] == config.EMBED_BATCH
    assert not doc_kw["show_progress_bar"] and doc_kw["normalize_embeddings"]
    assert query_text == config.QUERY_PREFIX + "steel tariffs" and query_kw["normalize_embeddings"]


def test_model_is_loaded_once_with_the_pinned_revision(monkeypatch):
    loaded = []

    class SentenceTransformer(FakeModel):
        def __init__(self, name, revision, device):
            super().__init__()
            loaded.append((name, revision, device))

    monkeypatch.setitem(sys.modules, "sentence_transformers", types.SimpleNamespace(SentenceTransformer=SentenceTransformer))
    monkeypatch.setattr(embed, "_model", None)
    monkeypatch.setattr(config, "EMBED_DEVICE", "cpu")
    assert embed.get_model() is embed.get_model()
    assert loaded == [(config.EMBED_MODEL, config.EMBED_REVISION, "cpu")]


def test_build_with_nothing_new_returns_what_exists(monkeypatch):
    from conftest import make_candidates
    monkeypatch.setattr(embed, "encode_documents", lambda texts: fake_encode(texts))
    candidates = make_candidates([{"crawl_time": "2026-10-10 00:00:00"} for _ in range(2)])
    first = embed.build(candidates)
    assert embed.build(candidates, first) is first
    assert embed.load(config.BASELINE_DIR / "missing.parquet").empty

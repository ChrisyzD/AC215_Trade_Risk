import numpy as np
import pandas as pd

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

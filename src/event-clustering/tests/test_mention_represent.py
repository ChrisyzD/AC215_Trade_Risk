import numpy as np
import pytest

from trade_risk_event_clustering import encoder, mention, represent


def M(n=3, **kw):
    return [{"mention_id": f"m{i}", "article_id": f"a{i}", "mention_index": 0, "crawl_time": "2026-01-01",
             "description": f"desc {i}", "title": f"title {i}", "gkg_record_id": "g", "in_s1": True, **kw} for i in range(n)]


class Fake:
    calls = 0

    def encode(self, texts, **kw):
        Fake.calls += 1
        return np.array([[len(t), 1.0] for t in texts], dtype="float32")


def test_text_identical_to_encoder():
    for m in M():
        for v in encoder.VARIANTS:
            assert represent.text(m, v) == encoder.text(m, v)
    assert represent.text(M(1)[0], "desc") == "desc 0" and represent.text(M(1)[0], "desc_title") == "desc 0 | title 0"


def test_unknown_variant_and_missing_title():
    with pytest.raises(ValueError):
        represent.text(M(1)[0], "nope")
    with pytest.raises(ValueError):
        represent.text({"mention_id": "x", "description": "d"}, "desc_title")


def test_optional_fields_and_extra():
    out = mention.validate(M())
    assert out[0]["event_type"] is None and out[0]["evidence"] == [] and out[0]["extra"] == {"gkg_record_id": "g", "in_s1": True}
    with pytest.raises(mention.MentionError):
        mention.normalize({"mention_id": "x"})
    with pytest.raises(mention.MentionError):
        mention.validate(M(2)[:1] * 2)


def test_cache_key_covers_encoder_variant_text_spec(tmp_path):
    base = represent.cache_key("enc-A", "desc", M())
    assert base == represent.cache_key("enc-A", "desc", M())
    assert base != represent.cache_key("enc-B", "desc", M())
    assert base != represent.cache_key("enc-A", "desc_title", M())
    changed = M(); changed[1]["description"] = "different"
    assert base != represent.cache_key("enc-A", "desc", changed)
    assert base != represent.cache_key("enc-A", "desc", M(), max_length=128)


def test_vectors_cached_and_encoder_interchangeable(tmp_path):
    Fake.calls = 0
    a = represent.vectors(Fake(), M(), "desc", "enc-A", tmp_path)
    b = represent.vectors(None, M(), "desc", "enc-A", tmp_path)          # cache hit needs no model
    assert Fake.calls == 1 and np.array_equal(a, b)
    with pytest.raises(LookupError):
        represent.vectors(None, M(), "desc", "enc-B", tmp_path)          # another checkpoint never reuses the cache
    represent.vectors(Fake(), M(), "desc", "enc-B", tmp_path)
    assert Fake.calls == 2

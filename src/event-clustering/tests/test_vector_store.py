"""Per-mention vector store: a rolling window that moves by a few mentions embeds only those, not the whole window."""

import numpy as np
from test_mention_represent import Fake, M

from trade_risk_event_clustering import represent


class Counting(Fake):
    def __init__(self):
        self.texts = []

    def encode(self, texts, **kw):
        self.texts += list(texts)
        return super().encode(texts, **kw)


def _window(a, b):
    return M(b)[a:]


def test_a_moved_window_embeds_only_the_new_mentions(tmp_path):
    first, info = Counting(), {}
    X1 = represent.vectors(first, _window(0, 10), "desc", "enc-A", tmp_path, info=info)
    assert len(first.texts) == 10 and info["embedded"] == 10 and info["reused"] == 0 and not info["cache_hit"]

    second, info = Counting(), {}
    X2 = represent.vectors(second, _window(2, 12), "desc", "enc-A", tmp_path, info=info)       # two out, two in
    assert second.texts == ["desc 10", "desc 11"] and info["embedded"] == 2 and info["reused"] == 8
    assert np.array_equal(X2[:8], X1[2:])                                                       # reused, bit for bit

    info = {}
    X3 = represent.vectors(None, _window(2, 12), "desc", "enc-A", tmp_path, info=info)         # same window: no model
    assert info["cache_hit"] and info["embedded"] == 0 and np.array_equal(X3, X2)


def test_the_store_holds_only_the_current_window(tmp_path):
    represent.vectors(Counting(), _window(0, 10), "desc", "enc-A", tmp_path)
    represent.vectors(Counting(), _window(8, 18), "desc", "enc-A", tmp_path)
    f = represent.store_path(tmp_path, "enc-A", "desc")
    with np.load(f) as z:
        assert sorted(z["hashes"]) == sorted(represent.text_sha256(f"desc {i}") for i in range(8, 18))
    assert len(list(tmp_path.glob("*.npz"))) == 1                         # no file per window


def test_encoder_variant_and_text_never_share_vectors(tmp_path):
    represent.vectors(Counting(), M(3), "desc", "enc-A", tmp_path)
    other = Counting()
    represent.vectors(other, M(3), "desc", "enc-B", tmp_path)              # another checkpoint embeds everything
    assert len(other.texts) == 3
    titled = Counting()
    represent.vectors(titled, M(3), "desc_title", "enc-A", tmp_path)       # another variant too
    assert len(titled.texts) == 3
    changed = M(3)
    changed[1]["description"] = "rewritten"
    again = Counting()
    represent.vectors(again, changed, "desc", "enc-A", tmp_path)           # a changed text is embedded again
    assert again.texts == ["rewritten"]


def test_an_unreadable_store_is_rebuilt_not_trusted(tmp_path):
    represent.vectors(Counting(), M(4), "desc", "enc-A", tmp_path)
    represent.store_path(tmp_path, "enc-A", "desc").write_bytes(b"not an npz")
    again = Counting()
    X = represent.vectors(again, M(4), "desc", "enc-A", tmp_path)
    assert len(again.texts) == 4 and X.shape == (4, 2)


def test_without_a_cache_everything_is_embedded_each_time():
    m = Counting()
    info = {}
    represent.vectors(m, M(3), "desc", "enc-A", None, info=info)
    represent.vectors(m, M(3), "desc", "enc-A", None, info=info)
    assert len(m.texts) == 6 and info["embedded"] == 3 and info["store"] is None

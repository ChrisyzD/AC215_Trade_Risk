"""Chunking of extracted text (event_data.chunking): spans, order, overlap, edges, determinism. No dependencies."""

import itertools

import pytest

from trade_risk_processor.event_data import chunking

LOREM = ("Officials said the measure would apply to imports of hot-rolled coil and plate from several countries. "
         "Industry groups warned that buyers would face higher costs within weeks. The ministry will publish the "
         "final list of products before the duties take effect next month. Exporters asked for a delay. ")


def para(n: int, i: int = 0) -> str:
    words = (LOREM * (n // len(LOREM.split()) + 1)).split()[:n]
    words[0] = f"P{i}"
    return " ".join(words).rstrip(".") + "."


# ---------------------------------------------------------------- chunking


def test_chunking_spans_order_overlap_and_determinism():
    text = "\n".join([para(40, 0), para(120, 1), para(450, 2), para(15, 3), para(90, 4)])
    a = chunking.chunk(text, 200, 30, 40)
    assert a == chunking.chunk(text, 200, 30, 40)
    n_words = len(text.split())
    assert a[0]["token_start"] == 0 and a[-1]["token_end"] == n_words
    for c in a:
        assert text[c["char_start"]:c["char_end"]] == c["text"]
        assert c["n_tokens"] == len(c["text"].split()) <= 200 + 30
    for p, c in itertools.pairwise(a):
        assert p["token_start"] < c["token_start"] <= p["token_end"]          # in order, no gap
        assert c["overlap_tokens"] == p["token_end"] - c["token_start"] <= 30
    starts = {i for i, w in enumerate(text.split()) if i and text.split()[i - 1].endswith(".") and w[0].isupper()}
    assert any(c["token_start"] in starts for c in a[1:])                       # overlaps begin at sentences
    assert [c["chunk_index"] for c in a] == list(range(len(a)))


def test_chunking_edges():
    assert chunking.chunk("", 200, 30, 40) == [] and chunking.chunk("  \n ", 200, 30, 40) == []
    one = chunking.chunk(para(50), 200, 30, 40)
    assert len(one) == 1 and one[0]["overlap_tokens"] == 0
    run_on = " ".join(f"w{i}" for i in range(500))                               # no sentence or paragraph end
    c = chunking.chunk(run_on, 200, 0, 0)
    assert [x["n_tokens"] for x in c] == [200, 200, 100] and c[1]["token_start"] == 200
    tail = chunking.chunk("\n".join([para(190, 0), para(20, 1)]), 200, 30, 40)    # a 20-word tail is merged
    assert len(tail) == 1 and tail[0]["n_tokens"] == 210
    with pytest.raises(ValueError):
        chunking.chunk("a b", 10, 10, 0)

from collections import Counter

import pytest

from trade_risk_event_clustering import encoder
from trade_risk_event_clustering_model import finetune, track


def data():
    ev = {f"m{e}{i}": f"e{e}" for e in range(12) for i in range(4)}
    pos = [(f"m{e}{i}", f"m{e}{j}", f"e{e}") for e in range(12) for i in range(4) for j in range(i + 1, 4)]
    neg = [(f"m{e}0", f"m{e + 1}0", "RELATED_EVENT") for e in range(11)] + [(f"m{e}1", f"m{(e + 5) % 12}1", "SAME_TOPIC")
                                                                           for e in range(12)]
    return ev, pos, neg


def test_negatives_are_never_of_the_pairs_event_and_related_come_first():
    ev, pos, neg = data()
    T = finetune.triples(pos + [("m00", "m01", "e0")], neg + [("m00", "m02", "RELATED_EVENT")], ev, 1)
    assert all(n is None or ev[n] != e for _, _, n, e in T)
    rel = {frozenset(x[:2]) for x in neg if x[2] == "RELATED_EVENT"}
    for a, b, n, _ in T:
        if any(frozenset((x, y)) in rel for x in (a, b) for y in ev if ev[y] != ev[x]):
            assert frozenset((a, n)) in rel or frozenset((b, n)) in rel
    assert any(n is None for _, _, n, _ in T)


def test_no_batch_holds_an_event_twice_and_every_triple_is_used_once():
    ev, pos, neg = data()
    T = finetune.triples(pos, neg, ev, 1)
    B = finetune.batches(T, 8, ev, 3)
    for b in B:
        c = Counter(x for t in b for x in {t[3], *([ev[t[2]]] if t[2] else [])})
        assert max(c.values()) == 1 and 1 < len(b) <= 8
    used = [t for b in B for t in b]
    assert len(used) == len(set(used)) >= len(T) - 6
    assert finetune.batches(T, 8, ev, 3) == B and finetune.batches(T, 8, ev, 4) != B


def test_text_variants():
    m = {"description": "d", "title": "t"}
    assert encoder.text(m, "desc") == "d" and encoder.text(m, "desc_title") == "d | t"
    with pytest.raises(ValueError):
        encoder.text(m, "x")


def test_tracking_is_off_by_default(monkeypatch):
    monkeypatch.delenv("WANDB_MODE", raising=False)
    assert track.start("bge", "cluster", {}, "g") is None
    assert track.flat({"a": {"b": 1, "c": "x", "d": True}, "e": 2.0}) == {"a/b": 1, "e": 2.0}

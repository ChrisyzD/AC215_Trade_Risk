"""The copied vocabulary must stay identical to rag-baseline's, the source of truth for alerts."""

import ast
from pathlib import Path

import pytest

from trade_risk_api import vocab

BASELINE_VOCAB = Path(__file__).resolve().parents[2] / "rag-baseline/src/trade_risk_baseline/vocab.py"
COPIED = ["Implementer", "InstrumentGroup", "Direction", "Stage", "Severity", "ProductScope", "TextSource"]


def _literals(path: Path) -> dict[str, tuple[str, ...]]:
    out = {}
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Subscript):
            name = node.targets[0].id
            sl = node.value.slice
            elts = sl.elts if isinstance(sl, ast.Tuple) else [sl]
            out[name] = tuple(e.value for e in elts)
    return out


@pytest.mark.skipif(not BASELINE_VOCAB.exists(), reason="rag-baseline not checked out")
@pytest.mark.parametrize("name", COPIED)
def test_copied_vocab_matches_baseline(name):
    assert vocab.values(getattr(vocab, name)) == _literals(BASELINE_VOCAB)[name]


def test_labels_cover_vocab():
    assert set(vocab.LABELS["stage"]) == set(vocab.values(vocab.Stage))
    assert set(vocab.LABELS["instrument_group"]) == set(vocab.values(vocab.InstrumentGroup))
    assert set(vocab.LABELS["impact_channel"]) == set(vocab.values(vocab.ImpactChannel))
    assert set(vocab.LABELS["trigger"]) == set(vocab.values(vocab.Trigger))
    assert set(vocab.LABELS["sector"]) == set(vocab.values(vocab.Sector))


def test_country_normalisation():
    assert vocab.normalise_country("de") == "EU"
    assert vocab.normalise_country("GB") == "GB"
    assert vocab.as_implementer("VN") == "other"
    assert vocab.as_implementer("FR") == "EU"
    assert vocab.normalise_country("other") == "other"

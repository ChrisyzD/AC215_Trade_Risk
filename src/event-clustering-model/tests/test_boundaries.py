"""Architecture guards: offline research depends on one production inference implementation."""

from trade_risk_event_clustering import inference
from trade_risk_event_clustering_model import cli, io, artifacts


def test_research_uses_shared_dispatcher_and_owns_dataset_readers():
    assert cli.run_method is inference.run_method
    assert callable(io.mentions) and callable(io.reference) and callable(io.pairs)


def test_export_refuses_missing_checkpoint(tmp_path):
    import pytest
    from trade_risk_event_clustering.registry import Unavailable
    with pytest.raises(Unavailable, match="completed"):
        artifacts.export(tmp_path / "not-trained", tmp_path / "artifact", "future-v1")
    assert not (tmp_path / "artifact").exists()

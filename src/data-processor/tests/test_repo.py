"""Where the repository is: TRADE_RISK_REPO_ROOT, else the checkout around the package."""

from trade_risk_processor import repo
from trade_risk_processor.layer1_eval import config


def test_the_root_is_the_checkout_unless_the_environment_names_one(monkeypatch, tmp_path):
    monkeypatch.delenv(repo.ENV, raising=False)
    root = repo.root()
    assert (root / "src" / "data-processor" / "pyproject.toml").exists()
    assert config.REPO == root and config.SERVICE == root / "src" / "data-processor"
    monkeypatch.setenv(repo.ENV, str(tmp_path))
    assert repo.root() == tmp_path

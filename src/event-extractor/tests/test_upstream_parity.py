"""The extractor restates a few data-processor definitions instead of importing its code (upstream.py, runs.py, the
disruption vocabularies). These tests pin each one to the processor's source in this checkout: same code (compared as
syntax trees, names aside) or same values. They read the processor's files as text and never import them; without
the checkout (the extractor on its own) they are skipped."""

import ast
from pathlib import Path

import pytest

from trade_risk_event_extractor import config, disruption, upstream

PROC = config.REPO_ROOT / "src" / "data-processor" / "src" / "trade_risk_processor"
pytestmark = pytest.mark.skipif(not PROC.exists(), reason="no data-processor checkout next to the extractor")
HERE = Path(upstream.__file__).parent


def _defs(path: Path) -> dict[str, ast.AST]:
    tree = ast.parse(path.read_text())
    out = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            out[node.name] = node
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            out[node.targets[0].id] = node.value
    return out


def _body(node: ast.AST) -> str:
    """The definition without its name (bodies are compared, so a renamed copy still matches)."""
    if isinstance(node, ast.FunctionDef):
        node = ast.FunctionDef(name="_", args=node.args, body=node.body, decorator_list=[], returns=node.returns,
                               type_comment=None, type_params=[])
    return ast.dump(node, annotate_fields=False, include_attributes=False)


def test_runs_is_the_processors_file():
    assert (HERE / "runs.py").read_bytes() == (PROC / "runs.py").read_bytes()


@pytest.mark.parametrize("ours,file,theirs", [
    ("clean_title", "layer1_eval/rules.py", "clean_title"),
    ("dedupe_key", "layer1_eval/rules.py", "dedupe_key"),
    ("SUFFIX", "layer1_eval/rules.py", "SUFFIX"),
    ("PREFIX", "layer1_eval/rules.py", "PREFIX"),
    ("NON_ALNUM", "layer1_eval/rules.py", "NON_ALNUM"),
    ("week_start", "layer1.py", "week_start"),
    ("read_fetch_log", "fulltext.py", "read"),
    ("select_attempt", "fulltext.py", "select"),
])
def test_upstream_helpers_match_the_processor(ours, file, theirs):
    assert _body(_defs(HERE / "upstream.py")[ours]) == _body(_defs(PROC / file)[theirs])


def test_disruption_vocabularies_are_layer3s():
    vocab = _defs(PROC / "layer3_vocab.py")
    for name in ("DISRUPTION_TYPES", "CHOKEPOINTS", "DISRUPTION_STATUSES"):
        assert getattr(disruption, name) == ast.literal_eval(vocab[name]), name


def test_store_cap_and_data_dir_are_the_processors():
    cfg = (PROC / "config.py").read_text()
    assert f"STORE_MAX_CHARS = {config.STORE_MAX_CHARS:_}" in cfg
    assert 'DATA_DIR = Path(os.environ.get("PROCESSOR_DATA_DIR", "data"))' in cfg
    assert 'OUT3_DIR = DATA_DIR / "processed/layer3"' in cfg

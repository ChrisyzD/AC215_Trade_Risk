"""The API's text module must be model-training's: same functions, and URL words as Jev saw them."""

import inspect
import json
from pathlib import Path

import pytest

from trade_risk_student_api import text

HERE = Path(__file__).parent
TRAINING = HERE.parents[1] / "model-training" / "src" / "trade_risk_training" / "text.py"


def test_slug_matches_jev_lab_on_real_urls():
    for c in json.loads((HERE / "fixtures" / "slug_cases.json").read_text())["cases"]:
        assert text.slug(c["url"]) == c["url_words"], c["url"]


@pytest.mark.skipif(not TRAINING.exists(), reason="src/model-training is not next to this service")
def test_same_functions_as_model_training():
    import importlib.util
    spec = importlib.util.spec_from_file_location("training_text", TRAINING)
    theirs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(theirs)
    assert text.TEXT_VERSION == theirs.TEXT_VERSION and text.FIELDS == theirs.FIELDS
    assert text.SLUG_JUNK.pattern == theirs.SLUG_JUNK.pattern and text.MAX_NAMES == theirs.MAX_NAMES
    for fn in ("slug", "_names", "render", "render_rows"):
        assert inspect.getsource(getattr(text, fn)) == inspect.getsource(getattr(theirs, fn)), fn

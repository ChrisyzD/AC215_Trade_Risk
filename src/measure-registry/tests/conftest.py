from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixture_data() -> Path:
    """A data dir laid out like a real one, holding small real FR responses recorded on 2026-11-01."""
    return FIXTURES / "data"

"""Shared by every test module: layer 2 is scored by Jev unless a test asks for the student, as the tests written
before the student became the default (config.LAYER2_SCORER) expect, and no test reaches the student API."""

import pytest

from trade_risk_processor import config


@pytest.fixture(autouse=True)
def jev_scores_layer2(monkeypatch):
    monkeypatch.setattr(config, "LAYER2_SCORER", "jev")
    monkeypatch.setattr(config, "STUDENT_URL", "http://student.invalid")
    monkeypatch.setattr(config, "STUDENT_RETRY_WAIT_S", 0.0)

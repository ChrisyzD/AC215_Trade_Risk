"""The API on the tiny test bundle (tests/fixtures/tiny_bundle, made by src/model-training/scripts/make_tiny_bundle.py):
real loading, tokenizer, ONNX Runtime and self-check; random weights."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from trade_risk_student_api.app import create_app
from trade_risk_student_api.model import Student

BUNDLE = Path(__file__).parent / "fixtures" / "tiny_bundle"


@pytest.fixture(scope="session")
def student():
    return Student(BUNDLE)


@pytest.fixture
def client(student):
    return TestClient(create_app(student))

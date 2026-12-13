from datetime import date

import pytest
from factories import event, evidence, settled, version
from fastapi.testclient import TestClient

from trade_risk_api import config
from trade_risk_api.api import create_app
from trade_risk_api.store import Store


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No test reaches Gemini, and every test sees the same default as-of logic."""
    monkeypatch.setattr(config, "GEMINI_API_KEY", None)
    monkeypatch.setattr(config, "GEMINI_USE_VERTEX", False)
    monkeypatch.setattr(config, "DEFAULT_AS_OF", None)
    # as on a machine with Google credentials: which backend is chosen then depends only on the settings a test makes
    monkeypatch.setattr(config, "adc_available", lambda: True)
    # no stored links unless a test makes a store: the rules link every report, whatever this machine's .env says
    from trade_risk_api.v2 import link_store

    monkeypatch.setattr(config, "LINKS_DIR", None)
    monkeypatch.setattr(config, "LINKS_JOB", False)
    monkeypatch.setattr(config, "LINKS_CHECK_S", 0.0)
    link_store.STORE.reset()


@pytest.fixture
def small_store() -> Store:
    """Hand-built events around the brief week of Monday 2026-10-19 (window 10-12 .. 10-18)."""
    return Store([
        event("ev-new", [version(1, "2026-10-14", "proposal", 0.30)],
              evidence=[evidence("n1", "2026-10-13T09:00:00+00:00")]),
        event("ev-changed", [version(1, "2026-10-01", "rumor", 0.10), version(2, "2026-10-15", "proposal", 0.40)],
              instrument_group="trade_defence"),
        event("ev-watch", [version(1, "2026-10-01", "passed", 0.80, eff="2026-12-01"),
                           version(2, "2026-10-16", "passed", 0.85, eff="2026-12-01")]),
        event("ev-gb", [version(1, "2026-10-14")], implementer="GB"),
        event("ev-cars", [version(1, "2026-10-14")], hs_codes=["8703"], sectors=["vehicles_parts"]),
        event("ev-future", [version(1, "2026-10-20")]),
        event("ev-expired", [version(1, "2026-07-01")]),
        settled("ev-settled", [version(1, "2026-03-02", "rumor", 0.2), version(2, "2026-04-06", "proposal", 0.7)],
                "in_force", "2026-05-01"),
    ], seed="small")


@pytest.fixture
def client(small_store, monkeypatch) -> TestClient:
    # small_store holds an event from 10-20, which would push the default demo week out by one.
    monkeypatch.setattr(config, "DEFAULT_AS_OF", date(2026, 10, 19))
    return TestClient(create_app(store=small_store))


@pytest.fixture(scope="session")
def seed_store() -> Store:
    return Store.from_jsonl(config.SEED_PATH)


@pytest.fixture(autouse=True)
def no_event_membership():
    """Tests never read a membership file from the shell's API_EVENT_MEMBERSHIP_PATH; a test pins its own."""
    from trade_risk_api.v2 import membership

    membership.STORE.pin(None)
    yield
    membership.STORE.reset()


@pytest.fixture(autouse=True)
def storyline_cards(monkeypatch):
    """Tests written before milestone 5 read one card per storyline; event cards (the default) are tested in
    test_event_cards.py, which sets the unit itself."""
    from trade_risk_api.v2 import stories

    monkeypatch.setattr(stories, "UNIT", "storyline")

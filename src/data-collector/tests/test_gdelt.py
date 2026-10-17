import time

import httpx
import pytest

from trade_risk_collector import gdelt

TS = "20261017180000"


@pytest.mark.parametrize("ts", ["20261017180000", "20261017184500", "20260101000000", "20261231234500"])
def test_parse_ts_accepts_grid_timestamps(ts):
    assert gdelt.parse_ts(ts) == ts


@pytest.mark.parametrize(
    "ts",
    [
        "20261017181000",  # not on the 15-min grid
        "20261017180030",  # seconds
        "2026101718",      # too short
        "2026101718000",   # 13 digits (strptime alone would accept this)
        "2026-10-17",      # wrong format
        "20261399180000",  # month 13
    ],
)
def test_parse_ts_rejects(ts):
    with pytest.raises(ValueError):
        gdelt.parse_ts(ts)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda s: None)


def client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_gkg_retries_network_errors():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) < 3:
            raise httpx.ConnectError("boom", request=request)
        return httpx.Response(200, content=b"zip")

    with client(handler) as c:
        assert gdelt.fetch_gkg(TS, c) == b"zip"
    assert len(calls) == 3


def test_fetch_gkg_retries_5xx():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(503) if len(calls) == 1 else httpx.Response(200, content=b"zip")

    with client(handler) as c:
        assert gdelt.fetch_gkg(TS, c) == b"zip"
    assert len(calls) == 2


def test_fetch_gkg_gives_up_after_last_attempt():
    calls = []

    def handler(request):
        calls.append(1)
        raise httpx.ConnectError("boom", request=request)

    with client(handler) as c, pytest.raises(httpx.ConnectError):
        gdelt.fetch_gkg(TS, c)
    assert len(calls) == 3


def test_fetch_gkg_404_is_not_retried():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(404)

    with client(handler) as c:
        assert gdelt.fetch_gkg(TS, c) is None
    assert len(calls) == 1

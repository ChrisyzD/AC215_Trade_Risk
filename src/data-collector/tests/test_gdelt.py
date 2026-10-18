import time

import httpx
import pytest

from trade_risk_collector import config, gdelt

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


@pytest.fixture
def sleeps(monkeypatch) -> list:
    out = []
    monkeypatch.setattr(time, "sleep", out.append)
    return out


def test_fetch_gkg_429_honours_retry_after(sleeps):
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "7"})
        return httpx.Response(200, content=b"zip")

    with client(handler) as c:
        assert gdelt.fetch_gkg(TS, c) == b"zip"
    assert sleeps == [7]


def test_fetch_gkg_429_is_bounded(sleeps):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(429, headers={"Retry-After": "3600"})

    with client(handler) as c, pytest.raises(httpx.HTTPStatusError) as e:
        gdelt.fetch_gkg(TS, c)
    assert len(calls) == config.HTTP_RETRIES
    assert sleeps == [config.MAX_RETRY_AFTER_S] * (config.HTTP_RETRIES - 1)  # capped, not 1 hour
    assert gdelt.is_outage(e.value) and not gdelt.is_forbidden(e.value)


@pytest.mark.parametrize("retry_after", [None, "Wed, 21 Oct 2026 07:28:00 GMT"])
def test_fetch_gkg_429_without_seconds_uses_backoff(sleeps, retry_after):
    headers = {"Retry-After": retry_after} if retry_after else {}
    with client(lambda request: httpx.Response(429, headers=headers)) as c, pytest.raises(httpx.HTTPStatusError):
        gdelt.fetch_gkg(TS, c)
    assert sleeps == [1, 2]


def test_fetch_gkg_403_fails_fast():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(403)

    with client(handler) as c, pytest.raises(httpx.HTTPStatusError) as e:
        gdelt.fetch_gkg(TS, c)
    assert len(calls) == 1
    assert gdelt.is_forbidden(e.value) and not gdelt.is_outage(e.value)


def test_error_classification():
    req = httpx.Request("GET", gdelt.gkg_url(TS))

    def status_error(code):
        return httpx.HTTPStatusError("x", request=req, response=httpx.Response(code, request=req))

    assert gdelt.is_outage(httpx.ConnectError("x", request=req))
    assert gdelt.is_outage(httpx.ReadTimeout("x", request=req))
    assert gdelt.is_outage(status_error(503))
    assert not gdelt.is_outage(status_error(400))
    assert not gdelt.is_outage(ValueError("bad zip"))  # parse / storage errors say nothing about GDELT

"""Talking to GDELT: validate batch timestamps, find the latest batch, download GKG zips"""

import logging
import time
from datetime import datetime, timedelta

import httpx

from trade_risk_collector import config

log = logging.getLogger(__name__)


def gkg_url(ts: str) -> str:
    """Timestamp -> download URL of that GKG batch"""
    return f"{config.BASE_URL}/{ts}.gkg.csv.zip"


def parse_ts(s: str) -> str:
    """Validate a batch timestamp: 14 digits YYYYMMDDHHMMSS on the 15-minute grid. Returns it unchanged."""
    if len(s) != 14 or not s.isdigit():
        raise ValueError(f"{s!r}: expected 14 digits YYYYMMDDHHMMSS")
    try:
        t = datetime.strptime(s, config.TS_FORMAT)
    except ValueError:
        raise ValueError(f"{s!r}: not a valid date/time") from None
    if t.minute % config.BATCH_MINUTES or t.second:
        raise ValueError(
            f"{s!r}: GKG batches are published every {config.BATCH_MINUTES} min "
            "(minutes 00/15/30/45, seconds 00)"
        )
    return s


def prev_ts(ts: str) -> str:
    """The batch 15 minutes before ts"""
    t = datetime.strptime(ts, config.TS_FORMAT) - timedelta(minutes=config.BATCH_MINUTES)
    return t.strftime(config.TS_FORMAT)


def _get(client: httpx.Client, url: str) -> httpx.Response:
    """GET with retries on network errors and 5xx. 4xx (incl. 404) is returned as-is, never retried."""
    for attempt in range(1, config.HTTP_RETRIES + 1):
        try:
            resp = client.get(url, timeout=config.HTTP_TIMEOUT)
        except httpx.TransportError as e:
            err: Exception = e
        else:
            if resp.status_code < 500:
                return resp
            err = httpx.HTTPStatusError(f"server error {resp.status_code}", request=resp.request, response=resp)
        if attempt == config.HTTP_RETRIES:
            raise err
        delay = config.RETRY_BACKOFF_S * 2 ** (attempt - 1)
        log.warning("%s failed (%s), retry %d/%d in %ss", url, err, attempt, config.HTTP_RETRIES - 1, delay)
        time.sleep(delay)
    raise AssertionError("unreachable")


def latest_ts(client: httpx.Client) -> str:
    """Read lastupdate.txt and return the newest GDELT timestamp"""
    resp = _get(client, f"{config.BASE_URL}/lastupdate.txt")
    resp.raise_for_status()
    url = resp.text.split()[-1]
    assert url.endswith(".gkg.csv.zip"), url
    return url.rsplit("/", 1)[-1][:14]  # first 14 chars are the timestamp, e.g. 20261016014500


def fetch_gkg(ts: str, client: httpx.Client) -> bytes | None:
    """Download one GKG batch. Returns None if GDELT hasn't published it (404)."""
    resp = _get(client, gkg_url(ts))
    if resp.status_code == 404:
        log.warning("GKG not published: %s", ts)
        return None
    resp.raise_for_status()
    log.info("Downloaded %s (%d bytes)", ts, len(resp.content))
    return resp.content


def find_available(ts: str, client: httpx.Client) -> tuple[str, bytes, int] | None:
    """Starting at ts, step back 15 min at a time until a GKG batch exists.
    Returns (actual timestamp, zip_bytes, lookback) or None if nothing within MAX_LOOKBACK"""
    for lookback in range(config.MAX_LOOKBACK + 1):
        data = fetch_gkg(ts, client)
        if data is not None:
            return ts, data, lookback
        ts = prev_ts(ts)
    return None

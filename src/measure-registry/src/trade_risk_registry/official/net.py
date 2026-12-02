"""The only module that touches the network: one GET at a time, an honest user agent, a pause after each request
and a few retries on transient failures. Tests replace `get`."""

from __future__ import annotations

import logging
import time
import urllib.error
import urllib.request

from . import sources

log = logging.getLogger(__name__)


class NotFound(Exception):
    """404 or 410: the page does not exist (the end of a paged feed, for example)."""


def get(url: str, accept: str = sources.JSON, timeout: float = sources.TIMEOUT_S) -> bytes:
    last: Exception | None = None
    for attempt in range(sources.RETRIES):
        req = urllib.request.Request(url, headers={"User-Agent": sources.USER_AGENT, "Accept": accept})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (fixed https hosts)
                body = resp.read()
            time.sleep(sources.SLEEP_S)
            return body
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                time.sleep(sources.SLEEP_S)
                raise NotFound(url) from e
            if e.code not in (429, 500, 502, 503, 504):
                raise
            last = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
        wait = sources.SLEEP_S * 2 ** (attempt + 2)
        log.warning("GET %s failed (%s); retry in %.0f s", url, last, wait)
        time.sleep(wait)
    assert last is not None
    raise last

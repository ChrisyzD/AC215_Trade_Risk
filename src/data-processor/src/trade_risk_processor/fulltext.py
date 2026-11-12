"""Article text for layer 3: fetched from the article's URL, extracted with trafilatura, and logged.

Every fetch attempt is one line of an append-only log (layer 3 keeps one per week, a file per day): url, attempt_at,
via ("live"; another source, such as an archive, would add its own value), status, http_status, final_url,
content_type, bytes, chars, sha256, text (the whole extraction, up to STORE_MAX_CHARS), title, pub_date, extractor,
error. A line is never changed. The text an article is judged on is its URL's earliest ok attempt (select): a URL
that worked once is never fetched again, so its text never changes. A URL whose last attempt failed for a transient
reason (a timeout, a connection error, HTTP 408/425/429/5xx) is tried again on a later run, at most
FETCH_MAX_ATTEMPTS times within FETCH_RETRY_WINDOW_H of its first attempt (due). Other failures are final.

Polite by default: an honest user agent, robots.txt honoured (an explicit disallow blocks; a missing or unreadable
robots.txt does not), at most FETCH_PER_HOST requests at a time per host, Retry-After honoured on 429 and 503 (up to
FETCH_RETRY_AFTER_CAP_S), no paywall workarounds. Statuses:

    ok          a body of at least MIN_TEXT_CHARS characters
    too_short   a page, but less text than that (a paywall stub, a video page, an index)
    http_error  any status but 200 after redirects (http_status says which)
    timeout     no answer within FETCH_TIMEOUT_S
    not_html    another content type (PDF, image, ...)
    too_large   more than FETCH_MAX_BYTES
    not_url     the GKG identifier is not an http(s) URL
    robots      robots.txt disallows it for our agent
    error       anything else: DNS, TLS, connection, decoding, extraction
"""

import asyncio
import hashlib
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from trade_risk_processor import config

log = logging.getLogger(__name__)

STATUSES = ("ok", "too_short", "http_error", "timeout", "not_html", "too_large", "not_url", "robots", "error")
RETRY_HTTP = frozenset({408, 425, 429, 500, 502, 503, 504})
HTML_TYPES = ("text/html", "application/xhtml+xml", "text/plain")


def now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def extractor() -> str:
    import trafilatura

    return f"trafilatura {trafilatura.__version__}"


def extract(content: bytes, url: str) -> dict:
    """Main text, title and publication date of one page (bytes, so trafilatura detects the encoding itself)."""
    import trafilatura

    doc = trafilatura.bare_extraction(content, url=url, with_metadata=True, include_comments=False,
                                      include_tables=False)
    if doc is None:
        return {"text": "", "title": None, "pub_date": None}
    return {"text": (doc.text or "").strip(), "title": doc.title or None, "pub_date": doc.date or None}


def transient(a: dict) -> bool:
    return a["status"] in ("timeout", "error") or (a["status"] == "http_error" and a.get("http_status") in RETRY_HTTP)


def select(attempts: list[dict]) -> dict | None:
    """The attempt an article is judged on: its URL's earliest ok attempt; None when there is none."""
    good = [a for a in attempts if a["status"] == "ok"]
    return min(good, key=lambda a: a["attempt_at"]) if good else None


def report(attempts: list[dict]) -> dict | None:
    """The attempt to report for a URL: the selected one, else the latest failure, else None (never tried)."""
    return select(attempts) or (max(attempts, key=lambda a: a["attempt_at"]) if attempts else None)


def due(attempts: list[dict], at: datetime) -> bool:
    """Whether a URL should be fetched now: never tried; or no success yet, its latest failure transient, fewer than
    FETCH_MAX_ATTEMPTS tries, and still within FETCH_RETRY_WINDOW_H of the first."""
    if not attempts:
        return True
    if select(attempts) is not None or len(attempts) >= config.FETCH_MAX_ATTEMPTS:
        return False
    if not transient(max(attempts, key=lambda a: a["attempt_at"])):
        return False
    first = min(datetime.fromisoformat(a["attempt_at"]) for a in attempts)
    return at < first + timedelta(hours=config.FETCH_RETRY_WINDOW_H)


def read(paths: list[Path]) -> dict[str, list[dict]]:
    """url -> its attempts, oldest first, from log files. A line that cannot be read (a write cut short) is skipped
    with a warning; a later run then fetches that URL again."""
    out: dict[str, list[dict]] = {}
    bad = 0
    for p in paths:
        with p.open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    a = json.loads(line)
                except json.JSONDecodeError:
                    bad += 1
                    continue
                out.setdefault(a["url"], []).append(a)
    if bad:
        log.warning("%d unreadable lines in the fetch log (%s); their URLs are fetched again", bad,
                    ", ".join(p.name for p in paths))
    for a in out.values():
        a.sort(key=lambda x: x["attempt_at"])
    return out


def append(path: Path, attempts: list[dict]) -> None:
    """Add attempts to a log file, flushed to disk."""
    if not attempts:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for a in attempts:
            fh.write(json.dumps(a, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def fetch_all(urls: list[str], transport=None, keep_html: bool = False) -> list[dict]:
    """One attempt per distinct URL, in the order given. Never raises: every failure is an attempt with its status.
    transport: an httpx transport for tests (httpx.MockTransport); the network otherwise. keep_html adds the page's
    bytes as "html" to each attempt that got a 200 (the evaluation keeps them; the log never does)."""
    urls = list(dict.fromkeys(urls))
    return asyncio.run(_fetch_all(urls, transport, keep_html)) if urls else []


async def _fetch_all(urls: list[str], transport, keep_html: bool = False) -> list[dict]:
    import httpx

    hosts: dict[str, asyncio.Semaphore] = {}
    robots: dict[str, asyncio.Task] = {}
    total = asyncio.Semaphore(config.FETCH_CONCURRENCY)
    ext = extractor()
    async with httpx.AsyncClient(transport=transport, follow_redirects=True,
                                 timeout=httpx.Timeout(config.FETCH_TIMEOUT_S),
                                 headers={"User-Agent": config.FETCH_UA,
                                          "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5"}) as client:
        async def one(url: str) -> dict:
            parts = urlsplit(url) if isinstance(url, str) else None
            if not parts or parts.scheme not in ("http", "https") or not parts.hostname:
                return _attempt(url, "not_url", ext)
            host = parts.hostname.lower()
            if host not in robots:
                robots[host] = asyncio.ensure_future(_robots(client, f"{parts.scheme}://{parts.netloc}"))
            rp = await robots[host]
            if rp is not None and not rp.can_fetch(config.FETCH_ROBOTS_AGENT, url):
                return _attempt(url, "robots", ext)
            sem = hosts.setdefault(host, asyncio.Semaphore(config.FETCH_PER_HOST))
            async with total, sem:
                return await _get(client, url, ext, keep_html)

        return list(await asyncio.gather(*(one(u) for u in urls)))


async def _robots(client, origin: str) -> RobotFileParser | None:
    """The host's robots.txt rules, or None (allow everything) when there is none or it cannot be read."""
    try:
        r = await client.get(f"{origin}/robots.txt")
    except Exception:
        return None
    if r.status_code != 200:
        return None
    rp = RobotFileParser()
    rp.parse(r.text.splitlines())
    return rp


def _attempt(url, status: str, ext: str, at: datetime | None = None, **kw) -> dict:
    text = kw.pop("text", "") or ""
    text = text[:config.STORE_MAX_CHARS]
    return {"url": url, "attempt_at": _iso(at or now()), "via": "live", "status": status,
            "http_status": kw.get("http_status"), "final_url": kw.get("final_url"),
            "content_type": kw.get("content_type"), "bytes": kw.get("bytes"), "chars": len(text),
            "sha256": hashlib.sha256(text.encode()).hexdigest() if text else None, "text": text,
            "title": kw.get("title"), "pub_date": kw.get("pub_date"), "extractor": ext, "error": kw.get("error")}


async def _get(client, url: str, ext: str, keep_html: bool = False) -> dict:
    """One attempt: up to two requests when the first gets a short Retry-After (429, 503) or a connection error."""
    import httpx

    at = now()
    for i in range(2):
        try:
            async with client.stream("GET", url) as r:
                info = {"http_status": r.status_code, "final_url": str(r.url),
                        "content_type": r.headers.get("content-type")}
                if r.status_code != 200:
                    wait = _retry_after(r) if r.status_code in (429, 503) else None
                    if i == 0 and wait is not None:
                        await asyncio.sleep(wait)
                        continue
                    return _attempt(url, "http_error", ext, at, **info)
                ctype = (info["content_type"] or "").split(";")[0].strip().lower()
                if ctype and not ctype.startswith(HTML_TYPES):
                    return _attempt(url, "not_html", ext, at, **info)
                body, size = bytearray(), int(r.headers.get("content-length") or 0)
                if size > config.FETCH_MAX_BYTES:
                    return _attempt(url, "too_large", ext, at, bytes=size, **info)
                async for chunk in r.aiter_bytes():
                    body += chunk
                    if len(body) > config.FETCH_MAX_BYTES:
                        return _attempt(url, "too_large", ext, at, bytes=len(body), **info)
            x = await asyncio.to_thread(extract, bytes(body), info["final_url"])
            status = "ok" if len(x["text"]) >= config.MIN_TEXT_CHARS else "too_short"
            a = _attempt(url, status, ext, at, bytes=len(body), text=x["text"], title=x["title"],
                         pub_date=x["pub_date"], **info)
            return a | {"html": bytes(body)} if keep_html else a
        except httpx.TimeoutException as e:
            return _attempt(url, "timeout", ext, at, error=f"{type(e).__name__}")
        except httpx.TransportError as e:
            if i == 0:
                await asyncio.sleep(2)
                continue
            return _attempt(url, "error", ext, at, error=f"{type(e).__name__}: {e}"[:300])
        except Exception as e:  # decoding, extraction: never fatal
            return _attempt(url, "error", ext, at, error=f"{type(e).__name__}: {e}"[:300])
    return _attempt(url, "error", ext, at, error="retries exhausted")


def _retry_after(r) -> float | None:
    """Seconds to wait from a Retry-After header in seconds, when it is short enough to wait for."""
    v = r.headers.get("retry-after", "")
    try:
        s = float(v)
    except ValueError:
        return None
    return s if 0 <= s <= config.FETCH_RETRY_AFTER_CAP_S else None

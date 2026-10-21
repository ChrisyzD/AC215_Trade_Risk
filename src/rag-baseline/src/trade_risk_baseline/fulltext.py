"""Fetch article bodies -- late, and only for documents that survived retrieval.

Indexing 30k URLs would mean paywalls, JS rendering and days of runtime for a question
this stage is not asking. Retrieval runs on GKG cards; only the handful of documents that
actually reach a prompt get their body fetched, which is a few hundred requests per run.

Failure is normal and never fatal: a document that cannot be fetched falls back to its
card, and the caller records which was used via ``text_source``.
"""

import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import httpx

from trade_risk_baseline import config

log = logging.getLogger(__name__)

UA = "Mozilla/5.0 (compatible; TradeRiskWeekly/0.1; AC215 academic research)"


def cache_path(url: str, directory: Path | None = None) -> Path:
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
    return (directory or config.FULLTEXT_DIR) / f"{digest}.txt"


def extract(html: str) -> str:
    import trafilatura

    text = trafilatura.extract(html, include_comments=False, include_tables=False)
    return (text or "").strip()


def fetch_one(url: str, client: httpx.Client, directory: Path | None = None) -> str:
    """Body text for one URL, or '' if it cannot be had. Cached on disk, failures included."""
    p = cache_path(url, directory)
    if p.exists():
        return p.read_text(encoding="utf-8")

    text = ""
    try:
        resp = client.get(url, timeout=config.FULLTEXT_TIMEOUT, follow_redirects=True,
                          headers={"User-Agent": UA})
        if resp.status_code == 200:
            text = extract(resp.text)[: config.FULLTEXT_MAX_CHARS]
        else:
            log.debug("fulltext %s -> HTTP %d", url, resp.status_code)
    except Exception as e:  # network, TLS, decoding, parser -- all non-fatal
        log.debug("fulltext %s failed: %r", url, e)

    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")  # cache the miss too: do not retry all run
    return text


def fetch_many(urls: list[str], directory: Path | None = None) -> dict[str, str]:
    """Bodies for many URLs. Returns url -> text, '' where extraction produced nothing."""
    if not config.FULLTEXT_ENABLED or not urls:
        return {u: "" for u in urls}

    unique = list(dict.fromkeys(urls))
    with httpx.Client() as client:
        with ThreadPoolExecutor(max_workers=config.FULLTEXT_CONCURRENCY) as pool:
            texts = list(pool.map(lambda u: fetch_one(u, client, directory), unique))

    got = sum(1 for t in texts if t)
    log.info("fulltext: %d/%d URLs yielded body text", got, len(unique))
    return dict(zip(unique, texts))


def fetched_at() -> str:
    """Timestamp of the fetch, recorded because the body is today's, not the as-of date's."""
    return datetime.now(timezone.utc).isoformat()

"""Article page retrieval and main-text extraction, after rag-baseline's fulltext.py (httpx, trafilatura, results
cached per article on disk, failures cached too), with these differences:

- robots.txt is honoured for every host a request reaches (redirects are followed hop by hop); an unreachable or
  5xx robots.txt counts as a disallow, a 401/403 one too, other 4xx as no rules (RFC 9309, conservatively);
- one request at a time per host with a delay (or the host's Crawl-delay if longer), a few at a time overall;
- timeouts, network errors, 429 and 5xx are transient: retried with backoff in the run, and again in a later run;
- only public pages: no cookies, logins, JavaScript or paywall workarounds; 401/402/403/451 are access_denied;
- the full extracted text is kept (no 4,000-character cut);
- HTTP 200 is never success on its own: a page is `ok` only when the extracted text, after cleaning.clean, has at
  least min_words words and the page still carries the article's headline (title_overlap), else no_text, too_short
  or content_mismatch.

httpx and trafilatura are main dependencies (layer 3 fetches with them too) and are imported only where used.
"""

import gzip
import hashlib
import json
import logging
import os
import threading
import time
import urllib.robotparser
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from trade_risk_event_extractor import runs
from trade_risk_event_extractor.upstream import NON_ALNUM, clean_title, dedupe_key

log = logging.getLogger(__name__)

TRANSIENT_STATUSES = {"timeout", "network_error", "robots_unavailable"}   # plus http_error with 429 or 5xx
STOP = frozenset(("the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "by", "at", "from", "as", "is",
                 "are", "was", "were", "be", "its", "it", "this", "that", "after", "over", "amid", "says", "say",
                 "said", "new", "will"))


def html_sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def text_sha(t: str) -> str:
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def _write(path: Path, data: bytes) -> None:
    """Atomic: a temp file in the same folder, then renamed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


# ---------------------------------------------------------------- cache


class Cache:
    """fetch/<article_id>.json (the last fetch record), html/<article_id>.html.gz (the page, when one was read), and
    extract/<article_id>-<extract fingerprint>.json (the extraction of that page). Mutable and local; runs record the
    hashes of what they used."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def record(self, aid: str) -> dict | None:
        p = self.root / "fetch" / f"{aid}.json"
        return json.loads(p.read_text()) if p.exists() else None

    def put_record(self, aid: str, rec: dict) -> None:
        _write(self.root / "fetch" / f"{aid}.json", json.dumps(rec, indent=1, sort_keys=True).encode())

    def html(self, aid: str, sha: str) -> bytes | None:
        p = self.root / "html" / f"{aid}.html.gz"
        if not p.exists():
            return None
        b = gzip.decompress(p.read_bytes())
        return b if html_sha(b) == sha else None

    def put_html(self, aid: str, b: bytes) -> None:
        _write(self.root / "html" / f"{aid}.html.gz", gzip.compress(b, mtime=0))

    def extraction(self, aid: str, fp: str, sha: str) -> dict | None:
        p = self.root / "extract" / f"{aid}-{fp}.json"
        if not p.exists():
            return None
        e = json.loads(p.read_text())
        return e if e.get("html_sha256") == sha else None

    def put_extraction(self, aid: str, fp: str, e: dict) -> None:
        _write(self.root / "extract" / f"{aid}-{fp}.json", json.dumps(e, ensure_ascii=False).encode("utf-8"))


def reuse(rec: dict | None, policy: str) -> bool:
    """Whether a cached fetch record is used instead of fetching again. policy: none (reuse every record), transient
    (fetch again after a transient failure; the default), failed (fetch again after any failure), all (refetch)."""
    if rec is None or policy == "all":
        return False
    if policy == "none" or rec["fetch_status"] == "fetched":
        return True
    return not rec["transient"] if policy == "transient" else False


# ---------------------------------------------------------------- fetch


class Fetcher:
    """Polite GETs: robots.txt per host, one request at a time per host with a delay, bounded retries."""

    def __init__(self, cfg: dict, client=None, sleep=time.sleep, clock=time.monotonic):
        import httpx

        self.cfg, self.sleep, self.clock, self.httpx = cfg, sleep, clock, httpx
        self.client = client or httpx.Client(
            headers={"User-Agent": cfg["user_agent"]}, follow_redirects=False,
            timeout=httpx.Timeout(cfg["read_timeout_s"], connect=cfg["connect_timeout_s"]),
            limits=httpx.Limits(max_connections=cfg["global_concurrency"]))
        self.host_lock = defaultdict(threading.Lock)
        self.last: dict[str, float] = {}
        self.robots: dict[str, tuple[str, object]] = {}
        self.guard = threading.Lock()
        self.requests = 0                        # HTTP requests made (tests and statistics)

    # One request to a host, honouring its delay. Returns (status, headers, body bytes or None, final error)
    def _request(self, url: str, read_body: bool, delay: float):
        host = urlsplit(url).netloc.lower()
        with self.host_lock[host]:
            wait = self.last.get(host, float("-inf")) + delay - self.clock()
            if wait > 0:
                self.sleep(wait)
            try:
                with self.guard:
                    self.requests += 1
                with self.client.stream("GET", url) as r:
                    if not read_body:
                        return r.status_code, r.headers, None, None
                    buf = bytearray()
                    for part in r.iter_bytes():
                        buf += part
                        if len(buf) > self.cfg["max_bytes"]:
                            return r.status_code, r.headers, None, "too_large"
                    return r.status_code, r.headers, bytes(buf), None
            except self.httpx.TimeoutException as e:
                return None, None, None, f"timeout: {type(e).__name__}"
            except self.httpx.HTTPError as e:
                return None, None, None, f"network_error: {type(e).__name__}: {e}"[:300]
            finally:
                self.last[host] = self.clock()

    def _robots(self, url: str) -> tuple[str, object]:
        """('allowed'|'denied'|'unavailable', parser or None) for the URL's host, fetched once per host."""
        s = urlsplit(url)
        origin = f"{s.scheme}://{s.netloc.lower()}"
        with self.guard:
            if origin in self.robots:
                return self.robots[origin]
        robots_url, status, body, err = origin + "/robots.txt", None, None, None
        for _ in range(self.cfg["max_redirects"] + 1):           # robots.txt may redirect (often to https or www)
            status, headers, body, err = self._request(robots_url, True, self.cfg["domain_delay_s"])
            if status in (301, 302, 303, 307, 308) and headers.get("location"):
                robots_url = urljoin(robots_url, headers["location"])
                continue
            break
        if err or status is None or status >= 500 or status == 429:
            out = ("unavailable", None)
        elif status in (401, 403):
            out = ("denied", None)
        elif status == 200 and body is not None:
            rp = urllib.robotparser.RobotFileParser()
            rp.parse(body.decode("utf-8", "replace").splitlines())
            out = ("allowed", rp)
        else:                                                       # 404 and other 4xx: no rules
            out = ("allowed", None)
        if out[0] != "unavailable":                                 # asked again on the next attempt
            with self.guard:
                self.robots[origin] = out
        return out

    def _delay(self, rp) -> float:
        cd = rp.crawl_delay(self.cfg["robots_agent"]) if rp is not None else None
        return max(self.cfg["domain_delay_s"], float(cd or 0))

    def fetch(self, url: str) -> tuple[dict, bytes | None]:
        """One article URL -> (fetch record, page bytes when fetch_status is 'fetched')."""
        rec = {"url": url, "final_url": None, "http_status": None, "content_type": None, "robots": None,
               "attempts": 0, "fetched_at": None, "fetch_status": None, "transient": False, "error": None,
               "html_sha256": None, "html_bytes": None}
        if urlsplit(url).scheme not in ("http", "https"):
            return rec | {"fetch_status": "invalid_url"}, None
        current = url
        for attempt in range(1, self.cfg["max_attempts"] + 1):
            rec["attempts"] = attempt
            _, retry_after, body = self._follow(current, rec)
            if rec["fetch_status"] == "fetched" or not rec["transient"] or attempt == self.cfg["max_attempts"]:
                return rec, body
            wait = self.cfg["backoff_s"] * 2 ** (attempt - 1)
            if retry_after is not None:
                wait = max(wait, min(retry_after, self.cfg["max_retry_after_s"]))
            self.sleep(wait)
        return rec, None

    def _follow(self, url: str, rec: dict):
        """One attempt: follow redirects hop by hop, robots checked per hop. Fills rec; returns (status,
        retry_after, body)."""
        rec.update(fetch_status=None, transient=False, error=None)
        for _ in range(self.cfg["max_redirects"] + 1):
            robots, rp = self._robots(url)
            rec["robots"] = robots
            if robots == "unavailable":
                rec.update(fetch_status="robots_unavailable", transient=True, final_url=url)
                return None, None, None
            if robots == "denied" or (rp is not None and not rp.can_fetch(self.cfg["robots_agent"], url)):
                rec.update(fetch_status="robots_disallowed", final_url=url, robots="disallowed")
                return None, None, None
            status, headers, body, err = self._request(url, True, self._delay(rp))
            rec.update(fetched_at=runs.now(), final_url=url, http_status=status)
            if err:
                kind = err.split(":")[0]
                rec.update(fetch_status=kind, transient=kind in TRANSIENT_STATUSES, error=err)
                return status, None, None
            rec["content_type"] = headers.get("content-type")
            if status in (301, 302, 303, 307, 308) and headers.get("location"):
                url = urljoin(url, headers["location"])
                continue
            retry_after = _retry_after(headers)
            if status == 200:
                ct = (rec["content_type"] or "").lower()
                if "html" not in ct and "xml" not in ct:
                    rec["fetch_status"] = "not_html"
                    return status, None, None
                rec.update(fetch_status="fetched", html_sha256=html_sha(body), html_bytes=len(body))
                return status, None, body
            if status in (401, 402, 403, 451):
                rec["fetch_status"] = "access_denied"
            elif status in (404, 410):
                rec["fetch_status"] = "not_found"
            else:
                rec.update(fetch_status="http_error", transient=status == 429 or status >= 500)
            return status, retry_after, None
        rec.update(fetch_status="too_many_redirects")
        return None, None, None

    def fetch_many(self, items: list[tuple[str, str]]) -> dict[str, tuple[dict, bytes | None]]:
        """(article_id, url) pairs -> {article_id: (record, bytes)}, at most global_concurrency at once."""
        with ThreadPoolExecutor(max_workers=self.cfg["global_concurrency"]) as pool:
            return dict(zip([a for a, _ in items], pool.map(lambda x: self.fetch(x[1]), items)))


def _retry_after(headers) -> float | None:
    v = headers.get("retry-after") if headers is not None else None
    try:
        return float(v) if v is not None else None
    except ValueError:
        return None


# ---------------------------------------------------------------- extract


def extractor_version() -> str:
    import trafilatura

    return f"trafilatura {trafilatura.__version__}"


def extract(html: bytes, url: str, cfg: dict) -> dict:
    """Main text of a page: {text (one paragraph per line, or None), page_title, page_date}. Run in one thread."""
    import trafilatura

    out = trafilatura.extract(html, url=url, output_format="json", with_metadata=True,
                              include_comments=cfg["include_comments"], include_tables=cfg["include_tables"],
                              favor_precision=cfg["favor_precision"], deduplicate=False)
    if not out:
        return {"text": None, "page_title": None, "page_date": None}
    d = json.loads(out)
    lines = [ln.strip() for ln in (d.get("text") or "").splitlines()]
    text = "\n".join(ln for ln in lines if ln)
    return {"text": text or None, "page_title": d.get("title"), "page_date": d.get("date")}


def _tokens(s: str | None) -> set[str]:
    return set(NON_ALNUM.sub(" ", (s or "").lower()).split())


def title_overlap(headline: str, page_title: str | None, text: str | None) -> float | None:
    """Share of the headline's content words (3+ letters, not stop words) found in the page title or text."""
    h = {t for t in dedupe_key(clean_title(headline)).split() if len(t) >= 3 and t not in STOP}
    if not h:
        return None
    return round(len(h & (_tokens(page_title) | _tokens(text))) / len(h), 4)


def judge(text: str | None, page_title: str | None, headline: str, cfg: dict) -> dict:
    """Extraction status of a fetched page from its (cleaned) text: ok, no_text, too_short or content_mismatch."""
    n = len(text.split()) if text else 0
    ov = title_overlap(headline, page_title, text) if text else None
    check = (None if ov is None else "match" if ov >= cfg["title_match"]
             else "weak" if ov >= cfg["title_mismatch"] else "mismatch")
    status = ("no_text" if not text else "too_short" if n < cfg["min_words"]
              else "content_mismatch" if check == "mismatch" else "ok")
    return {"extraction_status": status, "clean_words": n, "clean_chars": len(text) if text else 0,
            "title_overlap": ov, "title_check": check}

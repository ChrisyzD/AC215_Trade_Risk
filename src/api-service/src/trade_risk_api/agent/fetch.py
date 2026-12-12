"""One guarded fetch of a page a user linked, and its text.

The link comes from anyone who opens the page, so the fetch must not be a way into our own network:

- only http and https, on ports 80 and 443, with no user name in the address;
- the host's name is resolved first and every address it resolves to must be public (not private, loopback,
  link-local, the cloud metadata address, multicast or reserved); the connection is then made to the address that
  was checked, not to the name, so a name that changes its answer between the check and the connection gains nothing;
- a redirect is followed at most REDIRECTS times and each hop is checked the same way;
- at most config.FETCH_MAX_BYTES and config.FETCH_TIMEOUT_S for the whole fetch, text pages only.

It is also polite, as the processor's fetcher is (src/data-processor fulltext.py): an honest user agent, and
robots.txt honoured (an explicit disallow blocks; a missing or unreadable robots.txt does not).

The text is read with the standard library alone (the API image has no HTML library): the article body a page
declares in JSON-LD when it has one, else the paragraphs inside <article>, else every paragraph; navigation, scripts,
forms and footers are left out. That is cruder than the processor's extractor, and enough for one page a person
chose: when it finds too little, FetchError says so and the page asks the user to paste the text.

Nothing is executed and no cookie is kept. The text is untrusted: callers pass it to a model as data.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from trade_risk_api import config

REDIRECTS = 4
ROBOTS_MAX_BYTES = 500_000
TEXT_MIN = 300              # characters: less is a page we could not read (a script-built page, a login wall)
TEXT_MAX = 50_000
URL_MAX = 2_000
TYPES = ("text/html", "application/xhtml+xml", "text/plain")
MESSAGES = {
    "not_url": "That is not a web address we can open: it must start with http:// or https://.",
    "private_address": "That address is not on the public internet.",
    "robots": "The site asks robots not to read that page.",
    "http_error": "The site did not return the page.",
    "timeout": "The site took too long to answer.",
    "too_large": "The page is too large.",
    "not_html": "That address is not a web page (it may be a PDF or an image).",
    "too_short": "We could not find the article's text on that page (it may need JavaScript or a login).",
    "error": "The page could not be read.",
}


class FetchError(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail

    @property
    def message(self) -> str:
        return MESSAGES.get(self.code, MESSAGES["error"])


@dataclass
class Page:
    url: str                    # after redirects
    title: str
    text: str
    source: str                 # the host, without "www."
    published: datetime | None
    bytes: int


@dataclass
class Response:
    status: int
    headers: dict[str, str]     # lower-case names
    body: bytes


# --- the address ------------------------------------------------------------------------------------------------------

def check_url(url: str):
    """The parsed address, or FetchError: http or https, a host, port 80 or 443, no user name, and not a private
    address written out."""
    url = (url or "").strip()
    if not url or len(url) > URL_MAX or any(c in url for c in "\r\n\t "):
        raise FetchError("not_url")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as e:
        raise FetchError("not_url", str(e)) from e
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        raise FetchError("not_url")
    if port not in (None, 80, 443):
        raise FetchError("not_url", "port")
    try:                                    # an address written out is refused before anything is started;
        literal = ipaddress.ip_address(parts.hostname)      # a name is checked when it is resolved (checked_address)
    except ValueError:
        literal = None
    if literal is not None and not is_public(str(literal)):
        raise FetchError("private_address")
    return parts


def is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(ip.is_global) and not (ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
                                       or ip.is_private or ip.is_unspecified)


def resolve(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as e:
        raise FetchError("http_error", f"the name does not resolve: {e}") from e
    return list(dict.fromkeys(i[4][0] for i in infos))


def checked_address(parts, resolver: Callable[[str, int], list[str]] = resolve) -> str:
    """The address to connect to: the first the host resolves to, once every one of them is public."""
    port = parts.port or (443 if parts.scheme == "https" else 80)
    addresses = resolver(parts.hostname, port)
    if not addresses or not all(is_public(a) for a in addresses):
        raise FetchError("private_address", parts.hostname)
    return addresses[0]


# --- one request ------------------------------------------------------------------------------------------------------

def _inflate(body: bytes, encoding: str, limit: int) -> bytes:
    enc = encoding.lower().strip()
    if enc in ("", "identity"):
        return body
    if enc not in ("gzip", "x-gzip", "deflate"):
        raise FetchError("error", f"content encoding {enc}")
    d = zlib.decompressobj(16 + zlib.MAX_WBITS if "gzip" in enc else zlib.MAX_WBITS)
    try:
        out = d.decompress(body, limit + 1)
    except zlib.error as e:
        raise FetchError("error", "bad compression") from e
    if len(out) > limit:
        raise FetchError("too_large")
    return out


def open_url(url: str, address: str, limit: int, deadline: float) -> Response:
    """GET the address the name was checked against. No redirect is followed here."""
    parts = urlsplit(url)
    https = parts.scheme == "https"
    port = parts.port or (443 if https else 80)
    left = deadline - time.monotonic()
    if left <= 0:
        raise FetchError("timeout")
    conn = None
    try:
        sock = socket.create_connection((address, port), timeout=left)
        if https:
            conn = http.client.HTTPSConnection(parts.hostname, port, timeout=left)
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=parts.hostname)
        else:
            conn = http.client.HTTPConnection(parts.hostname, port, timeout=left)
        conn.sock = sock                                # the checked address: http.client connects only when unset
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        conn.request("GET", path, headers={"User-Agent": config.FETCH_UA, "Accept": "text/html,*/*;q=0.5",
                                           "Accept-Language": "en", "Accept-Encoding": "gzip", "Connection": "close"})
        resp = conn.getresponse()
        headers = {k.lower(): v for k, v in resp.getheaders()}
        chunks, size = [], 0
        while True:
            if time.monotonic() > deadline:
                raise FetchError("timeout")
            chunk = resp.read(65536)
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                raise FetchError("too_large")
            chunks.append(chunk)
        return Response(resp.status, headers, _inflate(b"".join(chunks), headers.get("content-encoding", ""), limit))
    except FetchError:
        raise
    except (TimeoutError, socket.timeout) as e:
        raise FetchError("timeout") from e
    except (OSError, http.client.HTTPException, ssl.SSLError) as e:
        raise FetchError("http_error", f"{type(e).__name__}: {e}"[:200]) from e
    finally:
        if conn is not None:
            conn.close()


Opener = Callable[[str, str, int, float], Response]
Resolver = Callable[[str, int], list[str]]


def get(url: str, limit: int, deadline: float, opener: Opener = open_url, resolver: Resolver = resolve,
        redirects: int = REDIRECTS) -> tuple[str, Response]:
    """Follow redirects, checking each hop's address. Returns the last address and its answer."""
    for _ in range(redirects + 1):
        parts = check_url(url)
        resp = opener(url, checked_address(parts, resolver), limit, deadline)
        if resp.status in (301, 302, 303, 307, 308) and resp.headers.get("location"):
            url = urljoin(url, resp.headers["location"].strip())
            continue
        return url, resp
    raise FetchError("http_error", "too many redirects")


def allowed_by_robots(url: str, deadline: float, opener: Opener = open_url, resolver: Resolver = resolve) -> bool:
    parts = urlsplit(url)
    try:
        _, resp = get(f"{parts.scheme}://{parts.netloc}/robots.txt", ROBOTS_MAX_BYTES, deadline, opener, resolver, 2)
    except FetchError as e:
        if e.code == "private_address":
            raise
        return True                                     # no robots.txt we can read: nothing forbids the page
    if resp.status != 200:
        return True
    rp = RobotFileParser()
    rp.parse(resp.body.decode("utf-8", errors="replace").splitlines())
    return rp.can_fetch(config.FETCH_ROBOTS_AGENT, url)


# --- the text ---------------------------------------------------------------------------------------------------------

_SKIP = {"script", "style", "nav", "header", "footer", "aside", "form", "figure", "noscript", "button", "svg",
         "select", "iframe", "template", "figcaption"}
_VOID = {"br", "img", "meta", "link", "input", "hr", "source", "wbr", "area", "base", "col", "embed", "track"}
_TEXT = {"p", "h1", "h2", "h3", "li", "blockquote"}
_ARTICLE_TYPES = ("article", "newsarticle", "reportagenewsarticle", "blogposting", "analysisnewsarticle",
                  "liveblogposting", "report", "webpage")


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.skip = 0
        self.in_article = 0
        self.cur: list[str] | None = None
        self.cur_tag = ""
        self.blocks: list[tuple[str, str, bool]] = []       # (tag, text, inside <article>)
        self.title: list[str] = []
        self.in_title = False
        self.meta: dict[str, str] = {}
        self.ld: list[str] = []
        self.in_ld = False

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if key and a.get("content"):
                self.meta.setdefault(key, a["content"].strip())
            return
        if tag in _VOID:
            if tag == "br" and self.cur is not None:
                self.cur.append(" ")
            return
        if tag == "script" and "ld+json" in a.get("type", "").lower():
            self.in_ld = True
            self.ld.append("")
        if tag in _SKIP:
            self.skip += 1
        if tag in ("article", "main"):
            self.in_article += 1
        if tag == "title" and not self.stack.count("svg"):
            self.in_title = True
        if tag in _TEXT and not self.skip and self.cur is None:
            self.cur, self.cur_tag = [], tag
        self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in _VOID or tag == "meta":
            return
        if tag == "script":
            self.in_ld = False
        if tag in _SKIP and self.skip:
            self.skip -= 1
        if tag in ("article", "main") and self.in_article:
            self.in_article -= 1
        if tag == "title":
            self.in_title = False
        if self.cur is not None and tag == self.cur_tag:
            text = re.sub(r"\s+", " ", "".join(self.cur)).strip()
            if text:
                self.blocks.append((tag, text, self.in_article > 0))
            self.cur = None
        if tag in self.stack:
            while self.stack and self.stack.pop() != tag:
                pass

    def handle_data(self, data):
        if self.in_ld and self.ld:
            self.ld[-1] += data
        elif self.in_title:
            self.title.append(data)
        elif self.cur is not None and not self.skip:
            self.cur.append(data)


def _ld_articles(blobs: list[str]) -> list[dict]:
    out = []

    def walk(x):
        if isinstance(x, dict):
            t = x.get("@type")
            types = [str(v).lower() for v in (t if isinstance(t, list) else [t]) if v]
            if any(v in _ARTICLE_TYPES for v in types):
                out.append(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    for b in blobs:
        try:
            walk(json.loads(b.strip()))
        except ValueError:
            continue
    return out


def _when(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        t = datetime.fromisoformat(str(s).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def extract(html_text: str) -> dict:
    """A page's title, text and publication time. The text is the JSON-LD article body when the page declares one of
    some length, else its paragraphs (those inside <article> or <main> when they carry the text)."""
    r = _Reader()
    try:
        r.feed(html_text)
        r.close()
    except Exception:  # a page too broken to parse: what was read so far is used
        pass
    articles = _ld_articles(r.ld)
    body = max((str(a.get("articleBody") or "") for a in articles), key=len, default="")
    body = re.sub(r"[ \t]+", " ", body).strip()
    paras = [(tag, t, inside) for tag, t, inside in r.blocks if len(t) >= 25 or tag == "h1"]
    inside = [t for tag, t, i in paras if i and tag != "h1"]
    chosen = inside if sum(map(len, inside)) >= TEXT_MIN else [t for tag, t, _ in paras if tag != "h1"]
    text = body if len(body) >= max(TEXT_MIN, 0.6 * sum(map(len, chosen))) else "\n\n".join(dict.fromkeys(chosen))
    headline = next((str(a["headline"]) for a in articles if a.get("headline")), "")
    h1 = next((t for tag, t, _ in r.blocks if tag == "h1"), "")
    title = (r.meta.get("og:title") or headline or h1 or re.sub(r"\s+", " ", "".join(r.title)).strip())
    published = (_when(r.meta.get("article:published_time")) or _when(r.meta.get("datepublished")) or
                 next((t for a in articles if (t := _when(a.get("datePublished")))), None))
    return {"title": title.strip()[:300], "text": text[:TEXT_MAX], "published": published,
            "site": r.meta.get("og:site_name", "")}


def _decode(resp: Response) -> str:
    m = re.search(r"charset=([\w-]+)", resp.headers.get("content-type", ""), re.I)
    enc = m.group(1) if m else None
    if not enc:
        m = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", resp.body[:4096], re.I)
        enc = m.group(1).decode("ascii", "replace") if m else "utf-8"
    try:
        return resp.body.decode(enc, errors="replace")
    except LookupError:
        return resp.body.decode("utf-8", errors="replace")


def fetch(url: str, opener: Opener = open_url, resolver: Resolver = resolve,
          clock: Callable[[], float] = time.monotonic) -> Page:
    """The page behind a link a user gave, as text; FetchError with a code and a sentence for the user otherwise."""
    deadline = clock() + config.FETCH_TIMEOUT_S
    check_url(url)
    if not allowed_by_robots(url, deadline, opener, resolver):
        raise FetchError("robots")
    final, resp = get(url, config.FETCH_MAX_BYTES, deadline, opener, resolver)
    if resp.status != 200:
        raise FetchError("http_error", f"status {resp.status}")
    ctype = resp.headers.get("content-type", "text/html").split(";")[0].strip().lower()
    if ctype not in TYPES:
        raise FetchError("not_html", ctype)
    raw = _decode(resp)
    got = extract(raw) if ctype != "text/plain" else {"title": "", "text": raw[:TEXT_MAX], "published": None,
                                                    "site": ""}
    if len(got["text"]) < TEXT_MIN:
        raise FetchError("too_short", f"{len(got['text'])} characters")
    host = (urlsplit(final).hostname or "").removeprefix("www.")
    return Page(url=final, title=got["title"], text=got["text"], source=host, published=got["published"],
                bytes=len(resp.body))

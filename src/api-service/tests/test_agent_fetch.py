"""The guarded fetch (agent/fetch.py): which addresses it opens, how it follows redirects, what it reads from a page.
No network: the resolver and the opener are stand-ins."""

import gzip

import pytest

from trade_risk_api import config
from trade_risk_api.agent import fetch
from trade_risk_api.agent.fetch import FetchError, Response

PUBLIC = "93.184.216.34"
PARA = ("The president signed a proclamation on Tuesday putting a 50 percent tariff on Canadian whey, the White House "
        "said, in a move that widens the trade dispute with Ottawa. ")
ARTICLE = f"""<html><head><title>Whey tariff signed | The Daily</title>
<meta property="og:title" content="Whey tariff signed">
<meta property="article:published_time" content="2026-09-25T14:05:00Z">
<script>var x = "<p>not text, this is a script that is long enough to pass for a paragraph</p>";</script></head>
<body><nav><p>Home News Business Sport Weather and a lot of other links in the navigation bar</p></nav>
<article><h1>Whey tariff signed</h1><p>{PARA}</p><p>{PARA.replace('Tuesday', 'Wednesday')}</p>
<figure><p>A photo caption that should not be part of the text of the article at all.</p></figure>
<p>Short.</p><p>{PARA.replace('Tuesday', 'Thursday')}</p></article>
<footer><p>Copyright The Daily. All rights reserved. Terms and conditions apply to everything.</p></footer>
</body></html>"""


def site(pages: dict, seen: list | None = None):
    """An opener over a dict of {url: Response or (status, headers, body)}; unknown addresses are 404."""
    def opener(url, address, limit, deadline):
        if seen is not None:
            seen.append((url, address))
        r = pages.get(url)
        if r is None:
            return Response(404, {}, b"")
        if isinstance(r, Exception):
            raise r
        if isinstance(r, Response):
            return r
        status, headers, body = r
        body = body.encode() if isinstance(body, str) else body
        if len(body) > limit:
            raise FetchError("too_large")
        return Response(status, {"content-type": "text/html; charset=utf-8", **headers}, body)
    return opener


def dns(table: dict | None = None):
    return lambda host, port: (table or {}).get(host, [PUBLIC])


# --- which addresses --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("url", ["", "ftp://example.com/a", "file:///etc/passwd", "example.com/a", "http:///a",
                                 "http://user:pw@example.com/", "http://example.com:8080/", "http://exa mple.com/",
                                 "javascript:alert(1)", "http://example.com:99999/", "http://" + "a" * 2100 + ".com/"])
def test_only_plain_web_addresses_are_opened(url):
    with pytest.raises(FetchError) as e:
        fetch.check_url(url)
    assert e.value.code == "not_url" and e.value.message.startswith("That is not a web address")


def test_web_addresses_on_the_usual_ports_are_fine():
    for url in ("http://example.com", "https://example.com:443/a?b=1", "http://example.com:80/"):
        assert fetch.check_url(url).hostname == "example.com"


@pytest.mark.parametrize("address", ["10.0.0.5", "127.0.0.1", "169.254.169.254", "192.168.1.1", "172.16.0.9",
                                     "100.64.0.1", "0.0.0.0", "::1", "fc00::1", "fe80::1", "::ffff:10.0.0.1",
                                     "::ffff:127.0.0.1", "224.0.0.1", "not-an-ip", "fe80::1%eth0"])
def test_addresses_inside_a_network_are_not_public(address):
    assert not fetch.is_public(address)


def test_public_addresses_are_public():
    assert fetch.is_public(PUBLIC) and fetch.is_public("2606:2800:220:1:248:1893:25c8:1946")
    assert fetch.is_public("::ffff:93.184.216.34")


def test_a_name_that_resolves_to_any_private_address_is_refused():
    parts = fetch.check_url("http://intranet.example/")
    for answers in (["10.0.0.5"], [PUBLIC, "127.0.0.1"], []):
        with pytest.raises(FetchError) as e:
            fetch.checked_address(parts, lambda h, p, a=answers: a)
        assert e.value.code == "private_address"
    assert fetch.checked_address(parts, dns()) == PUBLIC


def test_an_ip_address_in_the_link_is_checked_like_any_other():
    for url in ("http://127.0.0.1/", "http://169.254.169.254/latest/meta-data/", "http://[::1]/", "http://10.1.2.3/"):
        with pytest.raises(FetchError) as e:
            fetch.fetch(url, opener=site({}))                         # the real resolver: a literal needs no lookup
        assert e.value.code == "private_address"
        with pytest.raises(FetchError) as e:                          # and it is refused before a run is started
            fetch.check_url(url)
        assert e.value.code == "private_address"
    assert fetch.check_url(f"http://{PUBLIC}/").hostname == PUBLIC


# --- the fetch --------------------------------------------------------------------------------------------------------

def test_a_page_is_fetched_from_the_checked_address_and_read():
    seen: list = []
    page = fetch.fetch("https://www.daily.example/whey", opener=site({"https://www.daily.example/whey": (200, {}, ARTICLE)},
                                                                      seen), resolver=dns())
    assert seen == [("https://www.daily.example/robots.txt", PUBLIC), ("https://www.daily.example/whey", PUBLIC)]
    assert (page.title, page.source, page.url) == ("Whey tariff signed", "daily.example",
                                                   "https://www.daily.example/whey")
    assert page.published.isoformat() == "2026-09-25T14:05:00+00:00"
    assert page.text.count("50 percent tariff on Canadian whey") == 3
    for junk in ("navigation bar", "photo caption", "Copyright", "not text", "Short."):
        assert junk not in page.text


def test_a_redirect_is_followed_and_each_hop_is_checked():
    pages = {"http://short.example/x": (302, {"location": "https://www.daily.example/whey"}, ""),
             "https://www.daily.example/whey": (200, {}, ARTICLE),
             "http://evil.example/": (302, {"location": "http://inside.example/admin"}, ""),
             "http://loop.example/": (302, {"location": "http://loop.example/"}, "")}
    assert fetch.fetch("http://short.example/x", opener=site(pages), resolver=dns()).url == \
        "https://www.daily.example/whey"
    with pytest.raises(FetchError) as e:
        fetch.fetch("http://evil.example/", opener=site(pages), resolver=dns({"inside.example": ["10.0.0.7"]}))
    assert e.value.code == "private_address"
    with pytest.raises(FetchError) as e:
        fetch.fetch("http://evil.example/", opener=site({**pages, "http://evil.example/": (
            302, {"location": "file:///etc/passwd"}, "")}), resolver=dns())
    assert e.value.code == "not_url"
    with pytest.raises(FetchError) as e:
        fetch.fetch("http://loop.example/", opener=site(pages), resolver=dns())
    assert e.value.code == "http_error" and "redirects" in e.value.detail


def test_robots_txt_is_honoured_and_a_missing_one_forbids_nothing():
    url = "https://www.daily.example/whey"
    pages = {url: (200, {}, ARTICLE)}
    no = "User-agent: *\nDisallow: /\n"
    with pytest.raises(FetchError) as e:
        fetch.fetch(url, opener=site({**pages, "https://www.daily.example/robots.txt": (200, {}, no)}), resolver=dns())
    assert e.value.code == "robots" and "asks robots" in e.value.message
    ours = f"User-agent: {config.FETCH_ROBOTS_AGENT}\nDisallow: /whey\n\nUser-agent: *\nAllow: /\n"
    with pytest.raises(FetchError):
        fetch.fetch(url, opener=site({**pages, "https://www.daily.example/robots.txt": (200, {}, ours)}), resolver=dns())
    other = "User-agent: GPTBot\nDisallow: /\n"
    for robots in ((200, {}, other), (500, {}, ""), FetchError("timeout")):
        assert fetch.fetch(url, opener=site({**pages, "https://www.daily.example/robots.txt": robots}),
                           resolver=dns()).title == "Whey tariff signed"


def test_what_is_not_a_readable_page_says_why():
    url = "https://x.example/a"
    for page, code in (((404, {}, "gone"), "http_error"), ((200, {"content-type": "application/pdf"}, "%PDF"), "not_html"),
                       ((200, {}, "<html><body><div id=app></div><script>render()</script></body></html>"), "too_short"),
                       ((200, {}, "x" * (config.FETCH_MAX_BYTES + 1)), "too_large"), (FetchError("timeout"), "timeout")):
        with pytest.raises(FetchError) as e:
            fetch.fetch(url, opener=site({url: page}), resolver=dns())
        assert e.value.code == code and e.value.message
    assert "JavaScript or a login" in FetchError("too_short").message


def test_the_whole_fetch_has_one_deadline():
    deadlines: list = []
    inner = site({"https://a.example/x": (302, {"location": "https://b.example/y"}, ""),
                  "https://b.example/y": (200, {}, ARTICLE)})

    def opener(url, address, limit, deadline):
        deadlines.append(deadline)
        return inner(url, address, limit, deadline)

    fetch.fetch("https://a.example/x", opener=opener, resolver=dns(), clock=lambda: 500.0)
    assert len(deadlines) == 3 and set(deadlines) == {500.0 + config.FETCH_TIMEOUT_S}   # robots.txt, the hop, the page
    with pytest.raises(FetchError) as e:                    # and once it has passed, nothing is opened
        fetch.open_url("http://x.example/", PUBLIC, 1000, deadline=-1.0)
    assert e.value.code == "timeout"


# --- the text ---------------------------------------------------------------------------------------------------------

def test_the_article_body_a_page_declares_is_preferred_and_gives_title_and_date():
    body = PARA * 4
    html = f"""<html><head><script type="application/ld+json">
    {{"@context": "https://schema.org", "@graph": [{{"@type": "WebSite", "name": "The Daily"}},
      {{"@type": ["NewsArticle"], "headline": "Whey tariff signed", "datePublished": "2026-09-25T10:00:00-04:00",
        "articleBody": {fetch.json.dumps(body)}}}]}}</script></head>
    <body><p>A cookie banner paragraph that is long enough to count as a paragraph of text.</p></body></html>"""
    got = fetch.extract(html)
    assert got["text"] == body.strip() and got["title"] == "Whey tariff signed"
    assert got["published"].isoformat() == "2026-09-25T10:00:00-04:00"


def test_paragraphs_outside_an_article_are_used_when_there_is_no_article():
    html = f"<html><body><div><h1>Head</h1><p>{PARA}</p><p>{PARA}</p><p>{PARA.upper()}</p></div></body></html>"
    got = fetch.extract(html)
    assert got["title"] == "Head" and got["text"].count("\n\n") == 1          # the repeated paragraph once
    assert fetch.extract("<<<not html at all")["text"] == ""


def test_compressed_and_oddly_encoded_pages_are_read():
    raw = gzip.compress(ARTICLE.encode())
    assert fetch._inflate(raw, "gzip", 100_000) == ARTICLE.encode()
    with pytest.raises(FetchError) as e:
        fetch._inflate(gzip.compress(b"x" * 500_000), "gzip", 10_000)          # a small file that grows
    assert e.value.code == "too_large"
    with pytest.raises(FetchError):
        fetch._inflate(b"junk", "gzip", 1000)
    latin = "<html><head><meta charset='iso-8859-1'></head><body><p>caf\xe9</p></body></html>".encode("latin-1")
    assert "café" in fetch._decode(Response(200, {"content-type": "text/html"}, latin))
    assert "café" in fetch._decode(Response(200, {"content-type": "text/html; charset=bogus"}, "café".encode()))

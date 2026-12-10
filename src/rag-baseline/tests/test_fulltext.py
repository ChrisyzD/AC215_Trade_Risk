"""Late full-text fetching over a mocked transport: no network. A failure is cached and never fatal."""

import httpx

from trade_risk_baseline import config, fulltext

ARTICLE = """<html><head><title>Steel tariffs</title></head><body><nav>Home | World</nav><article>
<h1>US raises tariffs on steel</h1>
<p>The United States raised tariffs on imported steel to 50 percent on Tuesday, the commerce department said.</p>
<p>The measure takes effect next month and applies to imports from all trading partners, officials told reporters.</p>
<p>Trading partners said they would study the decision before deciding whether to respond with measures of their own.</p>
</article></body></html>"""


def transport(seen):
    def handle(request):
        seen.append(str(request.url))
        assert request.headers["User-Agent"] == fulltext.UA
        if request.url.path == "/ok":
            return httpx.Response(200, text=ARTICLE)
        if request.url.path == "/boom":
            raise httpx.ConnectError("refused")
        return httpx.Response(404, text="gone")
    return httpx.MockTransport(handle)


def test_body_text_is_extracted_truncated_and_cached(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(config, "FULLTEXT_MAX_CHARS", 60)
    with httpx.Client(transport=transport(seen)) as client:
        text = fulltext.fetch_one("https://news.test/ok", client, tmp_path)
        assert "The United States raised tariffs" in text and len(text) == 60 and "Home | World" not in text
        assert fulltext.fetch_one("https://news.test/ok", client, tmp_path) == text
    assert seen == ["https://news.test/ok"]
    assert fulltext.cache_path("https://news.test/ok", tmp_path).read_text(encoding="utf-8") == text


def test_http_errors_and_network_failures_become_empty_and_are_not_retried(tmp_path):
    seen = []
    with httpx.Client(transport=transport(seen)) as client:
        assert fulltext.fetch_one("https://news.test/missing", client, tmp_path) == ""
        assert fulltext.fetch_one("https://news.test/boom", client, tmp_path) == ""
        assert fulltext.fetch_one("https://news.test/boom", client, tmp_path) == ""
    assert seen == ["https://news.test/missing", "https://news.test/boom"]


def test_fetch_many_deduplicates_and_reports_misses(tmp_path, monkeypatch):
    seen = []
    real = httpx.Client
    monkeypatch.setattr(fulltext.httpx, "Client", lambda: real(transport=transport(seen)))
    urls = ["https://news.test/ok", "https://news.test/missing", "https://news.test/ok"]
    out = fulltext.fetch_many(urls, tmp_path)
    assert set(out) == {"https://news.test/ok", "https://news.test/missing"}
    assert out["https://news.test/ok"] and out["https://news.test/missing"] == ""
    assert sorted(seen) == ["https://news.test/missing", "https://news.test/ok"]


def test_fetch_many_does_nothing_when_disabled(monkeypatch):
    monkeypatch.setattr(config, "FULLTEXT_ENABLED", False)
    monkeypatch.setattr(fulltext.httpx, "Client", lambda: (_ for _ in ()).throw(AssertionError("no client")))
    assert fulltext.fetch_many(["https://a.test/x"]) == {"https://a.test/x": ""}
    monkeypatch.setattr(config, "FULLTEXT_ENABLED", True)
    assert fulltext.fetch_many([]) == {}


def test_cache_path_is_stable_per_url_and_fetched_at_is_utc(tmp_path):
    a, b = fulltext.cache_path("https://x.test/1", tmp_path), fulltext.cache_path("https://x.test/2", tmp_path)
    assert a != b and a == fulltext.cache_path("https://x.test/1", tmp_path) and a.suffix == ".txt"
    assert fulltext.cache_path("https://x.test/1").parent == config.FULLTEXT_DIR
    assert fulltext.fetched_at().endswith("+00:00")

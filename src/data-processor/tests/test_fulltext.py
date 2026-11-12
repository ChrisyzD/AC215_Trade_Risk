"""Fetching article text on a fake web (httpx.MockTransport): extraction, every status, Retry-After, robots.txt, the
per-host limit, which attempt an article uses, when a URL is due again, and the log's tolerance of a cut-off line."""

import asyncio
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from trade_risk_processor import config, fulltext

ARTICLE = ("<html><head><title>Port strike halts shipping</title>"
           "<meta property='article:published_time' content='2026-10-19T08:00:00Z'></head><body>"
           "<nav>Home | News | Sports | Weather | Contact us</nav><article><h1>Port strike halts shipping</h1>"
           + "".join(f"<p>Day {i}: dockworkers walked off the job, halting container traffic at the port. Shippers "
                     f"diverted cargo to other ports, and importers warned of delays of up to {i + 1} weeks.</p>"
                     for i in range(4))
           + "</article><footer>Copyright 2026 Example News</footer></body></html>")


def _run(handler, urls):
    return fulltext.fetch_all(urls, httpx.MockTransport(handler))


def _routes(table: dict):
    """A handler from path -> response; robots.txt is 404 unless listed."""
    def handle(request):
        r = table.get(request.url.path)
        if r is None:
            return httpx.Response(404)
        return r(request) if callable(r) else r
    return handle


def test_extract_keeps_the_article_and_its_date():
    x = fulltext.extract(ARTICLE.encode(), "https://example.com/news/a")
    assert x["text"].startswith("Port strike halts shipping") and "Day 3: dockworkers walked off" in x["text"]
    assert "Contact us" not in x["text"] and "Copyright" not in x["text"]
    assert x["title"] == "Port strike halts shipping" and x["pub_date"] == "2026-10-19"


def test_statuses():
    big = httpx.Response(200, headers={"content-type": "text/html", "content-length": str(config.FETCH_MAX_BYTES + 1)},
                         content=b"x")

    def timeout(request):
        raise httpx.ReadTimeout("slow", request=request)

    handle = _routes({"/ok": httpx.Response(200, html=ARTICLE),
                      "/short": httpx.Response(200, html="<html><body><p>Subscribe to read.</p></body></html>"),
                      "/pdf": httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF"),
                      "/big": big, "/slow": timeout, "/gone": httpx.Response(410)})
    urls = ["https://e.com/ok", "https://e.com/short", "https://e.com/pdf", "https://e.com/big", "https://e.com/slow",
            "https://e.com/gone", "not a url", "https://e.com/ok"]
    got = {a["url"]: a for a in _run(handle, urls)}
    assert len(got) == 7                                                   # a repeated URL is fetched once
    assert {u: a["status"] for u, a in got.items()} == {
        "https://e.com/ok": "ok", "https://e.com/short": "too_short", "https://e.com/pdf": "not_html",
        "https://e.com/big": "too_large", "https://e.com/slow": "timeout", "https://e.com/gone": "http_error",
        "not a url": "not_url"}
    ok = got["https://e.com/ok"]
    assert ok["chars"] == len(ok["text"]) >= config.MIN_TEXT_CHARS and ok["http_status"] == 200
    assert ok["via"] == "live" and ok["final_url"] == "https://e.com/ok" and ok["pub_date"] == "2026-10-19"
    assert ok["extractor"].startswith("trafilatura ") and len(ok["sha256"]) == 64
    assert got["https://e.com/gone"]["http_status"] == 410 and got["https://e.com/gone"]["text"] == ""
    assert all(set(a) == set(ok) for a in got.values())


def test_retry_after_is_honoured_once(monkeypatch):
    monkeypatch.setattr(fulltext.asyncio, "sleep", _no_sleep)
    seen = {"n": 0}

    def busy(request):
        seen["n"] += 1
        return httpx.Response(429, headers={"retry-after": "1"}) if seen["n"] == 1 else httpx.Response(200, html=ARTICLE)

    long_wait = httpx.Response(503, headers={"retry-after": str(config.FETCH_RETRY_AFTER_CAP_S + 1)})
    got = _run(_routes({"/busy": busy, "/later": long_wait}), ["https://e.com/busy", "https://e.com/later"])
    assert [a["status"] for a in got] == ["ok", "http_error"] and seen["n"] == 2
    assert fulltext.transient(got[1])                                      # a 503 may work on a later run


async def _no_sleep(_):
    return None


def test_robots_and_user_agent():
    agents = []

    def handle(request):
        agents.append(request.headers["user-agent"])
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private/\n\nUser-agent: TradeRiskWeekly\n"
                                            "Disallow: /news/\n")
        return httpx.Response(200, html=ARTICLE)

    got = _run(handle, ["https://e.com/news/a", "https://e.com/private/b", "https://e.com/open/c"])
    assert [a["status"] for a in got] == ["robots", "ok", "ok"]   # our own group overrides "*"
    assert set(agents) == {config.FETCH_UA}


def test_per_host_limit():
    live, peak = {}, {}

    async def handle(request):
        h = request.url.host
        live[h] = live.get(h, 0) + 1
        peak[h] = max(peak.get(h, 0), live[h])
        await asyncio.sleep(0.01)
        live[h] -= 1
        return httpx.Response(404) if request.url.path == "/robots.txt" else httpx.Response(200, html=ARTICLE)

    urls = [f"https://{h}/news/{i}" for h in ("a.com", "b.com") for i in range(8)]
    got = fulltext.fetch_all(urls, httpx.MockTransport(handle))
    assert all(a["status"] == "ok" for a in got)
    assert peak == {"a.com": config.FETCH_PER_HOST, "b.com": config.FETCH_PER_HOST}


def _a(status, hours_ago, http=None, now=datetime(2026, 10, 20, tzinfo=timezone.utc)):
    return {"url": "u", "status": status, "http_status": http,
            "attempt_at": (now - timedelta(hours=hours_ago)).isoformat(timespec="seconds")}


def test_select_report_and_due():
    now = datetime(2026, 10, 20, tzinfo=timezone.utc)
    assert fulltext.due([], now)
    ok_late, ok_early, fail = _a("ok", 1), _a("ok", 5), _a("timeout", 9)
    assert fulltext.select([fail, ok_late, ok_early]) is ok_early and fulltext.report([fail]) is fail
    assert fulltext.report([]) is None and not fulltext.due([fail, ok_early], now)        # an ok URL is done
    assert fulltext.due([_a("timeout", 1)], now) and fulltext.due([_a("http_error", 1, 503)], now)
    assert not fulltext.due([_a("http_error", 1, 404)], now)                              # final failures
    assert not fulltext.due([_a("robots", 1)], now) and not fulltext.due([_a("too_short", 1)], now)
    assert not fulltext.due([_a("timeout", config.FETCH_RETRY_WINDOW_H + 1)], now)        # out of the window
    assert not fulltext.due([_a("timeout", 3), _a("timeout", 2), _a("timeout", 1)], now)  # FETCH_MAX_ATTEMPTS


def test_log_is_appended_and_a_cut_line_is_skipped(tmp_path, caplog):
    p = tmp_path / "log.jsonl"
    fulltext.append(p, [_a("timeout", 2) | {"url": "x"}, _a("ok", 1) | {"url": "x"}, _a("ok", 1) | {"url": "y"}])
    with p.open("a") as fh:
        fh.write('{"url": "z", "status": "o')                              # a write cut short
    with caplog.at_level("WARNING"):
        got = fulltext.read([p])
    assert [a["status"] for a in got["x"]] == ["timeout", "ok"] and set(got) == {"x", "y"}
    assert "unreadable lines" in caplog.text
    fulltext.append(p, [])
    assert len(p.read_text().splitlines()) == 4


@pytest.mark.parametrize("cap", [10, 25])
def test_store_cap(monkeypatch, cap):
    monkeypatch.setattr(config, "STORE_MAX_CHARS", cap)
    monkeypatch.setattr(config, "MIN_TEXT_CHARS", 5)
    a = _run(_routes({"/ok": httpx.Response(200, html=ARTICLE)}), ["https://e.com/ok"])[0]
    assert a["status"] == "ok" and len(a["text"]) == a["chars"] == cap
    assert json.loads(json.dumps(a)) == a

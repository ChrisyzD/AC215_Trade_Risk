"""Full text of the event dataset (Module 2B), offline: extraction and judging on local HTML; the polite fetcher on a
mock transport; and a whole extraction run over a synthetic dataset run (cache reuse, retry policy, offline mode,
failed articles kept, raw and cleaned text, schemas, manifest). Needs the fulltext group; chunking and cleaning are
tested in test_event_chunking.py and test_event_cleaning.py."""

import json

import pandas as pd
import pyarrow.parquet as pq
import pytest
from test_event_chunking import para
from test_event_data import write_gold

from trade_risk_processor import runs
from trade_risk_processor.event_data import build, cleaning, config, schema

# ---------------------------------------------------------------- extraction

trafilatura = pytest.importorskip("trafilatura", reason="fulltext group not installed (uv sync --group fulltext)")
httpx = pytest.importorskip("httpx", reason="fulltext group not installed (uv sync --group fulltext)")
from trade_risk_processor.event_data import fulltext, textrun


def prose(n: int, i: int) -> str:
    """A paragraph of n words unlike the other paragraphs (para() repeats the same words, which cleaning would drop as
    a repeated passage)."""
    return " ".join(f"{w} q{i}x{j}" if j % 4 == 3 else w for j, w in enumerate(para(n, i).split()))


NEWSLETTER = "Sign up to our free email newsletter here."


def page(headline: str, n_paras: int = 4, words: int = 60) -> bytes:
    body = "".join(f"<p>{prose(words, i)}</p>" for i in range(n_paras))
    return (f"<html><head><title>{headline} | Site News</title></head><body>"
            f"<nav><a href='/'>Home</a> <a href='/s'>Subscribe now</a> <a href='/l'>Sign in</a></nav>"
            f"<article><h1>{headline}</h1>{body}<p>{NEWSLETTER}</p></article>"
            f"<footer>Copyright 2026. Cookie settings. Contact us.</footer></body></html>").encode()


def test_extract_and_judge_on_local_html():
    h = "Country A raises steel tariffs to 50 percent"
    e = fulltext.extract(page(h), "https://site.com/a", config.EXTRACT)
    assert e["text"] and "Officials said" in e["text"] and "Home" not in e["text"].split("\n")[0]
    assert "\n\n" not in e["text"] and e["page_title"].startswith(h)
    j = fulltext.judge(e["text"], e["page_title"], h, config.EXTRACT)
    assert j["extraction_status"] == "ok" and j["title_check"] == "match" and j["clean_words"] >= 200
    assert fulltext.judge(e["text"], e["page_title"], "Volcano erupts near remote island village",
                          config.EXTRACT)["extraction_status"] == "content_mismatch"
    c = cleaning.clean(e["text"], h, e["page_title"], config.CLEAN)
    assert {r["rule"] for r in c["removed"]} == {"title_line", "subscription_prompt"}
    assert NEWSLETTER not in c["text"] and c["text"].count("\n") == 3      # the four article paragraphs
    short = fulltext.extract(page(h, n_paras=1, words=40), "https://site.com/b", config.EXTRACT)
    assert fulltext.judge(short["text"], short["page_title"], h, config.EXTRACT)["extraction_status"] in (
        "too_short", "no_text")
    empty = fulltext.extract(b"<html><body><nav>Home</nav></body></html>", "https://site.com/c", config.EXTRACT)
    assert fulltext.judge(empty["text"], empty["page_title"], h, config.EXTRACT)["extraction_status"] in (
        "no_text", "too_short")
    assert fulltext.judge(None, None, h, config.EXTRACT)["extraction_status"] == "no_text"


# ---------------------------------------------------------------- fetcher


class Site:
    """A mock web: url -> list of responses (the last one repeats), robots.txt per origin, request log."""

    def __init__(self, pages: dict, robots: dict | None = None):
        self.pages, self.robots, self.log = pages, robots or {}, []

    def __call__(self, request):
        url = str(request.url)
        self.log.append(url)
        if url.endswith("/robots.txt"):
            origin = url[: -len("/robots.txt")]
            r = self.robots.get(origin, (404, ""))
            return httpx.Response(r[0], text=r[1])
        seq = self.pages.get(url, [(404, b"", {})])
        status, body, headers = seq.pop(0) if len(seq) > 1 else seq[0]
        return httpx.Response(status, content=body, headers={"content-type": "text/html; charset=utf-8", **headers})


def fetcher(site: Site, sleeps: list | None = None, **cfg):
    client = httpx.Client(transport=httpx.MockTransport(site), follow_redirects=False)
    return fulltext.Fetcher(config.FETCH | cfg, client=client,
                            sleep=(sleeps.append if sleeps is not None else lambda s: None), clock=lambda: 0.0)


def test_fetcher_statuses_robots_and_retries():
    ok = page("Headline")
    site = Site({
        "https://a.com/ok": [(200, ok, {})],
        "https://a.com/private/x": [(200, ok, {})],
        "https://a.com/flaky": [(503, b"", {}), (503, b"", {"retry-after": "7"}), (200, ok, {})],
        "https://a.com/gone": [(404, b"", {})],
        "https://a.com/paywall": [(403, b"", {})],
        "https://a.com/pdf": [(200, b"%PDF", {"content-type": "application/pdf"})],
        "https://a.com/big": [(200, b"x" * 2000, {})],
        "https://a.com/moved": [(301, b"", {"location": "https://b.com/story"})],
        "https://b.com/story": [(200, ok, {})],
        "https://c.com/x": [(200, ok, {})],
    }, robots={"https://a.com": (200, "User-agent: *\nDisallow: /private/\n"),
               "https://b.com": (200, "User-agent: TradeRiskWeekly\nDisallow: /\n"),
               "https://c.com": (503, "")})
    sleeps: list = []
    f = fetcher(site, sleeps)
    rec, body = f.fetch("https://a.com/ok")
    assert rec["fetch_status"] == "fetched" and body == ok and rec["html_sha256"] == fulltext.html_sha(ok)
    rec, _ = f.fetch("https://a.com/private/x")
    assert rec["fetch_status"] == "robots_disallowed" and "https://a.com/private/x" not in site.log
    rec, body = f.fetch("https://a.com/flaky")
    assert rec["fetch_status"] == "fetched" and rec["attempts"] == 3 and body == ok
    assert 2.0 in sleeps and 7.0 in sleeps                                  # backoff, then Retry-After
    for url, status, transient in (("https://a.com/gone", "not_found", False),
                                   ("https://a.com/paywall", "access_denied", False),
                                   ("https://a.com/pdf", "not_html", False),
                                   ("ftp://a.com/x", "invalid_url", False)):
        rec, body = f.fetch(url)
        assert (rec["fetch_status"], rec["transient"], body) == (status, transient, None)
        assert rec["attempts"] <= 1
    rec, _ = fetcher(site, max_bytes=1000).fetch("https://a.com/big")
    assert rec["fetch_status"] == "too_large"
    rec, _ = f.fetch("https://a.com/moved")                                  # the redirect target's robots.txt
    assert rec["fetch_status"] == "robots_disallowed" and rec["final_url"] == "https://b.com/story"
    rec, _ = f.fetch("https://c.com/x")                                      # robots.txt 503: never the page
    assert rec["fetch_status"] == "robots_unavailable" and rec["transient"] and rec["attempts"] == 3
    assert "https://c.com/x" not in site.log
    assert config.FETCH["domain_delay_s"] in sleeps                          # one host, requests spaced


def test_reuse_policy():
    ok = {"fetch_status": "fetched", "transient": False}
    flaky = {"fetch_status": "timeout", "transient": True}
    gone = {"fetch_status": "not_found", "transient": False}
    assert [fulltext.reuse(r, "transient") for r in (ok, flaky, gone, None)] == [True, False, True, False]
    assert [fulltext.reuse(r, "failed") for r in (ok, flaky, gone)] == [True, False, False]
    assert [fulltext.reuse(r, "none") for r in (ok, flaky, gone)] == [True, True, True]
    assert not fulltext.reuse(ok, "all")


# ---------------------------------------------------------------- extraction run


@pytest.fixture
def dataset(tmp_path):
    out = tmp_path / "events" / "event_gold"
    build.build(write_gold(tmp_path / "gold"), out)
    return out


def web(dataset_dir):
    """Every dataset URL served: titles on the page, with g0003 gone, g0004 paywalled, g0005 always 503, g0006 a
    different story, and g0011 / g0012 the same page."""
    A = pd.read_parquet(runs.current(dataset_dir)[0] / "articles.parquet")
    title = {r.source_record_id: r.title for r in A.itertuples()}
    pages = {}
    for r in A.itertuples():
        g = r.source_record_id
        pages[r.url] = ([(404, b"", {})] if g == "g0003" else [(403, b"", {})] if g == "g0004"
                        else [(503, b"", {})] if g == "g0005"
                        else [(200, page("Volcano erupts near remote island village"), {})] if g == "g0006"
                        else [(200, page(title["g0011"]), {})] if g in ("g0011", "g0012")
                        else [(200, page(title[g], n_paras=2 + int(g[-1]) % 4), {})])
    return A, Site(pages)


def run(dataset_dir, tmp_path, site, **kw):
    return textrun.run(mode="ids", ids=kw.pop("ids"), dataset_dir=dataset_dir, out_dir=tmp_path / "fulltext",
                       cache_dir=tmp_path / "cache", fetcher_factory=lambda: fetcher(site), **kw)


def test_extraction_run_outputs_cache_and_retry(dataset, tmp_path, monkeypatch):
    A, site = web(dataset)
    m2a = runs.sha256(runs.current(dataset)[0] / runs.MANIFEST)
    skip = A.set_index("source_record_id").loc["g0002", "article_id"]
    ids = [a for a in A["article_id"] if a != skip]                       # all but one: it stays not_attempted
    m = run(dataset, tmp_path, site, ids=ids)
    d, cur = runs.current(tmp_path / "fulltext")
    assert cur["run_id"] == m["run_id"] and runs.valid(d, cur) and not m["kept"]
    assert m["dataset_run"]["manifest_sha256"] == m2a == runs.sha256(runs.current(dataset)[0] / runs.MANIFEST)
    assert pq.read_schema(d / "text_articles.parquet").equals(schema.TEXT_ARTICLES)
    assert pq.read_schema(d / "chunks.parquet").equals(schema.CHUNKS)
    T = pd.read_parquet(d / "text_articles.parquet").merge(A[["article_id", "source_record_id"]], on="article_id")
    st = T.set_index("source_record_id")["extraction_status"]
    assert len(T) == len(A) and st["g0002"] == "not_attempted"
    assert (st["g0003"], st["g0004"], st["g0005"], st["g0006"]) == ("not_found", "access_denied", "http_error",
                                                                     "content_mismatch")
    assert T.set_index("source_record_id").loc["g0005", "transient"]
    assert T.set_index("source_record_id").loc["g0006", "text"]            # kept, though not chunked
    ok = T[T["extraction_status"] == "ok"]
    C = pd.read_parquet(d / "chunks.parquet")
    assert set(C["article_id"]) == set(ok["article_id"]) and C["chunk_id"].is_unique
    assert C.groupby("article_id").size().sort_index().tolist() == \
        ok.set_index("article_id")["n_chunks"].sort_index().tolist()
    texts = ok.set_index("article_id")["text"]
    assert all(texts[c.article_id][c.char_start:c.char_end] == c.text for c in C.itertuples())
    X = T[T["raw_text"].notna()]                                           # raw text kept, cleaned text rebuilt
    assert X["text"].notna().all() and (X["clean_config"] == textrun.clean_config_fp()).all()
    assert all(cleaning.restore(r.raw_text, list(r.removed_lines)) == r.text for r in X.itertuples())
    assert all(NEWSLETTER in r.raw_text and NEWSLETTER not in r.text for r in X.itertuples())
    assert X["removed_lines"].map(lambda rs: {r["rule"] for r in rs} == {"title_line", "subscription_prompt"}).all()
    assert (X["clean_words"] < X["extracted_words"]).all() and ok["short_text"].notna().all()
    assert m["clean_config"] == textrun.clean_config_fp() and m["settings"]["clean"] == config.CLEAN
    assert m["stats"]["cleaning"]["lines_removed"]["subscription_prompt"] == len(X)
    dup = m["stats"]["text_duplicate_pairs"]
    assert any(p["identical"] for p in dup) and m["stats"]["success_rate"] == round(len(ok) / len(ids), 4)
    for name, o in cur["outputs"].items():
        assert runs.sha256(d / name) == o["sha256"]

    # Same run again: pages, records and extractions all come from the cache; only the transient failure is asked
    monkeypatch.setattr(fulltext, "extract", lambda *a, **k: pytest.fail("extraction should come from the cache"))
    n = len(site.log)
    again = run(dataset, tmp_path, site, ids=ids)
    asked = site.log[n:]
    flaky = A.set_index("source_record_id").loc["g0005", "url"]
    assert set(asked) - {"https://site.com/robots.txt"} == {flaky}
    assert again["kept"]                                                   # the 503 again: nothing changed
    n = len(site.log)
    assert run(dataset, tmp_path, site, ids=ids, retry="none")["kept"] and len(site.log) == n
    assert run(dataset, tmp_path, site, ids=ids, retry="none", offline=True)["kept"] and len(site.log) == n
    with pytest.raises(SystemExit, match="offline"):                       # the 503 would be asked again
        run(dataset, tmp_path, site, ids=ids, offline=True)
    assert len(site.log) == n

    # Other cleaning settings: a new run from the same cached pages, no request, the earlier run untouched
    monkeypatch.undo()
    monkeypatch.setitem(config.CLEAN, "max_rule_words", 5)                  # the newsletter line is now kept
    new = run(dataset, tmp_path, site, ids=ids, retry="none", offline=True)
    assert not new["kept"] and new["run_id"] != m["run_id"] and len(site.log) == n
    assert runs.valid(d, cur) and new["stats"]["cleaning"]["lines_removed"].get("subscription_prompt") is None


def test_offline_run_without_cache_fails_before_any_request(dataset, tmp_path):
    A, site = web(dataset)
    with pytest.raises(SystemExit, match="offline"):
        run(dataset, tmp_path, site, ids=A["article_id"].tolist()[:2], offline=True)
    assert site.log == [] and runs.current(tmp_path / "fulltext") is None


def test_pilot_subset_covers_reasons_and_near_duplicates():
    P = pd.DataFrame({"article_id": [f"a{i}" for i in range(12)],
                      "near_dup_group": ["g1", "g1"] + [f"s{i}" for i in range(10)],
                      "source_name": ["d1", "d1", "d2", "d2", "d3", "d4", "d5", "d6", "d7", "d8", "d9", "d9"],
                      "pilot_reasons": ["multi"] * 4 + ["single"] * 4 + ["generic"] * 2 + ["conflict;multi"] * 2})
    s = textrun.pilot_subset(P, 7)
    assert len(s) == 7 == len(set(s)) and {"a0", "a1"} <= set(s)
    reasons = set(P.set_index("article_id").loc[s, "pilot_reasons"].str.split(";").explode())
    assert reasons == {"multi", "single", "generic", "conflict"}
    assert s == textrun.pilot_subset(P, 7)


def test_too_many_articles_refused(dataset, tmp_path, monkeypatch):
    A, site = web(dataset)
    monkeypatch.setattr(config, "MAX_SELECTED", 3)
    with pytest.raises(SystemExit, match="more than 3"):
        run(dataset, tmp_path, site, ids=A["article_id"].tolist()[:4])
    assert site.log == []


def test_manifest_is_json_and_links_dataset(dataset, tmp_path):
    A, site = web(dataset)
    m = run(dataset, tmp_path, site, ids=A["article_id"].tolist()[:3])
    d, cur = runs.current(tmp_path / "fulltext")
    on_disk = json.loads((d / runs.MANIFEST).read_text())
    assert on_disk["selection"]["article_ids"] == A["article_id"].tolist()[:3]
    assert on_disk["dataset_run"]["run_id"] == runs.current(dataset)[1]["run_id"]
    assert set(on_disk["versions"]) == {"trafilatura", "httpx", "lxml", "python"} and m["run_id"] == cur["run_id"]


def test_schema_rejects_missing_status():
    df = pd.DataFrame({c: [None] for c in schema.TEXT_ARTICLES.names})
    with pytest.raises(ValueError, match="non-nullable"):
        schema.table(df, schema.TEXT_ARTICLES)

"""LLM event extraction (Module 3A), offline: response schema, validation (empty and multiple events, primary
consistency, evidence references, dates), deterministic mention ids, cost, the cached and retried model call, and whole
runs over a synthetic dataset run and full-text run with a fake model (statuses, provenance, immutability, cache
reuse, refusals). No model SDK and no network."""

import json

import pandas as pd
import pyarrow.parquet as pq
import pytest
from test_event_data import write_gold

from trade_risk_event_extractor import runs
from trade_risk_event_extractor import build, chunking, config, extraction, extractrun, llm, schema
from trade_risk_event_extractor.extraction import Article

P = [("New Delhi, October 16: India raised the export duty on petrol to Rs 2.5 per litre and cut the duty on diesel "
      "exports to Rs 8.5 per litre, effective from October 16, the finance ministry said."),
     "The levies were introduced on March 27 to keep fuel at home. Officials review the rates every fortnight.",
     ("Separately, on Tuesday the trade minister said talks with the European Union on a trade agreement would "
      "resume in November.")]


def article(paras=P, target=30, overlap=5) -> Article:
    text = "\n".join(paras)
    cs = chunking.chunk(text, target, overlap, 5)
    return Article("a1", "India revises fuel export duties", "example.com", "2026-10-16T05:45:00Z", "2026-10-16",
                   text, tuple((f"a1:{c['chunk_index']:03d}", c["char_start"], c["char_end"]) for c in cs))


def ev(**kw) -> dict:
    return {"description": "India raised the petrol export duty to Rs 2.5 per litre and cut the diesel export duty.",
            "salience_score": 3, "is_primary": True, "evidence_confidence": "high", "modality": "actual",
            "event_date": None, "event_date_text": None, "effective_date": None, "effective_date_text": None,
            "supporting_chunks": ["C0"]} | kw


def answer(*events, reason=None) -> str:
    return json.dumps({"events": list(events), "no_event_reason": reason})


def check(text: str, a: Article | None = None):
    x, errs = extraction.parse(text)
    assert x is not None, errs
    return extraction.validate(x, a or article())


# ---------------------------------------------------------------- input and schema


def test_segments_cover_text_once_and_render_has_no_label_fields():
    a = article()
    segs = extraction.segments(a)
    assert len(segs) > 2 and [s[0] for s in segs] == [f"C{i}" for i in range(len(segs))]
    assert " ".join(t for _, _, t in segs).split() == a.text.split()           # overlap shown once
    assert extraction.check_input(a) == []
    p = extraction.render(a)
    assert all(f"[{lab}] " in p for lab, _, _ in segs) and a.title in p and "first seen by GDELT" in p
    assert set(Article.__dataclass_fields__) == {"article_id", "title", "source", "first_seen", "page_date", "text",
                                                 "chunks"}                          # nothing to carry a weak label
    broken = Article(**{**a.__dict__, "chunks": a.chunks[1:]})
    assert extraction.check_input(broken) == ["chunks_do_not_span_text", "segments_do_not_rebuild_text"]
    assert extraction.check_input(Article(**{**a.__dict__, "text": "", "chunks": ()})) == ["no_text_or_chunks"]


@pytest.mark.parametrize("bad, field", [
    (ev(salience_score=4), "salience_score"), (ev(modality="rumoured"), "modality"),
    (ev(evidence_confidence="certain"), "evidence_confidence"), (ev(event_date="2026-13-01"), "event_date"),
    (ev(event_date="Oct 16"), "event_date"), (ev(effective_date="2026-02-30"), "effective_date"),
    (ev(supporting_chunks=[]), "supporting_chunks"), (ev(description="short"), "description"),
    ({k: v for k, v in ev().items() if k != "is_primary"}, "is_primary"),
])
def test_schema_rejects_invalid_or_missing_attributes(bad, field):
    x, errs = extraction.parse(answer(bad))
    assert x is None and any(f"events.0.{field}" in e for e in errs)


def test_schema_rejects_non_json_and_empty():
    assert extraction.parse("not json")[0] is None
    assert extraction.parse(None) == (None, ["empty_response"])
    assert extraction.parse(answer(ev(event_date="2026-10", event_date_text="October")))[0] is not None   # month only


# ---------------------------------------------------------------- validation


def test_empty_and_multiple_events():
    assert check(answer(reason="An explainer with background only.")) == ([], [])
    assert check(answer()) == ([], ["no events and no no_event_reason"])
    two = answer(ev(), ev(description="The trade minister said EU trade agreement talks would resume in November.",
                          supporting_chunks=["C2"], modality="planned", is_primary=False))
    errors, _ = check(two)
    assert errors == ["event 1: not primary with the top salience 3 (mark it primary or lower it)"]
    assert check(answer(ev(), ev(description="EU trade agreement talks will resume in November, the minister said.",
                                 supporting_chunks=["C2"], is_primary=False, salience_score=1)))[0] == []
    both = answer(ev(), ev(description="EU trade agreement talks will resume in November, the minister said.",
                           supporting_chunks=["C2"]))                       # two equally central primary events
    assert check(both)[0] == []
    assert "identical event descriptions" in check(answer(ev(), ev()))[0]


def test_primary_consistency():
    assert check(answer(ev(is_primary=False)))[0] == ["no primary event"]
    errors, _ = check(answer(ev(salience_score=2), ev(description="Another development of the week was reported.",
                                                      is_primary=False, salience_score=3)))
    assert "event 0: primary but salience 2 below the article's top 3" in errors


def test_evidence_references_and_dates():
    a = article()
    assert check(answer(ev(supporting_chunks=["C0", "C9"])), a)[0] == ["event 0: unknown chunk labels ['C9']"]
    assert check(answer(ev(event_date="2026-10-16")), a)[0] == ["event 0: event_date without event_date_text"]
    ok = answer(ev(event_date="2026-10-16", event_date_text="October 16", effective_date="2026-10-16",
                   effective_date_text="effective from October 16", supporting_chunks=["C0", "C1"]))
    assert check(ok, a) == ([], [])                                          # the phrase crosses C0 and C1
    _, w = check(answer(ev(event_date="2026-10-16", event_date_text="16th of October")), a)
    assert w == ["event 0: event_date_text not found in the text"]
    _, w = check(answer(ev(effective_date="2026-10-16", effective_date_text="effective from October 16")), a)
    assert w == ["event 0: effective_date_text not in its supporting chunks"]  # C0 alone holds half of it
    _, w = check(answer(ev(event_date="2026-03-27", event_date_text="March 27", supporting_chunks=["C0"])), a)
    assert w == ["event 0: event_date_text not in its supporting chunks"]
    _, w = check(answer(ev(event_date="2026-11-02", event_date_text="October 16")), a)
    assert w == ["event 0: actual event dated after the article was first seen"]


def test_mention_ids_are_deterministic_and_map_chunk_ids():
    a = article()
    e1 = ev(supporting_chunks=["C1", "C0", "C0"])
    e2 = ev(description="EU trade agreement talks will resume in November, the minister said.",
            supporting_chunks=["C2"], is_primary=False, salience_score=1, modality="planned")
    rows = [extraction.mentions(extraction.parse(answer(*es))[0], a, []) for es in ((e1, e2), (e2, e1))]
    assert [r["event_mention_id"] for r in rows[0]] == ["a1:m00", "a1:m01"]
    assert rows[0] == rows[1]                                                # model order does not matter
    assert rows[0][0]["supporting_chunk_ids"] == ["a1:000", "a1:001"]       # chunk order, no repeats
    assert rows[0][1]["supporting_chunk_ids"] == [extraction.segments(a)[2][1]]
    assert len({r["content_sha256"] for r in rows[0]}) == 2


def test_request_settings_and_prompt_rules():
    req = extractrun.request(article())
    assert "temperature" not in req["settings"] and "temperature" not in config.LLM        # the model's default
    assert req["settings"]["thinking_level"] == "LOW" and req["settings"]["model"] == "gemini-3.8-flash"
    assert req["prompt_version"] == extraction.PROMPT_VERSION == "extract-v2"
    assert "An exact date is not required" in extraction.SYSTEM and "null date is expected" in extraction.SYSTEM
    for m in ("actual", "announced", "planned", "speculative"):                              # every modality defined
        assert f"\n    {m} " in extraction.SYSTEM
    assert extraction.LLMEventMention.model_fields["modality"].annotation.__args__ == (
        "actual", "announced", "planned", "speculative")
    # the prompt hash follows the instructions; the response schema hash only the schema
    assert extraction.prompt_sha() != extraction.schema_sha()


def test_client_settings_per_provider(monkeypatch):
    monkeypatch.setitem(config.LLM, "provider", "vertex")
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.setattr(extractrun, "_setting", lambda name: None)
    with pytest.raises(SystemExit, match="GOOGLE_CLOUD_PROJECT"):            # before any SDK import or request
        extractrun.make_client()
    monkeypatch.setitem(config.LLM, "provider", "gemini")
    with pytest.raises(SystemExit, match="GEMINI_API_KEY"):
        extractrun.make_client()
    a = article()
    keys = {p: llm.request_key(extractrun.request(a)) for p in ("gemini", "vertex")
            if not monkeypatch.setitem(config.LLM, "provider", p)}
    assert keys["gemini"] != keys["vertex"]                                  # providers never share cached answers


# ---------------------------------------------------------------- model call, cache, cost


class FakeClient:
    """Answers per article title: a list of responses (JSON text or an exception), the last one repeating."""

    def __init__(self, by_title: dict):
        self.by_title, self.calls = {k: list(v) for k, v in by_title.items()}, []

    def generate(self, system, prompt, schema_, settings):
        self.calls.append(prompt)
        title = next(t for t in self.by_title if f"title: {t}\n" in prompt)
        seq = self.by_title[title]
        r = seq.pop(0) if len(seq) > 1 else seq[0]
        if isinstance(r, Exception):
            raise r
        return {"text": r, "model_version": "fake-001", "finish_reason": "STOP",
                "usage": {"prompt_tokens": 1000, "output_tokens": 200, "thinking_tokens": 300, "cached_tokens": None,
                          "total_tokens": 1500}}


class Err(Exception):
    def __init__(self, code):
        super().__init__(f"{code} error")
        self.code = code


def test_price_and_cost():
    assert llm.price("gemini-3.8-flash", "2026-11-10", config.PRICING["gemini"])["input"] == 0.75
    assert llm.price("gemini-3.8-flash", "2027-01-01", config.PRICING["gemini"])["output"] == 7.50
    assert llm.price("gemini-3.8-flash", "2026-11-11", config.PRICING["vertex"]) == {
        "from": "2026-01-01", "input": 1.50, "output": 7.50}
    assert llm.price("unknown-model", "2026-11-10", config.PRICING["gemini"]) is None
    assert extractrun.prices() is config.PRICING[config.LLM["provider"]]
    usage = {"prompt_tokens": 1_000_000, "output_tokens": 100_000, "thinking_tokens": 100_000}
    assert llm.cost(usage, {"input": 0.75, "output": 3.75}) == 0.75 + 0.75   # thinking billed as output
    assert llm.cost(None, {"input": 1, "output": 1}) is None and llm.cost(usage, None) is None


def test_ask_retries_caches_and_fails_explicitly(tmp_path):
    cache, sleeps = llm.Cache(tmp_path), []
    req = {"provider": "gemini", "settings": {}, "system": "s", "prompt": "title: T\n", "schema_sha256": "x"}
    c = FakeClient({"T": [Err(503), Err(429), answer()]})
    rec, hit = llm.ask(c, req, None, cache, config.LLM, sleeps.append)
    assert not hit and rec["attempts"] == 3 and sleeps == [2.0, 4.0] and rec["key"] == llm.request_key(req)
    rec2, hit = llm.ask(None, req, None, cache, config.LLM)                  # from the cache, no client needed
    assert hit and rec2 == rec and len(c.calls) == 3
    with pytest.raises(Err):                                                 # 400 is not retried, nothing cached
        llm.ask(FakeClient({"T": [Err(400)]}), req | {"prompt": "title: T\nother"}, None, cache, config.LLM)
    assert cache.get(llm.request_key(req | {"prompt": "title: T\nother"})) is None
    with pytest.raises(RuntimeError, match="not in the cache"):
        llm.ask(None, req | {"prompt": "new"}, None, cache, config.LLM)
    assert llm.request_key(req) != llm.request_key(req | {"settings": {"model": "other"}})


def test_a_request_timeout_is_set_on_the_client_and_a_timeout_is_retried_a_bounded_number_of_times(tmp_path):
    import httpx

    assert config.LLM["request_timeout_s"] > 0 and "request_timeout_s" not in extractrun.GEN_KEYS   # not in the cache key
    g = llm.GeminiClient(api_key="k", timeout_s=7.5)
    assert g.client._api_client._http_options.timeout == 7500                                       # milliseconds
    assert llm.GeminiClient(api_key="k").client._api_client._http_options.timeout is None           # unchanged without it
    assert llm.retryable(httpx.ReadTimeout("The read operation timed out")) and llm.retryable(httpx.ConnectTimeout("x"))
    req = {"provider": "gemini", "settings": {}, "system": "s", "prompt": "title: T\n", "schema_sha256": "x"}
    cache, sleeps = llm.Cache(tmp_path), []
    rec, _ = llm.ask(FakeClient({"T": [httpx.ReadTimeout("t"), answer()]}), req, None, cache, config.LLM, sleeps.append)
    assert rec["attempts"] == 2 and sleeps == [2.0]
    hung = FakeClient({"T": [httpx.ReadTimeout("t")]})                                              # never answers
    with pytest.raises(httpx.ReadTimeout):
        llm.ask(hung, req | {"prompt": "title: T\nother"}, None, cache, config.LLM, sleeps.append)
    assert len(hung.calls) == config.LLM["api_attempts"]                                            # bounded, then it fails


# ---------------------------------------------------------------- runs


@pytest.fixture
def runs_dirs(tmp_path):
    """A dataset run from the synthetic gold and a full-text run over it, written directly (no fetching): every
    article extracted ok, except g0003 (partial_text) and g0004 (boilerplate_suspected, not reviewed)."""
    ds = tmp_path / "event_gold"
    build.build(write_gold(tmp_path / "gold"), ds)
    dd, dm = runs.current(ds)
    A = pd.read_parquet(dd / "articles.parquet")
    rows, chunks = [], []
    for r in A.itertuples():
        text = "\n".join(f"{r.title} paragraph {i}: officials announced measure {r.source_record_id} number {i} on "
                         f"October {i + 10}, and exporters responded within days to the decision." for i in range(4))
        cs = chunking.chunk(text, 40, 8, 10)
        rows.append({"article_id": r.article_id, "extraction_status": "ok", "text": text,
                     "text_sha256": "x", "clean_words": len(text.split()), "page_date": "2026-10-16",
                     "short_text": False, "partial_text": r.source_record_id == "g0003",
                     "boilerplate_suspected": r.source_record_id == "g0004"})
        chunks += [{"chunk_id": f"{r.article_id}:{c['chunk_index']:03d}", "article_id": r.article_id,
                    "chunk_index": c["chunk_index"], "char_start": c["char_start"], "char_end": c["char_end"]}
                   for c in cs]
    tx = tmp_path / "fulltext"
    run_id = runs.new_run_id()
    tmp = runs.begin(tx, run_id)
    pd.DataFrame(rows).to_parquet(tmp / "text_articles.parquet")
    pd.DataFrame(chunks).to_parquet(tmp / "chunks.parquet")
    runs.publish(tx, tmp, {"run_id": run_id, "dataset_run": {"run_id": dm["run_id"]}, "outputs": {
        n: {"rows": len(d), "sha256": runs.sha256(tmp / n)} for n, d in (("text_articles.parquet", rows),
                                                                          ("chunks.parquet", chunks))}})
    return ds, tx, A.set_index("source_record_id")


def ids(A, *gs):
    return [A.loc[g, "article_id"] for g in gs]


def go(dirs, tmp_path, client=None, **kw):
    ds, tx, _ = dirs
    return extractrun.run(dataset_dir=ds, text_dir=tx, out_dir=tmp_path / "llm", cache_dir=tmp_path / "cache",
                          client_factory=(lambda: client) if client else None, sleep=lambda s: None, **kw)


def test_eligibility_and_selection(runs_dirs):
    ds, tx, A = runs_dirs
    data = extractrun.load(ds, tx)
    el = extractrun.eligibility(data["A"])
    assert el[A.loc["g0003", "article_id"]] == "excluded_partial_text"
    assert el[A.loc["g0004", "article_id"]] == "needs_review"
    with pytest.raises(SystemExit, match="not eligible"):
        extractrun.select(data, "ids", ids(A, "g0001", "g0003"))
    chosen, _ = extractrun.select(data, "eligible", None)
    assert len(chosen) == len(A) - 2 and chosen == extractrun.select(data, "eligible", None)[0]


def test_dry_run_checks_inputs_without_requests(runs_dirs, tmp_path, monkeypatch):
    ds, tx, A = runs_dirs
    d = extractrun.dry_run("ids", ids(A, "g0001", "g0002"), ds, tx, dump_dir=tmp_path / "prompts")
    assert d["ok"] and d["selected"] == 2 and not (tmp_path / "llm").exists()
    assert all(r["input_problems"] == [] and r["weak_label_leaks"] == [] and r["input_tokens"] > 0
               for r in d["articles"])
    assert d["estimate"]["selection"]["usd"]["gemini-3.8-flash"]["expected"] > 0
    assert (tmp_path / "prompts" / f"{A.loc['g0001', 'article_id']}.txt").exists()

    # leak_check: a prompt that carries the article's weak event title is caught; values too short to mean anything
    # (the synthetic one-letter note) are ignored
    aid, leaked = A.loc["g0001", "article_id"], "Steel tariff event title for the leak check"
    assert extractrun.leak_check({aid: "title: nothing related"}, ds) == {}
    read = pd.read_parquet

    def with_title(p, columns=None, **k):
        df = read(p, columns=columns, **k)
        if str(p).endswith("weak_labels.parquet"):
            df.loc[df["article_id"] == aid, "weak_event_title"] = leaked
        return df
    monkeypatch.setattr(extractrun.pd, "read_parquet", with_title)
    assert extractrun.leak_check({aid: f"title: {leaked.upper()}"}, ds) == {aid: [f"weak_event_title={leaked!r}"]}


def test_run_statuses_provenance_cache_and_immutability(runs_dirs, tmp_path):
    ds, tx, A = runs_dirs
    sel = ids(A, "g0001", "g0002", "g0005", "g0006", "g0007")
    title = {g: A.loc[g, "title"] for g in ("g0001", "g0002", "g0005", "g0006", "g0007")}
    multi = answer(ev(description="Officials announced the first measure, with exporters responding within days.",
                      supporting_chunks=["C0", "C1"]),
                   ev(description="Exporters responded within days to the decision announced by the officials.",
                      supporting_chunks=["C2"], is_primary=False, salience_score=1, modality="actual"))
    client = FakeClient({
        title["g0001"]: [multi],
        title["g0002"]: [answer(reason="No concrete development.")],
        title["g0005"]: [answer(ev(supporting_chunks=["C99"])), answer(ev())],          # invalid, then fixed
        title["g0006"]: [answer(ev(is_primary=False))],                                 # invalid twice
        title["g0007"]: [Err(400)],                                                     # api error
    })
    m2a, m2b = (runs.sha256(runs.current(d)[0] / runs.MANIFEST) for d in (ds, tx))
    with pytest.raises(SystemExit, match="no cached response"):                         # no live requests by default
        go(runs_dirs, tmp_path, client, mode="ids", ids=sel)
    assert client.calls == []
    m = go(runs_dirs, tmp_path, client, mode="ids", ids=sel, allow_live=True)
    d, cur = runs.current(tmp_path / "llm")
    assert not m["kept"] and cur["run_id"] == m["run_id"] and runs.valid(d, cur)
    assert pq.read_schema(d / "article_results.parquet").equals(schema.LLM_ARTICLES)
    assert pq.read_schema(d / "event_mentions.parquet").equals(schema.MENTIONS)
    R = pd.read_parquet(d / "article_results.parquet").set_index("article_id")
    M = pd.read_parquet(d / "event_mentions.parquet")
    st = {g: R.loc[A.loc[g, "article_id"], "status"] for g in title}
    assert st == {"g0001": "ok", "g0002": "no_events", "g0005": "ok", "g0006": "invalid_output",
                  "g0007": "api_error"}
    a5, a6 = A.loc["g0005", "article_id"], A.loc["g0006", "article_id"]
    assert R.loc[a5, "n_requests"] == 2 and R.loc[a6, "n_requests"] == 2 and "no primary event" in R.loc[a6, "errors"]
    assert sum("YOUR PREVIOUS ANSWER WAS INVALID" in p for p in client.calls) == 2
    assert R.loc[A.loc["g0007", "article_id"], "error"].startswith("Err: 400")
    assert len(M) == 3 and M["event_mention_id"].is_unique
    assert M[M["article_id"] == A.loc["g0001", "article_id"]]["event_mention_id"].str.endswith(":m00").sum() == 1
    C = pd.read_parquet(runs.current(tx)[0] / "chunks.parquet")
    assert set(M["supporting_chunk_ids"].explode()) <= set(C["chunk_id"])
    # provenance and cost
    assert cur["dataset_run"]["run_id"] == runs.current(ds)[1]["run_id"]
    assert cur["dataset_run"]["manifest_sha256"] == m2a
    assert cur["text_run"]["run_id"] == runs.current(tx)[1]["run_id"] and cur["text_run"]["manifest_sha256"] == m2b
    assert cur["settings"]["prompt_version"] == extraction.PROMPT_VERSION and cur["live"]
    assert cur["settings"]["schema_sha256"] == extraction.schema_sha() and cur["settings"]["llm"] == config.LLM
    pp = llm.price(config.LLM["model"], runs.now()[:10], extractrun.prices())
    assert cur["pricing"]["price_per_1m"] == pp
    requests = 1 + 1 + 2 + 2
    assert cur["stats"]["requests"] == requests and cur["stats"]["cost_usd"] == pytest.approx(
        requests * (1000 * pp["input"] + 500 * pp["output"]) / 1e6)
    assert (runs.sha256(runs.current(ds)[0] / runs.MANIFEST), runs.sha256(runs.current(tx)[0] / runs.MANIFEST)) == \
        (m2a, m2b)                                                                          # inputs untouched

    # Again: every answered request comes from the cache; only the api error is asked again; the run is kept
    n = len(client.calls)
    again = go(runs_dirs, tmp_path, client, mode="ids", ids=sel, allow_live=True)
    assert again["kept"] and again["cost_this_run_usd"] == 0 and len(client.calls) == n + 1
    # The same outputs from the cache alone, for the answered articles, offline
    ok_ids = ids(A, "g0001", "g0002", "g0005", "g0006")
    off = go(runs_dirs, tmp_path, None, mode="ids", ids=ok_ids)
    assert not off["kept"] and off["stats"]["cached_requests"] == off["stats"]["requests"] == 6
    d2, _ = runs.current(tmp_path / "llm")
    M2 = pd.read_parquet(d2 / "event_mentions.parquet")
    assert M2.equals(M.reset_index(drop=True)) and runs.valid(d, cur)                     # reproducible; first run kept
    assert len(runs.history(tmp_path / "llm")) == 2


def test_refusals_before_any_request(runs_dirs, tmp_path, monkeypatch):
    A = runs_dirs[2]
    client = FakeClient({A.loc["g0001", "title"]: [answer()]})
    monkeypatch.setattr(config, "LLM_MAX_COST_USD", 0.0)
    with pytest.raises(SystemExit, match="allow_cost"):
        go(runs_dirs, tmp_path, client, mode="ids", ids=ids(A, "g0001"), allow_live=True)
    monkeypatch.setattr(config, "LLM_MAX_SELECTED", 1)
    with pytest.raises(SystemExit, match="allow_large"):
        go(runs_dirs, tmp_path, client, mode="ids", ids=ids(A, "g0001", "g0002"), allow_live=True, allow_cost=True)
    monkeypatch.setitem(extractrun.prices(), config.LLM["model"], [])
    monkeypatch.setattr(config, "LLM_MAX_COST_USD", 100.0)
    with pytest.raises(SystemExit, match="no price"):                                   # no price: no live run
        go(runs_dirs, tmp_path, client, mode="ids", ids=ids(A, "g0001"), allow_live=True)
    assert client.calls == [] and runs.current(tmp_path / "llm") is None


def test_budget_stops_requests_before_the_limit(runs_dirs, tmp_path, monkeypatch):
    ds, tx, A = runs_dirs
    gs = ("g0001", "g0002", "g0005", "g0006")
    client = FakeClient({A.loc[g, "title"]: [answer(reason="none")] for g in gs})
    data = extractrun.load(ds, tx)
    p = llm.price(config.LLM["model"], runs.now()[:10], extractrun.prices())
    worst = max(extractrun.Budget(1, p).worst(extractrun.request(a)) for a in extractrun.articles(data, ids(A, *gs)))
    per_call = (1000 * p["input"] + 500 * p["output"]) / 1e6         # what each fake response costs
    # a request goes only if spent + its worst case fits: two fit (0 and 1 call spent), the third does not
    limit = worst + 1.5 * per_call
    monkeypatch.setattr(config, "LLM_MAX_COST_USD", limit)
    m = go(runs_dirs, tmp_path, client, mode="ids", ids=ids(A, *gs), allow_live=True, allow_cost=True)
    R = pd.read_parquet(runs.current(tmp_path / "llm")[0] / "article_results.parquet")
    assert R["status"].tolist() == ["no_events", "no_events", "budget_stopped", "budget_stopped"]
    assert len(client.calls) == 2 and R["error"].iloc[2].startswith("not sent: spent")
    assert m["budget"]["spent_usd"] == pytest.approx(2 * per_call) and m["budget"]["spent_usd"] <= limit
    assert m["budget"]["requests_stopped"] == 2
    assert m["stats"]["cost_this_run_usd"] == pytest.approx(2 * per_call)


def test_a_run_its_budget_stopped_is_completed_by_the_next_with_no_answer_paid_twice(runs_dirs, tmp_path):
    ds, tx, A = runs_dirs
    gs = ("g0001", "g0002", "g0005", "g0006")
    by = {A.loc[g, "title"]: [answer(reason="none")] for g in gs}
    data = extractrun.load(ds, tx)
    p = llm.price(config.LLM["model"], runs.now()[:10], extractrun.prices())
    worst = max(extractrun.Budget(1, p).worst(extractrun.request(a)) for a in extractrun.articles(data, ids(A, *gs)))
    per_call = (1000 * p["input"] + 500 * p["output"]) / 1e6
    first = go(runs_dirs, tmp_path, FakeClient(by), mode="ids", ids=ids(A, *gs), allow_live=True, allow_cost=True,
               max_cost_usd=worst + 1.5 * per_call)                              # two requests fit, two are stopped
    assert first["stats"]["status"] == {"no_events": 2, "budget_stopped": 2}
    again = FakeClient(by)
    m = go(runs_dirs, tmp_path, again, mode="ids", ids=ids(A, *gs), allow_live=True, allow_cost=True, max_cost_usd=1.0)
    assert len(again.calls) == 2 and m["stats"]["cached_requests"] == 2          # only the stopped two are sent
    assert m["stats"]["status"] == {"no_events": 4} and m["stats"]["cost_this_run_usd"] == pytest.approx(2 * per_call)
    assert runs.current(tmp_path / "llm")[1]["run_id"] == m["run_id"] != first["run_id"]


def test_full_text_run_from_another_dataset_run_is_refused(runs_dirs):
    ds, tx, _ = runs_dirs
    d, m = runs.current(tx)
    run_id = runs.new_run_id()
    tmp = runs.begin(tx, run_id)
    for n in m["outputs"]:
        (tmp / n).write_bytes((d / n).read_bytes())
    runs.publish(tx, tmp, m | {"run_id": run_id, "dataset_run": {"run_id": "other"}})   # valid, but not ours
    with pytest.raises(SystemExit, match="was made from dataset run other"):
        extractrun.load(ds, tx)

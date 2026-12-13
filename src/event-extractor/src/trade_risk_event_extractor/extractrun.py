"""One LLM extraction run: selected articles of the selected dataset run (Module 2A) and extraction run (Module 2B) ->
validated event mentions.

Reads both runs (never writes to them) and checks that the extraction run was made from that dataset run. Eligible
articles are extracted ok, not partial_text, and, when boilerplate_suspected, included by config.BOILERPLATE_REVIEW.
The model input is extraction.Article: title, source, first-seen time, page date and the cleaned text in chunks; weak
labels are read only by leak_check, which proves they are not in any prompt.

dry_run builds and checks every prompt and estimates tokens and cost, with no request and no output. run asks the
model (or the cache) per article, validates each answer, asks once more with the errors after an invalid one, and
writes config.LLM_OUT_DIR/runs/<run_id>/ with article_results.parquet (every selected article and its status),
event_mentions.parquet and manifest.json (the two runs read, selection, model settings, prompt and schema hashes,
pricing, input fingerprint, tokens, cost, output hashes), selected in CURRENT.json. A run over the same inputs and
cached responses keeps the selected run. Live requests need allow_live; a run is refused above config.LLM_MAX_SELECTED
articles without allow_large, and when its estimated cost exceeds config.LLM_MAX_COST_USD without allow_cost.

scope picks the extractor (SCOPES): policy (extraction.py, extract-v2, the default, unchanged) or disruption
(disruption.py, extract-disruption-v1, runs under config.LLM_DISRUPTION_OUT_DIR). Each scope is its own run over the
same dataset and full-text runs; unified.py joins their mentions.
"""

import hashlib
import json
import logging
import os
import platform
import time
from collections import Counter
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from trade_risk_event_extractor import config, disruption, extraction, llm, runs, schema
from trade_risk_event_extractor.build import _order
from trade_risk_event_extractor.extraction import Article

log = logging.getLogger(__name__)
GEN_KEYS = ("model", "seed", "thinking_level", "max_output_tokens")   # what a request carries
LEAK_MIN_CHARS = 8
# scope -> its extractor module (PROMPT_VERSION, SYSTEM, LLMExtraction, prompt_sha, schema_sha, parse, validate,
# feedback, mentions), its stored mention table and where its runs go by default. A policy run is exactly what it was
# before scopes existed: same requests (cache keys), settings and fingerprint.
SCOPES = {
    "policy": {"module": extraction, "mentions": schema.MENTIONS, "out_dir": config.LLM_OUT_DIR,
               "dataset": f"{config.DATASET}_llm_extraction"},
    "disruption": {"module": disruption, "mentions": schema.DISRUPTION_MENTIONS,
                   "out_dir": config.LLM_DISRUPTION_OUT_DIR, "dataset": f"{config.DATASET}_llm_extraction_disruption"},
}


def _x(scope: str):
    if scope not in SCOPES:
        raise SystemExit(f"unknown scope {scope!r}: {', '.join(SCOPES)}")
    return SCOPES[scope]["module"]


# ---------------------------------------------------------------- inputs


def _current(d: Path, what: str) -> tuple[Path, dict]:
    cur = runs.current(d)
    if cur is None:
        raise SystemExit(f"no {what} run selected in {d}")
    if not runs.valid(*cur):
        raise SystemExit(f"{what} run {cur[1]['run_id']} does not match its manifest")
    return cur


def load(dataset_dir: Path, text_dir: Path) -> dict:
    """The selected dataset and extraction runs, checked to belong together, and the tables extraction needs."""
    dd, dm = _current(dataset_dir, "dataset")
    td, tm = _current(text_dir, "full-text")
    if tm["dataset_run"]["run_id"] != dm["run_id"]:
        raise SystemExit(f"full-text run {tm['run_id']} was made from dataset run {tm['dataset_run']['run_id']}, "
                         f"not the selected {dm['run_id']}")
    A = pd.read_parquet(dd / "articles.parquet", columns=["article_id", "title", "source_name", "crawl_time"])
    T = pd.read_parquet(td / "text_articles.parquet", columns=[
        "article_id", "extraction_status", "text", "text_sha256", "clean_words", "page_date", "short_text",
        "partial_text", "boilerplate_suspected"])
    C = pd.read_parquet(td / "chunks.parquet", columns=["chunk_id", "article_id", "chunk_index", "char_start",
                                                        "char_end"])
    return {"dataset": (dd, dm), "text": (td, tm), "A": A.merge(T, on="article_id", validate="1:1"), "C": C}


def eligibility(A: pd.DataFrame) -> pd.Series:
    """Per article: eligible, or why not."""
    def one(r):
        if r.extraction_status != "ok":
            return "no_full_text"
        if r.partial_text:
            return "excluded_partial_text"
        if r.boilerplate_suspected:
            rev = config.BOILERPLATE_REVIEW.get(r.article_id)
            return "needs_review" if rev is None else "eligible" if rev[0] else "excluded_after_review"
        return "eligible"
    return pd.Series([one(r) for r in A.itertuples()], index=A["article_id"])


def articles(data: dict, ids: list[str]) -> list[Article]:
    A = data["A"].set_index("article_id")
    C = data["C"].sort_values(["article_id", "chunk_index"])
    by = {a: tuple(zip(g["chunk_id"], g["char_start"].astype(int), g["char_end"].astype(int)))
          for a, g in C.groupby("article_id")}
    out = []
    for aid in ids:
        r = A.loc[aid]
        out.append(Article(article_id=aid, title=r["title"], source=r["source_name"],
                           first_seen=pd.Timestamp(r["crawl_time"]).strftime("%Y-%m-%dT%H:%M:%SZ"),
                           page_date=r["page_date"] if isinstance(r["page_date"], str) else None,
                           text=r["text"], chunks=by.get(aid, ())))
    return out


def select(data: dict, mode: str, ids: list[str] | None, tiers: tuple[str, ...] | None = None) -> tuple[list[str], dict]:
    """(article ids, reason per id). Every selected article must be eligible. mode tiers: every eligible article of
    those input tiers (the dataset run's l3_context.parquet, l3input's runs), in the seeded order."""
    el = eligibility(data["A"])
    if mode == "pilot":
        chosen, why = list(config.LLM_PILOT), dict(config.LLM_PILOT)
    elif mode == "eligible":
        chosen = sorted(el[el == "eligible"].index, key=_order)
        why = {a: "eligible" for a in chosen}
    elif mode == "ids":
        chosen, why = list(dict.fromkeys(ids or [])), {a: "explicit" for a in ids or []}
    elif mode == "tiers":
        ctx = data["dataset"][0] / "l3_context.parquet"
        if not tiers or not ctx.exists():
            raise SystemExit("selection tiers needs tiers and a dataset run with l3_context.parquet (l3input)")
        X = pd.read_parquet(ctx, columns=["article_id", "tier"]).set_index("article_id")["tier"]
        from trade_risk_event_extractor import l3input      # here: l3input imports this module
        unknown = set(tiers) - set(l3input.TIERS)
        if unknown:
            raise SystemExit(f"unknown tiers: {sorted(unknown)} (known: {', '.join(l3input.TIERS)})")
        # a known tier that no article of this day reached is empty, not an error: a day's first hours and its quiet
        # hours have none (H2). The run is then an empty, valid run.
        chosen = sorted((a for a in X.index[X.isin(tiers)] if el.get(a) == "eligible"), key=_order)
        why = {a: X[a] for a in chosen}
    else:
        raise SystemExit(f"unknown selection {mode!r}")
    bad = {a: el.get(a, "not_in_dataset") for a in chosen if el.get(a) != "eligible"}
    if bad or (not chosen and mode != "tiers"):     # only the tier route (the pipeline's) may select nothing
        raise SystemExit(f"selection empty or not eligible: {bad}")
    return chosen, why


def leak_check(prompts: dict[str, str], dataset_dir: Path) -> dict[str, list[str]]:
    """Weak-label values found in an article's prompt (none expected): its weak event id, the event title and the
    labeller's note, when at least LEAK_MIN_CHARS long (shorter values match ordinary text by chance)."""
    d, _ = _current(dataset_dir, "dataset")
    W = pd.read_parquet(d / "weak_labels.parquet", columns=["article_id", "weak_event_id", "weak_event_title",
                                                             "label_note"]).set_index("article_id")
    out = {}
    for aid, p in prompts.items():
        low = " ".join(p.lower().split())
        hits = [f"{c}={W.at[aid, c]!r}" for c in W.columns if isinstance(W.at[aid, c], str)
                and len(W.at[aid, c]) >= LEAK_MIN_CHARS and " ".join(W.at[aid, c].lower().split()) in low]
        if hits:
            out[aid] = hits
    return out


# ---------------------------------------------------------------- requests and estimates


def request(a: Article, extra: str = "", scope: str = "policy", model: str | None = None) -> dict:
    """Everything sent for one article; its hash is the cache key. model: a config.FALLBACK_MODELS name (its own
    provider and settings, so its own key); None is config.LLM (Gemini), unchanged."""
    x = _x(scope)
    if model is None:
        provider, settings = config.LLM["provider"], {k: config.LLM[k] for k in GEN_KEYS}
    else:
        f = config.FALLBACK_MODELS[model]
        provider = f["provider"]
        settings = {k: f[k] for k in ("model", "seed", "max_output_tokens", "reasoning_effort")}
    return {"provider": provider, "settings": settings,
            "prompt_version": x.PROMPT_VERSION, "schema_sha256": x.schema_sha(),
            "system": x.SYSTEM, "prompt": x.render(a) + extra}


def model_id(model: str | None) -> str:
    """The model name a request with that model setting asks."""
    return config.LLM["model"] if model is None else config.FALLBACK_MODELS[model]["model"]


def model_price(model: str | None, day: str, endpoint: str | None = None) -> dict | None:
    if model is None:
        return llm.price(config.LLM["model"], day, prices(endpoint))
    f = config.FALLBACK_MODELS[model]
    return llm.price(f["model"], day, config.PRICING[f["provider"]])


def _schema_chars(req: dict) -> int:
    x = next(s["module"] for s in SCOPES.values() if s["module"].PROMPT_VERSION == req["prompt_version"])
    return len(json.dumps(x.LLMExtraction.model_json_schema()))


def estimate(a: Article, req: dict) -> dict:
    """Offline token estimate of one request (no tokenizer call): input from characters, output from an allowance
    per expected event, thinking as a low / expected / high range."""
    e = config.ESTIMATE
    chars = len(req["system"]) + len(req["prompt"]) + _schema_chars(req)
    n_events = min(e["max_events"], max(1, round(len(a.text.split()) / e["words_per_event"])))
    return {"input_tokens": round(chars / e["chars_per_token"]),
            "output_tokens": e["output_base"] + e["output_per_event"] * n_events, "expected_events": n_events}


def cost_range(ests: list[dict], model: str, day: str, endpoint: str | None = None) -> dict | None:
    """USD for these requests under each thinking assumption, with the expected share of repeated requests."""
    p = llm.price(model, day, prices(endpoint))
    if p is None:
        return None
    k = 1 + config.ESTIMATE["invalid_retry_rate"]
    inp = sum(x["input_tokens"] for x in ests)
    out = sum(x["output_tokens"] for x in ests)
    return {name: round(k * (inp * p["input"] + (out + think * len(ests)) * p["output"]) / 1e6, 4)
            for name, think in config.ESTIMATE["thinking"].items()} | {"price_per_1m": p}


def dry_run(mode: str = "pilot", ids: list[str] | None = None, dataset_dir: Path | None = None,
            text_dir: Path | None = None, dump_dir: Path | None = None, scope: str = "policy",
            tiers: tuple[str, ...] | None = None) -> dict:
    """Build and check every prompt of the selection; estimate tokens and cost. No request, no run written (prompts
    go to dump_dir if given)."""
    x = _x(scope)
    dataset_dir, text_dir = Path(dataset_dir or config.OUT_DIR), Path(text_dir or config.TEXT_OUT_DIR)
    data = load(dataset_dir, text_dir)
    chosen, why = select(data, mode, ids, tiers)
    arts = articles(data, chosen)
    reqs = {a.article_id: request(a, scope=scope) for a in arts}
    leaks = leak_check({k: r["system"] + r["prompt"] for k, r in reqs.items()}, dataset_dir)
    rows, ests = [], []
    for a in arts:
        est = estimate(a, reqs[a.article_id])
        ests.append(est)
        rows.append({"article_id": a.article_id, "source": a.source, "words": len(a.text.split()),
                     "chunks": len(a.chunks), "reason": why[a.article_id], **est,
                     "input_problems": extraction.check_input(a), "weak_label_leaks": leaks.get(a.article_id, []),
                     "cache_key": llm.request_key(reqs[a.article_id])})
    if dump_dir:
        Path(dump_dir).mkdir(parents=True, exist_ok=True)
        (Path(dump_dir) / "system.txt").write_text(x.SYSTEM)
        for aid, r in reqs.items():
            (Path(dump_dir) / f"{aid}.txt").write_text(r["prompt"])
    el = eligibility(data["A"])
    every = articles(data, sorted(el[el == "eligible"].index, key=_order))
    every_est = [estimate(a, request(a, scope=scope)) for a in every]
    day = runs.now()[:10]
    cache = llm.Cache(config.LLM_CACHE_DIR)
    return {
        "dataset_run": data["dataset"][1]["run_id"], "text_run": data["text"][1]["run_id"],
        "model": config.LLM["model"], "scope": scope, "prompt_version": x.PROMPT_VERSION,
        "prompt_sha256": x.prompt_sha(), "schema_sha256": x.schema_sha(),
        "selected": len(arts), "articles": rows,
        "ok": not any(r["input_problems"] or r["weak_label_leaks"] for r in rows),
        "cached": sum(cache.get(r["cache_key"]) is not None for r in rows),
        "eligibility": {k: int(v) for k, v in el.value_counts().items()},
        "estimate": {
            "selection": {"input_tokens": sum(x["input_tokens"] for x in ests),
                          "output_tokens": sum(x["output_tokens"] for x in ests),
                          "usd": {m: cost_range(ests, m, day) for m in prices()}},
            "all_eligible": {"articles": len(every), "input_tokens": sum(x["input_tokens"] for x in every_est),
                             "usd": {m: cost_range(every_est, m, day) for m in prices()}},
            "assumptions": config.ESTIMATE, "pricing": config.PRICING_SOURCE[config.LLM['provider']], "day": day},
    }


# ---------------------------------------------------------------- run


def _worst_usd(chars: int, p: dict) -> float:
    """The most one request of that many characters (system, prompt, schema) can cost (config.LLM_BUDGET)."""
    inp = chars / config.ESTIMATE["chars_per_token"] * (1 + config.LLM_BUDGET["input_margin"])
    return (inp * p["input"] + config.LLM_BUDGET["worst_output_tokens"] * p["output"]) / 1e6


class Budget:
    """The hard cap on what one run spends on new requests (config.LLM_MAX_COST_USD, LLM_BUDGET): a request is sent
    only if the money already spent plus its worst case fits; what it actually cost is then charged."""

    def __init__(self, limit: float, price: dict):
        self.limit, self.price, self.spent, self.stopped = limit, price, 0.0, 0

    def worst(self, req: dict) -> float:
        return _worst_usd(len(req["system"]) + len(req["prompt"]) + _schema_chars(req), self.price)

    def allows(self, req: dict) -> bool:
        return self.spent + self.worst(req) <= self.limit

    def charge(self, usd: float) -> None:
        self.spent += usd


def _pick_model(a: Article, cache: llm.Cache, scope: str, accept: tuple, send: str | None) -> str | None:
    """The model whose answer this article uses: the first of Gemini, then the accepted fallbacks, whose first request
    is cached; else the model new requests go to (send)."""
    for m in (None, *accept):
        if cache.get(llm.request_key(request(a, scope=scope, model=m))) is not None:
            return m
    return send


def _extract(a: Article, client, cache: llm.Cache, sleep, budget: Budget | None = None, scope: str = "policy",
             accept: tuple = (), send: str | None = None) -> dict:
    """One article: request, validate, ask once more with the errors if invalid. Returns the article result. A new
    request the budget cannot cover is not sent: the article ends as budget_stopped. With fallback models (accept,
    send) the article keeps one model throughout (_pick_model); without them it is config.LLM's, as before."""
    x_ = _x(scope)
    m_ = _pick_model(a, cache, scope, accept, send) if (accept or send) else None
    res = {"article_id": a.article_id, "request_keys": [], "n_requests": 0, "cached_requests": 0,
           "prompt_tokens": 0, "output_tokens": 0, "thinking_tokens": 0, "cost_usd": 0.0, "cost_this_run_usd": 0.0,
           "errors": [], "warnings": [], "mentions": [], "status": None, "error": None, "raw_output": None,
           "model_version": None, "finish_reason": None, "no_event_reason": None, "endpoint": None,
           "model": model_id(m_)}
    if m_ != send:
        client = None                     # cached answers of another model than the client's: never sent to it
    extra = ""
    for _ in range(config.LLM["validation_retries"] + 1):
        req = request(a, extra, scope, m_)
        res["request_keys"].append(llm.request_key(req))
        if client is not None and cache.get(llm.request_key(req)) is None and not (budget and budget.allows(req)):
            if budget:
                budget.stopped += 1
            res.update(status="budget_stopped", error=f"not sent: spent {budget and round(budget.spent, 6)} USD of "
                                                      f"{budget and budget.limit}, worst case of this request "
                                                      f"{budget and round(budget.worst(req), 6)}")
            return res
        try:
            rec, hit = llm.ask(client, req, x_.LLMExtraction, cache, config.LLM, sleep)
        except llm.BudgetStop as e:
            if budget:
                budget.stopped += 1
            res.update(status="budget_stopped", error=f"{e}"[:300])
            return res
        except Exception as e:  # noqa: BLE001  any failure of the call is the article's explicit api_error
            res.update(status="api_error", error=f"{type(e).__name__}: {e}"[:300])
            return res
        res["n_requests"] += 1
        res["cached_requests"] += hit
        u = rec.get("usage") or {}
        for k in ("prompt_tokens", "output_tokens", "thinking_tokens"):
            res[k] += u.get(k) or 0
        p = model_price(m_, runs.now()[:10], endpoint_name(rec.get("endpoint")))
        c = llm.cost(u, p) or 0.0
        res["cost_usd"] += c
        res["cost_this_run_usd"] += 0.0 if hit else c
        if budget and not hit:
            budget.charge(c)
        res.update(raw_output=rec.get("text"), model_version=rec.get("model_version"),
                   finish_reason=rec.get("finish_reason"), endpoint=rec.get("endpoint"))
        if not hit and client is not None:
            sleep(config.LLM["sleep_s"])
        x, errors = x_.parse(rec.get("text"))
        if x is None and rec.get("finish_reason") == "MAX_TOKENS":
            errors = ["answer cut off at max_output_tokens (MAX_TOKENS)", *errors]
        warnings = []
        if x is not None:
            errors, warnings = x_.validate(x, a)
        if not errors:
            res.update(status="ok" if x.events else "no_events", errors=[], warnings=warnings,
                       no_event_reason=x.no_event_reason, mentions=x_.mentions(x, a, warnings))
            return res
        res["errors"] = errors
        extra = x_.feedback(errors)
    res["status"] = "invalid_output"
    return res


def endpoint_name(base_url: str | None) -> str | None:
    """config.VERTEX_ENDPOINTS name of the host that answered (None: not recorded, the default location)."""
    return next((k for k, v in config.VERTEX_ENDPOINTS.items() if v["base_url"] == base_url), None)


def prices(endpoint: str | None = None) -> dict:
    """The configured provider's price table (config.PRICING), or an endpoint's own (config.PRICING_ENDPOINT)."""
    return config.PRICING_ENDPOINT.get(endpoint) or config.PRICING[config.LLM["provider"]]


def _setting(name: str) -> str | None:
    """An environment variable, else its value in the repo-root .env (as jev_lab reads TYPESAFE_API_KEY)."""
    if os.environ.get(name):
        return os.environ[name]
    env = config.REPO_ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip().removeprefix("export ").strip() == name and v.strip():
                return v.strip().strip('"').strip("'")
    return None


def make_client(endpoint: str | None = None) -> llm.GeminiClient:
    """The configured provider's client: Vertex AI with application default credentials and GOOGLE_CLOUD_PROJECT (at
    config.LLM["location"], or the named config.VERTEX_ENDPOINTS entry), or the Gemini API with GEMINI_API_KEY."""
    if config.LLM["provider"] == "vertex":
        project = _setting("GOOGLE_CLOUD_PROJECT")
        if not project:
            raise SystemExit("GOOGLE_CLOUD_PROJECT is not set (environment or repo-root .env)")
        where = config.VERTEX_ENDPOINTS[endpoint] if endpoint else {"location": config.LLM["location"]}
        return llm.GeminiClient(vertex={"project": project, **where}, timeout_s=config.LLM["request_timeout_s"])
    if endpoint:
        raise SystemExit("--endpoint is a Vertex AI setting")
    key = _setting("GEMINI_API_KEY")
    if not key:
        raise SystemExit("GEMINI_API_KEY is not set (environment or repo-root .env)")
    return llm.GeminiClient(api_key=key, timeout_s=config.LLM["request_timeout_s"])


def run(mode: str = "pilot", ids: list[str] | None = None, allow_live: bool = False, allow_large: bool = False,
        allow_cost: bool = False, dataset_dir: Path | None = None, text_dir: Path | None = None,
        out_dir: Path | None = None, cache_dir: Path | None = None, client_factory=None, sleep=time.sleep,
        scope: str = "policy", tiers: tuple[str, ...] | None = None, max_cost_usd: float | None = None,
        ledger: Path | None = None, ledger_cap_usd: float | None = None, endpoint: str | None = None,
        model: str | None = None, accept: tuple[str, ...] = (), allow_uncached: bool = False) -> dict:
    """Extract the selection with the scope's extractor (policy or disruption) into a run and select it, or keep the
    selected run when nothing changed. Without allow_live only cached responses are used: the run is refused if a first
    request is not cached (a repeated request after an invalid answer that is not cached ends as api_error).

    Budgets: max_cost_usd (default config.LLM_MAX_COST_USD) caps this run's new spend. With ledger (a Spend file shared
    by the runs of one campaign) every HTTP attempt is also checked against ledger_cap_usd and written there, so several
    runs (days, resumed runs) share one cumulative cap. Every answer is cached as it arrives: a run stopped by its
    budget, an error or an interrupt is resumed by running it again (answered articles come from the cache, free).

    Fallback models (disruption scope): model sends new requests to that config.FALLBACK_MODELS entry instead of
    Gemini; accept names fallbacks whose cached answers count too. Each article is answered by one model, Gemini's
    cache first (_pick_model), and records it (model column, manifest response_models).

    allow_uncached (cache-only runs): an article no model answered is kept in the run as api_error (not cached)
    instead of refusing the run; nothing is sent."""
    limit = config.LLM_MAX_COST_USD if max_cost_usd is None else max_cost_usd
    if endpoint is not None and endpoint not in config.VERTEX_ENDPOINTS:
        raise SystemExit(f"unknown endpoint {endpoint!r}: {', '.join(config.VERTEX_ENDPOINTS)}")
    accept = tuple(dict.fromkeys((*accept, *([model] if model else []))))
    if accept and scope == "policy":
        raise SystemExit("fallback models are for the disruption scope; policy extraction is frozen")
    if unknown := set(accept) - set(config.FALLBACK_MODELS):
        raise SystemExit(f"unknown fallback model {sorted(unknown)}: {', '.join(config.FALLBACK_MODELS)}")
    if model and endpoint:
        raise SystemExit("--endpoint is a Gemini setting; a fallback model has its own")
    if (ledger is None) != (ledger_cap_usd is None):
        raise SystemExit("ledger and ledger_cap_usd go together")
    x = _x(scope)
    dataset_dir, text_dir = Path(dataset_dir or config.OUT_DIR), Path(text_dir or config.TEXT_OUT_DIR)
    out_dir, cache = Path(out_dir or SCOPES[scope]["out_dir"]), llm.Cache(cache_dir or config.LLM_CACHE_DIR)
    data = load(dataset_dir, text_dir)
    chosen, why = select(data, mode, ids, tiers)
    if len(chosen) > config.LLM_MAX_SELECTED and not allow_large:
        raise SystemExit(f"{len(chosen)} articles selected, more than {config.LLM_MAX_SELECTED}: pass allow_large")
    arts = articles(data, chosen)
    bad = {a.article_id: extraction.check_input(a) for a in arts if extraction.check_input(a)}
    leaks = leak_check({a.article_id: x.SYSTEM + x.render(a) for a in arts}, dataset_dir)
    if bad or leaks:
        raise SystemExit(f"inputs not fit to send: {bad or ''} {leaks or ''}")

    todo = [a for a in arts if all(cache.get(llm.request_key(request(a, scope=scope, model=m))) is None
                                   for m in (None, *accept))]
    if todo and not allow_live and not allow_uncached:
        raise SystemExit(f"{len(todo)} of {len(arts)} articles have no cached response: pass allow_live (paid "
                         "requests) or check the inputs with dry_run")
    if allow_uncached and not allow_live:
        log.warning("%d articles have no cached response: recorded as api_error, nothing sent", len(todo))
        todo = []
    day = runs.now()[:10]
    client = None
    if todo:
        p = model_price(model, day, endpoint)
        if p is None:
            raise SystemExit(f"no price for {model_id(model)} on {day}: the budget cannot be enforced")
        est = cost_range([estimate(a, request(a, scope=scope, model=model)) for a in todo], config.LLM["model"], day,
                         endpoint) if model is None else None
        if model is not None:             # the same estimate at the fallback's price
            k = 1 + config.ESTIMATE["invalid_retry_rate"]
            ests = [estimate(a, request(a, scope=scope, model=model)) for a in todo]
            inp, out = sum(x["input_tokens"] for x in ests), sum(x["output_tokens"] for x in ests)
            est = {n: round(k * (inp * p["input"] + (out + t * len(ests)) * p["output"]) / 1e6, 4)
                   for n, t in config.ESTIMATE["thinking"].items()}
        if est["high"] > limit and not allow_cost:
            raise SystemExit(f"{len(todo)} uncached requests, estimated cost {est['high']} USD (high) is above "
                             f"{limit}: pass allow_cost (the budget still stops the run)")
        budget = Budget(limit, p)
        client = client_factory() if client_factory else make_client(endpoint) if model is None else \
            make_fallback_client(model)
        if ledger is not None:
            spend_before = llm.Spend(ledger).total()
            ledger_run_id = runs.new_run_id()

            def worst(system, prompt, sch):
                return _worst_usd(len(system) + len(prompt) + len(json.dumps(sch.model_json_schema())), p)

            client = llm.Guarded(client, llm.Spend(ledger), ledger_cap_usd, p, worst, ledger_run_id)
            log.info("ledger %s: %.4f of %.2f USD spent before this run", ledger, spend_before, ledger_cap_usd)
        log.info("%d requests to %s (%d cached), budget %s USD", len(todo), model_id(model),
                 len(arts) - len(todo), limit)
    else:
        budget, ledger_run_id = None, None
    fb = {"accept": accept, "send": model} if accept else {}
    results = [_extract(a, client, cache, sleep, budget, scope, **fb) for a in arts]

    R, M = _tables(results, arts, scope)
    ledger_run_id = ledger_run_id if client is not None and ledger is not None else None
    budget_info = {"limit_usd": limit, "rule": config.LLM_BUDGET,
                   "spent_usd": round(budget.spent, 6) if budget else 0.0,
                   "requests_stopped": budget.stopped if budget else 0}
    if ledger is not None:                # only when used: other manifests stay as they were
        rows = llm.Spend(ledger).rows()
        mine = [r for r in rows if ledger_run_id and r["run_id"] == ledger_run_id]
        budget_info["ledger"] = {"path": str(ledger), "cap_usd": ledger_cap_usd,
                                 "total_usd": round(sum(r["usd"] for r in rows), 6),
                                 "this_run_usd": round(sum(r["usd"] for r in mine), 6),
                                 "this_run_attempts": sum(r["outcome"] == "reserved" for r in mine),
                                 "this_run_errors": sum(r["outcome"] == "error" for r in mine),
                                 "ledger_run_id": ledger_run_id}
    (dd, dm), (td, tm) = data["dataset"], data["text"]
    links = {
        "dataset_run": {"dir": str(dataset_dir), "run_id": dm["run_id"],
                        "manifest_sha256": runs.sha256(dd / runs.MANIFEST),
                        "articles_sha256": dm["outputs"]["articles.parquet"]["sha256"]},
        "text_run": {"dir": str(text_dir), "run_id": tm["run_id"], "manifest_sha256": runs.sha256(td / runs.MANIFEST),
                     "text_articles_sha256": tm["outputs"]["text_articles.parquet"]["sha256"],
                     "chunks_sha256": tm["outputs"]["chunks.parquet"]["sha256"]}}
    settings = {"llm": config.LLM, "prompt_version": x.PROMPT_VERSION,
                "prompt_sha256": x.prompt_sha(), "schema_sha256": x.schema_sha()}
    if scope != "policy":                 # policy settings (and so fingerprints) as before scopes existed
        settings["scope"] = scope
    if endpoint is not None:
        settings["endpoint"] = config.VERTEX_ENDPOINTS[endpoint]
    if accept:                            # only then: other settings (and fingerprints) stay as they were
        settings["fallback_models"] = {"send": model, "accept": list(accept),
                                       "models": {m: config.FALLBACK_MODELS[m] for m in accept}}
    responses = [(r["article_id"], r["request_keys"][:r["n_requests"]], r["status"]) for r in results]
    fp = runs.fingerprint({"links": links, "selection": chosen, "settings": settings, "responses": responses,
                           "boilerplate_review": config.BOILERPLATE_REVIEW})
    cur = runs.current(out_dir)
    if cur and cur[1].get("input_fingerprint") == fp and runs.valid(*cur):
        log.info("same inputs, settings and responses as run %s; it stays selected", cur[1]["run_id"])
        return cur[1] | {"kept": True, "cost_this_run_usd": round(float(R["cost_this_run_usd"].sum()), 6)}

    run_id = runs.new_run_id()
    tmp = runs.begin(out_dir, run_id)
    try:
        tables = {"article_results.parquet": (R, schema.LLM_ARTICLES),
                  "event_mentions.parquet": (M, SCOPES[scope]["mentions"])}
        for name, (df, sch) in tables.items():
            pq.write_table(schema.table(df, sch), tmp / name, compression="zstd")
        manifest = {
            "dataset": SCOPES[scope]["dataset"], "run_id": run_id, "created_at": runs.now(),
            "code_version": config.CODE_VERSION, **links,
            "selection": {"mode": mode, "article_ids": chosen, "reasons": why},
            "boilerplate_review": {k: list(v) for k, v in config.BOILERPLATE_REVIEW.items()},
            "settings": settings, "live": client is not None,
            "budget": budget_info,
            "pricing": {"source": config.PRICING_SOURCE[config.LLM['provider']], "day": day,
                        "price_per_1m": llm.price(config.LLM["model"], day, prices()),
                        **({"price_per_1m_by_endpoint": {e: llm.price(config.LLM["model"], day, prices(e))
                                                         for e in config.VERTEX_ENDPOINTS}} if scope != "policy" else {})},
            "versions": {"python": platform.python_version(), "google_genai": _genai_version()},
            "input_fingerprint": fp, "stats": stats(R, M),
            **({"response_endpoints": _endpoints(results)} if scope != "policy" else {}),
            **({"response_models": _models(R, M), "pricing_fallback": {
                m: model_price(m, day) for m in accept}} if accept else {}),
            "outputs": {n: {"rows": len(df), "sha256": runs.sha256(tmp / n)} for n, (df, _) in tables.items()},
        }
        runs.publish(out_dir, tmp, manifest)
    except BaseException:
        runs.discard(tmp)
        raise
    log.info("run %s: %d articles, %d mentions", run_id, len(R), len(M))
    return manifest | {"kept": False, "cost_this_run_usd": manifest["stats"]["cost_this_run_usd"]}


def _endpoints(results: list[dict]) -> dict:
    """Which endpoint answered each article's last response. A cached record from before endpoints were recorded was
    answered by config.LLM["location"] (global)."""
    unrec = f"{config.LLM['location']} (not recorded)"
    by = {r["article_id"]: r["endpoint"] or unrec for r in results if r["n_requests"]}
    return {"counts": dict(Counter(by.values())), "articles": {a: e for a, e in by.items() if e != unrec}}


def _models(R: pd.DataFrame, M: pd.DataFrame) -> dict:
    """Per extraction model: articles, statuses, no-event rate, mentions and cost (a mixed-model run's provenance)."""
    out = {}
    for m, g in R.groupby("model"):
        done = g["status"].isin(["ok", "no_events"]).sum()
        out[m] = {"articles": len(g), "status": {k: int(v) for k, v in g["status"].value_counts().items()},
                  "no_event_rate": round(float((g["status"] == "no_events").sum() / done), 4) if done else None,
                  "mentions": int((M["model"] == m).sum()), "cost_usd": round(float(g["cost_usd"].sum()), 6),
                  "model_versions": sorted(v for v in g["model_version"].dropna().unique())}
    return out


def make_fallback_client(model: str) -> llm.OpenAPIClient:
    f = config.FALLBACK_MODELS[model]
    project = _setting("GOOGLE_CLOUD_PROJECT")
    if not project:
        raise SystemExit("GOOGLE_CLOUD_PROJECT is not set (environment or repo-root .env)")
    return llm.OpenAPIClient(project, f["location"], f["min_interval_s"])


def _genai_version() -> str | None:
    try:
        from google import genai
        return genai.__version__
    except ImportError:
        return None


def _tables(results: list[dict], arts: list[Article], scope: str = "policy") -> tuple[pd.DataFrame, pd.DataFrame]:
    x = _x(scope)
    by_id = {a.article_id: a for a in arts}
    rows, ments = [], []
    for r in results:
        a = by_id[r["article_id"]]
        rows.append({k: r[k] for k in schema.LLM_ARTICLES.names if k in r} | {
            "n_chunks": len(a.chunks), "n_mentions": len(r["mentions"]), "model": r["model"],
            "prompt_version": x.PROMPT_VERSION, "text_sha256": hashlib.sha256(a.text.encode()).hexdigest()})
        for m in r["mentions"]:
            ments.append(m | {"model": r["model"], "prompt_version": x.PROMPT_VERSION,
                              "request_key": r["request_keys"][r["n_requests"] - 1]})
    R = pd.DataFrame(rows, columns=schema.LLM_ARTICLES.names)
    for c in ("n_chunks", "n_requests", "cached_requests", "prompt_tokens", "output_tokens", "thinking_tokens",
              "n_mentions"):
        R[c] = R[c].astype("int32")
    M = pd.DataFrame(ments, columns=SCOPES[scope]["mentions"].names)
    for c in ("mention_index", "salience_score"):
        M[c] = M[c].astype("int32")
    M["is_primary"] = M["is_primary"].astype(bool)
    return R, M


def stats(R: pd.DataFrame, M: pd.DataFrame) -> dict:
    return {
        "articles": len(R), "status": {k: int(v) for k, v in R["status"].value_counts().items()},
        "mentions": len(M), "mentions_per_article": {str(k): int(v) for k, v in
                                                     R["n_mentions"].value_counts().sort_index().items()},
        "primary_per_article": {str(k): int(v) for k, v in
                                M.groupby("article_id")["is_primary"].sum().value_counts().sort_index().items()},
        "modality": {k: int(v) for k, v in M["modality"].value_counts().items()},
        **({"disruption_type": {k: int(v) for k, v in M["disruption_type"].value_counts().items()}}
           if "disruption_type" in M else {}),
        "evidence_confidence": {k: int(v) for k, v in M["evidence_confidence"].value_counts().items()},
        "with_event_date": int(M["event_date"].notna().sum()),
        "with_effective_date": int(M["effective_date"].notna().sum()),
        "warnings": dict(Counter(w for ws in M["warnings"] for w in ws) +
                         Counter(w for ws in R["warnings"] for w in ws if not w.startswith("event "))),
        "requests": int(R["n_requests"].sum()), "cached_requests": int(R["cached_requests"].sum()),
        "repeated_after_invalid": int((R["n_requests"] > 1).sum()),
        "tokens": {k: int(R[k].sum()) for k in ("prompt_tokens", "output_tokens", "thinking_tokens")},
        "cost_usd": round(float(R["cost_usd"].sum()), 6),
        "cost_this_run_usd": round(float(R["cost_this_run_usd"].sum()), 6),
    }

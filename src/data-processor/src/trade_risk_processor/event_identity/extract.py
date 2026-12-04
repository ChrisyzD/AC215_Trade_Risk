"""extract-v2 over the frozen pending articles, unchanged, under a cumulative cap measured from this namespace's own
response cache. Resumable: answered requests are cached; a rerun pays only for the rest."""

import json
from pathlib import Path

from trade_risk_processor import runs
from trade_risk_processor.event_data import config as econfig
from trade_risk_processor.event_data import extraction, extractrun, llm
from trade_risk_processor.event_identity import cohort
from trade_risk_processor.event_identity import config as cfg

UNKNOWN_MARGIN = 0.25                  # kept free for attempts that failed without usage


def paths(root: Path) -> dict:
    return {"dataset": root / "extract_input" / "dataset", "text": root / "extract_input" / "fulltext",
            "out": root / "extraction", "cache": root / "llm_cache" / "extraction",
            "ledger": root / "ledgers" / "extraction.jsonl"}


def spent(root: Path) -> dict:
    usd, n, blind = 0.0, 0, 0
    c = paths(root)["cache"]
    p = llm.price(econfig.LLM["model"], runs.now()[:10], extractrun.prices())
    for f in sorted(c.rglob("*.json")) if c.exists() else []:
        x = llm.cost(json.loads(f.read_text()).get("usage"), p)
        if x is None:
            x, blind = (econfig.LLM_BUDGET["worst_output_tokens"] * p["output"] + 60_000 * p["input"]) / 1e6, blind + 1
        usd, n = usd + x, n + 1
    return {"usd": round(usd, 6), "records": n, "without_usage": blind}


def run(live: bool = False, root: Path | None = None) -> dict:
    root = Path(root or cfg.ROOT)
    fz, P = cohort.load_frozen(root), paths(root)
    if extraction.prompt_sha() != cfg.EXTRACT_PROMPT_SHA or extraction.schema_sha() != cfg.EXTRACT_SCHEMA_SHA:
        raise SystemExit("the extraction prompt or schema in the code is not the frozen extract-v2")
    before = spent(root)
    limit = round(cfg.EXTRACT_CAP_USD - before["usd"] - UNKNOWN_MARGIN, 6)
    if live and limit <= 0:
        raise SystemExit(f"extraction cap reached: {before}")
    P["ledger"].parent.mkdir(parents=True, exist_ok=True)

    def log(row):
        with P["ledger"].open("a") as f:
            f.write(json.dumps(row, sort_keys=True, default=str) + "\n")
    log({"event": "begin", "at": runs.now(), "live": live, "spent_before": before, "limit_usd": limit})
    old = econfig.LLM_MAX_COST_USD
    econfig.LLM_MAX_COST_USD = max(limit, 0.0)
    try:
        m = extractrun.run("ids", fz["pending"], allow_live=live, allow_large=True, allow_cost=True,
                           dataset_dir=P["dataset"], text_dir=P["text"], out_dir=P["out"], cache_dir=P["cache"])
    finally:
        econfig.LLM_MAX_COST_USD = old
    after = spent(root)
    out = {"event": "end", "at": runs.now(), "run_id": m["run_id"], "kept": m.get("kept"), "stats": m["stats"],
           "spent_after": after, "cap_usd": cfg.EXTRACT_CAP_USD}
    log(out)
    return out


def prefill(shard: int, n: int, root: Path | None = None, client_factory=None, sleep=None) -> dict:
    """Ask shard `shard` of `n` of the uncached articles into the cache (a fixed split by position), under an equal
    share of what is left of the cap when the shards start together. `run` then builds the run from the cache."""
    import time
    root = Path(root or cfg.ROOT)
    fz, P = cohort.load_frozen(root), paths(root)
    share = (cfg.EXTRACT_CAP_USD - spent(root)["usd"] - UNKNOWN_MARGIN) / n
    data = extractrun.load(P["dataset"], P["text"])
    arts = extractrun.articles(data, fz["pending"])[shard::n]
    p = llm.price(econfig.LLM["model"], runs.now()[:10], extractrun.prices())
    b, cache = extractrun.Budget(share, p), llm.Cache(P["cache"])
    client = (client_factory or extractrun.make_client)()
    st = {}
    for a in arts:
        r = extractrun._extract(a, client, cache, sleep or time.sleep, b)
        st[r["status"]] = st.get(r["status"], 0) + 1
    out = {"event": "prefill", "at": runs.now(), "shard": shard, "of": n, "status": st, "spent": round(b.spent, 6),
           "limit": round(share, 6)}
    P["ledger"].parent.mkdir(parents=True, exist_ok=True)
    with P["ledger"].open("a") as f:
        f.write(json.dumps(out) + "\n")
    return out

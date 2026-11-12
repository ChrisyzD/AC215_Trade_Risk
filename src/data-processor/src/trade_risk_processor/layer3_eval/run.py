"""Gemini on a week's labelled rows: any prompt version (layer3_prompts), model and thinking level, the article's text
or only its card, and an independent repeat run. Inputs are built by the processor's own layer3.state from the frozen
frame rows and texts, and calls go through the processor's gemini.py, so the evaluation asks exactly what production
would ask. Answers are cached per variant and week (config.llm_cache).

A variant is (prompt, model, thinking); its identity's fingerprint is layer3_prompts.fingerprint over the prompt and
the settings, as in production. Paid calls need --yes (or a typed "yes") after the plan is shown.
"""

import json
import sys
import time
from datetime import datetime, timezone

import pandas as pd

from trade_risk_processor import config as pconfig
from trade_risk_processor import gemini, layer3, layer3_prompts
from trade_risk_processor.layer1_eval import manifest
from trade_risk_processor.layer3_eval import config, data

HISTORY = 20     # cached answers a variant needs before its own mean tokens are used in a plan


def variant(prompt: str, model: str | None = None, thinking: str | None = None) -> tuple:
    """(prompt module, settings, identity) of a variant; the processor's settings where not given."""
    mod = layer3_prompts.load(prompt)
    s = layer3.settings() | ({"model": model} if model else {}) | ({"thinking": thinking} if thinking else {})
    return mod, s, {"prompt": prompt, "fingerprint": layer3_prompts.fingerprint(mod, s), "model": s["model"]}


def labelled(week: str) -> pd.DataFrame:
    """Every frozen label of the week (all its rounds), with srs: the row is in the week's labelled prefix of the
    order (the simple random sample the main numbers use); audited rows outside it are srs False."""
    parts = []
    for p in sorted((config.root() / "labels").glob("*.parquet")):
        manifest.require(p)
        L = pd.read_parquet(p)
        parts.append(L[L["week"].astype(str) == week])
    if not parts or not sum(len(x) for x in parts):
        raise SystemExit(f"no frozen labels for {week}; label it first (label-batches, label-ingest)")
    L = pd.concat(parts, ignore_index=True)
    if L["row_id"].duplicated().any():
        raise SystemExit(f"{week}: a row is labelled in two rounds")
    K = data.load_kept(week)[["row_id", "order", "audit_id", "jev_category"]]
    L = L.merge(K, on="row_id", how="left", validate="1:1")
    L["srs"] = L["order"] < config.N_LABEL[week]
    return L.sort_values("order").reset_index(drop=True)


def inputs(week: str, row_ids, card: bool = False) -> tuple[pd.DataFrame, dict, list[dict]]:
    """The frame rows (with row_id), each article's text attempt (by GKGRECORDID; none when card) and its state."""
    A = data.articles(week, row_ids).reset_index()
    texts = {} if card else data.chosen_texts(week)
    sel = {r.GKGRECORDID: texts.get(r.DocumentIdentifier) for r in A.itertuples()}
    return A, sel, layer3.states(A, sel)


def _tag(card: bool, repeat: bool) -> str:
    return ("-card" if card else "") + ("-repeat" if repeat else "")


def plan(prompt: str, week: str, model=None, thinking=None, card=False, repeat=False, limit=None) -> dict:
    """Calls a run would make and their cost: from this variant's own cached mean tokens once it has HISTORY answers,
    else the processor's estimates. Nothing is called."""
    mod, s, ident = variant(prompt, model, thinking)
    L = labelled(week)
    _, _, sts = inputs(week, L["row_id"], card)
    cache = config.llm_cache(prompt, ident["fingerprint"], week, _tag(card, repeat))
    keys = list(dict.fromkeys(layer3.key(st) for st in sts))
    have, _ = gemini.read([cache], set(keys), ident) if cache.exists() else ({}, 0)
    todo = [k for k in keys if k not in have][:limit]
    hist = [r["usage"] for r in have.values()]
    if len(hist) >= HISTORY:
        tin = sum(u["prompt"] for u in hist) / len(hist)
        tcached = sum(u["cached"] for u in hist) / len(hist)
        tout = sum(u["output"] + u["thoughts"] for u in hist) / len(hist)
        source = f"mean of {len(hist)} cached answers"
    else:   # no thought tokens: LOW rarely thinks here (3 of ~3,000 gemini-3.8-flash answers had any)
        tin, tcached, tout = pconfig.TOKENS_IN_PER_CALL, 0, pconfig.TOKENS_OUT_PER_CALL
        source = "processor estimates"
    per_call = layer3.usd(s["model"], tin, tcached, tout, 0)
    return {"variant": ident | {"thinking": s["thinking"], "input": "card" if card else "text", "repeat": repeat},
            "week": week, "rows": len(L), "distinct_inputs": len(keys), "cached": len(have), "to_call": len(todo),
            "tokens_per_call": {"in": round(tin), "cached": round(tcached), "out": round(tout), "source": source},
            "usd": round(len(todo) * per_call, 3), "price_version": pconfig.PRICE_VERSION, "cache": str(cache)}


def confirmed(p: dict, yes: bool) -> bool:
    if p["to_call"] == 0 or yes:
        return True
    print(json.dumps(p, indent=1))
    if not sys.stdin.isatty():
        return False
    return input(f"{p['to_call']:,} Gemini calls, about ${p['usd']}. Type yes to run: ").strip() == "yes"


def run(prompt: str, week: str, model=None, thinking=None, card=False, repeat=False, limit=None,
        final: bool = False) -> dict:
    """Ask the variant about every labelled row of the week that its cache lacks, in passes. Returns the counts."""
    if week == config.TEST_WEEK and not final:
        raise SystemExit(f"{week} is the sealed test week: only `run --final` asks Gemini about it")
    mod, s, ident = variant(prompt, model, thinking)
    L = labelled(week)
    _, _, sts = inputs(week, L["row_id"], card)
    cache = config.llm_cache(prompt, ident["fingerprint"], week, _tag(card, repeat))
    keys = [layer3.key(st) for st in sts]
    first = {k: st for k, st in zip(keys, sts)}
    out = {"new_calls": 0, "failed": 0, "passes": 0, "usage": layer3.zero_usage()}
    for p in range(config.PASSES):
        have, _ = gemini.read([cache], set(first), ident) if cache.exists() else ({}, 0)
        todo = [st for k, st in first.items() if k not in have][:limit]
        if not todo:
            break
        if p:
            time.sleep(10.0 * 2 ** (p - 1))
        out["passes"] += 1
        r = gemini.ask(todo, cache, ident, config.CONCURRENCY, prompt=mod, s=s)
        out["new_calls"] += r["new_calls"]
        out["failed"] += r["errors"]
        out["usage"] = layer3.add_usage(out["usage"], r["usage"])
        if r["fatal"]:
            raise SystemExit(f"Gemini rejected the request ({r['fatal']}); nothing more is asked")
        if limit:
            break
    out["usd"] = round(layer3.usd(s["model"], out["usage"]["prompt"], out["usage"]["cached"], out["usage"]["output"],
                                  out["usage"]["thoughts"]), 4)
    return out | {"variant": ident | {"thinking": s["thinking"]}, "cache": str(cache),
                  "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def judgments(prompt: str, week: str, model=None, thinking=None, card=False, repeat=False) -> pd.DataFrame:
    """The variant's judgments of the week's labelled rows, from its cache (no calls): layer3.table's columns plus
    row_id. A row whose input was never answered is judge_status failed."""
    mod, s, ident = variant(prompt, model, thinking)
    L = labelled(week)
    A, sel, sts = inputs(week, L["row_id"], card)
    cache = config.llm_cache(prompt, ident["fingerprint"], week, _tag(card, repeat))
    keys = [layer3.key(st) for st in sts]
    have, _ = gemini.read([cache], set(keys), ident) if cache.exists() else ({}, 0)
    J = layer3.table(A, sel, keys, have)
    J.insert(0, "row_id", A["row_id"].to_numpy())
    return J


def log_final(entry: dict) -> None:
    config.FINAL_LOG.parent.mkdir(parents=True, exist_ok=True)
    with config.FINAL_LOG.open("a") as fh:
        fh.write(json.dumps(entry) + "\n")


def finals() -> list[dict]:
    return [json.loads(x) for x in config.FINAL_LOG.read_text().splitlines() if x.strip()] \
        if config.FINAL_LOG.exists() else []

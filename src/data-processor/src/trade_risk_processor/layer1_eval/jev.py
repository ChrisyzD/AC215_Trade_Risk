"""Jev reference answers: the frozen v2_scope question set on every design row, cached with jev_lab.client.

Jev sees title, source, URL words, locations, organizations and date (v2_scope.INPUTS), the same fields as the frozen
v2_scope result. Calls go in chunks so an interrupted run keeps what it finished; failed calls are retried next run.
A chunk whose every call fails (no credits, bad key, outage) stops the run instead of sending the rest.
"""

import sys
import time

import numpy as np
import pandas as pd

from trade_risk_processor.jev_lab import client, questions
from trade_risk_processor.jev_lab.cli import COST_PER_TOKEN
from trade_risk_processor.jev_lab.inputs import names, state, themes
from trade_risk_processor.layer1_eval import config, frame

V2 = questions.load("v2_scope")
FINGERPRINT = questions.fingerprint(V2)
COLUMNS = ("title", "SourceCommonName", "DocumentIdentifier", "Locations", "Organizations", "crawl_time", "Themes")
CHUNK = 2000


def states(f: pd.DataFrame, inputs=V2.INPUTS) -> list[dict]:
    """f: frame rows with COLUMNS -> one Jev input per row, in order (the fields a question set asks for; a set
    that does not ask for themes gets the same state as before the field existed)."""
    return [state({"title": r.title, "source": r.SourceCommonName, "url": r.DocumentIdentifier,
                   "locations": names(r.Locations, loc=True), "organizations": names(r.Organizations),
                   "crawl_time": r.crawl_time, "themes": themes(r.Themes)}, inputs) for r in f.itertuples()]


def ask(sts: list[dict], cache, concurrency: int = 50, call=None, questions=V2.QUESTIONS) -> dict:
    """client.ask over sts in chunks. Returns answers by key and this run's calls, errors, tokens and seconds."""
    t0, new, errors, tokens, answers = time.monotonic(), 0, 0, 0, {}
    for i in range(0, len(sts), CHUNK):
        r = client.ask(sts[i:i + CHUNK], questions, cache, concurrency, call)
        new, errors, tokens = new + r["new_calls"], errors + r["errors"], tokens + r["tokens"]
        answers = r["answers"]
        if r["new_calls"]:
            print(f"  {min(i + CHUNK, len(sts)):,}/{len(sts):,}  new {new:,}  errors {errors}  "
                  f"{time.monotonic() - t0:.0f}s", flush=True)
        if r["new_calls"] and r["errors"] == r["new_calls"]:
            print(f"  every call of this chunk failed: stopping, {len(sts) - i - CHUNK:,} states not sent",
                  file=sys.stderr, flush=True)
            break
    return {"answers": answers, "new_calls": new, "errors": errors, "tokens": tokens,
            "seconds": round(time.monotonic() - t0, 1)}


def design_states(week: str, D: pd.DataFrame) -> list[dict]:
    f = frame.load(week, COLUMNS)
    return states(f.loc[D["row_id"]])


def pilot(weeks, n: int, seed: int, concurrency: int, call=None) -> dict:
    """Ask Jev on n design rows drawn at random over the weeks (so strata appear in proportion); extrapolate."""
    Ds = {w: pd.read_parquet(config.design_path(w)) for w in weeks}
    total = sum(len(D) for D in Ds.values())
    rng = np.random.default_rng(seed)
    new = errors = tokens = 0
    seconds = 0.0
    for w, D in Ds.items():
        take = D.iloc[np.sort(rng.choice(len(D), size=round(n * len(D) / total), replace=False))]
        r = ask(design_states(w, take), config.jev_cache(w, FINGERPRINT), concurrency, call)
        new, errors, tokens, seconds = new + r["new_calls"], errors + r["errors"], tokens + r["tokens"], seconds + r["seconds"]
    if new == 0:
        raise SystemExit("every pilot row is already cached, so there is nothing to time; use another --seed")
    per_call = tokens / max(new - errors, 1)
    rate = (new - errors) / max(seconds, 1e-9)
    return {"pilot_calls": new, "errors": errors, "tokens": tokens,
            "tokens_per_call": round(per_call), "seconds": round(seconds, 1), "calls_per_second": round(rate, 1),
            "usd_per_call": per_call * COST_PER_TOKEN, "usd_pilot": round(tokens * COST_PER_TOKEN, 4),
            "design_rows": {w: len(D) for w, D in Ds.items()},
            "est_usd_all": round(total * per_call * COST_PER_TOKEN, 2),
            "est_hours_all": round(total / max(rate, 1e-9) / 3600, 2), "cost_per_token_usd": COST_PER_TOKEN}


def scores(week: str, answers: dict, sts: list[dict], D: pd.DataFrame) -> pd.DataFrame:
    """One row per design row: v2_scope score, its two parts and the tags. Missing answers stay NaN."""
    rows = []
    for rid, s in zip(D["row_id"], sts):
        a = answers.get(client.key(s))
        if a is None:
            rows.append({"row_id": rid})
            continue
        rows.append({"row_id": rid, "score": float(V2.score(a)), "p_none": a["category"]["probabilities"].get("none"),
                     "trade_effect": a["trade_effect"]["noul"], **{f"tag_{k}": v for k, v in V2.tags(a).items()}})
    return pd.DataFrame(rows)

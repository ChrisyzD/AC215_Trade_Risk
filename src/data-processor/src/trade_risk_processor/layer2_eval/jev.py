"""Ask a question set on some rows of a week and turn the answers into scores: the layer-1 lab's Jev plumbing
(jev_lab.client through layer1_eval.jev) with the question set as a parameter.

Answers are reused by fingerprint: a set whose questions and inputs equal another's reads that set's cache, and
v2_scope reads layer 1's frozen cache. Those seed caches are never written to; a set's new answers go to its own
cache. Before any call, `preview` says how many calls a run needs and what they cost.
"""

import hashlib
import inspect
import json

import numpy as np
import pandas as pd

from trade_risk_processor.jev_lab import client, questions
from trade_risk_processor.jev_lab.cli import COST_PER_TOKEN
from trade_risk_processor.layer1_eval import frame
from trade_risk_processor.layer1_eval import jev as l1_jev
from trade_risk_processor.layer2_eval import config, data


def load_set(name: str):
    return questions.load(name)


def score_source(mod) -> str:
    """The fingerprint leaves score() out (same answers, new scoring is free), so results record it separately."""
    return hashlib.sha256(inspect.getsource(mod.score).encode()).hexdigest()[:12]


def states(week: str, row_ids, mod) -> list[dict]:
    """One Jev input per row, in row_ids order, built exactly as layer 1 built them (so seed caches match)."""
    f = frame.load(week, l1_jev.COLUMNS).loc[np.asarray(row_ids)]
    return l1_jev.states(f, mod.INPUTS)


def cached(fingerprint: str, week: str, keys: set[str]) -> tuple[dict, dict]:
    """Answers and token counts already on disk for these keys, from every seed cache of the fingerprint."""
    answers, tokens = {}, {}
    for p in config.seed_caches(fingerprint, week):
        with p.open() as f:
            for line in f:
                if not line.strip():
                    continue
                rec = json.loads(line)
                if rec["key"] in keys and "answers" in rec:
                    answers[rec["key"]] = rec["answers"]
                    tokens[rec["key"]] = rec.get("tokens")
    return answers, tokens


def tokens_per_call(name: str, fingerprint: str) -> tuple[float, int]:
    """Mean tokens of the cached calls of this fingerprint (every set that shares the questions, every week, and the
    side files of checks), and how many there are."""
    vals = []
    for p in (config.root() / "jev").rglob(f"*-{fingerprint}-*.jsonl"):
        with p.open() as f:
            vals += [json.loads(x).get("tokens") or 0 for x in f if x.strip()]
    vals = [v for v in vals if v]
    return (float(np.mean(vals)), len(vals)) if vals else (float(config.TOKENS_PER_CALL_DEFAULT), 0)


def scope_rows(week: str, scope: str, L: pd.DataFrame) -> np.ndarray:
    """A run always covers the labelled layer-1-pass rows plus the retention scope (sample or full)."""
    return np.unique(np.concatenate([data.rows_in_scope(week, "labels", L), data.rows_in_scope(week, scope, L)]))


def preview(mod, weeks, scope: str, L: pd.DataFrame, limit: int | None = None) -> dict:
    """Rows in scope per week, how many are cached, how many calls a run would make, and what they cost."""
    fp = questions.fingerprint(mod)
    per_call, measured = tokens_per_call(mod.NAME, fp)
    out, total = {}, 0
    for w in weeks:
        ids = scope_rows(w, scope, L)
        sts = states(w, ids, mod)
        keys = {client.key(s) for s in sts}
        have, _ = cached(fp, w, keys)
        todo = len(keys) - len(have)
        if limit is not None:
            todo = min(todo, limit)
        out[w] = {"rows": len(ids), "cached": len(have), "to_call": todo}
        total += todo
    tokens = total * per_call
    return {"set": mod.NAME, "fingerprint": fp, "scope": scope, "weeks": out, "to_call": total,
            "tokens_per_call": round(per_call), "tokens_per_call_measured_on": measured,
            "tokens": round(tokens), "usd": round(tokens * COST_PER_TOKEN, 4),
            "minutes_at_500_per_s": round(total / config.CALLS_PER_S / 60, 1),
            "minutes_at_100_per_s": round(total / (config.CALLS_PER_S / 5) / 60, 1)}


def ask(mod, week: str, sts: list[dict], concurrency: int = 50, call=None, limit: int | None = None) -> dict:
    """Answers for every state: seed caches first, then Jev for the rest (at most `limit`), written to the set's own
    cache. Returns answers and tokens by key, plus this run's new_calls, errors, tokens, seconds."""
    fp = questions.fingerprint(mod)
    keys = [client.key(s) for s in sts]
    answers, tokens = cached(fp, week, set(keys))
    todo = [s for s, k in zip(sts, keys) if k not in answers]
    if limit is not None:
        todo = todo[:limit]
    r = {"new_calls": 0, "errors": 0, "tokens": 0, "seconds": 0.0}
    if todo:
        r = l1_jev.ask(todo, config.cache_path(mod.NAME, fp, week), concurrency, call, questions=mod.QUESTIONS)
        own, own_tokens = cached(fp, week, {client.key(s) for s in todo})
        answers |= own
        tokens |= own_tokens
    return {"answers": answers, "tokens_by_key": tokens, "new_calls": r["new_calls"], "errors": r["errors"],
            "tokens": r["tokens"], "seconds": r["seconds"]}


def scores(mod, answers: dict, tokens_by_key: dict, sts: list[dict], row_ids) -> tuple[pd.DataFrame, int]:
    """One row per row_id: the set's score, its tags and the call's tokens. A missing answer or a score() that raises
    leaves NaN; the second kind is counted and returned."""
    rows, failed = [], 0
    has_tags = hasattr(mod, "tags")
    for rid, s in zip(row_ids, sts):
        k = client.key(s)
        a = answers.get(k)
        row = {"row_id": int(rid), "tokens": tokens_by_key.get(k)}
        if a is not None:
            try:
                row["score"] = float(mod.score(a))
                if has_tags:
                    row |= {f"tag_{t}": v for t, v in mod.tags(a).items()}
            except Exception:
                failed += 1
        rows.append(row)
    S = pd.DataFrame(rows)
    if "score" not in S:
        S["score"] = np.nan
    return S, failed

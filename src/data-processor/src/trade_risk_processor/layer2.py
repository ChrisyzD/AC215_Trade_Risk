"""Layer 2, Jev on what layer 1 passes: v2_mean (experiments/layer2/QUESTION_SETS.md, step 5). Pure functions, no I/O.

Jev answers v2_scope's questions (a three-way category, trade_effect and five tags) on each article's title, source,
URL words, locations, organizations and date. The score is the mean of 1 - P(none) and P(trade_effect); an article is
kept when its score reaches the threshold. The Jev input is built the way layer1_eval.jev.states built it for the
evaluation, so production asks Jev exactly what was evaluated (tests/test_layer2.py compares the two). Like layer1.py,
nothing here imports layer1_eval.config or layer2_eval: their repo-relative paths do not exist in the image.
"""

import hashlib
import inspect

import numpy as np
import pandas as pd

from trade_risk_processor.jev_lab import client, questions
from trade_risk_processor.jev_lab.inputs import names, state, themes
from trade_risk_processor.jev_lab.questions import v2_mean as SET

COLUMNS = ("GKGRECORDID", "dkey", "title", "SourceCommonName", "DocumentIdentifier", "Locations", "Organizations",
           "crawl_time", "Themes")   # what is read from layer 1's articles.parquet
CATEGORIES = ("policy", "disruption", "none")
TAGS = ("category", "sector", "affected", "instrument", "stage", "evidence")
SCORES = {"GKGRECORDID": "string", "dkey": "string", "scored": "bool", "score": "float64", "kept": "bool",
          **{f"p_{c}": "float64" for c in CATEGORIES}, "trade_effect": "float64", **{t: "string" for t in TAGS},
          "tokens": "Int64", "model": "string"}   # the columns of scores.parquet, in order


def fingerprint() -> str:
    """The set's questions and inputs, and the Jev model asked (client.MODEL, read now, not at import)."""
    return questions.fingerprint(SET, client.MODEL)


def cache_identity() -> dict:
    """What a cached Jev answer must have been written under to be reused: the fingerprint and the model. The
    fingerprint leaves the model out for client.LEGACY_MODEL, so the model is part of the identity on its own. The set's
    name is recorded for tracing only: sets that share questions and inputs (v2_scope, v2_mean) share answers."""
    return {"question_set": SET.NAME, "fingerprint": fingerprint(), "model": client.MODEL}


def score_source() -> str:
    """As layer2_eval.jev.score_source: the fingerprint leaves score() out, so it is pinned separately."""
    return hashlib.sha256(inspect.getsource(SET.score).encode()).hexdigest()[:12]


def states(f: pd.DataFrame) -> list[dict]:
    """One Jev input per article row (COLUMNS), in order."""
    return [state({"title": r.title, "source": r.SourceCommonName, "url": r.DocumentIdentifier,
                   "locations": names(r.Locations, loc=True), "organizations": names(r.Organizations),
                   "crawl_time": r.crawl_time, "themes": themes(r.Themes)}, SET.INPUTS) for r in f.itertuples()]


def fields(a: dict | None) -> dict:
    """What is stored of one answer: the score, the category probabilities, trade_effect and the tags."""
    if a is None:
        return {"scored": False}
    p = a["category"]["probabilities"]
    # the student (student.answers) gives the score's parts and no tags: its category is its most likely one
    tags = {"category": a["category"]["choice"]} if "student_score" in a else SET.tags(a)
    return {"scored": True, "score": float(SET.score(a)), **{f"p_{c}": float(p.get(c, 0.0)) for c in CATEGORIES},
            "trade_effect": float(a["trade_effect"]["noul"]), **tags}


def table(f: pd.DataFrame, records: dict, threshold: float, allow_unscored: bool) -> pd.DataFrame:
    """scores.parquet for the articles f: one row each, in order. records: key(state) -> cache record (answers,
    tokens, model). An article without a record is unscored: kept only when allow_unscored."""
    keys = [client.key(s) for s in states(f)]
    rec = [records.get(k) for k in keys]
    S = pd.DataFrame([fields(r["answers"] if r else None) for r in rec], index=range(len(f)))
    S["GKGRECORDID"], S["dkey"] = f["GKGRECORDID"].to_numpy(), f["dkey"].to_numpy()
    S["tokens"] = [r.get("tokens") if r else None for r in rec]
    S["model"] = [r.get("model") if r else None for r in rec]
    S = S.reindex(columns=list(SCORES))
    S["scored"] = S["scored"].fillna(False).astype(bool)
    S["kept"] = keep(S["scored"].to_numpy(), S["score"].to_numpy(dtype=float), threshold, allow_unscored)
    return S.astype(SCORES)


def keep(scored: np.ndarray, score: np.ndarray, threshold: float, allow_unscored: bool) -> np.ndarray:
    return np.where(scored, np.nan_to_num(score, nan=-np.inf) >= threshold, allow_unscored)


def threshold_for_share(scores, share: float) -> float:
    """The smallest score t that keeps at most `share` of these scores (score >= t): the threshold this set of
    articles alone would have needed for the budget. inf when there are none."""
    v = np.sort(np.asarray(scores, dtype=float))
    if not len(v):
        return float("inf")
    u = np.unique(v)
    ok = u[(len(v) - np.searchsorted(v, u, side="left")) / len(v) <= share]
    return float(ok.min()) if len(ok) else float("inf")

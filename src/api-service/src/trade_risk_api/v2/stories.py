"""News for one user: GDELT stories that layer 3 kept, judged for this user by the fine-tuned relevance model.

The stories come from the relevance tuner's export (seed/stories.jsonl.gz): each carries its card exactly as the
model was trained to read it, and the export's first line carries the model's instruction. This module only renders
the user, the same way the tuner does (`trade_risk_tuning.prompts.render_profile`).

Two steps, so one request stays cheap:
1. a shortlist by overlap (shared HS heading, shared countries, measures on all goods), no model call;
2. the tuned model judges each shortlisted story: direct, indirect or none, urgency, what it touches and why.

When the endpoint is not configured or a call fails, the shortlist is returned as it is, marked `method: "rules"`,
so the page still works for teammates without GCP access.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from trade_risk_api import config, nl
from trade_risk_api.v2.data import EU

log = logging.getLogger(__name__)

DEFAULT_PATH = config.SERVICE_DIR / "seed" / "stories.jsonl.gz"
ROLE_WORDS = {"importer": "imports into", "exporter": "exports from", "both": "imports into and exports from"}
URGENCY_RANK = {"high": 0, "medium": 1, "low": 2}


class Judgment(BaseModel):
    """The tuned model's answer; the same schema it was trained on."""

    relevance: Literal["direct", "indirect", "none"]
    urgency: Literal["high", "medium", "low"]
    touches: str = ""
    why: str = ""


@dataclass
class Stories:
    meta: dict
    rows: list[dict]

    @classmethod
    def load(cls, path: Path | str | None = None) -> Stories:
        p = Path(path or os.environ.get("API_STORIES_PATH") or DEFAULT_PATH)
        if not p.exists():
            return cls(meta={"days": [], "student_system": ""}, rows=[])
        with gzip.open(p, "rt") as fh:
            lines = [json.loads(x) for x in fh if x.strip()]
        meta = lines[0]["meta"] if lines and "meta" in lines[0] else {}
        return cls(meta=meta, rows=[r for r in lines if "meta" not in r])


@dataclass
class User:
    """The user as the model reads them. `text` is their own words; built from the profile when absent."""

    role: str
    home: str
    origins: list[str]
    goods: list[tuple[str, str]]          # (label, HS-4 or "")
    text: str = ""
    countries: set[str] = field(init=False)

    def __post_init__(self) -> None:
        c = {self.home, *self.origins}
        self.countries = c | {"EU"} if c & EU else c

    def words(self) -> str:
        if self.text.strip():
            return self.text.strip()
        goods = ", ".join(g for g, _ in self.goods) or "goods"
        where = "from" if self.role == "importer" else "to"
        return f"We {'import' if self.role == 'importer' else 'export'} {goods} {where} " \
               f"{', '.join(self.origins) or 'several countries'}; home market {self.home}."

    def render(self) -> str:
        """Must match trade_risk_tuning.prompts.render_profile: the model was tuned on that format."""
        goods = "; ".join(f"{g} (HS {h})" if h else g for g, h in self.goods) or "not stated"
        return (f"In their words: {self.words()}\n"
                f"Read as: {self.role}; {ROLE_WORDS[self.role]} {self.home}; goods: {goods}; partner countries: "
                f"{', '.join(self.origins) or 'not stated'}")


def user_message(u: User, card: str) -> str:
    return f"USER\n{u.render()}\n\nEVENT\n{card}"


def overlap_parts(u: User, s: dict) -> dict:
    """Why a story is on the shortlist: the HS codes it shares with the user's goods, whether it covers all goods,
    and the countries it shares with the user. `score` is 2 for an HS match, 1 for all goods, plus shared countries
    (at most 2)."""
    heads = [h for _, h in u.goods if h]
    hs = sorted({c for c in s.get("hs_codes", []) for h in heads if c[:4] == h or (len(c) == 2 and h.startswith(c))})
    shared = sorted(u.countries & set(s.get("countries", [])))
    all_goods = "all_goods" in s.get("sectors", [])
    return {"hs": hs, "all_goods": all_goods, "countries": shared,
            "score": 2 * bool(hs) + all_goods + min(len(shared), 2)}


def overlap(u: User, s: dict) -> int:
    return overlap_parts(u, s)["score"]


def shortlist(u: User, rows: list[dict], k: int) -> list[dict]:
    scored = [(overlap(u, s), s["crawl_time"], s) for s in rows]
    scored = [x for x in scored if x[0] >= 2]   # a goods match, or two shared countries
    scored.sort(key=lambda x: x[1], reverse=True)   # newest first among equal scores (the sort below is stable)
    scored.sort(key=lambda x: -x[0])
    return [s for _, _, s in scored[:k]]


# --- the tuned model ------------------------------------------------------------------------------------------------

_CACHE: dict[str, Judgment] = {}
_LOCK = threading.Lock()


def endpoint() -> str | None:
    return config.RELEVANCE_ENDPOINT if config.GOOGLE_CLOUD_PROJECT else None


def _client():
    from google import genai
    from google.genai import types

    nl._ignore_missing_key_file()   # the .env.example placeholder would break Application Default Credentials
    http = types.HttpOptions(timeout=int(config.GEMINI_TIMEOUT_S * 1000), base_url=config.RELEVANCE_BASE_URL)
    return genai.Client(vertexai=True, project=config.GOOGLE_CLOUD_PROJECT, location=config.RELEVANCE_LOCATION,
                        http_options=http)


def _judge_one(client, system: str, msg: str) -> Judgment | None:
    key = hashlib.sha256(f"{config.RELEVANCE_ENDPOINT}\n{system}\n{msg}".encode()).hexdigest()
    with _LOCK:
        if key in _CACHE:
            return _CACHE[key]
    from google.genai import types

    try:
        resp = client.models.generate_content(
            model=config.RELEVANCE_ENDPOINT, contents=msg,
            config=types.GenerateContentConfig(system_instruction=system, temperature=0.0, max_output_tokens=256,
                                               response_mime_type="application/json", response_schema=Judgment))
        out = Judgment.model_validate(json.loads(resp.text))
    except Exception as exc:  # noqa: BLE001 - network, quota, a malformed answer: that story is skipped
        log.warning("relevance call failed: %s", exc)
        return None
    with _LOCK:
        if len(_CACHE) > 5000:
            _CACHE.clear()
        _CACHE[key] = out
    return out


def judge(system: str, msgs: list[str]) -> list[Judgment | None]:
    """The tuned model's answers, in order; None where a call failed."""
    client = _client()   # keep a reference: the SDK closes its HTTP client when this is collected
    with ThreadPoolExecutor(max_workers=config.RELEVANCE_CONCURRENCY) as pool:
        return list(pool.map(lambda m: _judge_one(client, system, m), msgs))


# --- the view -------------------------------------------------------------------------------------------------------

def _public(s: dict) -> dict:
    return {k: s.get(k) for k in ("id", "title", "source", "url", "crawl_time", "category", "summary", "countries",
                                  "stage", "chokepoint")}


def for_user(stories: Stories, u: User, limit: int, k: int, show_none: bool = False) -> dict:
    cands = shortlist(u, stories.rows, k)
    base = {"days": stories.meta.get("days", []), "stories": len(stories.rows), "checked": len(cands),
            "guideline": stories.meta.get("guideline")}
    ep = endpoint()
    system = stories.meta.get("student_system", "")

    def rules(note: str | None = None) -> dict:
        items = [{**_public(s), "relevance": None, "urgency": None, "touches": "", "why": "", "score": overlap(u, s),
                  "similar": []} for s in cands[:limit]]
        return {**base, "method": "rules", "model": None, "note": note, "items": items}

    if not ep or not cands or not system:
        return rules()
    answers = judge(system, [user_message(u, s["card"]) for s in cands])
    if all(a is None for a in answers):
        return rules("the relevance model did not answer; showing the overlap shortlist")
    items, failed = [], 0
    for s, a in zip(cands, answers):
        if a is None:
            failed += 1
            continue
        if a.relevance == "none" and not show_none:
            continue
        items.append({**_public(s), **a.model_dump(), "score": overlap(u, s)})
    items.sort(key=lambda x: (x["relevance"] != "direct", URGENCY_RANK[x["urgency"]], -x["score"]))
    return {**base, "method": "tuned", "model": ep, "failed": failed, "items": fold(items)[:limit]}


def fold(items: list[dict]) -> list[dict]:
    """One item per story told several times: reports of the same kind, countries and stage that the model judged
    alike are folded into the first, which lists the others under `similar`. A stand-in until the event clusters
    (the forecasting side's) are served."""
    out: list[dict] = []
    by: dict[tuple, dict] = {}
    for x in items:
        k = (x["category"], tuple(x["countries"] or ()), x["stage"], x["relevance"], x["urgency"])
        if k in by:
            by[k]["similar"].append({"id": x["id"], "title": x["title"], "source": x["source"], "url": x["url"]})
        else:
            by[k] = {**x, "similar": []}
            out.append(by[k])
    return out


def trace(stories: Stories, u: User, k: int) -> dict:
    """Every step of one request, for the "how it works" page: the shortlist with its reasons, and for each story the
    exact input the model got, its answer and how long it took (a cached answer takes ~0 ms)."""
    import time

    scores = [(overlap_parts(u, s), s) for s in stories.rows]
    passing = [(o, s) for o, s in scores if o["score"] >= 2]
    cands = shortlist(u, stories.rows, k)
    ids = {s["id"] for s in cands}
    system = stories.meta.get("student_system", "")
    ep = endpoint()
    calls = []
    client = _client() if ep and system and cands else None

    def one(s: dict) -> dict:
        msg = user_message(u, s["card"])
        t0 = time.monotonic()
        a = _judge_one(client, system, msg) if client else None
        return {"story": _public(s), "why_shortlisted": overlap_parts(u, s), "input": msg,
                "answer": a.model_dump() if a else None, "ms": round((time.monotonic() - t0) * 1000)}

    if cands:
        with ThreadPoolExecutor(max_workers=config.RELEVANCE_CONCURRENCY) as pool:
            calls = list(pool.map(one, cands))
    return {"stories": len(stories.rows), "days": stories.meta.get("days", []),
            "score_counts": {str(n): sum(o["score"] == n for o, _ in scores) for n in range(5)},
            "passing": len(passing), "shortlisted": len(ids), "shortlist_size": k,
            "model": ep, "system": system, "calls": calls}


def record_feedback(path: Path, row: dict) -> None:
    """Append one reaction ("useful", "not_relevant", "already_knew") with the exact input the model saw: real
    labels that can replace synthetic users in the next tuning round."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK, path.open("a") as fh:
        fh.write(json.dumps({"at": datetime.now(UTC).isoformat(), **row}, ensure_ascii=False) + "\n")

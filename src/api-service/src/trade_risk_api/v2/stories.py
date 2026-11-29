"""News for one user: GDELT stories that layer 3 kept, judged for this user by the fine-tuned relevance model.

The stories come from the relevance tuner's export (seed/stories.jsonl.gz): each carries its card exactly as the
model was trained to read it, and the export's first line carries the model's instruction. This module only renders
the user, the same way the tuner does (`trade_risk_tuning.prompts.render_profile`).

Two steps, so one request stays cheap:
1. a shortlist by lanes and direction (`matching`: goods, who acts on whom, routes), no model call;
2. the tuned model judges each shortlisted story: direct, indirect or none, urgency, what it touches and why.

When the endpoint is not configured or every call fails, the shortlist is returned as it is, marked `method: "rules"`,
so the page still works for teammates without GCP access.
"""

from __future__ import annotations

import functools
import gzip
import hashlib
import json
import logging
import os
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from trade_risk_api import config, nl
from trade_risk_api.v2 import matching, odds, playbook, storylines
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
    _lines: storylines.Storylines | None = field(default=None, repr=False)

    @functools.cached_property
    def now(self):
        """The newest report's time: the data's "now", which the odds are computed at."""
        return max((odds._t(r) for r in self.rows), default=None)

    @property
    def lines(self) -> storylines.Storylines:
        """The stories as storylines (interim rules until the event-clustering task's output is served)."""
        if self._lines is None:
            self._lines = storylines.build(self.rows)
        return self._lines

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


def card_user(p: matching.Profile) -> User:
    """The user as the tuned model was trained to read them: role, home, goods with their first HS heading, partner
    countries. Inputs and directions are not in that format yet; the user's own words carry them."""
    role = p.role if p.role in ROLE_WORDS else "importer"
    goods = [(g.label, g.hs[0][:4] if g.hs and g.hs[0][:4].isdigit() else "") for g in p.goods()]
    return User(role=role, home=p.home, origins=p.partners(), goods=goods, text=p.text)


# At most this many shortlist places per channel. A war near a chokepoint makes dozens of storylines on the user's
# route that the model, judging each alone, mostly calls none (a live check: 13 of 24 places, all none); the places
# go to the user's goods instead.
CHANNEL_CAP = {"route": 3, "local_disruption": 2}


def shortlist(p: matching.Profile, stories: Stories, k: int) -> list[tuple[dict, matching.Hit, int]]:
    """One story per storyline that touches the user's lanes in a direction that matters (docs/matching/SPEC.md),
    strongest first: direct before indirect, the closest goods match, then the newest; disruption channels capped
    (CHANNEL_CAP). The story is the storyline's strongest match; the model judges the storyline through it."""
    hits = [(s, h) for s in stories.rows if (h := matching.recall(p, s))]
    hits.sort(key=lambda x: x[0]["crawl_time"], reverse=True)   # stable: newest first among equals
    hits.sort(key=lambda x: x[1].rank())
    out, seen, per = [], set(), Counter()
    for s, h in hits:
        li = stories.lines.of_story[s["id"]]
        if li in seen or per[h.channel] >= CHANNEL_CAP.get(h.channel, k):
            continue
        seen.add(li)
        per[h.channel] += 1
        out.append((s, h, li))
        if len(out) == k:
            break
    return out


_ODDS: list = []


REL_RANK = {"direct": 0, "indirect": 1, "none": 2}


def _better(a: Judgment, b: Judgment) -> bool:
    return (REL_RANK[a.relevance], URGENCY_RANK[a.urgency]) < (REL_RANK[b.relevance], URGENCY_RANK[b.urgency])


def _second(stories: Stories, li: int, shown: str) -> dict | None:
    """The first report of the storyline's largest event, when the storyline has three or more reports."""
    evs = [stories.lines.events[i] for i in stories.lines.lines[li]]
    if sum(len(e.members) for e in evs) < 3:
        return None
    r = max(evs, key=lambda e: len(e.members)).members[0]
    return r if r["id"] != shown else None


def odds_model() -> odds.Model | None:
    if not _ODDS:
        _ODDS.append(odds.Model.load())
    return _ODDS[0]


def _line(stories: Stories, li: int, shown: str, days: int = 56, hit: matching.Hit | None = None) -> dict:
    """The storyline of an item: its events and stages, the other reports, and the odds of its next stage within the
    user's horizon, as of the newest report in the data (the data's "now")."""
    sm = stories.lines.summary(li)
    reps = [m for i in stories.lines.lines[li] for m in stories.lines.events[i].members]
    others = sorted((m for m in reps if m["id"] != shown), key=lambda m: m["crawl_time"], reverse=True)
    similar = [{"id": m["id"], "title": m["title"], "source": m["source"], "url": m["url"]} for m in others[:8]]
    m = odds_model()
    now = stories.now
    sm["odds"] = m.odds(reps, now, days) if m and now else None
    # how much is being written, today against yesterday: a fact every storyline has, ladder or not
    age = [(now - odds._t(r)).total_seconds() / 86400 for r in reps] if now else []
    sm["activity"] = {"last24h": sum(a <= 1 for a in age), "prev24h": sum(1 < a <= 2 for a in age)}
    # where the storyline stands: its highest stage, not its newest event's (a late proposal in a storyline already in
    # force is a side note, not the storyline going back to early)
    stage = max((e["stage"] for e in sm["events"] if e["stage"] in odds.LADDER), key=odds.LADDER.get, default=None)
    consider = playbook.actions(hit, sm["odds"], stage) if hit else []
    return {"storyline": sm, "similar": similar, "consider": consider}


# --- the tuned model ------------------------------------------------------------------------------------------------

_CACHE: dict[str, Judgment] = {}
_LOCK = threading.Lock()


def endpoint() -> str | None:
    """The tuned model's endpoint, or None when it is not configured or the machine has no Google credentials (then
    the shortlist is returned at once instead of after every call has failed)."""
    return config.RELEVANCE_ENDPOINT if config.GOOGLE_CLOUD_PROJECT and config.adc_available() else None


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


def for_user(stories: Stories, p: matching.Profile, limit: int, k: int, show_none: bool = False) -> dict:
    cands = shortlist(p, stories, k)
    u = card_user(p)
    base = {"days": stories.meta.get("days", []), "stories": len(stories.rows), "checked": len(cands),
            "guideline": stories.meta.get("guideline"), "source": stories.meta.get("source", "seed"),
            "as_of": stories.now.isoformat() if stories.now else None}
    ep = endpoint()
    system = stories.meta.get("student_system", "")

    def rules(note: str | None = None) -> dict:
        items = [{**_public(s), "relevance": None, "urgency": None, "touches": "", "why": "", "match": h.public(),
                  **_line(stories, li, s["id"], p.horizon_days, h)} for s, h, li in cands[:limit]]
        return {**base, "method": "rules", "model": None, "note": note, "items": items}

    if not ep or not cands or not system:
        return rules()
    # a storyline of three or more reports is judged through two of them (its strongest match and the first report of
    # its largest event): one off-topic headline must not hide the whole storyline
    asks = [(j, s) for j, (s, _, li) in enumerate(cands)]
    asks += [(j, r) for j, (s, _, li) in enumerate(cands) if (r := _second(stories, li, s["id"]))]
    answers = judge(system, [user_message(u, r["card"]) for _, r in asks])
    if all(a is None for a in answers):
        return rules("the relevance model did not answer; showing the matched stories")
    best: dict[int, tuple[Judgment, dict]] = {}
    for (j, r), a in zip(asks, answers):
        if a is not None and (j not in best or _better(a, best[j][0])):
            best[j] = (a, r)
    items, failed = [], 0
    for j, (s, h, li) in enumerate(cands):
        if j not in best:
            failed += 1
            continue
        a, r = best[j]
        if a.relevance == "none" and not show_none:
            continue
        items.append({**_public(r), **a.model_dump(), "match": h.public(), "_rank": h.rank(),
                      **_line(stories, li, r["id"], p.horizon_days, h)})
    items.sort(key=lambda x: (x["relevance"] != "direct", URGENCY_RANK[x["urgency"]], x.pop("_rank")))
    return {**base, "method": "tuned", "model": ep, "failed": failed, "items": items[:limit]}


def trace(stories: Stories, p: matching.Profile, k: int) -> dict:
    """Every step of one request, for the "how it works" page: how many stories touch which lane and how, the
    shortlist with its reasons, and for each story the exact input the model got, its answer and how long it took
    (a cached answer takes ~0 ms)."""
    import time
    matched = [(s, h) for s in stories.rows if (h := matching.recall(p, s))]
    hits = [h for _, h in matched]
    cands = shortlist(p, stories, k)
    u = card_user(p)
    system = stories.meta.get("student_system", "")
    ep = endpoint()
    client = _client() if ep and system and cands else None

    def one(sh: tuple[dict, matching.Hit, int]) -> dict:
        s, h, li = sh
        msg = user_message(u, s["card"])
        t0 = time.monotonic()
        a = _judge_one(client, system, msg) if client else None
        return {"story": _public(s), "match": h.public(), "storyline": _line(stories, li, s["id"], p.horizon_days)["storyline"],
                "input": msg,
                "answer": a.model_dump() if a else None, "ms": round((time.monotonic() - t0) * 1000)}

    calls = []
    if cands:
        with ThreadPoolExecutor(max_workers=config.RELEVANCE_CONCURRENCY) as pool:
            calls = list(pool.map(one, cands))
    by = Counter((h.relevance, h.channel) for h in hits)
    return {"stories": len(stories.rows), "days": stories.meta.get("days", []),
            "lanes": [{"good": x.good.label, "use": x.good.use, "origin": x.origin, "dest": x.dest, "side": x.side}
                      for x in p.lanes],
            "matched": len(hits), "storylines": len({stories.lines.of_story[s["id"]] for s, _ in matched}),
            "all_storylines": len(stories.lines.lines), "by_channel": [{"relevance": r, "channel": c, "n": n} for (r, c), n in by.most_common()],
            "shortlisted": len(cands), "shortlist_size": k, "model": ep, "system": system, "user_card": u.render(),
            "calls": calls}


def record_feedback(path: Path, row: dict) -> None:
    """Append one reaction ("useful", "not_relevant", "already_knew") with the exact input the model saw: real
    labels that can replace synthetic users in the next tuning round."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK, path.open("a") as fh:
        fh.write(json.dumps({"at": datetime.now(UTC).isoformat(), **row}, ensure_ascii=False) + "\n")

"""An AI-assisted summary of one storyline: how it developed, every sentence citing the events and reports it rests on.

On demand (the page asks when a card's detail opens), the same for every reader, and cached by what it was written
from: the storyline's events (their ids, stages and sizes) and the evidence chosen for them. The model reads only the
storyline's ladder and, for each event, its representative mention and a few others' descriptions: never an article's
full text. A sentence that cites nothing it was given is dropped.

When the model is off (API_STORYLINE_SUMMARY_LLM unset, the default), not configured, over the day's budget or
failing, the answer is a deterministic timeline built from the same ladder, so the detail never waits on a model.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from trade_risk_api import config, nl
from trade_risk_api.v2 import storylines

log = logging.getLogger(__name__)

PROMPT_VERSION = "storyline-summary-v1"
EVENTS_MAX = 12          # events of a storyline the summary is written from: the largest, in time order
EVIDENCE_PER_EVENT = 2   # other members' mention descriptions given beside an event's representative
SENTENCES_MAX = 5
TIMELINE_MAX = 6         # events the deterministic timeline names

_MEMO: dict[str, dict] = {}
_LOCK = threading.Lock()


def enabled() -> bool:
    return os.environ.get("API_STORYLINE_SUMMARY_LLM", "").strip().lower() in {"1", "true", "yes"}


def cache_dir() -> Path:
    return Path(os.environ.get("API_SUMMARY_CACHE_DIR") or Path(tempfile.gettempdir()) / "trade-risk-summaries")


class Sentence(BaseModel):
    text: str
    cites: list[str]


class Written(BaseModel):
    sentences: list[Sentence]


def _date(m: dict) -> str:
    return str(m.get("crawl_time", ""))[:10]


def _chosen(L: storylines.Storylines, li: int) -> list[int]:
    """The events the summary is written from: the EVENTS_MAX largest of the storyline, oldest first."""
    evs = L.lines[li]
    big = sorted(evs, key=lambda i: (-len(L.events[i].all_members), i))[:EVENTS_MAX]
    return sorted(big, key=lambda i: (storylines._t(L.events[i].all_members[0]), i))


def evidence(L: storylines.Storylines, li: int) -> tuple[list[dict], dict[str, dict]]:
    """The storyline as the model reads it, and the reference of every id it may cite (E1.. events, A1.. reports)."""
    refs: dict[str, dict] = {}
    rows = []
    a = 0
    for n, i in enumerate(_chosen(L, li), 1):
        e = L.events[i]
        rep, mention = e.lead()
        eid = f"E{n}"
        refs[eid] = {"kind": "event", "id": e.id, "title": rep["title"], "url": rep.get("url")}
        reports = []
        others = [m for m in reversed(e.primary or e.all_members) if m["id"] != rep["id"]][:EVIDENCE_PER_EVENT]
        for m, desc in [(rep, e.description)] + [(m, ((e.mentions.get(m["id"]) or [{}])[0]).get("description")
                                                  or m.get("summary") or "") for m in others]:
            a += 1
            refs[f"A{a}"] = {"kind": "article", "id": m["id"], "title": m["title"], "url": m.get("url"),
                             "source": m.get("source"), "date": _date(m)}
            reports.append({"id": f"A{a}", "date": _date(m), "source": m.get("source"), "says": desc[:400]})
        rows.append({"id": eid, "first_seen": _date(e.all_members[0]), "last_seen": _date(e.all_members[-1]),
                     "stage": e.stage, "reports": len(e.all_members), "scope": e.scope, "what": e.description[:400],
                     "evidence": reports})
    return rows, refs


def _key(rows: list[dict], refs: dict[str, dict]) -> str:
    basis = {"v": PROMPT_VERSION, "model": config.GEMINI_MODEL,
             "events": [(refs[r["id"]]["id"], r["stage"], r["reports"]) for r in rows],
             "articles": sorted(v["id"] for v in refs.values() if v["kind"] == "article")}
    return hashlib.sha256(json.dumps(basis, sort_keys=True).encode()).hexdigest()


def prompt(rows: list[dict], total: int) -> str:
    return (
        "You summarise how one trade-policy or supply-chain storyline developed, for a trade manager.\n"
        "Use only the events and evidence below (JSON). Write 2 to 4 short sentences in time order: what happened, "
        "how it moved (proposed, adopted, in force, lifted; for a disruption: started, ongoing, resolved), and the "
        "latest state. Every sentence must cite, in `cites`, the event ids (E1, E2, ...) and report ids (A1, A2, ...) "
        "it rests on. Do not add facts, forecasts, advice or opinions. Say 'reports say' when only reports support it.\n"
        f"The storyline has {total} events; these are its largest, oldest first.\n\n"
        + json.dumps(rows, ensure_ascii=False))


def timeline(rows: list[dict], refs: dict[str, dict]) -> list[dict]:
    """The deterministic summary: the largest events in time order, each a sentence with its date and stage."""
    keep = sorted(sorted(rows, key=lambda r: -r["reports"])[:TIMELINE_MAX], key=lambda r: (r["first_seen"], r["id"]))
    out = []
    for r in keep:
        stage = f" ({r['stage'].replace('_', ' ')})" if r["stage"] else ""
        n = r["reports"]
        out.append({"text": f"{r['first_seen']}{stage}: {r['what']} [{n} report{'s' if n != 1 else ''}]",
                    "cites": [refs[r["id"]]] + [refs[x["id"]] for x in r["evidence"][:1]]})
    return out


def _written(rows: list[dict], refs: dict[str, dict], total: int) -> list[dict] | None:
    """The model's sentences with their citations resolved; None when no backend, no budget or nothing usable."""
    try:
        out = nl._generate(prompt(rows, total), Written)
    except Exception as exc:  # noqa: BLE001 - no backend, budget, network, a malformed answer
        log.warning("storyline summary not written: %s", exc)
        return None
    if not isinstance(out, Written):
        out = Written.model_validate(out if isinstance(out, dict) else json.loads(str(out)))
    keep = []
    for s in out.sentences[:SENTENCES_MAX]:
        cites = list(dict.fromkeys(c.strip() for c in s.cites))
        if s.text.strip() and cites and all(c in refs for c in cites):
            keep.append({"text": s.text.strip(), "cites": [refs[c] for c in cites]})
    return keep or None


def _read(key: str) -> dict | None:
    with _LOCK:
        if key in _MEMO:
            return _MEMO[key]
    f = cache_dir() / f"{key}.json"
    try:
        got = json.loads(f.read_text())
    except (OSError, ValueError):
        return None
    with _LOCK:
        _MEMO[key] = got
    return got


def _write(key: str, value: dict) -> None:
    with _LOCK:
        _MEMO[key] = value
    try:
        d = cache_dir()
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f".{key}.tmp"
        tmp.write_text(json.dumps(value, ensure_ascii=False))
        os.replace(tmp, d / f"{key}.json")
    except OSError as exc:
        log.warning("storyline summary not cached on disk: %s", exc)


def for_storyline(L: storylines.Storylines, li: int, storyline_id: str) -> dict:
    """The summary of storyline li: cached, else written by the model when it is on, else the timeline."""
    rows, refs = evidence(L, li)
    key = _key(rows, refs)
    base = {"storyline_id": storyline_id, "events": len(L.lines[li]), "events_used": len(rows), "key": key[:16]}
    if cached := _read(key):
        return {**base, **cached, "cached": True}
    if enabled():
        sentences = _written(rows, refs, len(L.lines[li]))
        if sentences:
            value = {"method": "llm", "model": config.GEMINI_MODEL, "prompt_version": PROMPT_VERSION,
                     "generated_at": datetime.now(UTC).isoformat(timespec="seconds"), "sentences": sentences}
            _write(key, value)
            return {**base, **value, "cached": False}
    return {**base, "method": "timeline", "model": None, "sentences": timeline(rows, refs), "cached": False}

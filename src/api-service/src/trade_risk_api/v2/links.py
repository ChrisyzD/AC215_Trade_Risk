"""Links stored once (docs/official-verification/PLAN_LINKS.md): each report about a US measure is linked by the rule
shortlist and one Gemini call, and the answer is appended to the store that official.link reads (v2/link_store.py).
It is the linker tests/eval/links measured once (README there, "An LLM linker, tried once"): the same shortlist,
the same instructions and the same text sent, so a cached answer of that experiment is this module's answer too.

    python -m trade_risk_api.v2.links run [--stories FILE] [--as-of T] [--answers FILE] [--no-model] [--dry]
    python -m trade_risk_api.v2.links status [--days 14]
    python -m trade_risk_api.v2.links sample [--n 30] [--since DAY] > sheet.tsv     # the weekly hand check
    python -m trade_risk_api.v2.links tally sheet.tsv

Live, it is the first step of forecast-live's loop (v2/forecast.py `watch`, where API_LINKS_JOB is set), so a freeze
or a settlement of the same run reads the answers just stored. One process writes a store; the API only reads it.

**One run** (`run`), over the US-policy reports of the feed and those it remembers from the last LINKS_DAYS days:

- **A new report** (or one the live path has read again: its fields changed) gets the shortlist as the record stands
  now (verify.shortlist: official.score with the rules that drop a measure for want of evidence switched off, a score
  of 0 or more, the best 12) and one call. An empty shortlist is an answer too, "none", and costs no call.
- **A report asked before** is asked again only when its shortlist holds a candidate none of its earlier answers
  were shown: the record gained a measure, or a measure its first document. It is asked as the record stood when the
  last such candidate got its first document, so a settlement as of a due time reads it if the document was public by
  then, whenever the record came to hold it.
- **An answer that could not be read** is asked once more. A call that failed leaves no line, and the next run asks.
- **Budget.** A run stops asking at LINKS_RUN_CALLS calls or when the UTC day's calls reach LINKS_DAY_USD at list
  price (ledger.jsonl in the store); what is left waits, and until then the rules link it. The newest reports first.

**What a line rests on** (`as_of`): the later of the report's own time and the newest document among the candidates
shown. official.link reads a line only as of that time or later, so nothing is read before it could have been known.

**The call.** gemini-3.8-flash on Vertex AI (Application Default Credentials; never an API key), temperature 0,
thinking low, a JSON answer: `measures`, the candidates' ids the report is about, and `evidence`, one sentence. The
instructions are the labellers' guideline (verify_prompt.GUIDELINE, a checked copy of tests/eval/links/GUIDELINE.md)
with the experiment's adapter; the report is written as the labellers read it and the candidates as the record stood,
in the record's order. An id copied with a slip is read as the candidate it almost spells.
"""

from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
import json
import logging
import random
import sys
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from trade_risk_api import config
from trade_risk_api.agent import gemini
from trade_risk_api.agent.ledger import Ledger
from trade_risk_api.v2 import link_store, official, verify, verify_prompt

log = logging.getLogger(__name__)

THINKING = "LOW"
MAX_OUT = 4096                       # output tokens with thinking; an answer is about 100
KEEP = (*official._READ, "source", "url")      # what the job remembers of a report: what the rules and the call read
TRIES = 2                            # an answer that cannot be read is asked this many times in all
PER_CALL_USD = 0.008                 # what a call is counted as before its real cost is known

ADAPTER = """You link one news report to the official US trade measures it is about. Labellers do this task under the
guideline below; follow it as they do. Two things differ from their setting.

- Where the guideline speaks of a storyline, you get one of its reports only: decide for that report, on the evidence
  in it.
- You do not get the whole record. You get a shortlist of candidate measures that rules drew from it, as the record
  stood at the time shown: only the documents public by then. The report may be about none of them. List only
  candidates, by their ids exactly as written in the brackets.

<guideline>
{guideline}
</guideline>

## Your answer

JSON: "measures", the ids of the candidates the report is about (an empty list when it is about none of them), and
"evidence", one short sentence: what in the report points to each measure listed, or why it is about none."""


def _ts(s) -> datetime:
    return official.ts(s)


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat(timespec="seconds")


# --- what is sent -----------------------------------------------------------------------------------------------------

def instructions() -> str:
    return ADAPTER.format(guideline=verify_prompt.GUIDELINE.strip())


def report_text(r: dict) -> str:
    """One report as the labellers read it (scripts/links_eval.storyline_text, without the storyline's heading)."""
    t = _ts(r["crawl_time"])
    out = [f"[{r['id']}] {t.astimezone(UTC).strftime('%Y-%m-%d %H:%M')} | {r.get('source') or '-'} | {r.get('title')}",
           f"    url: {r.get('url') or '-'}"]
    if r.get("summary"):
        out.append(f"    summary: {r['summary']}")
    if r.get("category") == "policy":
        f = [("by", ", ".join(r.get("implementers") or [])), ("on", ", ".join(r.get("affected") or [])),
             ("kind", r.get("instrument")), ("stage", r.get("stage")), ("goods", r.get("products")),
             ("HS", ", ".join(r.get("hs_codes") or [])), ("date", r.get("effective_date")),
             ("measure", r.get("measure_name"))]
        out.append("    model's reading: " + "; ".join(f"{k} {v}" for k, v in f if v))
    else:
        out.append(f"    model's reading: {r.get('category')} ({r.get('label')})")
    return "\n".join("\n".join(out).splitlines())


def user_text(r: dict, hits: list[official.Hit], as_of: datetime, order: dict[str, int]) -> str:
    views = sorted((h.view for h in hits), key=lambda v: order.get(v.id, 0))      # the record's order, not the rules'
    return "\n".join(["# The report", "", report_text(r), "",
                      f"# Candidate measures: the official record as of {as_of.isoformat()[:16]} UTC, the measures "
                      "rules drew for this report, in the record's order (not ranked)", "",
                      "Each: [id] legal basis | countries | title; its dates; the titles of its documents, oldest "
                      "first. 'all partners' means it applies to imports from every country.", "",
                      "\n\n".join(verify.measure_line(v) for v in views)])


def key_of(system: str, user: str, model: str | None = None) -> str:
    """What an answer depends on: the model, its thinking level, the temperature and the text sent (the experiment's
    key for its variant v1, so its cache answers here)."""
    what = [model or config.LINKS_MODEL, THINKING, 0.0, system, user]
    return hashlib.sha256(json.dumps(what).encode()).hexdigest()[:24]


def prompt_id() -> str:
    """Names the instructions and the shortlist an answer was made with; every line carries it."""
    what = [instructions(), THINKING, verify.FLOOR, verify.TOP_K, sorted(verify.RELAX.items())]
    return "links-v1-" + hashlib.sha256(json.dumps(what).encode()).hexdigest()[:8]


def named(listed: list[str], candidates: list[str]) -> list[str]:
    """The candidates an answer lists. An id copied with a slip (the experiment once dropped a word of a long id) is
    the candidate with the same closing hash, or the one it matches almost letter for letter; any other id is
    dropped."""
    out: list[str] = []
    for m in listed:
        if m in candidates:
            pick = [m]
        else:
            tail = [c for c in candidates if len(m) > 9 and c.endswith(m[-9:])]
            near = [c for c in candidates if difflib.SequenceMatcher(None, c, m).ratio() >= 0.95]
            pick = tail if len(tail) == 1 else near if len(near) == 1 else []
        out += [c for c in pick if c not in out]
    return out


# --- who answers ------------------------------------------------------------------------------------------------------

@dataclass
class Got:
    outcome: str                          # "ok" or "invalid"
    measures: list[str] = field(default_factory=list)
    evidence: str = ""
    usage: dict = field(default_factory=dict)
    usd: float = 0.0
    model_version: str | None = None
    backend: str = "vertex"
    raw: str | None = None


class Missing(RuntimeError):
    """A cache was asked for an answer it does not hold, and there is no model behind it."""


class Gemini:
    """One call per report on Vertex AI. A call that fails with a server error or a timeout is tried again as the
    agent's calls are (agent/gemini.py); what still fails is raised, and the run leaves the report for its next pass."""

    def __init__(self, model: str | None = None, location: str | None = None, client_=None, sleep=time.sleep) -> None:
        self.model = model or config.LINKS_MODEL
        self.location = location or config.LINKS_LOCATION or config.GOOGLE_CLOUD_LOCATION
        self._client = client_
        self._sleep = sleep

    def __call__(self, system: str, user: str) -> Got:
        from google.genai import types
        from pydantic import BaseModel

        class Answer(BaseModel):
            measures: list[str]
            evidence: str

        client = self._client or gemini.client(self.location)
        off = [types.SafetySetting(category=c, threshold=types.HarmBlockThreshold.OFF)
               for c in (types.HarmCategory.HARM_CATEGORY_HARASSMENT, types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                         types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                         types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT)]
        cfg = types.GenerateContentConfig(system_instruction=system, temperature=0.0, max_output_tokens=MAX_OUT,
                                          response_mime_type="application/json", response_schema=Answer,
                                          thinking_config=types.ThinkingConfig(thinking_level=THINKING),
                                          safety_settings=off)
        tried = 0
        while True:
            try:
                resp = client.models.generate_content(model=self.model, contents=user, config=cfg)
                break
            except Exception as e:
                waits = gemini.RETRY_QUOTA_S if getattr(e, "code", None) == 429 else gemini.RETRY_AFTER_S
                if tried >= len(waits) or not gemini._retryable(e):
                    raise
                self._sleep(waits[tried])
                tried += 1
        u = getattr(resp, "usage_metadata", None)
        get = lambda k: int(getattr(u, k, None) or 0) if u else 0   # noqa: E731
        usage = {"prompt": get("prompt_token_count"), "cached": get("cached_content_token_count"),
                 "output": get("candidates_token_count"), "thoughts": get("thoughts_token_count")}
        usd = gemini.usd(self.model, usage["prompt"], usage["cached"], usage["output"], usage["thoughts"],
                         self.location)
        text = getattr(resp, "text", None) or ""
        try:
            ans = Answer.model_validate_json(text)
        except Exception:      # noqa: BLE001 - cut off at the output cap, or not the JSON asked for
            return Got("invalid", usage=usage, usd=usd, model_version=getattr(resp, "model_version", None),
                       raw=text[:2000])
        return Got("ok", list(ans.measures), ans.evidence, usage, usd, getattr(resp, "model_version", None))


class Cached:
    """Answers kept by the text sent (the experiment's cache, data/links_llm/answers.jsonl): a rerun, a replay or a
    check costs nothing for what was asked before. `inner` answers the rest; without it a miss raises Missing."""

    def __init__(self, path: Path | str, inner=None) -> None:
        self.inner = inner
        self.hits = self.misses = 0
        self._by: dict[str, dict] = {}
        p = Path(path)
        if p.exists():
            for x in p.read_text(encoding="utf-8").splitlines():
                if x.strip():
                    rec = json.loads(x)
                    self._by[rec["key"]] = rec

    def __call__(self, system: str, user: str) -> Got:
        rec = self._by.get(key_of(system, user))
        if rec is None:
            self.misses += 1
            if self.inner is None:
                raise Missing("no cached answer for this text")
            return self.inner(system, user)
        self.hits += 1
        ans = rec.get("answer") or {}
        ok = rec.get("outcome") == "ok"
        return Got("ok" if ok else "invalid", list(ans.get("measures") or []), str(ans.get("evidence") or ""),
                   rec.get("usage") or {}, 0.0, rec.get("model_version"), "cache")


# --- what the job remembers of the reports ----------------------------------------------------------------------------

def fields_of(r: dict) -> str:
    return link_store.fingerprint(r, official._READ)


def reports_dir(folder: Path) -> Path:
    return folder / "reports"


def remembered(folder: Path, since: date) -> dict[tuple[str, str], dict]:
    """The reports the job has read, by id and fields, from the crawl day `since` on."""
    out: dict[tuple[str, str], dict] = {}
    d = reports_dir(folder)
    if not d.is_dir():
        return out
    for p in sorted(d.glob("[0-9]*.jsonl")):
        if p.stem < since.isoformat():
            continue
        for r in link_store.read_day(p):
            out[(str(r["id"]), fields_of(r))] = r
    return out


def remember(folder: Path, reports: list[dict]) -> None:
    by_day: dict[str, list[dict]] = {}
    for r in reports:
        by_day.setdefault(_ts(r["crawl_time"]).astimezone(UTC).date().isoformat(), []).append(r)
    for day, rs in by_day.items():
        p = reports_dir(folder) / f"{day}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            for r in rs:
                fh.write(json.dumps({**r, "crawl_time": _iso(_ts(r["crawl_time"]))}, ensure_ascii=False,
                                    default=str) + "\n")


# --- one run ----------------------------------------------------------------------------------------------------------

@dataclass
class Ask:
    r: dict
    fields: str
    hits: list[official.Hit]
    at: datetime            # the time the record is read at
    why: str                # new, record (the shortlist gained a candidate) or retry (the last answer was unreadable)


def _canon(data: dict, mid: str) -> str:
    m = (data.get("by_id") or {}).get(mid)
    return m["measure_id"] if m else mid


def plan(reports: dict[tuple[str, str], dict], lines: list[dict], data: dict, now: datetime,
         horizon: timedelta | None = None) -> list[Ask]:
    """What a run would ask, the newest reports first (module docstring)."""
    horizon = timedelta(days=config.LINKS_DAYS) if horizon is None else horizon
    shown: dict[tuple[str, str], set[str]] = {}       # every candidate a report's answers were shown
    last: dict[tuple[str, str], dict] = {}
    unread: Counter = Counter()
    for x in lines:
        k = (str(x.get("report")), str(x.get("fields")))
        last[k] = x
        if x.get("outcome") == "invalid":
            unread[k] += 1
        else:
            shown.setdefault(k, set()).update(_canon(data, c) for c in x.get("candidates") or [])
    out = []
    for k, r in reports.items():
        c = _ts(r["crawl_time"])
        if not official.about_us(r) or c > now or c < now - horizon:
            continue
        hits = verify.shortlist(r, data, now)
        prev = last.get(k)
        if prev is None:
            out.append(Ask(r, k[1], hits, now, "new"))
            continue
        if prev.get("outcome") == "invalid" and k not in shown:
            if unread[k] < TRIES:
                out.append(Ask(r, k[1], hits, now, "retry"))
            continue
        had = shown.get(k, set())
        gained = [h for h in hits if h.view.id not in had]
        if not gained:
            continue
        # as the record stood when the last of them got its first document
        at = min(now, max(c, max(h.view.times[0] for h in gained)))
        then = verify.shortlist(r, data, at) if at < now else hits
        if not any(h.view.id not in had for h in then):
            at, then = now, hits
        out.append(Ask(r, k[1], then, at, "record"))
    return sorted(out, key=lambda a: (-_ts(a.r["crawl_time"]).timestamp(), str(a.r["id"])))


def rests_on(a: Ask) -> datetime:
    """The time by which everything an answer is shown was public: the report's, or its candidates' newest document."""
    c = _ts(a.r["crawl_time"])
    return max([c, *(max(h.view.times) for h in a.hits if h.view.times)])


_WRITE = threading.Lock()


def _append(folder: Path, line: dict) -> None:
    p = link_store.lines_dir(folder) / f"{line['asked_at'][:10]}.jsonl"
    with _WRITE:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")


def run(reports: list[dict], data: dict, now: datetime, folder: Path | str, ask=None, *, day_usd: float | None = None,
        max_calls: int | None = None, workers: int | None = None, dry: bool = False, clock=None) -> dict:
    """One pass over the reports given and those remembered: plan, ask, append. `ask(system, user) -> Got` is the
    model (None: nothing is asked, and only the reports with no candidate get their line). `now` is the time the
    record is read at; `clock()` the time written as asked_at and counted against the day's budget (the wall clock)."""
    folder = Path(folder)
    clock = clock or (lambda: datetime.now(UTC))
    day_usd = config.LINKS_DAY_USD if day_usd is None else day_usd
    max_calls = config.LINKS_RUN_CALLS if max_calls is None else max_calls
    lines = link_store.read_all(folder)
    known = remembered(folder, (now - timedelta(days=config.LINKS_DAYS)).date())
    feed = {}
    for r in reports:
        if official.about_us(r) and _ts(r["crawl_time"]) <= now:
            feed[(str(r["id"]), fields_of(r))] = {k: r.get(k) for k in KEEP}
    fresh = [r for k, r in feed.items() if k not in known]
    asks = plan({**known, **feed}, lines, data, now)
    out = Counter(reports=len(feed), remembered=len(known), planned=len(asks), no_candidate=0, linked=0, about_none=0,
                  invalid=0, failed=0, uncached=0, waiting=0,
                  **{f"why_{w}": n for w, n in Counter(a.why for a in asks).items()})
    if dry:
        out["with_candidates"] = sum(bool(a.hits) for a in asks)
        return dict(out)
    remember(folder, fresh)
    system = instructions()
    order = {m["measure_id"]: i for i, m in enumerate(data.get("measures", []))}
    built = {"built_at": data.get("built_at"), "as_of": data.get("as_of")}
    pid, model = prompt_id(), config.LINKS_MODEL
    ledger = Ledger(folder / "ledger.jsonl")
    spent = ledger.day(clock())["usd"]
    state = {"usd": 0.0, "calls": 0, "booked": 0, "done": 0}      # booked: handed to a worker; done: back from it
    lock = threading.Lock()

    def base(a: Ask) -> dict:
        return {"report": str(a.r["id"]), "fields": a.fields, "as_of": _iso(rests_on(a)), "asked_at": _iso(clock()),
                "read_at": _iso(a.at), "why": a.why, "record": built,
                "candidates": [h.view.id for h in a.hits], "prompt": pid}

    def one(a: Ask) -> str:
        user = user_text(a.r, a.hits, a.at, order)
        try:
            got = ask(system, user)
        except Missing:
            return "uncached"
        except Exception as e:      # noqa: BLE001 - the report keeps no line and the next run asks again
            log.warning("links: call failed for %s (%s: %s)", a.r.get("id"), type(e).__name__, str(e)[:200])
            return "failed"
        finally:
            with lock:
                state["done"] += 1
        with lock:
            state["usd"] += got.usd
            state["calls"] += got.backend != "cache"
        cands = [h.view.id for h in a.hits]
        _append(folder, {**base(a), "outcome": got.outcome,
                         "measures": named(got.measures, cands) if got.outcome == "ok" else [],
                         "evidence": got.evidence, "model": model, "model_version": got.model_version,
                         "backend": got.backend, "key": key_of(system, user), "usage": got.usage,
                         "usd": round(got.usd, 6), **({"raw": got.raw} if got.raw else {})})
        return "linked" if got.outcome == "ok" and got.measures else "about_none" if got.outcome == "ok" else "invalid"

    todo = []
    for a in asks:
        if not a.hits:
            _append(folder, {**base(a), "outcome": "none", "measures": [], "evidence": ""})
            out["no_candidate"] += 1
        else:
            todo.append(a)
    if ask is None:
        out["waiting"] = len(todo)
        todo = []

    def room() -> bool:
        with lock:
            flying = state["booked"] - state["done"]
            return state["booked"] < max_calls and spent + state["usd"] + flying * PER_CALL_USD < day_usd

    try:
        with ThreadPoolExecutor(max_workers=max(1, workers or config.LINKS_WORKERS)) as pool:
            futures = []
            for i, a in enumerate(todo):
                while len([f for f in futures if not f.done()]) >= 2 * (workers or config.LINKS_WORKERS):
                    time.sleep(0.01)
                if not room():
                    out["waiting"] += len(todo) - i
                    break
                with lock:
                    state["booked"] += 1
                futures.append(pool.submit(one, a))
            for f in futures:
                out[f.result()] += 1
    finally:
        if state["calls"] or state["usd"]:
            ledger.add(uuid.uuid4().hex[:12], state["usd"], state["calls"], task="links", now=clock())
    link_store.STORE.reset()         # this process reads what it just wrote (forecast-live freezes next)
    return {**out, "calls": state["calls"], "usd": round(state["usd"], 4), "usd_today": round(spent + state["usd"], 4)}


def live(rows: list[dict], data: dict, now: datetime) -> dict:
    """The run forecast-live makes: the feed's reports against the record served, into config.LINKS_DIR, with Gemini
    when Vertex AI can be called from here."""
    if not config.LINKS_DIR:
        return {"skipped": "no links folder (API_LINKS_DIR)"}
    for name in ("httpx", "google_genai", "google_genai.models"):     # two INFO lines a call would bury the run's own
        logging.getLogger(name).setLevel(logging.WARNING)
    ask = Gemini() if gemini.available() else None
    got = run(rows, data, now, Path(config.LINKS_DIR), ask)
    if ask is None:
        got["model"] = "not available (GOOGLE_CLOUD_PROJECT and Google credentials are needed)"
    return got


# --- watching it (step 5 of the plan) ---------------------------------------------------------------------------------

# What a day's first asks looked like before the job was live: of the backfill's last 90 days of US-policy reports
# (14,839, on the record of 2026-12-13) the rules drew no candidate for 12%; on the labelled sets 18% to 23%, and of
# the reports asked an answer linked 37% (test) to 52% (test2). A day outside these ranges is worth a look.
NO_CANDIDATE_RANGE = (0.05, 0.30)
LINKED_RANGE = (0.20, 0.70)


def status(folder: Path | str, days: int = 14) -> dict:
    """Per day asked: lines, by outcome and reason, calls and cost; and what is outside the experiment's range."""
    per: dict[str, Counter] = {}
    for x in link_store.read_all(folder):
        d = per.setdefault(str(x.get("asked_at"))[:10], Counter())
        d["lines"] += 1
        d[f"why_{x.get('why')}"] += 1
        d["no_candidate"] += x.get("outcome") == "none"
        d["invalid"] += x.get("outcome") == "invalid"
        d["asked"] += x.get("outcome") in ("ok", "invalid")
        d["linked"] += x.get("outcome") == "ok" and bool(x.get("measures"))
        d["usd"] += float(x.get("usd") or 0.0)
    out, alerts = [], []
    for day in sorted(per)[-days:]:
        d = per[day]
        first = d["why_new"] or 0
        row = {"day": day, **{k: (round(v, 4) if k == "usd" else v) for k, v in sorted(d.items())},
               "share_no_candidate": round(d["no_candidate"] / d["lines"], 3) if d["lines"] else None,
               "share_linked": round(d["linked"] / d["asked"], 3) if d["asked"] else None}
        out.append(row)
        if first >= 50:
            s = row["share_no_candidate"]
            if s is not None and not NO_CANDIDATE_RANGE[0] <= s <= NO_CANDIDATE_RANGE[1]:
                alerts.append(f"{day}: {s:.0%} of the lines had no candidate (expected "
                              f"{NO_CANDIDATE_RANGE[0]:.0%} to {NO_CANDIDATE_RANGE[1]:.0%})")
            s = row["share_linked"]
            if s is not None and not LINKED_RANGE[0] <= s <= LINKED_RANGE[1]:
                alerts.append(f"{day}: {s:.0%} of the answers link a measure (expected "
                              f"{LINKED_RANGE[0]:.0%} to {LINKED_RANGE[1]:.0%})")
        if d["asked"] and d["invalid"] / d["asked"] > 0.02:
            alerts.append(f"{day}: {d['invalid']} of {d['asked']} answers could not be read")
    ledger = Ledger(Path(folder) / "ledger.jsonl")
    return {"days": out, "alerts": alerts, "spent": ledger.total(), "today": ledger.day()}


SHEET = ("verdict", "report", "measure", "measure_title", "evidence", "report_title", "report_url", "asked_at")


def sample(folder: Path | str, data: dict | None, n: int = 30, since: str | None = None, seed: int = 0) -> list[dict]:
    """Stored links drawn for a person to check: one row per (report, measure) of the latest answer per report asked
    since a day, at most n, drawn with a fixed seed. `verdict` is left empty: right, wrong or unsure."""
    folder = Path(folder)
    last: dict[tuple[str, str], dict] = {}
    for x in link_store.read_all(folder):
        last[(str(x.get("report")), str(x.get("fields")))] = x
    reports = remembered(folder, date.min)
    rows = []
    for k, x in sorted(last.items()):
        if x.get("outcome") != "ok" or (since and str(x.get("asked_at"))[:10] < since):
            continue
        r = reports.get(k, {})
        for mid in x.get("measures") or []:
            m = ((data or {}).get("by_id") or {}).get(mid) or {}
            rows.append({"verdict": "", "report": k[0], "measure": mid, "measure_title": m.get("title") or "",
                         "evidence": x.get("evidence") or "", "report_title": r.get("title") or "",
                         "report_url": r.get("url") or "", "asked_at": x.get("asked_at")})
    random.Random(seed).shuffle(rows)
    return rows[:n]


def tally(path: Path | str) -> dict:
    """Count a checked sheet. The plan's bar: at least 8 in 10 of the links a person judged are right."""
    with Path(path).open(encoding="utf-8", newline="") as fh:
        c = Counter((row.get("verdict") or "").strip().lower() or "unchecked"
                    for row in csv.DictReader(fh, delimiter="\t"))
    judged = c["right"] + c["wrong"]
    return {**c, "judged": judged, "right_share": round(c["right"] / judged, 3) if judged else None,
            "meets_the_bar": judged >= 10 and c["right"] / judged >= 0.8}


# --- command line -----------------------------------------------------------------------------------------------------

def _folder(given: str | None) -> Path:
    p = given or config.LINKS_DIR
    if not p:
        raise SystemExit("no links folder: pass --out or set API_LINKS_DIR")
    return Path(p)


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(prog="python -m trade_risk_api.v2.links", description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=("run", "status", "sample", "tally"))
    ap.add_argument("sheet", nargs="?", help="tally: the checked sheet")
    ap.add_argument("--out", help="the links folder (default API_LINKS_DIR)")
    ap.add_argument("--stories", help="run: a JSONL of story rows to link, instead of the live feed")
    ap.add_argument("--as-of", help="run: read the record as of this time (ISO), not now: for replays and checks")
    ap.add_argument("--answers", help="run: a cache of answers by the text sent (data/links_llm/answers.jsonl)")
    ap.add_argument("--no-model", action="store_true", help="run: ask nothing the cache does not hold")
    ap.add_argument("--dry", action="store_true", help="run: count what would be asked; write nothing")
    ap.add_argument("--day-usd", type=float, help="run: the day's budget (default API_LINKS_DAY_USD)")
    ap.add_argument("--max-calls", type=int, help="run: calls at most (default API_LINKS_RUN_CALLS)")
    ap.add_argument("--days", type=int, default=14, help="status: days listed")
    ap.add_argument("--n", type=int, default=30, help="sample: links drawn")
    ap.add_argument("--since", help="sample: links asked from this day on (YYYY-MM-DD)")
    a = ap.parse_args(argv)
    if a.cmd == "tally":
        if not a.sheet:
            raise SystemExit("tally needs the checked sheet")
        print(json.dumps(tally(a.sheet), indent=1))
        return
    folder = _folder(a.out)
    if a.cmd == "status":
        print(json.dumps(status(folder, a.days), indent=1))
        return
    data = official.RECORD.get()
    if a.cmd == "sample":
        w = csv.DictWriter(sys.stdout, SHEET, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(sample(folder, data, a.n, a.since))
        return
    if not data:
        raise SystemExit("no official record (API_OFFICIAL_DIR)")
    from trade_risk_api.v2 import forecast

    model = None if a.no_model or not gemini.available() else Gemini()
    ask = Cached(a.answers, model) if a.answers else model
    now = _ts(a.as_of) if a.as_of else datetime.now(UTC)
    print(json.dumps(run(forecast._rows(a.stories), data, now, folder, ask, day_usd=a.day_usd, max_calls=a.max_calls,
                         dry=a.dry), indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])

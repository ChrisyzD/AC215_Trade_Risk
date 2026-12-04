"""The news line's track record (step 4 of docs/official-verification/PLAN.md): every forecast forecast.freeze has
issued, and how forecast.settle_all settled it, read from the forecast folder (API_FORECAST_DIR) and served at
/v2/track-record/news. Nothing here writes: the folder is forecast-live's, mounted read-only.

- **One event, counted once.** Threads about one measure get the same forecast on the same day: the same question,
  window, event and probability, anchored on another storyline. That is one statement about one event, so it is
  counted once; `threads` says on how many threads it was shown.
- **By question**: how many forecasts were issued, settled (happened, did not happen, void) and not yet due; by
  probability range (the cards' words, forecast.SCALE), how many were given, how many of those are still pending,
  were scored and came true, for the forecasts and for each baseline they carry, side by side; and the Brier score of
  each. A void forecast is settled but not scored.
- **The list**: each forecast with its outcome in words and the official documents to check it by: the first
  document that appeared (Q1), else its measure's documents as the record stood at the due time (now, for a forecast
  not yet settled).

Daily forecasts of one measure overlap, so the number of measures and storylines matters more than the number of
forecasts; each question's summary gives both.
"""

from __future__ import annotations

import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from trade_risk_api import config
from trade_risk_api.v2 import forecast, official, settle

ts, iso = official.ts, forecast.iso

QUESTIONS = {      # each question's short name and what it asks, in the page's words
    "q1": ("News to official", "Does a first official document appear within 30, 60 or 90 days?"),
    "q2": ("Official to collected", "Are the duties collected (for a rule: is it in effect) by a date 8 or 12 weeks "
                                    "ahead?"),
    "q3_date": ("Later than announced", "Does the measure take effect later than the date the reports announce?"),
    "q3_rate": ("Lower than announced", "Is the duty rate decided lower than the one the reports announce?"),
}
BASELINES = {      # the baselines forecast.questions gives each forecast: what each is called and what it says
    "instrument_rate": ("The historical rate", "How often news-only storylines about the same kind of measure got an "
                                               "official document in time."),
    "instrument_stage_rate": ("The historical rate", "How often measures of the same legal basis and stage were in "
                                                     "force in time, week by week from 2025 on."),
    "official_date": ("Trusting the official date", "100% when a signed start falls before the date, else 0%."),
    "as_announced": ("Trusting the announcement", "0%: the measure lands on the date and at the rate announced."),
}
RANGES = [(lo, hi, w) for (lo, w), (hi, _) in zip(forecast.SCALE, [*forecast.SCALE[1:], (1.0, "")], strict=True)]
SETTLED = ("happened", "did_not_happen", "void")
OUTCOMES = {"settled": SETTLED, "happened": ("happened",), "did_not_happen": ("did_not_happen",), "void": ("void",),
            "pending": ("due", "not_due")}
ORDER = {q: i for i, q in enumerate(QUESTIONS)}
DOCS = 3           # documents cited per forecast
EVENT = ("by", "announced", "announced_rate")          # what the outcome's words need of an event definition
RESULT = ("forecast_id", "outcome", "y", "settled_at", "evidence")     # ... and of a settled line
NOT_YET = {"proposal": "still proposed", "passed": "decided, with no start set"}


@dataclass(frozen=True, slots=True)
class Item:
    """One forecast as the track record counts it: the threads that got the same one on the same day, merged."""

    forecast_id: str                  # the first thread's
    ids: tuple[str, ...]              # every thread's forecast id ...
    anchors: tuple[str, ...]          # ... and storyline anchor
    question: str
    window_days: int | None
    issued_at: datetime
    due: datetime
    p: float | None
    model: str
    text: str
    baselines: dict
    event: dict                       # the event definition's dates and rate (EVENT); the full one is in the log
    measure_id: str | None
    title: str | None                 # the measure's title as issued, else what the storyline's reports were about


def _key(f: dict) -> tuple:
    ev = f.get("event") or {}
    p = f.get("p")
    return (f["issued_at"], f["question"], f.get("window_days"), ev.get("measure_id") or f"storyline:{f['anchor']}",
            ev.get("announced"), ev.get("announced_rate"), None if p is None else round(float(p), 4))


def story_title(reports: list[dict]) -> str | None:
    """What a news-only storyline was about: the measure its reports name most often (layer 3's measure_name), else its
    newest headline."""
    names = Counter(r["measure_name"] for r in reports if r.get("measure_name"))
    if names:
        return names.most_common(1)[0][0]
    newest = max(reports, key=lambda r: str(r.get("crawl_time") or ""), default=None)
    return newest.get("title") if newest else None


def items(lines: list[dict], titles: dict[str, str | None]) -> list[Item]:
    """One issued day's forecasts as items, the same forecast on several threads merged. `titles`: what each
    news-only storyline was about, by anchor."""
    groups: dict[tuple, list[dict]] = {}
    for f in lines:
        groups.setdefault(_key(f), []).append(f)
    out = []
    for fs in groups.values():
        fs.sort(key=lambda f: f["forecast_id"])
        f = fs[0]
        ev = f.get("event") or {}
        out.append(Item(forecast_id=f["forecast_id"], ids=tuple(x["forecast_id"] for x in fs),
                        anchors=tuple(x["anchor"] for x in fs), question=f["question"],
                        window_days=f.get("window_days"), issued_at=ts(f["issued_at"]), due=ts(f["due"]),
                        p=None if f.get("p") is None else float(f["p"]), model=f.get("model") or "",
                        text=f.get("text") or "", baselines=dict(f.get("baselines") or {}),
                        event={k: ev[k] for k in EVENT if ev.get(k) is not None},
                        measure_id=ev.get("measure_id"),
                        title=(f.get("measure") or {}).get("title") or titles.get(f["anchor"])))
    return out


@dataclass
class Book:
    """The forecasts issued so far and their settlements."""

    items: list[Item]
    settled: dict[str, dict]          # forecast id -> its line in settled.jsonl
    _res: dict[str, dict | None] = field(init=False, repr=False)
    _summary: tuple | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        self._res = {it.forecast_id: next((self.settled[i] for i in it.ids if i in self.settled), None)
                     for it in self.items}

    def result(self, it: Item) -> dict | None:
        """Its settlement (any of its threads': they are one forecast), or None while it is not settled."""
        return self._res.get(it.forecast_id)

    def status(self, it: Item, now: datetime) -> str:
        """happened, did_not_happen or void once settled; before, due (settled within the hour or two the record
        and forecast-live take) or not_due."""
        s = self.result(it)
        return s["outcome"] if s else "due" if it.due <= now else "not_due"


def _stat(p: Path) -> tuple | None:
    try:
        s = p.stat()
    except OSError:
        return None
    return (s.st_size, s.st_mtime_ns)


class Log:
    """The forecast folder served (API_FORECAST_DIR). Thread-safe. Looked at no more often than FORECAST_CHECK_S; a
    file is read again only when it changed (an issued day is written once, settled.jsonl only grows)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._days: dict[str, tuple[tuple, list[Item]]] = {}
        self._book: Book | None = None
        self._sig: tuple | None = None
        self._checked = float("-inf")

    def _day(self, p: Path) -> list[Item]:
        snaps = p.with_name(f"{p.stem}.storylines.jsonl")
        key = (_stat(p), _stat(snaps))
        got = self._days.get(p.name)
        if got and got[0] == key:
            return got[1]
        titles = {s["anchor"]: story_title(s.get("reports") or []) for s in forecast._jsonl(snaps)}
        val = items(forecast._jsonl(p), titles)
        self._days[p.name] = (key, val)
        return val

    def get(self) -> Book | None:
        with self._lock:
            now = time.monotonic()
            if now - self._checked < config.FORECAST_CHECK_S:
                return self._book
            self._checked = now
            root = Path(config.FORECAST_DIR) if config.FORECAST_DIR else None
            if root is None or not root.is_dir():
                self._book, self._sig, self._days = None, None, {}
                return None
            days = sorted((root / "issued").glob("[0-9]*[0-9].jsonl"))
            files = [*days, *(p.with_name(f"{p.stem}.storylines.jsonl") for p in days), root / "settled.jsonl"]
            sig = tuple((p.name, _stat(p)) for p in files)
            if sig != self._sig or self._book is None:
                self._sig = sig
                self._days = {p.name: self._days[p.name] for p in days if p.name in self._days}
                settled = {s["forecast_id"]: {k: s.get(k) for k in RESULT}
                           for s in forecast._jsonl(root / "settled.jsonl")}
                self._book = Book([it for p in days for it in self._day(p)], settled)
            return self._book

    def reset(self) -> None:
        with self._lock:
            self._book = self._sig = None
            self._days = {}
            self._checked = float("-inf")


LOG = Log()      # the one /v2/track-record/news serves


# --- the summary ----------------------------------------------------------------------------------------------------

def _scores(given: list[tuple[float, int | None, bool]]) -> dict:
    """Forecasts (probability, outcome, settled) by probability range: how many were given, how many of those are not
    settled yet, how many were scored (settled as happened or not) and came true, and the mean probability the scored
    ones were given; the Brier score over all scored."""
    acc = {w: [0, 0, 0, 0, 0.0] for _, _, w in RANGES}
    for p, y, done in given:
        a = acc[forecast.word(p)]
        a[0] += 1
        a[1] += not done
        if y is not None:
            a[2], a[3], a[4] = a[2] + 1, a[3] + y, a[4] + p
    scored = [(p, y) for p, y, _ in given if y is not None]
    return {"bins": [{"label": w, "lo": lo, "hi": hi, "given": a[0], "pending": a[1], "scored": a[2],
                      "came_true": a[3], "said": round(a[4] / a[2], 4) if a[2] else None}
                     for lo, hi, w in RANGES if (a := acc[w])],
            "given": len(given), "scored": len(scored), "came_true": sum(y for _, y in scored),
            "brier": round(sum((p - y) ** 2 for p, y in scored) / len(scored), 4) if scored else None}


def _counts(its: list[Item], status: dict[str, str]) -> dict:
    st = Counter(status[it.forecast_id] for it in its)
    ahead = [it.due for it in its if status[it.forecast_id] == "not_due"]
    return {"issued": len(its), "threads": sum(len(it.ids) for it in its),
            "measures": len({it.measure_id for it in its if it.measure_id}),
            "storylines": len({a for it in its for a in it.anchors}),
            "settled": sum(st[o] for o in SETTLED), **{o: st[o] for o in SETTLED},
            "due": st["due"], "not_due": st["not_due"], "next_due": iso(min(ahead)) if ahead else None}


def _question(q: str, its: list[Item], book: Book, status: dict[str, str]) -> dict:
    ys = [(it, (book.result(it) or {}).get("y"), status[it.forecast_id] in SETTLED) for it in its if it.p is not None]
    names = [n for n in BASELINES if any(n in it.baselines for it in its)]
    return {"question": q, "name": QUESTIONS[q][0], "asks": QUESTIONS[q][1], **_counts(its, status),
            "forecast": _scores([(it.p, y, done) for it, y, done in ys]),
            "baselines": [{"name": n, "label": BASELINES[n][0], "about": BASELINES[n][1],
                           **_scores([(float(it.baselines[n]), y, done) for it, y, done in ys
                                      if it.baselines.get(n) is not None])}
                          for n in names]}


def summary(book: Book, now: datetime) -> dict:
    """Every forecast issued so far, counted: in all, and by question (all four, even one never asked yet)."""
    minute = now.replace(second=0, microsecond=0)
    if book._summary and book._summary[0] == minute:
        return book._summary[1]
    status = {it.forecast_id: book.status(it, now) for it in book.items}
    times = [it.issued_at for it in book.items]
    settled_at = [s["settled_at"] for s in book.settled.values() if s.get("settled_at")]
    out = {**_counts(book.items, status), "days": len({t.date() for t in times}),
           "first_issued": iso(min(times)) if times else None, "last_issued": iso(max(times)) if times else None,
           "last_settled": max(settled_at) if settled_at else None,
           "models": dict(Counter(it.model for it in book.items)),
           "questions": [_question(q, [it for it in book.items if it.question == q], book, status) for q in QUESTIONS]}
    book._summary = (minute, out)
    return out


# --- the list -------------------------------------------------------------------------------------------------------

def _day(x) -> str:
    t = ts(x)
    return f"{t:%-d %b %Y}" if t else "an unknown date"


def _rate(x) -> str:
    return f"{float(x):g}%" if x is not None else "an unknown rate"


def result_text(it: Item, s: dict | None, now: datetime) -> str:
    """The outcome in words, from the settlement's evidence (settle.settle)."""
    if s is None:
        return f"Due {_day(it.due)}" if it.due > now else f"Due {_day(it.due)}; being settled"
    ev, o = s.get("evidence") or {}, s["outcome"]
    if o == "void":
        return f"Cannot be settled: {ev.get('reason') or 'the record cannot say'}"
    if it.question == "q1":
        first = ev.get("first")
        if o == "happened" and first:
            return f"First official document on {_day(first.get('date'))}"
        return f"No official document by {_day(it.event.get('by'))}"
    if it.question == "q2":
        if o == "happened":
            how = ", confirmed by CBP" if ev.get("in_force_evidence") == "cbp" else ""
            return f"In force from {_day(ev.get('start'))}{how}"
        by = _day(ev.get("by") or it.event.get("by"))
        if ev.get("start"):
            return f"Not in force by {by}: its start is {_day(ev['start'])}"
        return f"Not in force by {by}: {NOT_YET.get(ev.get('stage'), 'no start set')}"
    if it.question == "q3_date":
        announced = _day(ev.get("announced") or it.event.get("announced"))
        if o == "did_not_happen":
            return f"Starts {_day(ev.get('start'))}, not later than the announced {announced}"
        if ev.get("start"):
            return f"Starts {_day(ev['start'])}, later than the announced {announced}"
        return f"No start set by {_day(it.due)}, against the announced {announced}"
    announced = _rate(ev.get("announced_rate", it.event.get("announced_rate")))
    rates = ev.get("rates") or []
    if o == "happened" and not rates:
        return f"No decision since the forecast: the announced {announced} was not imposed"
    top = _rate(max(rates)) if rates else "an unknown rate"
    return (f"Decided at {top}, below the announced {announced}" if o == "happened"
            else f"Decided at {top}, not below the announced {announced}")


def documents(it: Item, s: dict | None, data: dict | None, now: datetime) -> list[dict]:
    """The official documents to check a forecast by, newest first: the first that appeared (Q1), else up to DOCS of
    its measure's, as the record stood at the due time (now, while it is not yet due): those that set a start or a rate
    before those that only mark a stage, the newest of each first."""
    ev = (s or {}).get("evidence") or {}
    if ev.get("first"):
        return [ev["first"]]
    mid = it.measure_id or ev.get("measure_id") or next(iter(ev.get("measures") or []), None)
    m = data["by_id"].get(mid) if data and mid else None
    v = official.view(m, min(it.due, now)) if m else None
    if v is None:
        return []
    pairs = list(zip(v.docs, v.times, strict=True))
    marked = [x for x in pairs if x[0].get("stage") in official.MOVES] or pairs
    marked.sort(key=lambda x: (bool(x[0].get("starts") or x[0].get("rates")), x[1]), reverse=True)
    return [settle.document(d, t) for d, t in sorted(marked[:DOCS], key=lambda x: x[1], reverse=True)]


def public(it: Item, book: Book, data: dict | None, now: datetime) -> dict:
    s = book.result(it)
    return {"forecast_id": it.forecast_id, "question": it.question, "name": QUESTIONS[it.question][0],
            "text": it.text, "window_days": it.window_days, "issued_at": iso(it.issued_at), "due": iso(it.due),
            "p": None if it.p is None else round(it.p, 3), "word": None if it.p is None else forecast.word(it.p),
            "baselines": it.baselines, "model": it.model, "measure_id": it.measure_id, "title": it.title,
            "threads": len(it.ids), "outcome": book.status(it, now), "y": s.get("y") if s else None,
            "settled_at": s.get("settled_at") if s else None, "result": result_text(it, s, now),
            "documents": documents(it, s, data, now)}


def news(book: Book | None, data: dict | None, now: datetime, question: str | None = None, outcome: str | None = None,
         limit: int = 30, offset: int = 0) -> dict:
    """The page: the summary, and one page of the forecasts, filtered by question and outcome: the settled ones first,
    most recently due first, then the pending ones, soonest due first."""
    head = {"as_of": iso(now), "record_built_at": (data or {}).get("built_at"),
            "question": question, "outcome": outcome, "limit": limit, "offset": offset}
    if book is None:
        return {**head, "source": "none", **summary(Book([], {}), now), "total": 0, "items": []}
    status = {it.forecast_id: book.status(it, now) for it in book.items}
    sel = [it for it in book.items if (question is None or it.question == question)
           and (outcome is None or status[it.forecast_id] in OUTCOMES[outcome])]

    def order(it: Item) -> tuple:
        done, t = status[it.forecast_id] in SETTLED, it.due.timestamp()
        return (not done, -t if done else t, ORDER[it.question], it.window_days or 0, it.forecast_id)

    sel.sort(key=order)
    return {**head, "source": "log", **summary(book, now), "total": len(sel),
            "items": [public(it, book, data, now) for it in sel[offset:offset + limit]]}

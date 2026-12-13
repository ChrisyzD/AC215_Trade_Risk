"""Your measures (step 2 of docs/official-verification/PLAN_V2.md): the official US measures that concern a user's
goods, whether or not any news is about them, each with the storylines linked to it; and the user's news that no
official document stands behind. `POST /v2/official` serves it; the first page starts from it.

**Which measures.** A measure of the official record (official.py) concerns a user when one of their lanes meets it
on three things, all read from the measure's own documents public by the page's time:

- the side of the border its legal basis works on: a duty or an import rule (every basis but export controls) meets
  a lane into the US; an export-control rule meets a lane out of the US;
- the country: the measure names the lane's partner, or reaches every trading partner (`all_partners`). A lane that
  competes with imports from anywhere meets a measure on any country;
- the goods, the closest first: one of the user's HS headings is on the measure's own list (`hs4`); or on the list of
  a document it shares with other measures (`hs4_shared`); or, for a Section 232, a safeguard or an antidumping or
  countervailing case only (`WORD_BASES`), the measure's product uses the words of the user's good (`words`). A
  measure the record reads no goods for (no heading, no product: a tariff on a country, an investigation of a
  practice) is matched on the country and the legal basis alone and says so (`unstated`).

Words are matched against a product, never against a title: a title's words gave false rows (decided 2026-12-05: the
Section 338 actions "... With Respect to Motor Vehicles" matched "auto parts", and their duty list has no heading of
auto parts). A measure of another legal basis is matched on its headings or not at all. A measure that names goods,
none of them the user's, is not matched: its goods are stated; that includes a title that ends "With Respect to
Dairy". An ended measure is not listed.

**Rows.** Antidumping and countervailing cases on the same product are one row (`cases`): the case with the nearest
next date leads it, and the row carries every case's countries, documents, lanes and news.

**Two groups.** In process (proposed or decided, not in force): the nearest next official date first, then the most
recently changed. In force: the most recently changed first. "Changed" is the time of the measure's newest document.

**The news under a measure.** Every storyline in the feed that official.link ties to it (the same linker the cards
use, over the storyline's reports), the most reported first, each with its newest reports.

**Unconfirmed news.** The user's storylines about a US measure (stories.shortlist, as the news page reads them) that
link to no measure, on the thread the card shows. Their order is the news model's (news_model.py, Q1's weights at the
90-day window, fitted on the weeks before the sealed test period): a storyline whose reports state a duty rate or
have reached a formal proposal comes first, then the higher score. The score orders the list and is never returned.
Without a model file (`API_NEWS_MODEL`, seed/news_model.json) the two signals and the newest report order it.

**What happens next** (step 7 of PLAN_V2.md). Every measure in process, and every case of a row, carries Q2 as a
card shows it (`questions`, forecast.measure_questions and forecast.shown): is it in force within 8 and 12 weeks,
priced by the base rates as a card's Q2 is (step 6's model for antidumping and countervailing cases failed its test),
with where it stands (`step`: "Commerce's final determination is made, no start set") and a fact about past measures
(`said`: "131 measures have stood at this step since 2025; in 999 of their 1,298 weeks there, the measure was in
force within 12 weeks."). Where fewer than forecast.Q2_ENOUGH past measures stood there, no rate is given. A measure
in force has none.

**The page's time.** The measures are read as of the feed's newest report, as the cards are; when a live feed is
behind the record, as of the record's own time (a paused feed must not hide a new document). A saved sample keeps its
own date. Rules only: no model is called.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

from trade_risk_api import config
from trade_risk_api.v2 import forecast, landed, link_store, matching, news_model, official, stories

GOODS_RANK = {"hs4": 0, "hs4_shared": 1, "words": 2, "unstated": 3}
WORD_BASES = official.NAMED_GOODS        # s232, s201, adcvd: the legal bases whose product may be matched in words
DOCS = 6                 # documents listed on a row of several cases, as View.public lists them for one
LATEST = 3               # reports listed under a storyline
LINES = 5                # storylines listed under a measure; the rest are counted
HEADINGS = 12            # HS headings of a measure's own list that are returned; the rest are counted
SCORE_WINDOW = 90        # days: the window of Q1 the reported-only list is ordered at


@dataclass
class Match:
    """How one lane of the user meets a measure."""

    lane: matching.Lane
    goods: str                                   # hs4, hs4_shared, words, unstated
    headings: list[str] = field(default_factory=list)       # the user's headings on the measure's list

    def rank(self) -> int:
        return GOODS_RANK[self.goods]

    def public(self) -> dict:
        lane = self.lane
        return {"goods": self.goods, "headings": self.headings,
                "lane": {"good": lane.good.label, "use": lane.good.use, "origin": lane.origin, "dest": lane.dest,
                         "side": lane.side}}


_RESPECT = re.compile(r"\bwith respect to\s+(.+)$", re.I)


def goods_stated(v: official.View) -> bool:
    """Does the record read any goods for the measure: a heading, a product, a title that names goods by the measure's
    nature (official.NAMED_GOODS), or one that ends "with respect to <goods>"."""
    if v.hs4 or v.hs4_shared or v.goods or v.m.get("product"):
        return True
    about = _RESPECT.search(v.m.get("title") or "")
    return bool(about and official.words_of(about.group(1)))


def lane_match(lane: matching.Lane, v: official.View) -> Match | None:
    """How a lane meets a measure as it stood at the view's time, or None (module docstring)."""
    if v.instrument == "export_control":
        if lane.origin != "US" or lane.side == "compete":
            return None
        partner = lane.dest
    else:
        if lane.dest != "US":
            return None
        partner = lane.origin                    # None for a lane that competes with imports from anywhere
    named = bool(partner) and (v.all_partners or matching._in(partner, set(v.countries)))
    if not named and not (lane.side == "compete" and (v.all_partners or v.countries)):
        return None
    mine = {h[:4] for h in lane.good.hs if h[:4].isdigit()}
    if mine & v.hs4:
        return Match(lane, "hs4", sorted(mine & v.hs4))
    if mine & v.hs4_shared:
        return Match(lane, "hs4_shared", sorted(mine & v.hs4_shared))
    words = official.words_of(lane.good.label)
    if words and v.instrument in WORD_BASES and words <= official.words_of(v.m.get("product") or ""):
        return Match(lane, "words")
    if named and not goods_stated(v):
        return Match(lane, "unstated")
    return None


def closest(found: Iterable[Match]) -> list[Match]:
    """Matches with the closest goods first, one per good and partner."""
    out, seen = [], set()
    for m in sorted(found, key=Match.rank):
        k = (m.lane.good.label, m.lane.origin, m.lane.dest)
        if k not in seen:
            seen.add(k)
            out.append(m)
    return out


def matches(p: matching.Profile, v: official.View) -> list[Match]:
    """Every lane of the user the measure meets, the closest goods first, one per good and partner."""
    return closest(m for lane in p.lanes if (m := lane_match(lane, v)))


def clock(st: stories.Stories, data: dict | None) -> datetime | None:
    """The page's time (module docstring)."""
    built = official.ts((data or {}).get("as_of"))
    if st.now is None:
        return built
    if st.meta.get("source") == "live" and built is not None and built > st.now:
        return built
    return st.now


def _report(r: dict) -> dict:
    return {"id": r["id"], "title": r.get("title"), "source": r.get("source"), "url": r.get("url"),
            "crawl_time": str(r["crawl_time"])}


def _reports(st: stories.Stories, li: int) -> list[dict]:
    L = st.lines
    return sorted((m for e in L.lines[li] for m in L.events[e].members), key=lambda m: str(m["crawl_time"]))


_ABOUT: dict[tuple, dict[str, list[int]]] = {}
_LOCK = threading.Lock()


def about(st: stories.Stories, data: dict, as_of: datetime) -> dict[str, list[int]]:
    """Measure id -> the storylines in the feed linked to it (official.link over each storyline's reports), kept for
    the feed and the record it was computed on: every user's page asks for the same map."""
    key = (id(st), len(st.rows), data.get("built_at"), as_of.isoformat(), link_store.STORE.signature())
    with _LOCK:
        if key in _ABOUT:
            return _ABOUT[key]
    out: dict[str, list[int]] = {}
    for li in range(len(st.lines.lines)):
        reps = _reports(st, li)
        if any(official.about_us(r) for r in reps):
            for k in official.link(reps, data, as_of):
                out.setdefault(k.measure_id, []).append(li)
    with _LOCK:
        if len(_ABOUT) >= 4:
            _ABOUT.clear()
        _ABOUT[key] = out
    return out


def _line(st: stories.Stories, li: int) -> dict:
    """A storyline under a measure: what it is called, how much is written, and its newest reports."""
    reps = _reports(st, li)
    us = [r for r in reps if official.about_us(r)] or reps
    return {"storyline": st.lines.summary(li)["id"], "title": stories.topic(us) or reps[-1].get("title"),
            "reports": len(reps), "sources_n": len({r.get("source") for r in reps}),
            "first_seen": str(reps[0]["crawl_time"]), "last_seen": str(reps[-1]["crawl_time"]),
            "latest": [_report(r) for r in reversed(reps[-LATEST:])]}


def measure_item(v: official.View, ms: list[Match], lines: list[dict]) -> dict:
    """A measure on the user's goods: as it stood (View.public), how it meets their lanes, and the news about it."""
    cbp = next((d for d in reversed(v.docs) if d.get("source") == "csms"), None)
    return {**v.public(), "product": v.m.get("product"), "rates": sorted(v.rates),
            # what a model read from its documents, shown beside the rules' values and read by nothing here
            "read": official.read_shown(v),
            "headings": sorted(v.hs4)[:HEADINGS], "n_headings": len(v.hs4), "n_headings_shared": len(v.hs4_shared),
            "changed_at": v.times[-1].isoformat(),
            # CBP's own message to the trade (CSMS), when the record holds one: the duties are being collected
            "cbp": cbp and {"date": cbp.get("date"), "title": cbp.get("title"), "url": cbp.get("url")},
            "match": ms[0].public(), "also": [m.public() for m in ms[1:]],
            # decided or in force: what the news had announced beside what was decided (landed.py); None when none
            "landed": landed.of(v),
            # in process: is it in force within 8 and 12 weeks, as a count of past measures (module docstring)
            "questions": forecast.measure_questions(v, v.as_of, forecast.RATES.get()),
            "storylines": lines[:LINES], "n_storylines": len(lines), "reports": sum(x["reports"] for x in lines)}


Found = tuple[official.View, list[Match]]
KINDS = {("AD",): "antidumping duty", ("CVD",): "countervailing duty",
         ("AD", "CVD"): "antidumping and countervailing duty"}
CASE = ("measure_id", "title", "countries", "stage", "passed_at", "effective_at", "next_date", "next_date_kind",
        "next_date_label", "passed_date", "passed_date_kind", "passed_date_label", "due_date", "due_date_kind",
        "due_date_label", "due_date_note", "due_until", "n_documents")


def product_key(m: dict) -> str:
    """What makes antidumping and countervailing cases one row: their product. Empty for any other measure."""
    return " ".join((m.get("product") or "").lower().split()) if m.get("instrument") == "adcvd" else ""


def rows(found: list[Found]) -> list[list[Found]]:
    """The measures as the page lists them: antidumping and countervailing cases on the same product are one row;
    every other measure is a row of its own."""
    out: list[list[Found]] = []
    by: dict[str, list[Found]] = {}
    for f in found:
        key = product_key(f[0].m)
        if key and key in by:
            by[key].append(f)
            continue
        row = [f]
        if key:
            by[key] = row
        out.append(row)
    return out


def row_item(row: list[Found], lines_of) -> dict:
    """A row of the page: one measure (measure_item), or the cases on one product as one item. The first case leads:
    the item is that case's, with every case's countries, lanes, documents, headings, rates and news, and `cases`
    saying where each stands. `lines_of(view)` gives a measure's storylines."""
    lead, ms0 = row[0]
    if len(row) == 1:
        return {**measure_item(lead, ms0, lines_of(lead)), "cases": None}
    ms = closest(m for _, found in row for m in found)
    lines = {x["storyline"]: x for v, _ in row for x in lines_of(v)}
    item = measure_item(lead, ms, sorted(lines.values(), key=lambda x: (-x["reports"], x["storyline"])))
    docs: dict = {}
    for v, _ in row:
        for t, d in zip(v.times, v.docs, strict=True):
            docs.setdefault(d.get("doc_id") or d.get("url") or (d.get("date"), d.get("title")), (t, d))
    newest = [d for _, d in sorted(docs.values(), key=lambda x: x[0], reverse=True)]
    own = set().union(*(v.hs4 for v, _ in row))
    kinds = tuple(sorted({v.m.get("kind") for v, _ in row} - {None, ""}))
    cbp = next((d for d in newest if d.get("source") == "csms"), None)
    cases = []
    for v, _ in row:
        pub = v.public()
        cases.append({**{k: pub.get(k) for k in CASE}, "kind": v.m.get("kind"), "landed": landed.of(v),
                      "questions": forecast.measure_questions(v, v.as_of, forecast.RATES.get())})
    item.update({
        "title": f"{lead.m.get('product')} ({KINDS.get(kinds, 'antidumping or countervailing duty')})",
        "countries": sorted(set().union(*(v.countries for v, _ in row))),
        "all_partners": any(v.all_partners for v, _ in row),
        "documents": [{"date": d.get("date"), "source_label": d.get("source_label"), "title": d.get("title"),
                       "url": d.get("url"), "stage": d.get("stage")} for d in newest[:DOCS]],
        "n_documents": len(newest),
        "rates": sorted(set().union(*(v.rates for v, _ in row))),
        "read": official.read_shown([v for v, _ in row]),         # every case's, each value naming its case
        "headings": sorted(own)[:HEADINGS], "n_headings": len(own),
        "n_headings_shared": len(set().union(*(v.hs4_shared for v, _ in row)) - own),
        "changed_at": max(v.times[-1] for v, _ in row).isoformat(),
        "cbp": cbp and {"date": cbp.get("date"), "title": cbp.get("title"), "url": cbp.get("url")},
        "cases": cases})
    return item


class _Model:
    """The fitted news model (config.NEWS_MODEL_PATH), read once; None where no file is served."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model: news_model.Model | None = None
        self._read = False

    def get(self) -> news_model.Model | None:
        with self._lock:
            if not self._read:
                self._model = news_model.Model.load(config.NEWS_MODEL_PATH)
                self._read = True
            return self._model

    def reset(self) -> None:
        with self._lock:
            self._model, self._read = None, False


MODEL = _Model()


def signals(us: list[dict], as_of: datetime, model: news_model.Model | None) -> tuple[dict, float | None]:
    """What orders a reported-only storyline: whether its reports state a duty rate, whether they have reached a
    formal proposal, and the news model's score for a first official document (never shown)."""
    kind = forecast._most(us, "instrument") or "unknown"
    x = news_model.features(us, as_of, "q1", SCORE_WINDOW, {"instrument": kind})
    flags = {"rate_stated": bool(x.get("rate_stated")), "formal_proposal": bool(x.get("news_proposal"))}
    return flags, model.p("q1", x) if model else None


def unconfirmed(st: stories.Stories, data: dict, p: matching.Profile, as_of: datetime, k: int,
                model: news_model.Model | None) -> list[dict]:
    """The user's storylines about a US measure that no official measure is linked to, in the order the page lists
    them (module docstring)."""
    out = []
    for s, h, li in stories.shortlist(p, st, k):
        reps = sorted(stories.thread_of(st, li, s["id"]), key=lambda m: str(m["crawl_time"]))
        us = [r for r in reps if official.about_us(r) and official.ts(r["crawl_time"]) <= as_of]
        if not us or official.link(reps, data, as_of):
            continue
        flags, score = signals(us, as_of, model)
        out.append(({"storyline": st.lines.summary(li)["id"], "title": stories.topic(us) or reps[-1].get("title"),
                     "reports": len(reps), "sources_n": len({r.get("source") for r in reps}),
                     "first_seen": str(reps[0]["crawl_time"]), "last_seen": str(reps[-1]["crawl_time"]),
                     "signals": flags, "match": h.public(), "latest": [_report(r) for r in reversed(reps[-LATEST:])]},
                    score))
    out.sort(key=lambda x: x[0]["last_seen"], reverse=True)          # stable: the newest first among equals
    out.sort(key=lambda x: (not (x[0]["signals"]["rate_stated"] or x[0]["signals"]["formal_proposal"]),
                            -(x[1] or 0.0)))
    return [item for item, _ in out]


def listed(data: dict, p: matching.Profile, now: datetime) -> tuple[list[Found], list[Found]]:
    """The user's measures as they stood at now, in the page's two groups (in process, in force) and each group's
    order (module docstring)."""
    process, force = [], []
    for v in official._index(data, now).views:
        if v.ended:
            continue
        ms = matches(p, v)
        if ms:
            (force if v.stage == "in_force" else process).append((v, ms))
    process.sort(key=lambda x: x[0].times[-1], reverse=True)         # stable: the most recently changed among equals
    process.sort(key=lambda x: ((nxt := x[0].next_date()) is None, nxt[0] if nxt else ""))
    force.sort(key=lambda x: x[0].times[-1], reverse=True)
    return process, force


def for_user(st: stories.Stories, data: dict | None, p: matching.Profile, limit: int = 30, k: int = 60) -> dict:
    """The user's measures in two groups, and their unconfirmed news (module docstring). `source` is "none" where no
    official record is served: nothing can be said to lack an official document then, so both lists are empty."""
    now = clock(st, data)
    base = {"built_at": (data or {}).get("built_at"), "as_of": now.isoformat() if now else None,
            "news": {"source": st.meta.get("source", "seed"), "as_of": st.now.isoformat() if st.now else None,
                     "storylines": len(st.lines.lines)}}
    empty = {"total": 0, "items": []}
    none = {"total": 0, "measures": 0, "items": []}
    if not data or now is None:
        return {"source": "none", **base, "in_process": none, "in_force": none, "unconfirmed": empty}
    linked = about(st, data, now) if st.rows else {}
    process, force = listed(data, p, now)

    def lines_of(v: official.View) -> list[dict]:
        return sorted((_line(st, li) for li in linked.get(v.id, [])), key=lambda x: (-x["reports"], x["storyline"]))

    def group(found: list[Found]) -> dict:
        # a row stands where its first case does: the measures are in the group's order already
        listed = rows(found)
        return {"total": len(listed), "measures": len(found), "items": [row_item(r, lines_of) for r in listed[:limit]]}

    news = unconfirmed(st, data, p, now, k, MODEL.get()) if st.rows else []
    return {"source": "official", **base, "in_process": group(process), "in_force": group(force),
            "unconfirmed": {"total": len(news), "items": news[:limit]}}

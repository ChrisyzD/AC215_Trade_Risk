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
import random
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from trade_risk_api import config, nl, spend
from trade_risk_api.v2 import forecast, landed, matching, odds, official, playbook, storylines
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


_GROUPING = threading.Lock()


@dataclass
class Stories:
    meta: dict
    rows: list[dict]
    _lines: storylines.Storylines | None = field(default=None, repr=False)

    @functools.cached_property
    def now(self):
        """The newest report's time: the data's "now", at which a card and its official record are read."""
        return max((odds._t(r) for r in self.rows), default=None)

    @property
    def lines(self) -> storylines.Storylines:
        """The stories as storylines (interim rules until the event-clustering task's output is served)."""
        if self._lines is None:
            with _GROUPING:                  # seconds for a week of news: once, whoever asks first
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


LANE_FLOOR = 3   # storylines read for each lane before the rest compete: a lane's result must not depend on the others


def shortlist(p: matching.Profile, stories: Stories, k: int, unit: str = "storyline",
              pool: str | None = None) -> list[tuple[dict, matching.Hit, int]]:
    """One story per storyline (`unit` "event": per event) that touches the user's lanes in a direction that matters
    (docs/matching/SPEC.md). First every lane gets its LANE_FLOOR strongest storylines, so adding a product cannot
    push another lane's news out; then the rest by strength (direct before indirect, the closest goods match, then
    the newest), disruption channels capped (CHANNEL_CAP), up to k. The story is the storyline's strongest match; the
    model judges the storyline through it. The third element is the storyline's index (the event's, by unit).

    By event, a story counts for its primary event only: layer 3's fields, which recall reads, describe the article's
    main development, not the events it mentions in passing; and only a story whose fields agree with its event's
    other primary members (`Storylines.witnesses`) recalls it: a round-up whose primary mention is a diesel deal but
    whose fields are about EU car tariffs must not bring the diesel event to a car importer. `pool` "events" keeps
    the BGE events, "other" the stories without a mention (unassigned singletons)."""
    L = stories.lines
    key = (lambda sid: L.events_of[sid][0]) if unit == "event" else (lambda sid: L.of_story[sid])
    hits = [(s, h) for s in stories.rows if (h := matching.recall(p, s))]
    if unit == "event":
        hits = [(s, h) for s, h in hits if s["id"] in L.witnesses]
    if pool:
        hits = [(s, h) for s, h in hits if (L.events[L.events_of[s["id"]][0]].source == "unassigned") == (pool == "other")]
    hits.sort(key=lambda x: x[0]["crawl_time"], reverse=True)   # stable: newest first among equals
    hits.sort(key=lambda x: x[1].rank())
    out, seen, per, lane = [], set(), Counter(), Counter()

    def take(s: dict, h: matching.Hit) -> None:
        seen.add(key(s["id"]))
        per[h.channel] += 1
        out.append((s, h, key(s["id"])))

    for s, h in hits:                       # the floor for each lane
        if key(s["id"]) not in seen and lane[(h.lane.good.label, h.lane.origin, h.lane.dest)] < LANE_FLOOR and len(out) < k:
            lane[(h.lane.good.label, h.lane.origin, h.lane.dest)] += 1
            take(s, h)
    for s, h in hits:                       # then the strongest of the rest
        if len(out) >= k:
            break
        if key(s["id"]) in seen or per[h.channel] >= CHANNEL_CAP.get(h.channel, k):
            continue
        take(s, h)
    out.sort(key=lambda x: x[1].rank())
    return out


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


_INSTRUMENT = {"import_barrier": "tariffs and import limits", "trade_defence": "trade-defence duties",
               "export_barrier": "export limits", "sanctions": "sanctions", "sps_tbt": "product rules",
               "subsidy": "subsidies", "localisation_requirement": "local-content rules",
               "export_promotion": "export support"}
_DISRUPTION = {"route_or_port_closure": "route closed", "shipping_attack": "attacks on shipping",
               "output_or_export_halt": "output or exports halted", "accident_fire_outage": "accident or outage",
               "natural_disaster": "natural disaster", "strike": "strike", "shortage": "shortage",
               "congestion_delay": "congestion and delays"}
_CHOKEPOINT = {"hormuz": "Strait of Hormuz", "red_sea_bab_el_mandeb": "Red Sea and Bab el-Mandeb", "suez": "Suez Canal",
               "panama": "Panama Canal", "malacca": "Strait of Malacca", "black_sea": "Black Sea"}
SERIES_HOURS, SERIES_STEP = 48, 4


def _names(codes: list[str]) -> str:
    """Countries as `{CODE}` marks: the page writes the names (it has every country's; this service does not)."""
    codes = [c for c in codes if c != "ALL" and not (c in EU and "EU" in codes)]   # "the EU and Ireland" is the EU
    ns = [f"{{{c}}}" for c in codes]
    if not ns:
        return ""
    if len(ns) > 3:
        return f"{len(ns)} countries"
    return ns[0] if len(ns) == 1 else ", ".join(ns[:-1]) + " and " + ns[-1]


def _most(reps: list[dict], key: str) -> str | None:
    c = Counter(r.get(key) for r in reps if r.get(key) not in (None, "", "none", "other", "unknown"))
    return c.most_common(1)[0][0] if c else None


def topic(reps: list[dict], single: bool = False) -> str:
    """A storyline as a one-line title, the way an advisory is titled: the place and what happened for a disruption
    ("Strait of Hormuz: route closed"), the instrument and who applies it to whom for a policy ("Sanctions by {US} on
    {IR}"), countries as `{CODE}`. Empty when the reports do not say."""
    if not reps:
        return ""
    if Counter(r.get("category") for r in reps).most_common(1)[0][0] == "disruption":
        cp = _most(reps, "chokepoint")
        where = _CHOKEPOINT.get(cp or "") or _most(reps, "place") or ""
        # one report gives one place: say it, with the route it is near, not the strait as if the strait were hit
        place = reps[0].get("place") if single else None
        if place and cp in _CHOKEPOINT and _CHOKEPOINT[cp].lower() not in place.lower():
            where = f"{place[0].upper()}{place[1:]} (near the {_CHOKEPOINT[cp]} route)"
        what = _DISRUPTION.get(_most(reps, "disruption_type") or "", "")
        return f"{where}: {what}" if where and what else where     # no place: the report's own title says more
    name = _most(reps, "measure_name")
    instr = _most(reps, "instrument")
    pairs = Counter((tuple(sorted(r.get("implementers") or [])), tuple(sorted(r.get("affected") or []))) for r in reps
                    if r.get("implementers"))
    if not pairs:
        return name or ""
    imp, aff = pairs.most_common(1)[0][0]
    if name and len(name) <= 60:     # the measure's own name, as an advisory would title it, and who applies it
        name = f"easing or removal of {name}" if _most(reps, "direction") == "liberalising" and instr != "trade_agreement" else name
        return f"{name} ({_names(sorted(set(imp) | (set(aff) if instr == 'trade_agreement' else set())))})"
    if instr == "trade_agreement":
        agreed = _most(reps, "stage") in ("passed", "in_force")     # talks until it is agreed
        return f"{'Trade agreement' if agreed else 'Trade talks'}: {_names(sorted(set(imp) | set(aff)))}"
    who, on = _names(list(imp)), _names([a for a in aff if a not in imp])
    what = _INSTRUMENT.get(instr or "", "trade measure")
    # which way it goes is part of what it is: a request to cut a tariff must not read as a new tariff
    easing = _most(reps, "direction") == "liberalising"
    what = f"easing of {what}" if easing else what
    goods = _most(reps, "products") or ""
    goods = f": {goods}" if goods and len(goods) <= 70 and "," in goods or 0 < len(goods) <= 40 else ""
    return f"{what[0].upper()}{what[1:]} by {who}" + (f" on {on}" if on else "") + goods


def series(reps: list[dict], now: datetime) -> list[int]:
    """Reports per SERIES_STEP hours over the last SERIES_HOURS, oldest first: the storyline's pulse."""
    n = SERIES_HOURS // SERIES_STEP
    out = [0] * n
    for r in reps:
        h = (now - odds._t(r)).total_seconds() / 3600
        if 0 <= h < SERIES_HOURS:
            out[n - 1 - int(h // SERIES_STEP)] += 1
    return out


def _headline(m: dict) -> str:
    """A report's headline reduced to what a reprint keeps: its first six words, letters and digits only ("U.S." and
    "US" the same, a site's suffix after the headline gone)."""
    import re

    words = re.sub(r"[^a-z0-9 ]", "", str(m.get("title") or m["id"]).lower().replace("u.s.", "us")).split()
    return " ".join(words[:6])


def thread_of(stories: Stories, li: int, shown: str) -> list[dict]:
    """The reports of a storyline that are on the shown report's own thread: those that share its chokepoint or its
    pair of countries and instrument (its event, when it has neither). A storyline can hold more than one thing (the grouping
    is by rules); what the user is shown, counted and linked to must be the thing in front of them."""
    L = stories.lines
    reps = [m for i in L.lines[li] for m in L.events[i].members]
    me = next((m for m in reps if m["id"] == shown), None)
    if me is None:
        return reps
    keys = storylines.thread_keys(me)
    if keys:   # the reports on the same chokepoint, or the same pair of countries and instrument
        deal = ("import_barrier", "trade_agreement")   # layer 3 reads one bilateral deal as either, report by report

        def same(m: dict) -> bool:
            return bool(keys & storylines.thread_keys(m)) or (
                me.get("instrument") in deal and m.get("instrument") in deal and storylines._same_parties(me, m))
        return [m for m in reps if m["id"] == shown or same(m)]
    event = next(({x["id"] for x in L.events[i].members} for i in L.lines[li]
                  if any(x["id"] == shown for x in L.events[i].members)), {shown})
    return [m for m in reps if m["id"] in event]


def lead(reps: list[dict], stage: str | None, upcoming: str | None) -> dict:
    """The report that stands for a thread, the same for every reader. Among the reports layer 3 read in full, those
    that state the date of the coming change when there is one, at the thread's stage, naming the measure, its goods
    or the place: the one whose summary shares most with the others' (the medoid), so the thread is described by what
    its reports agree on, not by its newest headline. A thread's title and summary come from it."""
    def key(r: dict) -> tuple:
        return (r.get("label") == "relevant", bool(upcoming) and str(r.get("effective_date") or "")[:10] == upcoming,
                r.get("stage") == stage, bool(r.get("measure_name") or r.get("products") or r.get("place")))
    best = max(key(r) for r in reps)
    cands = sorted((r for r in reps if key(r) == best), key=lambda r: str(r["crawl_time"]), reverse=True)[:60]
    if len(cands) <= 2:
        return cands[0]
    toks = [storylines._tokens(r.get("summary") or r.get("title")) for r in cands]
    score = [sum(storylines._j(a, b) for b in toks) for a in toks]
    return cands[max(range(len(cands)), key=lambda i: (score[i], str(cands[i]["crawl_time"])))]


def dates(reps: list[dict], now: datetime | None) -> tuple[dict | None, dict | None]:
    """The effective dates the reports give, as two facts a reader plans by: the next one still to come, and the one
    already passed that most reports state. Each with how many reports state it; a date only one report in many gives
    is left out (it is as likely an error or another measure)."""
    full = Counter(str(r["effective_date"])[:10] for r in reps if len(str(r.get("effective_date") or "")) >= 10)
    floor = 2 if len(reps) >= 4 else 1
    today = now.date().isoformat() if now else ""
    ahead = [(n, d) for d, n in full.items() if d > today and n >= floor]
    past = [(n, d) for d, n in full.items() if d <= today and n >= floor]
    up = max(ahead)[::-1] if ahead else None
    was = max(past)[::-1] if past else None
    return (up and {"date": up[0], "reports": up[1]}), (was and {"date": was[0], "reports": was[1]})


LINKS_SHOWN = 3   # official measures a card lists; the rest are counted


def official_of(reps: list[dict], now: datetime | None) -> dict | None:
    """The official measures a thread about a US measure is about (official.link), as of the data's now: each with
    its stage, dates and documents. `links` is empty when the thread is news-only. None when the thread is not about a
    US measure (other governments' measures and disruptions are not linked) or no record is served here."""
    if now is None or not any(official.about_us(r) for r in reps):
        return None
    data = official.RECORD.get()
    if not data:
        return None
    links = official.link(reps, data, now)
    # `landed`: for a measure decided or in force, what had been announced beside what was decided (landed.py)
    # `read`: what a model read from the measure's documents, shown beside the rules' values (official.read_shown)
    return {"links": [{**k.public(), "landed": landed.of(k.view), "read": official.read_shown(k.view)}
                      for k in links[:LINKS_SHOWN]],
            "more": max(0, len(links) - LINKS_SHOWN), "record_built_at": data.get("built_at")}


def _line(stories: Stories, li: int, shown: str, days: int = 56, hit: matching.Hit | None = None,
          reps: list[dict] | None = None) -> dict:
    """What the shown report belongs to, described the same way for every reader: the reports on its thread, how many
    and from whom, where the thread stands (the official record's stage when a measure is linked, else the reports')
    and the dates its reports give, the official measures it is about, the report that stands for it, and what may
    happen next (the questions of forecast.py); as of the newest report in the data (the data's "now"). `reps`: the
    reports to describe, instead of the shown report's thread (an event's)."""
    sm = stories.lines.summary(li)
    reps = sorted(thread_of(stories, li, shown) if reps is None else reps, key=lambda m: m["crawl_time"])
    srcs = sorted({m["source"] for m in reps})
    sm.update({"reports": len(reps), "sources": srcs[:12], "sources_n": len(srcs),
               "first_seen": str(reps[0]["crawl_time"]), "last_seen": str(reps[-1]["crawl_time"])})
    now = stories.now
    # where the reports say it stands: the highest stage two reports carry (one report can be wrong); with one
    # report, its own
    pol = [r for r in reps if r.get("category") == "policy"]
    conf = odds.confirmed(pol)
    reported = next((k for k, v in odds.LADDER.items() if v == conf and k != "threatened"), None)
    if reported is None:
        reported = _most(reps, "stage")
    # where it stands: the official record decides when the thread is about a measure in it; otherwise the reports
    off = official_of(reps, now)
    best = off["links"][0] if off and off["links"] else None
    stage = best["stage"] if best else reported
    upcoming, since = dates(reps, now)
    me = lead(reps, reported, upcoming and upcoming["date"])
    sm["stage"] = stage
    sm["stage_source"] = "official" if best else "reports"
    sm["reported_stage"] = reported
    sm["official"] = off
    sm["upcoming"], sm["since"] = upcoming, since
    sm["lead"] = _public(me)
    sm["as_of"] = now.isoformat() if now else None
    others = sorted((m for m in reps if m["id"] != me["id"]), key=lambda m: m["crawl_time"], reverse=True)
    similar = [{"id": m["id"], "title": m["title"], "source": m["source"], "url": m["url"],
                "crawl_time": str(m["crawl_time"])} for m in others[:30]]
    sm["lead_label"] = me.get("label")
    # a wire story reprinted is one witness: how many different reports there are, by title
    sm["distinct"] = len({_headline(m) for m in reps})
    sm["direction"] = _most(reps, "direction")
    # what may happen next: the three questions (step 3 of docs/official-verification/PLAN.md), each with its
    # probability from the base rates and how many similar past cases came true; for a thread about a US measure only.
    # The card shows Q2 alone (PLAN_V2.md, step 1); the others are still issued and settled by forecast-live. Shown as
    # the measures page shows Q2 (forecast.shown: the step, a sentence about past measures, no rate where too few
    # stood there); what forecast-live issues and freezes is unchanged
    data = official.RECORD.get()
    rates = forecast.RATES.get()
    qs = forecast.questions(reps, data, now, rates) if off is not None and now else []
    sm["questions"] = [forecast.shown(q, rates) for q in qs]
    # only reported: how many past storylines like it got an official document within 90 days, as counts
    sm["history"] = forecast.history(qs, rates)
    # how much is being written, today against yesterday: a fact every thread has, ladder or not
    age = [(now - odds._t(r)).total_seconds() / 86400 for r in reps] if now else []
    sm["activity"] = {"last24h": sum(a <= 1 for a in age), "prev24h": sum(1 < a <= 2 for a in age),
                      "series": series(reps, now) if now else [], "step_hours": SERIES_STEP}
    sm["topic"] = topic([me], single=sm["distinct"] == 1) or topic(reps)
    # one report is not enough to act on: the only thing to check is the report
    consider = (["This rests on a single report. Look for a second source, or ask your broker or forwarder, before you act."]
                if sm["distinct"] == 1 else playbook.actions(hit, sm["questions"], stage) if hit else [])
    return {"storyline": sm, "similar": similar, "consider": consider}


# --- events ---------------------------------------------------------------------------------------------------------

UNIT = os.environ.get("API_NEWS_UNIT", "event")   # what a card is: "event" (a BGE event) or "storyline" (until MS5)
SUPPORTING_MAX = 200    # supporting articles a card lists; all are counted
ALSO_MENTIONED = 5      # events only mentioned in passing by a card's reports, listed in its detail
RELATED_SHOWN = 5       # related events an event's detail shows and its summary reads: its nearest, oldest first
TITLE_MAX = 100
TITLE_SLACK = 25
# where a description's main clause ends: what follows is circumstance or consequence (what was said, urged or called
# for is the event itself, so speech verbs are not a cut)
_CLAUSE = (", which ", ", while ", ", causing ", ", leading ", ", following ", ", after ", ", amid ", " amid ",
           ", raising ", ", prompting ", ", according to ", ", citing ", "; ", " — ", " - ")


def event_title(description: str) -> str:
    """A short title from the event's description (the representative mention), no model call: its first sentence up
    to where the main clause ends, else cut at a word before TITLE_MAX characters."""
    import re

    t = re.split(r"(?<=[a-z0-9)])\.\s", (description or "").strip(), maxsplit=1)[0].strip().rstrip(".")
    if len(t) <= TITLE_MAX + TITLE_SLACK:  # a sentence just over the limit reads better whole than cut a word short
        return t
    low = t.lower()
    cuts = [i for c in _CLAUSE if 35 <= (i := low.find(c)) <= TITLE_MAX]
    if cuts:
        return t[:min(cuts)].rstrip(" ,;")
    cut = t[:TITLE_MAX].rsplit(" ", 1)[0].rstrip(" ,;:")
    return f"{cut}…"


def distinct_titles(items: list[dict]) -> None:
    """Cards that would read the same are told apart by the day the event was first reported, then by its
    representative's source."""
    from collections import defaultdict

    def day(i: dict) -> str:
        d = str(i["storyline"]["first_seen"])[:10]
        return datetime.fromisoformat(d).strftime("%-d %b") if len(d) == 10 else d

    for fmt in (lambda i: f"{i['_title']} ({day(i)})", lambda i: f"{i['_title']} ({day(i)}, {i['storyline']['lead']['source']})"):
        groups = defaultdict(list)
        for i in items:
            groups[i["storyline"]["topic"].lower()].append(i)
        clash = [g for g in groups.values() if len(g) > 1]
        if not clash:
            return
        for g in clash:
            for i in g:
                i["storyline"]["topic"] = i["event"]["title"] = fmt(i)


def _brief(m: dict) -> dict:
    return {"id": m["id"], "title": m["title"], "source": m["source"], "url": m["url"], "crawl_time": str(m["crawl_time"])}


def _event_card(stories: Stories, ei: int, shown: str, days: int = 56, hit: matching.Hit | None = None) -> dict:
    """One event as a card, described the same way for every reader.

    The event's facts (stage, dates, official record, title) come from its primary members: layer 3 read each article
    for its main development, and for those that is this event. What it counts and lists (`reports`, sources, the
    supporting articles) is every article with a mention in it, each once. The representative article and its mention
    (`Event.lead`) name and describe it; `shown` is the article matched to this reader, which may differ.
    `storyline.id` is the card's identity (the event's id), so a reader hides or marks one event; the storyline it
    belongs to is `storyline.storyline_id`, its events `storyline.events` (oldest first)."""
    L = stories.lines
    e = L.events[ei]
    li = L.line_of[ei]
    rep, mention = e.lead()
    prim = e.primary or e.all_members
    line = _line(stories, li, rep["id"], days, hit, reps=prim)
    sm = line["storyline"]
    allm = sorted(e.all_members, key=lambda m: str(m["crawl_time"]))
    srcs = sorted({m["source"] for m in allm})
    now = stories.now
    age = [(now - odds._t(r)).total_seconds() / 86400 for r in allm] if now else []
    sm.update({"id": e.id, "storyline_id": sm["id"], "reports": len(allm), "sources": srcs[:12], "sources_n": len(srcs),
               "first_seen": str(allm[0]["crawl_time"]), "last_seen": str(allm[-1]["crawl_time"]),
               "distinct": len({_headline(m) for m in allm}), "lead": _public(rep), "lead_label": rep.get("label"),
               "activity": {"last24h": sum(a <= 1 for a in age), "prev24h": sum(1 < a <= 2 for a in age),
                            "series": series(allm, now) if now else [], "step_hours": SERIES_STEP}})
    # the title is the representative mention's own, so it says what the description says (layer 3's fields of the
    # same article can be about another of its developments); the facts below still come from layer 3
    sm["kind"] = topic([rep], single=sm["distinct"] == 1) or topic(prim)
    sm["topic"] = event_title(e.description) or sm["kind"]
    # the event's own neighbourhood, not its whole storyline: chains of links can make a storyline no reader follows
    near = L.nearest_related(ei, RELATED_SHOWN)
    sm["events_total"] = len(L.lines[li])
    sm["events"] = [L.entry(j) for j in sorted([ei, *near], key=lambda j: (odds._t(L.events[j].all_members[0]), j))]
    line["consider"] = (["This rests on a single report. Look for a second source, or ask your broker or forwarder, before you act."]
                        if sm["distinct"] == 1 else playbook.actions(hit, sm["questions"], sm["stage"]) if hit else [])
    supporting = [{**_brief(m), "primary": m["id"] in e.primary_ids} for m in reversed(allm)][:SUPPORTING_MAX]
    line["similar"] = [x for x in supporting if x["id"] != rep["id"]]
    # events the reports only mention in passing (no article has them as its main development): shown here, never
    # recalled on their own, since no article's layer-3 fields describe them
    also = Counter(j for m in allm for j in L.events_of[m["id"]][1:] if j != ei and not L.events[j].primary_ids)
    line["event"] = {
        "id": e.id, "scope": e.scope, "source": e.source, "description": e.description,
        "representative": {"article_id": rep["id"], "mention_id": (mention or {}).get("mention_id")},
        "best_match": shown, "primary": len(e.primary_ids), "secondary": len(allm) - len(e.primary_ids),
        "supporting_n": len(allm),
        "title": sm["topic"], "related": [L.events[j].id for j in near], "related_total": len(L.related_of(ei)),
        "also_mentioned": [{"event_id": L.events[j].id, "description": L.events[j].description, "reports": n,
                            "title": L.events[j].representative["title"], "url": L.events[j].representative.get("url")}
                           for j, n in also.most_common(ALSO_MENTIONED)],
        "cluster_id": e.cluster_id, "persistent": e.stored is not None,
    }
    if e.stored is not None:   # the persistent event (event-store-v1): its lifecycle and its reports before the window
        line["event"].update({
            "status": e.stored.get("status"), "lifecycle": e.stored.get("lifecycle"),
            "first_seen": e.stored.get("first_seen"), "n_articles_total": e.stored.get("n_articles_total"),
            "history_n": len(e.history),
            "history": [{"id": h.get("story_id"), "title": h.get("title"), "source": h.get("source"), "url": h.get("url"),
                         "crawl_time": str(h.get("crawl_time") or h.get("date") or "")} for h in e.history[:SUPPORTING_MAX]],
            "store_related": [{"event_id": r.get("event_id"), "type": r.get("type", "related")}
                              for r in e.stored.get("related") or []]})
    return line


# --- the tuned model ------------------------------------------------------------------------------------------------

_CACHE: dict[str, Judgment] = {}
_LOCK = threading.Lock()


def endpoint() -> str | None:
    """The tuned model's endpoint, or None when it is not configured or the machine has no Google credentials (then
    the shortlist is returned at once instead of after every call has failed)."""
    if not (config.GOOGLE_CLOUD_PROJECT and config.adc_available() and spend.left()):
        return None
    return config.RELEVANCE_ENDPOINT


def _client():
    from google import genai
    from google.genai import types

    nl._ignore_missing_key_file()   # the .env.example placeholder would break Application Default Credentials
    http = types.HttpOptions(timeout=int(config.GEMINI_TIMEOUT_S * 1000), base_url=config.RELEVANCE_BASE_URL)
    return genai.Client(vertexai=True, project=config.GOOGLE_CLOUD_PROJECT, location=config.RELEVANCE_LOCATION,
                        http_options=http)


RETRY_WAITS = (1.0, 3.0, 8.0)   # seconds before each further try of a call the model was too busy for


def _judge_one(client, system: str, msg: str) -> Judgment | None:
    key = hashlib.sha256(f"{config.RELEVANCE_ENDPOINT}\n{system}\n{msg}".encode()).hexdigest()
    with _LOCK:
        if key in _CACHE:
            return _CACHE[key]
    from google.genai import types

    out = None
    for wait in (*RETRY_WAITS, None):
        if not spend.left():
            return None
        try:
            resp = client.models.generate_content(
                model=config.RELEVANCE_ENDPOINT, contents=msg,
                config=types.GenerateContentConfig(system_instruction=system, temperature=0.0, max_output_tokens=256,
                                                   response_mime_type="application/json", response_schema=Judgment))
            spend.add(resp)
            out = Judgment.model_validate(json.loads(resp.text))
            break
        except Exception as exc:  # noqa: BLE001 - network, quota, a malformed answer
            # a busy model (429) or a server error passes in seconds: wait and ask again; anything else is not retried.
            # A story left unanswered is counted as failed and the page says so: it is never shown as "nothing found".
            busy = getattr(exc, "code", None) in (429, 500, 502, 503, 504)
            if wait is None or not busy:
                log.warning("relevance call failed: %s", exc)
                return None
            time.sleep(wait * (0.5 + random.random()))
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
                                  "stage", "chokepoint", "instrument", "implementers", "affected", "products", "direction",
                                  "hs_codes", "effective_date", "place", "disruption_type")}


def _also(p: matching.Profile, s: dict, best: matching.Hit) -> list[dict]:
    """The user's other goods and routes the report touches, besides the one it is filed under."""
    key = (best.lane.good.label, best.lane.origin, best.lane.dest)
    # only the lanes touched the same way and at least as closely: a loose match on another good is not "also"
    # a closed port or strait touches every lane through it, whatever the goods
    place = best.channel in ("route", "local_disruption")
    return [h.public() for h in matching.hits(p, s)
            if (h.lane.good.label, h.lane.origin, h.lane.dest) != key and h.channel == best.channel
            and (place or h.rank() <= best.rank())][:40 if place else 12]


def candidates(p: matching.Profile, stories: Stories, unit: str = "storyline", pool: str | None = None) -> int:
    """How many storylines (events, by unit) touch the user's lanes at all, before the shortlist's cap."""
    return len({s["id"] for s, _, _ in shortlist(p, stories, 10**9, unit, pool)}) if unit == "event" else \
        len({stories.lines.of_story[s["id"]] for s in stories.rows if matching.recall(p, s)})


OTHER_SHARE = 3    # by event, the stories without a mention get a shortlist of k // OTHER_SHARE of their own


def for_user(stories: Stories, p: matching.Profile, limit: int, k: int, show_none: bool = False,
             unit: str | None = None) -> dict:
    """The news for one user. By storyline (until milestone 5), one card per storyline. By event (`unit` "event",
    the default): one card per BGE event in `items`, and the stories no event holds (unassigned singletons) in
    `others`, "other relevant news", each list shortlisted, judged and ranked the same way.

    Event cards need a served membership. Without one (no grouping published yet, or none ever readable) every story
    is unassigned, so by event every card would be "other relevant news"; the default unit then falls back to one card
    per storyline, and `unit` in the answer says which was used. An explicit `unit` is kept as given."""
    if unit is None:
        unit = "storyline" if UNIT == "event" and stories.lines.grouping.get("method") == "none" else UNIT
    by_event = unit == "event"
    cands = shortlist(p, stories, k, unit, "events" if by_event else None)
    other = shortlist(p, stories, max(1, k // OTHER_SHARE), unit, "other") if by_event else []
    u = card_user(p)
    base = {"days": stories.meta.get("days", []), "stories": len(stories.rows), "checked": len(cands),
            "candidates": candidates(p, stories, unit, "events" if by_event else None),
            "guideline": stories.meta.get("guideline"), "source": stories.meta.get("source", "seed"),
            "as_of": stories.now.isoformat() if stories.now else None, "unit": unit}
    if by_event:
        base.update({"others_checked": len(other), "others_candidates": candidates(p, stories, unit, "other")})
    ep = endpoint()
    system = stories.meta.get("student_system", "")

    def card(r: dict, h: matching.Hit, key: int) -> dict:
        """The card's description: of the event (by event), or of the shown report's thread in its storyline."""
        return _event_card(stories, key, r["id"], p.horizon_days, h) if by_event else _line(stories, key, r["id"], p.horizon_days, h)

    def second(s: dict, key: int) -> dict | None:
        """A second report to judge the card through: the event's representative (by event), or the first report of
        the storyline's largest event; one off-topic headline must not hide the whole card."""
        if by_event:
            r = stories.lines.events[key].representative
            return r if r["id"] != s["id"] else None
        return _second(stories, key, s["id"])

    def rules(note: str | None = None) -> dict:
        def items(cs: list) -> list[dict]:
            return [{**_public(s), "relevance": None, "urgency": None, "touches": "", "why": "", "match": h.public(),
                     "also": _also(p, s, h), **card(s, h, key)} for s, h, key in cs[:limit]]
        out = {**base, "method": "rules", "model": None, "note": note, "items": items(cands)}
        return _titled({**out, "others": items(other)}) if by_event else out

    if not ep or not (cands or other) or not system:
        return rules()
    pools = [cands, other]
    asks = [(g, j, s) for g, cs in enumerate(pools) for j, (s, _, _) in enumerate(cs)]
    asks += [(g, j, r) for g, cs in enumerate(pools) for j, (s, _, key) in enumerate(cs) if (r := second(s, key))]
    answers = judge(system, [user_message(u, r["card"]) for _, _, r in asks])
    if all(a is None for a in answers):
        return rules("the relevance model did not answer; showing the matched stories")
    best: dict[tuple[int, int], tuple[Judgment, dict]] = {}
    for (g, j, r), a in zip(asks, answers):
        if a is not None and ((g, j) not in best or _better(a, best[(g, j)][0])):
            best[(g, j)] = (a, r)
    results = []
    for g, cs in enumerate(pools):
        items, failed, aside = [], 0, []
        for j, (s, h, key) in enumerate(cs):
            if (g, j) not in best:
                failed += 1
                continue
            a, r = best[(g, j)]
            # a strait on the sea route between the two countries of a lane is decided by the route, not by how the
            # model read the goods: the same trade typed two ways must not gain or lose a closed strait
            if a.relevance == "none" and h.channel == "route":
                a = a.model_copy(update={"relevance": h.relevance, "why": ""})
            if a.relevance == "none" and not show_none:
                aside.append(h.public()["lane"])
                continue
            # by event the card stays on the article matched to the reader; by storyline, on the one judged
            shown = s if by_event else r
            line = card(shown, h, key)
            # one report that layer 3 itself was not sure is about trade (commentary, a round-up): not an update
            if line["storyline"]["distinct"] == 1 and line["storyline"]["lead_label"] != "relevant" and not show_none:
                aside.append(h.public()["lane"])
                continue
            items.append({**_public(shown), **a.model_dump(), "match": h.public(), "also": _also(p, shown, h),
                          "_rank": h.rank(), **line})
        items.sort(key=lambda x: (x["relevance"] != "direct", URGENCY_RANK[x["urgency"]], x.pop("_rank")))
        results.append((items, failed, aside))
    (items, failed, aside), (oitems, _, _) = results
    out = {**base, "method": "tuned", "model": ep, "failed": failed, "items": items[:limit],
           "set_aside": len(cands) - failed - len(items), "aside": aside}
    return _titled({**out, "others": oitems[:limit]}) if by_event else out


def _titled(out: dict) -> dict:
    """Event cards that would read the same, told apart (`distinct_titles`), within the feed and within other news."""
    for key in ("items", "others"):
        for i in out[key]:
            i["_title"] = i["storyline"]["topic"]
        distinct_titles(out[key])
        for i in out[key]:
            i.pop("_title")
    return out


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

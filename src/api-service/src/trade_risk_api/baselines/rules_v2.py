"""Archived baseline: the rule-based same-event grouping the API served through milestone 4 (`interim_l3_rules_v2`).

Moved here unchanged from `trade_risk_api/v2/storylines.py` when same-event membership moved to the event-clustering
task's pre-trained BGE output (milestone 5). No serving module imports it; it stays for side-by-side evaluation
(scripts/storylines_eval.py), for the offline replay that base rates and odds were fitted on (v2/replay.py,
scripts/base_rates.py, scripts/odds_train.py), and as a rollback reference.

Original description follows.

Interim storylines: stories grouped into events, and events at different stages of one development linked.

A stand-in until the event-clustering task's output is served (docs/event-protocol on feat/event-dataset). It writes
the same two things that task does, under the same names, so its output can replace this with no other change:

- assignments (`STUDENT_ASSIGNMENTS`): each mention to a `canonical_event_id`, "ev-" + the first 12 hex digits of the
  SHA-256 of its sorted member ids. Here one story is one mention, `<story id>:m00`; layer 3 gives one measure per story.
- relations (`REFERENCE_RELATIONS` style): `RELATED_EVENT` between events that are different stages of one development.

A storyline is a connected component of RELATED_EVENT links: what the user follows.

Two measures, because they answer two questions. "Is this the same event" is strict and asks for shared words: two
outlets on one happening. "Is this the same storyline" does not: a tanker struck, the strikes that followed and the
oil price they moved share no words, but layer 3 read each article and named the same chokepoint. So events are
also linked into a storyline on what layer 3 extracted (`thread`): the same chokepoint, or the same pair of countries
under the same instrument with goods that agree, within THREAD_WINDOW of the thread's last report.

The rule, applied in crawl order (so it runs online, batch by batch): a story joins an earlier event within 14 days
when they are compatible (same kind; policy: overlapping implementers and affected countries, the same instrument
unless one is unknown; disruption: the same chokepoint or a shared country) and their titles or layer-3 summaries
share enough words; at the same stage it is the same event, at another stage a related one.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from trade_risk_api.v2.data import words

WINDOW = timedelta(days=14)
THREAD_WINDOW = timedelta(days=3)   # a thread goes quiet: a later report on the same key starts a new storyline
THREAD_LOOKBACK = 8                 # reports of a thread a new one is compared with
_NO_INSTRUMENT = (None, "", "unknown", "other")
# Layer 3 extracts fields only from the stories it calls relevant; a borderline report of the same crisis has none.
# For those, the chokepoint is read from its name in the title, else the summary (layer 3's vocabulary).
_CHOKEPOINT_NAMES = {
    "hormuz": ("strait of hormuz", "hormuz"),
    "red_sea_bab_el_mandeb": ("bab el-mandeb", "bab al-mandeb", "bab el mandeb", "bab al-mandab", "bab-el-mandeb", "red sea"),
    "suez": ("suez canal", "suez"),
    "panama": ("panama canal",),
    "malacca": ("strait of malacca", "malacca strait", "malacca"),
    "black_sea": ("black sea",),
}
TITLE_J = 0.3
SUMMARY_J = 0.35
METHOD = "interim_l3_rules_v2"
_GENERIC = set(words("says said new report reports update news amid after over week day year us u s trade "
                     "tariff tariffs deal talks"))


def _tokens(text: str | None) -> frozenset[str]:
    return frozenset(w for w in words(text or "") if w not in _GENERIC and len(w) > 2)


def _j(a: frozenset, b: frozenset) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _t(s: dict) -> datetime:
    return datetime.fromisoformat(str(s["crawl_time"]).replace("Z", "+00:00"))


def _meets(a: set, b: set) -> bool:
    return not a or not b or bool(a & b) or "ALL" in a or "ALL" in b


def _same_parties(a: dict, b: dict) -> bool:
    ia, ib = set(a.get("implementers") or []), set(b.get("implementers") or [])
    aa, ab = set(a.get("affected") or []), set(b.get("affected") or [])
    return bool(ia) and ia == ib and aa == ab


def compatible(a: dict, b: dict) -> bool:
    if a["category"] != b["category"]:
        return False
    if a["category"] == "disruption":
        ca, cb = a.get("chokepoint"), b.get("chokepoint")
        if ca and cb:
            return ca == cb
        return bool(set(a.get("disruption_countries") or []) & set(b.get("disruption_countries") or []))
    ia, ib = a.get("instrument"), b.get("instrument")
    if ia and ib and ia != ib and "unknown" not in (ia, ib) and "other" not in (ia, ib) and not _same_parties(a, b):
        return False   # layer 3 calls one bilateral deal an import barrier in one report, an agreement in the next
    return (_meets(set(a.get("implementers") or []), set(b.get("implementers") or []))
            and _meets(set(a.get("affected") or []), set(b.get("affected") or [])))


def same_goods(a: dict, b: dict) -> bool:
    """The goods do not contradict: a shared HS chapter, product word or sector, or one side names no goods."""
    ha, hb = {c[:2] for c in a.get("hs_codes") or []}, {c[:2] for c in b.get("hs_codes") or []}
    pa, pb = _tokens(a.get("products")), _tokens(b.get("products"))
    sa = set(a.get("sectors") or []) - {"all_goods", "other"}
    sb = set(b.get("sectors") or []) - {"all_goods", "other"}
    if a["category"] == "disruption":
        return True
    if (ha and hb and ha & hb) or (pa and pb and pa & pb) or (sa and sb and sa & sb):
        return True
    return not (ha or pa or sa) or not (hb or pb or sb)


def _names(a: dict, b: dict) -> float:
    return _j(_tokens(a.get("measure_name")), _tokens(b.get("measure_name")))


def similar(a: dict, b: dict) -> bool:
    """Same dedupe key; or titles (at least 3 shared words) or layer-3 summaries (4) alike with goods that agree."""
    if a.get("dkey") and a.get("dkey") == b.get("dkey"):
        return True
    if not same_goods(a, b):
        return False
    ta, tb = _tokens(a["title"]), _tokens(b["title"])
    sa, sb = _tokens(a.get("summary")), _tokens(b.get("summary"))
    if (_j(ta, tb) >= TITLE_J and len(ta & tb) >= 3) or (_j(sa, sb) >= SUMMARY_J and len(sa & sb) >= 4):
        return True
    if _names(a, b) >= 0.5:
        return True
    # the same parties at the same stage within three days: fewer shared words are enough
    near = abs(_t(a) - _t(b)) <= timedelta(days=3) and _stage(a) is not None and _stage(a) == _stage(b)
    return near and _same_parties(a, b) and (len(ta & tb) >= 2 or len(sa & sb) >= 3)


def linked(a: dict, b: dict) -> bool:
    """Stricter, for two stages of one development: same instrument (when both are read), and titles or measure
    names clearly alike. A loose link here would merge unrelated measures between the same countries."""
    ia, ib = a.get("instrument"), b.get("instrument")
    if ia and ib and ia != ib and not _same_parties(a, b):
        return False
    ta, tb = _tokens(a["title"]), _tokens(b["title"])
    return (_j(ta, tb) >= 0.4 and len(ta & tb) >= 3) or _names(a, b) >= 0.5


def _pairs(s: dict) -> set[frozenset[str]]:
    """Who acts on whom, either way round: a tariff and the retaliation against it are one pair."""
    return {frozenset((i, a)) for i in s.get("implementers") or [] for a in s.get("affected") or []
            if i != a and "ALL" not in (i, a)}


def _named_goods(s: dict) -> bool:
    return bool(s.get("hs_codes") or _tokens(s.get("products")) or set(s.get("sectors") or []) - {"all_goods", "other"})


def _named_chokepoint(s: dict) -> str | None:
    """The one chokepoint a text names; none when it names two (a report on several straits would bridge them)."""
    for text in (s.get("title"), s.get("summary")):
        low = (text or "").lower()
        found = {cp for cp, names in _CHOKEPOINT_NAMES.items() if any(n in low for n in names)}
        if found:
            return next(iter(found)) if len(found) == 1 else None
    return None


def thread_keys(s: dict) -> set[tuple]:
    """What a story can share a storyline on: layer 3's fields, and for a disruption without them the chokepoint
    its text names."""
    if s["category"] == "disruption":
        cp = s.get("chokepoint")
        if cp in (None, "", "none", "other"):
            cp = _named_chokepoint(s)
        return {("cp", cp)} if cp else set()
    pairs = _pairs(s)
    if s.get("instrument") in _NO_INSTRUMENT or len(pairs) != 1:
        return set()   # a report on several pairs of countries (a round-up, a summit) would bridge their storylines
    return {("pp", p, s["instrument"]) for p in pairs}


def thread(a: dict, b: dict) -> bool:
    """Two stories on one key belong to one storyline: always for a chokepoint; for a policy pair when their goods
    agree (both name goods that overlap, or neither names any: a general tariff dispute)."""
    if a["category"] == "disruption":
        return True
    return same_goods(a, b) and _named_goods(a) == _named_goods(b)


def _stage(s: dict) -> str | None:
    st = s.get("stage")
    return None if st in (None, "unknown", "ongoing") else st


@dataclass
class Event:
    members: list[dict] = field(default_factory=list)

    @property
    def id(self) -> str:
        return "ev-" + hashlib.sha256("\n".join(sorted(f"{m['id']}:m00" for m in self.members)).encode()).hexdigest()[:12]

    @property
    def stage(self) -> str | None:
        return next((_stage(m) for m in reversed(self.members) if _stage(m)), None)


@dataclass
class Storylines:
    events: list[Event]
    related: list[tuple[int, int]]          # indices into events
    of_story: dict[str, int]                # story id -> storyline index
    lines: list[list[int]]                  # storyline -> event indices, oldest first

    def assignments(self, run_id: str) -> list[dict]:
        """STUDENT_ASSIGNMENTS rows (docs/event-protocol/CONTRACTS_v1.md, section 4)."""
        return [{"run_id": run_id, "extraction_run_id": None, "model_mention_id": f"{m['id']}:m00",
                 "article_id": m["id"], "canonical_event_id": e.id, "supporting_chunk_ids": [], "method": METHOD,
                 "decision_source": "rule", "model_name": None, "model_version": None, "prompt_version": None,
                 "config_fingerprint": f"title_j={TITLE_J};summary_j={SUMMARY_J};window_days={WINDOW.days}",
                 "confidence": None, "decided_at_stream_time": str(m["crawl_time"])}
                for e in self.events for m in e.members]

    def relations(self) -> list[dict]:
        return [{"event_a": self.events[a].id, "event_b": self.events[b].id, "relation": "RELATED_EVENT",
                 "decision_source": "rule", "status": "silver"} for a, b in self.related]

    def summary(self, i: int) -> dict:
        """One storyline for the user: its events oldest first with their stage, its size and time span."""
        evs = [self.events[j] for j in self.lines[i]]
        ms = sorted((m for e in evs for m in e.members), key=_t)
        ladder = []
        for e in sorted(evs, key=lambda e: _t(e.members[0])):
            ladder.append({"event_id": e.id, "stage": e.stage, "first_seen": str(e.members[0]["crawl_time"]),
                           "reports": len(e.members), "title": e.members[0]["title"]})
        return {"id": "sl-" + hashlib.sha256("\n".join(sorted(e.id for e in evs)).encode()).hexdigest()[:12],
                "reports": len(ms), "events": ladder, "first_seen": str(ms[0]["crawl_time"]),
                "last_seen": str(ms[-1]["crawl_time"]), "sources": sorted({m["source"] for m in ms})[:12],
                "sources_n": len({m["source"] for m in ms})}


def _keys(s: dict) -> set[str]:
    """The blocks a story is compared within: who implements (policy), where it happens (disruption). A story with
    neither is compared only with others like it."""
    if s["category"] == "disruption":
        ks = {f"d:{c}" for c in s.get("disruption_countries") or []}
        if s.get("chokepoint"):
            ks.add(f"cp:{s['chokepoint']}")
        return ks or {"d:*"}
    return {f"p:{c}" for c in s.get("implementers") or []} or {"p:*"}


def build(rows: list[dict]) -> Storylines:
    events: list[Event] = []
    related: set[tuple[int, int]] = set()
    index: dict[str, list[int]] = {}      # block -> events with a member in it: space for time
    threads: dict[tuple, list[tuple[dict, int]]] = {}   # thread key -> its recent reports and their events
    for s in sorted(rows, key=_t):
        t = _t(s)
        same, rel = None, set()
        cands = sorted({i for k in _keys(s) for i in index.get(k, ())}, reverse=True)
        for i in cands:
            e = events[i]
            if t - _t(e.members[-1]) > WINDOW:
                continue
            # alike with two of the event's recent reports (one when it has fewer than three), so a chain of
            # pairwise likenesses cannot drift from one measure to another
            need = 1 if len(e.members) < 3 else 2
            if sum(compatible(s, m) and similar(s, m) for m in e.members[-20:]) < need:
                continue
            if _stage(s) is None or e.stage is None or _stage(s) == e.stage:
                if same is None:
                    same = i       # the newest matching event at this stage; older same-stage matches are left
            elif any(compatible(s, m) and linked(s, m) for m in e.members[:5] + e.members[-5:]):
                rel.add(i)        # another stage of the same development
        if same is None:
            events.append(Event([s]))
            same = len(events) - 1
        else:
            events[same].members.append(s)
        for k in _keys(s):
            if not index.setdefault(k, []) or index[k][-1] != same:
                if same not in index[k][-8:]:
                    index[k].append(same)
        for k in thread_keys(s):
            recent = threads.setdefault(k, [])
            rel |= {i for m, i in recent if t - _t(m) <= THREAD_WINDOW and thread(s, m)}
            recent.append((s, same))
            del recent[:-THREAD_LOOKBACK]
        related |= {(min(i, same), max(i, same)) for i in rel if i != same}
    # storylines: connected components over RELATED_EVENT
    parent = list(range(len(events)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in related:
        parent[find(a)] = find(b)
    comps: dict[int, list[int]] = {}
    for i in range(len(events)):
        comps.setdefault(find(i), []).append(i)
    lines = sorted(comps.values(), key=lambda c: _t(events[c[0]].members[0]))
    of_story = {m["id"]: li for li, c in enumerate(lines) for i in c for m in events[i].members}
    return Storylines(events=events, related=sorted(related), of_story=of_story, lines=lines)

"""Storylines: stories grouped into events by the event-clustering task's pre-trained BGE, and related events linked.

Two decisions, made by two different things:

- **Same event** (membership): the event-clustering job (`bge-pretrained`) clusters the extractor's mention
  descriptions; v2/membership.py serves the result as `event-membership-v1`. An event is one BGE cluster restricted to
  the served stories; its members are the stories with at least one mention in it. Policy and disruption alike.
- **Related events** (relations): the milestone-4 relation rules in v2/relations.py, on layer 3's article fields.
  BGE produces no relations. A storyline is a connected component of RELATED_EVENT links: what the user follows.

An article can mention several events. All its memberships are kept (`Event.all_members`, `Storylines.events_of`,
`Storylines.storylines_of`); its **primary** membership is the event of its `mention_index` 0 (the extractor orders
mentions primary first, then by salience). The primary one is what the existing consumers use: `of_story` (one
storyline per story, for the shortlist and Live), and the relation rules, because layer 3's fields describe the
article's main development, so they must not link a secondary event. Two events are never joined just because one
article mentions both: a round-up would chain unrelated measures.

Counting is by unique article: within a storyline `Event.members` lists each story once (in its primary event when
that is in the storyline, else in the earliest event holding it), so consumers that concatenate members count each
report once. The event ladder counts every member (`all_members`).

A story without a mention (not extracted, no events found, or newer than the snapshot) is a single-story event with
`source` "unassigned"; the relation rules can still link it into a storyline. Rules never decide membership: with no
membership file every story is unassigned, and `grouping` says so. The rule grouping served until milestone 5 is
archived in trade_risk_api/baselines/rules_v2.py.

Relations (`relations_r1` in RELATIONS; see `_relations`): BGE owns identity, so the milestone-4 rules only link
events, never merge them, and a gated link must join *different stages* of one development. For each story in crawl
order, at its primary event, the candidate events in its blocks (`relations._keys`) whose newest primary member is
within WINDOW are scanned with the milestone-4 gate: `compatible` and `similar` with at least one of the candidate's
last CANDIDATES primary members (two once the candidate has three or more). A candidate that passes, whose newest
known stage differs from the story's, and that is `compatible` and `linked` with one of its first or last EDGE primary
members, is a related event. A candidate at the same stage, or when either stage is unknown, is left alone (whether
it is the same event is BGE's decision). Thread links (the same chokepoint,
or one pair of countries under one instrument with goods that agree, within THREAD_WINDOW) are kept as in the
milestone-4 rules. Only stories whose layer-3 fields agree with most of their event's primary members take part
(`witnesses`): on 2026-10-12 one round-up otherwise joined the EU-China hybrid car deal to the Russian diesel
storyline. The gate changes links only, never membership.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass, field

from trade_risk_api.v2 import membership as membership_
from trade_risk_api.v2.relations import (  # noqa: F401  (thread_keys, _same_parties, _tokens, _j: read by stories.py)
    THREAD_LOOKBACK, THREAD_WINDOW, WINDOW, _j, _keys, _same_parties, _stage, _t, _tokens, compatible, linked,
    similar, thread, thread_keys)

METHOD = "bge-pretrained"
RELATIONS = "interim_l3_rules_v2:relations_r1+witness_majority"
CANDIDATES = 20     # a candidate's recent primary members the gate is voted on
EDGE = 5            # its first and last members a cross-stage link is checked against


@dataclass
class Event:
    id: str
    scope: str
    source: str                                            # "bge" or "unassigned"
    all_members: list[dict] = field(default_factory=list)  # every story with a mention in it, crawl order
    primary_ids: set[str] = field(default_factory=set)     # ... those for which it is the primary event
    members: list[dict] = field(default_factory=list)      # all_members, each story once per storyline (counting)
    mentions: dict[str, list[dict]] = field(default_factory=dict)   # story id -> its mentions in this event
    cluster_id: str | None = None                          # the snapshot's cluster (id is the persistent one when known)
    stored: dict | None = None                             # its event-store-v1 row: lifecycle, related
    history: list[dict] = field(default_factory=list)      # its members before the window (event-store-v1), newest first
    trusted: set[str] = field(default_factory=set, repr=False)   # the grouping's witnesses (shared by all events)

    @property
    def secondary(self) -> list[dict]:
        return [m for m in self.all_members if m["id"] not in self.primary_ids]

    @property
    def primary(self) -> list[dict]:
        return [m for m in self.all_members if m["id"] in self.primary_ids]

    @property
    def stage(self) -> str | None:
        """The newest known stage among its primary members; among all members when they give none."""
        for ms in (self.primary, self.all_members):
            st = next((_stage(m) for m in reversed(ms) if _stage(m)), None)
            if st:
                return st
        return None

    @property
    def representative(self) -> dict:
        """The report that stands for the event (`lead`)."""
        return self.lead()[0]

    def lead(self) -> tuple[dict, dict | None]:
        """The event's representative article and mention, the same for every reader. Among its primary members (all
        members when it has none), those whose layer-3 fields agree with the event's (`witnesses`) when there are any,
        so the card's title (from layer 3) and description (from the mention) speak of one thing: those layer 3 kept
        as relevant, then a mention that reports what happened
        (modality `actual`), then the most salient; among those, the mention whose description shares most words with
        the others' (the medoid), so the event is described by what its reports agree on. The mention is None for an
        unassigned story. Computed once, after the grouping is built."""
        if "_lead" in self.__dict__:
            return self.__dict__["_lead"]
        self.__dict__["_lead"] = out = self._choose()
        return out

    def _choose(self) -> tuple[dict, dict | None]:
        pool = self.primary or self.all_members
        pool = [s for s in pool if s["id"] in self.trusted] or pool
        cands = [(s, m) for s in pool for m in self.mentions.get(s["id"], ())[:1]] or [(s, None) for s in pool]

        def key(c: tuple[dict, dict | None]) -> tuple:
            s, m = c
            return (s.get("label") == "relevant", bool(m) and m.get("modality") == "actual",
                    (m or {}).get("salience_score") or 0)
        best = max(key(c) for c in cands)
        top = sorted((c for c in cands if key(c) == best), key=lambda c: str(c[0]["crawl_time"]), reverse=True)[:60]
        if len(top) <= 2:
            return top[0]
        toks = [_tokens((m or {}).get("description") or s.get("summary") or s.get("title")) for s, m in top]
        score = [sum(_j(a, b) for b in toks) for a in toks]
        return top[max(range(len(top)), key=lambda i: (score[i], str(top[i][0]["crawl_time"])))]

    @property
    def description(self) -> str:
        """What happened, in one sentence: the representative mention's description (the article's summary for an
        unassigned story)."""
        s, m = self.lead()
        return (m or {}).get("description") or s.get("summary") or s.get("title") or ""


@dataclass
class Storylines:
    events: list[Event]
    related: list[tuple[int, int]]          # indices into events
    of_story: dict[str, int]                # story id -> its primary storyline
    lines: list[list[int]]                  # storyline -> event indices, oldest first
    events_of: dict[str, list[int]] = field(default_factory=dict)       # story id -> all its events, primary first
    storylines_of: dict[str, list[int]] = field(default_factory=dict)   # story id -> all its storylines, primary first
    grouping: dict = field(default_factory=dict)                         # method, membership status and coverage
    line_of: dict[int, int] = field(default_factory=dict)                # event -> its storyline
    witnesses: set[str] = field(default_factory=set)                     # stories whose fields speak for their event

    def line_id(self, i: int) -> str:
        """Storyline i's id: from its events' ids, so the same events make the same id."""
        return "sl-" + hashlib.sha256("\n".join(sorted(self.events[j].id for j in self.lines[i])).encode()).hexdigest()[:12]

    def find_event(self, event_id: str) -> int | None:
        """The event with this id, in the stories served now."""
        if "_eids" not in self.__dict__:
            self.__dict__["_eids"] = {e.id: i for i, e in enumerate(self.events)}
        return self.__dict__["_eids"].get(event_id)

    def nearest_related(self, i: int, k: int = 5) -> list[int]:
        """At most k of the events linked to event i directly, oldest first: those sharing most articles with it, then
        the largest, then the closest in time. A storyline can grow by chains of links into something no reader
        follows; what an event's detail shows (and its summary reads) is its own neighbourhood."""
        me = self.events[i]
        mine = {m["id"] for m in me.all_members}
        t0 = _t(me.all_members[0])

        def score(j: int) -> tuple:
            e = self.events[j]
            return (-len(mine & {m["id"] for m in e.all_members}), -len(e.all_members),
                    abs((_t(e.all_members[0]) - t0).total_seconds()), j)
        best = sorted(self.related_of(i), key=score)[:k]
        return sorted(best, key=lambda j: (_t(self.events[j].all_members[0]), j))

    def entry(self, j: int) -> dict:
        """One event as a storyline lists it."""
        e = self.events[j]
        rep = e.representative
        return {"event_id": e.id, "stage": e.stage, "first_seen": str(e.all_members[0]["crawl_time"]),
                "last_seen": str(e.all_members[-1]["crawl_time"]), "reports": len(e.all_members),
                "title": rep["title"], "url": rep.get("url"), "description": e.description, "scope": e.scope,
                "source": e.source}

    def related_of(self, i: int) -> list[int]:
        """The events linked to event i directly (RELATED_EVENT), oldest first."""
        out = {b if a == i else a for a, b in self.related if i in (a, b)}
        return sorted(out, key=lambda j: (_t(self.events[j].all_members[0]), j))

    def summary(self, i: int) -> dict:
        """One storyline for the user: its events oldest first with their stage, its size and time span. Reports and
        sources count unique articles."""
        evs = [self.events[j] for j in self.lines[i]]
        ms = sorted({m["id"]: m for e in evs for m in e.all_members}.values(), key=_t)
        ladder = []
        for j in sorted(self.lines[i], key=lambda j: _t(self.events[j].all_members[0])):
            ladder.append(self.entry(j))
        return {"id": self.line_id(i),
                "reports": len(ms), "events": ladder, "first_seen": str(ms[0]["crawl_time"]),
                "last_seen": str(ms[-1]["crawl_time"]), "sources": sorted({m["source"] for m in ms})[:12],
                "sources_n": len({m["source"] for m in ms})}


def _unassigned_id(story_id: str) -> str:
    return "ev-u-" + hashlib.sha256(story_id.encode()).hexdigest()[:12]


def _events(rows: list[dict], m: membership_.Membership | None) -> tuple[list[Event], dict[str, list[int]]]:
    """Events from the membership, in crawl order of their first member; every story in at least one."""
    events: list[Event] = []
    by_cluster: dict[str, int] = {}
    store = m.events if m else None
    events_of: dict[str, list[int]] = {}
    for s in rows:
        mentions = m.by_story.get(s["id"], ()) if m else ()
        clusters = list(dict.fromkeys(x["cluster_id"] for x in mentions))   # primary first: mention_index order
        if not clusters:
            events.append(Event(id=_unassigned_id(s["id"]), scope=s["category"], source="unassigned",
                                all_members=[s], primary_ids={s["id"]}))
            events_of[s["id"]] = [len(events) - 1]
            continue
        mine = []
        for c in clusters:
            if c not in by_cluster:
                by_cluster[c] = len(events)
                scope = next(x["scope"] for x in mentions if x["cluster_id"] == c)
                pid = store.by_cluster.get((scope, c)) if store else None     # the persistent id, when published
                events.append(Event(id=pid or c, scope=s["category"], source="bge", cluster_id=c,
                                    stored=store.events.get(pid) if pid else None,
                                    history=store.history.get(pid, []) if pid else []))
            i = by_cluster[c]
            events[i].all_members.append(s)
            events[i].mentions[s["id"]] = [x for x in mentions if x["cluster_id"] == c]
            mine.append(i)
        events[mine[0]].primary_ids.add(s["id"])
        events_of[s["id"]] = mine
    return events, events_of


def witnesses(rows: list[dict], events: list[Event], events_of: dict[str, list[int]]) -> set[str]:
    """The stories whose layer-3 fields may speak for their primary event when events are linked.

    BGE reads a mention; layer 3 reads the article. In a round-up the two can disagree: a markets report whose primary
    mention is the diesel deal can carry layer-3 fields about an EU-China tariff, and through that tariff's thread it
    would join the two storylines. So a story links its event only when its fields are `compatible` with at least
    half of the event's other primary members (always for an unassigned story or an event of at most two primary
    members). The others stay members of their events; they only create no link."""
    out = set()
    for s in rows:
        e = events[events_of[s["id"]][0]]
        others = [x for x in e.primary if x["id"] != s["id"]]
        if e.source == "unassigned" or len(others) < 2 or 2 * sum(compatible(s, x) for x in others) >= len(others):
            out.add(s["id"])
    return out


def _relations(rows: list[dict], events: list[Event], events_of: dict[str, list[int]],
               ok: set[str]) -> set[tuple[int, int]]:
    """RELATED_EVENT pairs from the relation rules, on primary memberships, in crawl order (`relations_r1`: cross-stage
    and thread links only, as described in the module docstring), with the stories that may speak for their event
    (`ok`, from `witnesses`)."""
    rows = [s for s in rows if s["id"] in ok]
    related: set[tuple[int, int]] = set()
    seen: dict[int, list[dict]] = {}                      # event -> its primary members so far
    index: dict[str, list[int]] = {}                      # block -> events with a primary member in it
    threads: dict[tuple, list[tuple[dict, int]]] = {}     # thread key -> its recent reports and their events
    for s in rows:
        t, me = _t(s), events_of[s["id"]][0]
        rel = set()
        for i in sorted({i for k in _keys(s) for i in index.get(k, ())}, reverse=True):
            if i == me:
                continue
            ms = seen[i]
            if t - _t(ms[-1]) > WINDOW:
                continue
            need = 1 if len(ms) < 3 else 2
            if sum(compatible(s, x) and similar(s, x) for x in ms[-CANDIDATES:]) < need:
                continue
            st = next((_stage(x) for x in reversed(ms) if _stage(x)), None)
            if _stage(s) is None or st is None or _stage(s) == st:
                continue           # the same development at the same stage: BGE decides whether it is one event
            if any(compatible(s, x) and linked(s, x) for x in ms[:EDGE] + ms[-EDGE:]):
                rel.add(i)         # another stage of the same development
        seen.setdefault(me, []).append(s)
        for k in _keys(s):
            if not index.setdefault(k, []) or index[k][-1] != me:
                if me not in index[k][-8:]:
                    index[k].append(me)
        for k in thread_keys(s):
            recent = threads.setdefault(k, [])
            rel |= {i for x, i in recent if t - _t(x) <= THREAD_WINDOW and thread(s, x)}
            recent.append((s, me))
            del recent[:-THREAD_LOOKBACK]
        related |= {(min(i, me), max(i, me)) for i in rel if i != me}
    return related


def _components(n: int, related: set[tuple[int, int]], events: list[Event]) -> list[list[int]]:
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in related:
        parent[find(a)] = find(b)
    comps: dict[int, list[int]] = {}
    for i in range(n):
        comps.setdefault(find(i), []).append(i)
    for c in comps.values():
        c.sort(key=lambda i: (_t(events[i].all_members[0]), i))
    return sorted(comps.values(), key=lambda c: (_t(events[c[0]].all_members[0]), c[0]))


def _coverage(rows: list[dict], events: list[Event], events_of: dict[str, list[int]]) -> dict:
    out = {}
    for scope in sorted({s["category"] for s in rows}):
        ss = [s for s in rows if s["category"] == scope]
        assigned = [s for s in ss if events[events_of[s["id"]][0]].source == "bge"]
        out[scope] = {"stories": len(ss), "assigned": len(assigned), "unassigned": len(ss) - len(assigned),
                      "multi_event": sum(len(events_of[s["id"]]) > 1 for s in ss),
                      "events": sum(1 for e in events if e.scope == scope and e.source == "bge")}
    return out


def build(rows: list[dict], membership: membership_.Membership | None | bool = True) -> Storylines:
    """Storylines over the given story rows. `membership`: True (default) reads the served one (membership.STORE);
    None groups nothing (every story its own event); or a Membership."""
    rows = sorted(rows, key=_t)
    status: dict = {}
    if membership is True:
        membership, status = membership_.STORE.get({s["id"] for s in rows})
    elif membership is None:
        status = {"status": "missing", "error": "no membership given"}
    else:
        status = {"status": "ok", "error": None, **membership.describe()}
    events, events_of = _events(rows, membership)
    ok = witnesses(rows, events, events_of)
    for e in events:
        e.trusted = ok
    related = _relations(rows, events, events_of, ok)
    lines = _components(len(events), related, events)
    line_of = {i: li for li, c in enumerate(lines) for i in c}
    of_story = {sid: line_of[evs[0]] for sid, evs in events_of.items()}
    storylines_of = {sid: list(dict.fromkeys(line_of[i] for i in evs)) for sid, evs in events_of.items()}
    # each story listed once per storyline: in its primary event when that is in the storyline, else the earliest
    for li, c in enumerate(lines):
        owner: dict[str, int] = {}
        for i in c:
            for x in events[i].all_members:
                p = events_of[x["id"]][0]
                owner.setdefault(x["id"], p if line_of[p] == li else i)
        for i in c:
            events[i].members = [x for x in events[i].all_members if owner[x["id"]] == i]
    ids = {s["id"] for s in rows}
    match = None
    if membership is not None and rows:
        fp = (membership.meta.get("stories") or {}).get("ids_sha256")
        named = membership.story_ids
        match = {"exact": fp == membership_.ids_sha256(ids), "named": len(named),
                 "named_served": len(named & ids), "served_unnamed": len(ids - named)}
    sizes = Counter(len(e.all_members) for e in events if e.source == "bge")
    grouping = {"method": METHOD if membership is not None else "none", "relations": RELATIONS,
                "membership": status, "story_match": match, "coverage": _coverage(rows, events, events_of),
                "largest_event": max(sizes, default=0), "storylines": len(lines)}
    return Storylines(events=events, related=sorted(related), of_story=of_story, lines=lines,
                      events_of=events_of, storylines_of=storylines_of, grouping=grouping, line_of=line_of,
                      witnesses=ok)

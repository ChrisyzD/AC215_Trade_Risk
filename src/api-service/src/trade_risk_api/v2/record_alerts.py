"""Alerts from the official record (step 5 of docs/official-verification/PLAN_V2.md): what the record gained, over the
last weeks, for the measures on a user's goods. `POST /v2/official/alerts` serves it; the Alerts page starts from it.

An alert is raised by the record, not by a storyline changing state: most measures have no storyline before their
first document.

**When.** One alert per measure and moment: the time a document of it was published, or the time its documents say
it starts or ends. It is raised when that moment brought one of (`kinds`):

- `first_document`: the measure's first official document;
- `step`: the measure moved on (`step` says where to): decided (`passed`), in force (`in_force`), ended (`ended`),
  and for an antidumping or countervailing case Commerce's preliminary determination (`preliminary`) and the ITC's
  final vote (`itc_final`), the steps news_model.case_steps reads. A start or an end reached on the date the
  documents state has no document of its own (`by_date`): the alert links the document that states the date;
- `start_date`: its documents state a start, still ahead then, that they did not state before (set, or changed from
  `start_before`);
- `cbp`: a message of CBP to the trade (CSMS) about it, which says how the duties are collected. A message that
  names countries, none of them a partner on the user's lanes, is not theirs (a quota bulletin for another country);
- `goods`: its documents now cover the user's goods and did not before, so the measure became theirs with it.

Any other document (a postponement, a hearing notice, a correction, the same step published again) raises no alert;
`quiet` counts them.

**For whom.** The measure, as it stood at that moment, meets one of the user's lanes (user_measures.matches, read at
the alert's own time). An alert is so raised with what was public then: a later document neither adds nor removes
one. `row` is the measure's row on the first page when it is listed there now.

**One alert, several measures.** Measures that share the moment and a document raise one alert between them (one
CBP message about three of the user's measures is one alert), and so do antidumping and countervailing cases on the
same product, which the first page lists in one row. `measures` says what the moment brought to each; the alert's
own fields are those of the measure that moved furthest, and `title` is the measure's, the product's for cases on one
product, or null for several measures.

**The news after it.** The reports official.link ties to the measure (as the first page lists them under it: the
reports that link, never the rest of their event or storyline) that came after the alert, each under the latest alert
before it: the explanation, added as the reports arrive. `news.storylines` are the ids of the cards they belong to.

Read at the page's time (user_measures.clock), over the `weeks` before it, the newest first. Rules only.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from trade_risk_api.v2 import matching, news_model, official, stories, user_measures

WHAT = ("first_document", "step", "start_date", "cbp", "goods")
STEPS = ("preliminary", "passed", "itc_final", "in_force", "ended")      # in the order a measure takes them
CBP = "csms"
LATEST = 3               # reports listed under an alert; the rest are counted
TICK = timedelta(seconds=1)


@dataclass
class Raised:
    """What one moment brought to one measure of the user's."""

    m: dict
    at: datetime
    kinds: list[str]
    step: str | None
    docs: list[dict]                             # published at that moment, or the one that states the date reached
    by_date: bool
    before: official.View | None
    after: official.View
    ms: list[user_measures.Match]


@dataclass
class Alert:
    at: datetime
    raised: list[Raised]
    reports: dict[str, dict] = field(default_factory=dict)
    lines: set[str] = field(default_factory=set)


def steps(v: official.View) -> set[str]:
    """The steps a measure had taken at the view's time."""
    out = {"passed"} if v.stage in ("passed", "in_force") else set()
    if v.stage == "in_force":
        out.add("in_force")
    if v.ended:
        out.add("ended")
    if v.instrument == "adcvd":
        took = news_model.case_steps(v)
        out |= {k for k in ("preliminary", "itc_final") if took[k]}
    return out


def moments(m: dict, lo: datetime, hi: datetime) -> dict[datetime, list[dict]]:
    """The moments in (lo, hi] at which the record gained something for a measure -> the documents published then
    (none where a date its documents state was reached). A date only scheduled is no document."""
    out: dict[datetime, list[dict]] = {}
    for e in m.get("timeline") or []:
        t = official.ts(e.get("at"))
        if t is None or not lo < t <= hi or e.get("stage") == "scheduled":
            continue
        out.setdefault(t, [])
        if e.get("source") != "derived":
            out[t].append(e)
    # the dates its documents state: every start it has had (one that was put off is still the start the record knew
    # until then), its decision and its end
    dates = [h.get("effective_at") for h in m.get("schedule") or []]
    for t in map(official.ts, [*dates, m.get("effective_at"), m.get("passed_at"), m.get("ended_at")]):
        if t is not None and lo < t <= hi:
            out.setdefault(t, [])
    return out


def _stated(v: official.View, step: str | None) -> list[dict]:
    """The document that states a date the measure reached: for a start the newest that gives that start (then the
    one the start was known from), for an end the newest that ends it; else its newest document."""
    docs = list(reversed(v.docs))
    if step == "ended":
        pick = next((d for d in docs if d.get("stage") == "ended"), None)
    else:
        start = v.start.isoformat() if v.start else None
        pick = next((d for d in docs if start and start in (d.get("starts") or [])), None)
        if pick is None:
            known = [h["known_at"] for h in v.m.get("schedule") or [] if official.ts(h["known_at"]) <= v.as_of]
            pick = next((d for d in docs if known and d.get("at") == known[-1]), None)
    return [pick or docs[0]]


def _theirs(d: dict, v: official.View, ms: list[user_measures.Match]) -> bool:
    """Is a CBP message the user's: it names no country, or a partner on one of the lanes the measure meets."""
    named = set(d.get("countries") or []) - {"US"}
    if not named:
        return True
    partners = [x.lane.dest if v.instrument == "export_control" else x.lane.origin for x in ms]
    return any(c is None or matching._in(c, named) for c in partners)       # None: sold against imports from anywhere


def raised(m: dict, at: datetime, docs: list[dict], p: matching.Profile) -> Raised | bool:
    """What a moment brought to a measure for this user. Or, when it raises no alert, whether the measure was the
    user's then: its documents of that moment are the quiet ones."""
    after = official.view(m, at)
    if after is None:
        return False
    ms = user_measures.matches(p, after)
    if not ms:
        return False
    before = official.view(m, at - TICK)
    kinds, step = [], None
    if before is None:
        kinds.append("first_document")
    elif new := steps(after) - steps(before):
        kinds.append("step")
        step = max(new, key=STEPS.index)
    start_before = before.start if before else None
    if after.start is not None and after.start != start_before and after.start > at:
        kinds.append("start_date")
    if any(d.get("source") == CBP and _theirs(d, after, ms) for d in docs):
        kinds.append("cbp")
    if before is not None and not user_measures.matches(p, before):
        kinds.append("goods")
    if not kinds:
        return True
    return Raised(m, at, kinds, step, docs or _stated(after, step), not docs, before, after, ms)


def _doc(d: dict) -> dict:
    return {"date": d.get("date"), "source": d.get("source"), "source_label": d.get("source_label"),
            "title": d.get("title"), "url": d.get("url"), "stage": d.get("stage")}


def _iso(t: datetime | None) -> str | None:
    return t.isoformat() if t else None


def _key(d: dict) -> tuple:
    """A document at its moment: the USITC's steps of one investigation phase share an id."""
    return ("doc", d.get("doc_id") or d.get("url") or d.get("title"), d.get("at"))


def together(rs: list[Raised]) -> list[list[Raised]]:
    """What one moment brought, as alerts: measures that share a document, or are cases on the same product, are one
    alert."""
    out: list[tuple[set, list[Raised]]] = []
    for r in rs:
        keys = {_key(d) for d in r.docs}
        if product := user_measures.product_key(r.m):
            keys.add(("product", product))
        same = [g for g in out if g[0] & keys]
        for g in same:
            out.remove(g)
        out.append((keys.union(*(g[0] for g in same)), [x for g in same for x in g[1]] + [r]))
    return [g[1] for g in out]


def _side(r: Raised, rows: dict[str, str]) -> dict:
    """One measure's side of an alert: what the moment brought to it, where it stood before and after, and its row
    on the first page when it is listed there now."""
    start = "start_date" in r.kinds
    return {"measure_id": r.m["measure_id"], "row": rows.get(r.m["measure_id"]), "title": r.m.get("title"),
            "instrument": r.m.get("instrument"), "instrument_label": r.m.get("instrument_label"),
            "kind": r.m.get("kind"), "countries": sorted(r.after.countries), "kinds": r.kinds, "step": r.step,
            "stage_before": r.before.stage if r.before else None, "stage": r.after.stage, "ended": r.after.ended,
            "start_before": _iso(r.before.start) if start and r.before else None,
            "start": _iso(r.after.start) if start or r.step == "in_force" else None}


LEAD = ("row", "instrument", "instrument_label", "step", "stage_before", "stage", "ended", "start_before", "start")


def item(a: Alert, rows: dict[str, str]) -> dict:
    """An alert as the page shows it: the measures it is about, everything the moment brought, the documents, how it
    meets the user's trade, and the news that followed."""
    rs = a.raised
    lead = max(rs, key=lambda r: (STEPS.index(r.step) if r.step else -1, -rs.index(r)))     # the furthest step leads
    m, side = lead.m, _side(lead, rows)
    docs: dict = {}
    for r in rs:
        for d in r.docs:
            docs.setdefault(_key(d), d)
    ms = user_measures.closest(x for r in rs for x in r.ms)
    products = {user_measures.product_key(r.m) for r in rs}
    kinds = tuple(sorted({r.m.get("kind") for r in rs} - {None, ""}))
    title = (m.get("title") if len(rs) == 1 else
             f"{m.get('product')} ({user_measures.KINDS.get(kinds, 'antidumping or countervailing duty')})"
             if len(products) == 1 and "" not in products else None)
    news = sorted(a.reports.values(), key=lambda r: str(r["crawl_time"]))
    return {
        "id": f"{m['measure_id']}@{a.at.strftime('%Y%m%dT%H%M%SZ')}", "at": a.at.isoformat(),
        "kinds": [k for k in WHAT if any(k in r.kinds for r in rs)], "by_date": all(r.by_date for r in rs),
        "title": title, **{k: side[k] for k in LEAD}, "product": m.get("product"),
        "countries": sorted(set().union(*(r.after.countries for r in rs))),
        "all_partners": any(r.after.all_partners for r in rs),
        "rates": sorted(set().union(*(r.after.rates for r in rs))),
        # what a model read from their documents public then: shown, never what raises an alert
        "read": official.read_shown([r.after for r in rs]),
        "measures": [_side(r, rows) for r in rs],
        "documents": [_doc(d) for d in docs.values()],
        "match": ms[0].public(), "also": [x.public() for x in ms[1:]],
        "news": {"reports": len(news), "sources_n": len({r.get("source") for r in news}),
                 "storylines": sorted(a.lines), "latest": [user_measures._report(r) for r in reversed(news[-LATEST:])]},
    }


def _news(st: stories.Stories, data: dict, now: datetime, alerts: list[Alert]) -> None:
    """Put each report linked to an alert's measure under the latest alert of that measure before it. Only the
    reports that link (user_measures.about): the rest of their event or storyline is not news about the measure."""
    of: dict[str, list[Alert]] = {}
    for a in sorted(alerts, key=lambda a: a.at):
        for r in a.raised:
            of.setdefault(r.m["measure_id"], []).append(a)
    for mid, linked in user_measures.about(st, data, now).items():
        mine = of.get(mid)
        if not mine:
            continue
        times = [a.at for a in mine]
        for g, reps in linked:
            for rep in reps:
                t = official.ts(rep["crawl_time"])
                i = bisect_right(times, t) - 1 if t is not None else -1
                if i >= 0 and t > times[i]:
                    mine[i].reports[rep["id"]] = rep
                    mine[i].lines.add(g.id)


def for_user(st: stories.Stories, data: dict | None, p: matching.Profile, weeks: int = 12, limit: int = 100) -> dict:
    """The alerts the official record raised for this user over the weeks before the page's time, the newest first
    (module docstring). `source` is "none" where no official record is served."""
    now = user_measures.clock(st, data)
    base = {"built_at": (data or {}).get("built_at"), "as_of": _iso(now), "weeks": weeks}
    if not data or now is None:
        return {"source": "none", **base, "from": None, "total": 0, "kinds": dict.fromkeys(WHAT, 0), "quiet": 0,
                "items": []}
    lo = now - timedelta(weeks=weeks)
    by: dict[datetime, list[Raised]] = {}
    quiet: set = set()
    for m in data.get("measures", []):
        for at, docs in moments(m, lo, now).items():
            got = raised(m, at, docs, p)
            if isinstance(got, Raised):
                by.setdefault(at, []).append(got)
            elif got:
                quiet |= {_key(d) for d in docs}
    alerts = [Alert(at, rs) for at, found in by.items() for rs in together(found)]
    if st.rows and alerts:
        _news(st, data, now, alerts)
    rows = {v.id: row[0][0].id for group in user_measures.listed(data, p, now)
            for row in user_measures.rows(group) for v, _ in row}
    items = sorted((item(a, rows) for a in alerts), key=lambda x: x["id"])
    items.sort(key=lambda x: x["at"], reverse=True)                 # stable: by measure within a moment
    return {"source": "official", **base, "from": lo.isoformat(), "total": len(items),
            "kinds": {k: sum(k in x["kinds"] for x in items) for k in WHAT},
            # a document that raised an alert for another of the user's measures is not a quiet one
            "quiet": len(quiet - {_key(d) for a in alerts for r in a.raised if not r.by_date for d in r.docs}),
            "items": items[:limit]}

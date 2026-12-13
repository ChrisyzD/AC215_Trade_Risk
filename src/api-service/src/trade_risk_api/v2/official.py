"""The official record: US trade measures from 2025 on, each a dated timeline of official documents (Federal Register,
White House, CBP, USITC), as `registry official-build` (src/measure-registry) writes them; and the link from a
storyline to the measures it is about (step 2 of docs/official-verification/PLAN.md).

It reads `measures.json` from API_OFFICIAL_DIR and looks at `manifest.json` (written last by each build) at most
every API_OFFICIAL_CHECK_S seconds: when the manifest has changed, the measures are read again, so an hourly build
reaches /v2/official without a restart (as live.py does with the live feed). Without the folder, or before the first
build, the endpoints say so (`source: "none"`) and list nothing.

Linking by the rules (`link_report`, and `link` where no answer is stored) is no model, and a pure function of a
storyline's reports, the record and a time `as_of`. Where the linking job has stored an answer for a report
(v2/links.py, read through v2/link_store.py; off unless API_LINKS_DIR holds lines), `link` reads that answer
first, as of the same time; nothing in this module calls a model. The rules
see only the documents public by `as_of` (`view`: each timeline entry carries its own countries, HS headings and
duty rates) and only the reports seen by then. One rule stands over the others (the team's decision of 2026-12-02,
tests/eval/links/GUIDELINE.md): a link rests on evidence in the report itself, never on timing or context. Each
policy report with the US among its implementers is scored against every measure visible then, on:

- the law: a report that names the law a measure carries out ("the Graham bill", "the Russia sanctions bill") links to
  it; a report on a bill or a law links to nothing else;
- the legal basis: a basis the report names (Section 232, IEEPA, antidumping, ...) must be the measure's; otherwise
  layer 3's `instrument` must be one the measure's basis can carry (BASIS_OF). A report on dumping is about the AD
  case, on subsidies the CVD case;
- countries: the report's affected countries must meet the measure's, unless the measure reaches every partner or the
  report's own text names the measure's country;
- goods: an HS heading in common (worth more the fewer headings the measure lists) and the words of the goods; both
  sides naming goods with nothing in common counts against;
- words: the rarer words the report shares with the measure's own title, and for less with its other documents'
  titles or through layer 3's summary;
- a duty rate the report states that the measure's documents set (worth more the fewer measures set it), and a date
  the report states that is the measure's start or one of its documents'.

A contradiction (another basis named, other countries, a measure ended long before) rules a measure out, and so does
having nothing but countries to go on. A report links to the measures scoring at least THRESHOLD and within MARGIN of
its best; of one legal basis, only those whose own name it uses best (a report on steel does not link aluminum); and a
rate or a date alone links only when it singles out one measure. A report on a trade agreement that names no law and
no legal basis links to a measure on countries only by an HS heading, the day of one of its steps or a rate no other
measure sets (step 6 of PLAN_V2.md: the reports on the USMCA review and the Section 338 duties on Canada). A storyline
links to every measure one of its reports links to, best first, with how many reports support it. With none, the
storyline is news-only. What each rule adds is measured by scripts/links_explore.py; the linker as a whole by
scripts/links_eval.py.

Announced against decided (`landings`, step 6 of PLAN_V2.md): for a measure's first decision, what the reports
before it said would come (the rate and the day most of them state) beside what its decision documents set. Only
reports tied to that measure alone by its name, the law it carries out or its legal basis count. The feed forgets a
report after a week, so `forecast freeze` keeps the announcing ones each day and `forecast land` writes each
measure's line once (`landed.py` serves it).
"""

from __future__ import annotations

import json
import math
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from trade_risk_api import config
from trade_risk_api.v2 import link_store

STAGES = ("proposal", "passed", "in_force")


def root() -> Path | None:
    return Path(config.OFFICIAL_DIR) if config.OFFICIAL_DIR else None


class Official:
    """The measures being served. Thread-safe; reloads when manifest.json changes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: dict | None = None
        self._sig: tuple | None = None
        self._checked = float("-inf")

    def _signature(self) -> tuple | None:
        r = root()
        p = r / "manifest.json" if r else None
        if p is None or not p.exists():
            return None
        st = p.stat()
        return (str(p), st.st_mtime_ns, st.st_size)

    def get(self) -> dict | None:
        with self._lock:
            now = time.monotonic()
            if now - self._checked >= config.OFFICIAL_CHECK_S:
                self._checked = now
                sig = self._signature()
                if sig != self._sig:
                    self._sig = sig
                    self._data = _load(root()) if sig else None
            return self._data

    def reset(self) -> None:
        with self._lock:
            self._data = self._sig = None
            self._checked = float("-inf")


RECORD = Official()     # the one the API serves, the cards link to and the live page reports from


def _load(r: Path | None) -> dict | None:
    p = r / "measures.json" if r else None
    if p is None or not p.exists():
        return None
    return prepare(json.loads(p.read_text(encoding="utf-8")))


def prepare(data: dict) -> dict:
    """A build's measures.json, indexed: `by_id` (ids and aliases)."""
    by_id = {}
    for m in data.get("measures", []):
        by_id[m["measure_id"]] = m
        for a in m.get("aliases") or []:
            by_id.setdefault(a, m)
    data["by_id"] = by_id
    return data


_WORD = re.compile(r"[a-z0-9]+")


def _matches(m: dict, words: list[str]) -> bool:
    hay = " ".join([m.get("title") or "", m.get("product") or "", m.get("instrument_label") or ""]).lower()
    have = set(_WORD.findall(hay))
    return all(w in have or any(h.startswith(w) for h in have) for w in words)


def _meta(data: dict | None) -> dict:
    if not data:
        return {"source": "none", "built_at": None, "as_of": None, "coverage": {}, "labels": {}}
    labels = {m["instrument"]: m["instrument_label"] for m in data["measures"]}
    return {"source": "official", "built_at": data.get("built_at"), "as_of": data.get("as_of"),
            "coverage": data.get("coverage", {}), "labels": dict(sorted(labels.items()))}


def listing(data: dict | None, instrument: str | None = None, country: str | None = None, stage: str | None = None,
            status: str | None = None, q: str = "", limit: int = 50, offset: int = 0) -> dict:
    """Measures, most recently active first. A country filter keeps the measures naming that country and the ones
    that apply to all trading partners (`all_partners`), since those reach every origin."""
    measures = data["measures"] if data else []
    words = _WORD.findall(q.lower())
    country = country.upper() if country else None

    def keep(m: dict, skip: str = "") -> bool:
        return ((skip == "instrument" or not instrument or m["instrument"] == instrument)
                and (not country or country in m["countries"] or m["all_partners"])
                and (skip == "stage" or not stage or m["stage"] == stage)
                and (not status or m["status"] == status)
                and (not words or _matches(m, words)))

    items = [m for m in measures if keep(m)]
    facets = {"instrument": dict(Counter(m["instrument"] for m in measures if keep(m, "instrument")).most_common()),
              "stage": {s: sum(1 for m in measures if keep(m, "stage") and m["stage"] == s) for s in STAGES},
              "countries": [c for c, _ in Counter(c for m in measures for c in m["countries"]).most_common()]}
    return {**_meta(data), "total": len(items), "facets": facets, "items": items[offset:offset + limit]}


def one(data: dict | None, measure_id: str) -> dict | None:
    if not data:
        return None
    return data["by_id"].get(measure_id)


# --- a measure as it stood at a time --------------------------------------------------------------------------------

def ts(s: str | datetime | None) -> datetime | None:
    if s is None or s == "":
        return None
    t = s if isinstance(s, datetime) else datetime.fromisoformat(str(s).replace(" ", "T").replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


@dataclass(eq=False)
class View:
    """A measure as it stood at `as_of`: only the documents public by then, and the stage they had reached."""

    m: dict
    as_of: datetime
    docs: list[dict]                 # timeline entries public by as_of, oldest first (derived entries left out)
    times: list[datetime]            # their times
    stage: str                       # proposal, passed or in_force
    ended: bool
    countries: frozenset[str]        # the measure's own (its first decision or proposal names them)
    named: frozenset[str]            # every country its documents public by then name
    all_partners: bool
    hs4: frozenset[str]              # headings its own documents list
    hs4_shared: frozenset[str]       # headings only documents shared with other measures list
    words: frozenset[str]            # the words of its documents' titles and its product
    goods: frozenset[str]            # the words of its product, or of its title for a measure on named goods
    own: frozenset[str]              # the words of its own title and product: what it is called
    rates: frozenset[float]          # the duty rates its own documents set
    rates_shared: frozenset[float]   # ... and the ones only documents shared with other measures set
    law: frozenset[str]              # the name of the law it carries out, as law_tokens, when its title names one
    start: datetime | None = None    # the start of its duties (or rule) as known at as_of

    @property
    def id(self) -> str:
        return self.m["measure_id"]

    @property
    def instrument(self) -> str:
        return self.m["instrument"]

    def effective_at(self) -> datetime | None:
        """The start of its duties (or rule) as known at as_of, once it is decided."""
        if self.stage == "proposal" and self.instrument != "adcvd":
            return None
        return self.start

    def starts(self) -> list[datetime]:
        """Every start time its decided documents public by as_of set, oldest first."""
        return sorted({t for d in self.docs for x in d.get("starts") or [] if (t := ts(x))})

    def awaited(self) -> list[dict]:
        """The official dates the measure's documents had set by as_of and that no later document had settled by
        then (the registry's `dates`: a comment deadline, a hearing, the day a determination is due, a USITC vote)."""
        out = []
        for e in self.m.get("dates") or []:
            known, closed = ts(e.get("known_at")), ts(e.get("closed_at"))
            if known is not None and known <= self.as_of and (closed is None or closed > self.as_of):
                out.append(e)
        return out

    def _next(self) -> dict | None:
        built, nxt = ts(self.m.get("_as_of")), ts(self.m.get("next_date"))
        if built and self.as_of >= built and nxt and nxt > self.as_of:      # the record's own answer, while it holds
            return {"at": self.m["next_date"], "kind": self.m.get("next_date_kind") or "",
                    "label": self.m.get("next_date_label")}
        ahead = [] if self.ended else [e for e in self.awaited() if ts(e["at"]) > self.as_of]
        eff = self.effective_at()
        if eff and eff > self.as_of:
            ahead.append({"at": eff.isoformat(), "kind": "scheduled_effective", "label": "duties start"})
        return min(ahead, key=lambda e: ts(e["at"])) if ahead else None

    def next_date(self) -> tuple[str, str] | None:
        """The next official date after as_of, and its kind, as the record knew it then (a scheduled start or end, a
        comment deadline, a hearing, the day a determination is due, a USITC vote)."""
        nxt = self._next()
        return (nxt["at"], nxt["kind"]) if nxt else None

    def _over(self, due: bool) -> dict | None:
        """The latest awaited date whose day was over by as_of: still `due` while the notice that settles it may be
        printed (until its `due_until`, the registry's grace for that kind), else passed."""
        if self.ended or self.stage == "in_force":
            return None
        over = [e for e in self.awaited() if ts(e["at"]) <= self.as_of
                and ((u := ts(e.get("due_until"))) is not None and self.as_of < u) == due]
        return max(over, key=lambda e: ts(e["at"])) if over else None

    def passed_date(self) -> dict | None:
        """The latest official date that had passed by as_of with no document since, nor within its grace, for a
        measure still in process: it is shown as passed, not dropped."""
        return self._over(due=False)

    def due_date(self) -> dict | None:
        """The latest official date whose day was over by as_of with no notice yet, while the notice can still be
        printed (Commerce signs on the day, the Federal Register prints days later): due, not passed."""
        return self._over(due=True)

    def public(self) -> dict:
        """The measure as a card shows it: what it is, where it stood, its dates and its documents, newest first."""
        m = self.m
        nxt, gone, due = self._next(), self.passed_date(), self.due_date()
        eff = self.effective_at()
        docs = [{"date": d.get("date"), "source_label": d.get("source_label"), "title": d.get("title"),
                 "url": d.get("url"), "stage": d.get("stage")} for d in reversed(self.docs)]
        return {"measure_id": self.id, "title": m.get("title"), "instrument": self.instrument,
                "instrument_label": m.get("instrument_label"), "countries": sorted(self.countries),
                "all_partners": self.all_partners, "stage": self.stage, "status": "ended" if self.ended else "active",
                "in_force_evidence": m.get("in_force_evidence") if self.stage == "in_force" else None,
                "passed_at": m.get("passed_at") if self.stage != "proposal" else None,
                "effective_at": eff.isoformat() if eff else None,
                "ended_at": m.get("ended_at") if self.ended else None,
                "next_date": nxt["at"] if nxt else None, "next_date_kind": nxt["kind"] if nxt else None,
                "next_date_label": nxt.get("label") if nxt else None,
                "passed_date": gone["at"] if gone else None, "passed_date_kind": gone["kind"] if gone else None,
                "passed_date_label": gone.get("label_passed") if gone else None,
                "due_date": due["at"] if due else None, "due_date_kind": due["kind"] if due else None,
                "due_date_label": due.get("label") if due else None, "due_date_note": due.get("note_due") if due else None,
                "due_until": due.get("due_until") if due else None,
                "documents": docs[:6], "n_documents": len(docs), "as_of": self.as_of.isoformat()}


_LAW = re.compile(r"\bimplement(?:ing)?\b.{0,40}?\bthe\s+(.{3,90}?)\s+Act\b", re.I)
_LAW_STOP = frozenset("the of and to in for on a an o act us united states".split())


def law_tokens(text: str) -> frozenset[str]:
    """A text's words as a law's name is matched on them: countries as their codes, plurals and endings folded."""
    out = set()
    for w in _WORD.findall(text.lower().replace("u.s.", "us")):
        if len(w) > 1 and not w.isdigit() and w not in _LAW_STOP:
            out.add(COUNTRY_NAMES.get(w) or _stem(w))
    return frozenset(out)


def start_known(m: dict, as_of: datetime) -> datetime | None:
    """The start of a measure's duties (or rule) as it was known at as_of: from its schedule history when the build
    has one (registry `schedule`), else its final start."""
    hist = m.get("schedule")
    if hist is None:
        return ts(m.get("effective_at"))
    known = [h for h in hist if ts(h["known_at"]) <= as_of]
    return ts(known[-1]["effective_at"]) if known else None


def view(m: dict, as_of: datetime) -> View | None:
    """The measure as it stood at as_of; None before its first document was public."""
    docs, times = [], []
    for e in m.get("timeline") or []:
        t = ts(e.get("at"))
        if e.get("source") != "derived" and t is not None and t <= as_of:
            docs.append(e)
            times.append(t)
    if not docs:
        return None
    order = sorted(range(len(docs)), key=lambda i: times[i])
    docs, times = [docs[i] for i in order], [times[i] for i in order]
    passed = (p := ts(m.get("passed_at"))) is not None and p <= as_of
    eff = start_known(m, as_of)
    if m["instrument"] == "adcvd":       # an order is in force when it is published
        in_force = eff is not None and eff <= as_of
    else:
        in_force = passed and eff is not None and eff <= as_of
    ended = (e := ts(m.get("ended_at"))) is not None and e <= as_of
    own, shared, named, rates, rates_shared = set(), set(), set(), set(), set()
    timeline = m.get("timeline") or []
    for d in docs:      # in time order, as the registry's running list: what a document adds, then what it took off
        (shared if d.get("shared") else own).update(d.get("hs4") or [])
        own.update(d.get("hs4_own") or [])          # a shared document's codes under this measure's own heading
        own.difference_update(d.get("hs4_removed") or [])
        (rates_shared if d.get("shared") else rates).update(d.get("rates") or [])
        named.update(d.get("countries") or [])
    if not any("hs4" in d for d in timeline):       # a build from before the timeline carried its documents' goods
        own = {h.replace(".", "")[:4] for h in m.get("hs") or []}
        shared = {h.replace(".", "")[:4] for h in m.get("hs_shared") or []}
    if not any("rates" in d for d in timeline) and passed:      # ... or their rates: the measure's, once decided
        rates, rates_shared = set(m.get("rates") or []), set(m.get("rates_shared") or [])
    countries = frozenset(m.get("countries") or [])
    titles = " ".join(d.get("title") or "" for d in docs)
    title_words = words_of(" ".join([m.get("product") or "", titles]))
    goods = words_of(m.get("product") or "") or (words_of(m.get("title") or "") if m["instrument"] in NAMED_GOODS
                                                 else frozenset())
    name = words_of(" ".join([m.get("title") or "", m.get("product") or ""])) & title_words   # only what was public
    law = _LAW.search(" ".join([m.get("title") or "", titles]))
    return View(m=m, as_of=as_of, docs=docs, times=times,
                stage="in_force" if in_force else "passed" if passed else "proposal", ended=ended,
                countries=countries, named=frozenset(named - {"US"}), all_partners=bool(m.get("all_partners")),
                hs4=frozenset(own), hs4_shared=frozenset(shared - own), words=title_words, goods=goods, own=name,
                rates=frozenset(float(r) for r in rates), rates_shared=frozenset(float(r) for r in rates_shared) -
                frozenset(float(r) for r in rates), law=law_tokens(law.group(1)) if law else frozenset(), start=eff)


# --- what a model read from the documents: shown, never used --------------------------------------------------------

READ_STARTS = ("effective", "in_transit_cutoff")     # the model's date kinds shown as starts ...
READ_ENDS = ("end",)                                  # ... and as ends


def _read_value(v: View, doc: dict, x: dict) -> dict:
    """One value as the page shows it: the registry's item, its measure, and where its document can be read."""
    return {**{k: y for k, y in x.items() if k != "read_by"}, "measure_id": v.id,
            "source_label": doc.get("source_label"), "url": doc.get("url"), "read_by": "model"}


def read_shown(views: View | list[View] | None) -> dict | None:
    """The values a model read from a measure's documents (the registry's `read`, step 5 of
    docs/official-verification/PLAN_READING.md), as a page shows them beside the rules' own. Display only: the
    matching of a measure to a user's lanes, alerts, `next_date`, the linker, forecasts and their settlement read
    the rules' fields alone, and nothing here is read back by them. Only the documents public by each view's as_of
    count. Several views (the cases on one product, the measures of one alert) give one block, each value naming its
    measure. None when the record holds no reading for any of them.

    - `rates`, `countries`: what the model added, each with its measure, its document and the words it was read
      from, marked `read_by: "model"`: a country where the rules read none in that document, a rate wherever the
      rules do not hold it (docs/official-verification/KNOWN_ISSUES.md, issue 1). A country is given once.
    - `dates`: what a reader plans by, not the whole list (an antidumping case carries about 14). `ahead`: every
      date on or after the view's day, soonest first, none for a measure that has ended. `starts` (kinds effective
      and in_transit_cutoff) and `ends` (kind end): those before that day, newest first. `more`: how many of its
      other dates are left out (past comment deadlines, hearings and the ITC's steps). A date is what its document
      said: a later notice may have moved it, which the record's `next_date` follows and these do not.
    - `review`: the fields where the model read other values than the rules in a document the field draws on; the
      values shown for them are the rules'. Never rates: the model's are shown, and the registry keeps the
      difference (`read.review`)."""
    vs = [v for v in (views if isinstance(views, list) else [views]) if v is not None and v.m.get("read")]
    if not vs:
        return None
    first = vs[0].m["read"]
    dates: dict = {"ahead": [], "starts": [], "ends": [], "more": 0}
    out = {"read_by": "model", "model": first.get("model"), "prompt": first.get("prompt"),
           "fingerprint": first.get("fingerprint"), "rates": [], "countries": [], "dates": dates, "review": []}
    seen: set = set()
    review: set[str] = set()
    for v in vs:
        r, day = v.m["read"], v.as_of.date().isoformat()
        docs = {d["doc_id"]: d for d in v.docs if d.get("doc_id")}
        for x in r["rates"]["added"]:                       # a rate is its case's: AD margins, CVD subsidy rates
            if x["doc_id"] in docs and (k := ("rate", v.id, x["rate"])) not in seen:
                seen.add(k)
                out["rates"].append(_read_value(v, docs[x["doc_id"]], x))
        for x in r["countries"]["added"]:
            if x["doc_id"] in docs and (k := ("country", x["country"])) not in seen:
                seen.add(k)
                out["countries"].append(_read_value(v, docs[x["doc_id"]], x))
        for x in r["dates"]["added"]:
            if x["doc_id"] not in docs or (k := ("date", x["kind"], x["date"])) in seen:
                continue
            seen.add(k)
            to = (("ahead" if not v.ended else None) if x["date"] >= day else
                  "starts" if x["kind"] in READ_STARTS else "ends" if x["kind"] in READ_ENDS else None)
            if to:
                dates[to].append(_read_value(v, docs[x["doc_id"]], x))
            else:
                dates["more"] += 1
        review |= {x["field"] for x in r.get("review") or [] if x["doc_id"] in docs and x["field"] != "rates"}
    dates["ahead"].sort(key=lambda x: (x["date"], x.get("time") or "", x["kind"]))
    for k in ("starts", "ends"):
        dates[k].sort(key=lambda x: x["date"], reverse=True)
    out["review"] = sorted(review)
    return out


def read_of(m: dict, as_of: str | datetime | None) -> dict | None:
    """read_shown for a measure as the record holds it (GET /v2/official), as of the record's time."""
    t = ts(as_of)
    return read_shown(view(m, t)) if t is not None and m.get("read") else None


# --- words ---------------------------------------------------------------------------------------------------------

_STOP = frozenset("""
a an and are as at be been being by for from has have had in into is it its of on or that the their this these those
to was were will with not no nor new over under after before about against between amid among than then also more
most such per via up out off our your his her they them we you who whom whose which what when where why how all any
each every some other others many much few very just only even still yet already again back across along around
during while since until upon onto due despite because though although whether both either neither same own
says said say report reports reported reportedly news update week day days year years month months today time times
could would may might should must can cannot shall get got make made take took use used using help keep set put
high higher low lower big large small major key top first last next one two three four five six ten hundred
ongoing current recent latest early late long short full part way ways thing things lot lots
economic economy economies business businesses company companies firm firms group groups people person consumer
consumers customer customers service services industry industries sector sectors official officials leader leaders
minister ministry secretary spokesperson senator lawmakers congress bill law laws court ruling case cases issue issues
impact impacts effect effects cost costs price prices value pay paid payment payments sale sales trading traded
increase increased decrease cut cuts raise raised hike hikes rise rose fall fell drop dropped boost growth level
security strategy strategic approach move moves step steps call calls called seek seeks sought ask asked plan plans
""".split())
# words every trade measure's title or a report about one uses: they single out nothing
_GENERIC = frozenset("""
united state us u america american trade tariff duty additional import importation importing export exporting good
product article certain item measure action notice order executive proclamation president presidential section act
policy practice related relating concerning regarding respect adjusting adjust adjustment imposing impose imposition
implementing implement implementation modifying modify modification amendment amend further temporary suspension suspend
continuation extension extend rate valorem investigation initiation determination preliminary final review request
comment public hearing proposed proposal rule interim federal register cbp csm guidance ustr commerce department
administration government nation national country economy partner world global foreign domestic market industry sector
derivative part component within under trump white house official officials percent billion million plan deal agreement
response continued address addressing threat ensuring strengthening offset discrimination sanction sanctioning
target targeting impose imposed face facing hit new
""".split())
# countries are matched on their codes, not their names: a name in a report's text is read as its code
COUNTRY_NAMES = {
    "canada": "CA", "canadian": "CA", "china": "CN", "chinese": "CN", "prc": "CN", "beijing": "CN", "mexico": "MX",
    "mexican": "MX", "brazil": "BR", "brazilian": "BR", "india": "IN", "indian": "IN", "japan": "JP",
    "japanese": "JP", "korea": "KR", "korean": "KR", "vietnam": "VN", "vietnamese": "VN", "germany": "DE",
    "german": "DE", "russia": "RU", "russian": "RU", "moscow": "RU", "iran": "IR", "iranian": "IR", "tehran": "IR",
    "cuba": "CU", "cuban": "CU", "venezuela": "VE", "venezuelan": "VE", "israel": "IL", "israeli": "IL",
    "syria": "SY", "syrian": "SY", "nicaragua": "NI", "nicaraguan": "NI", "eu": "EU", "europe": "EU",
    "european": "EU", "britain": "GB", "british": "GB", "uk": "GB", "switzerland": "CH", "swiss": "CH",
    "chile": "CL", "chilean": "CL", "argentina": "AR", "argentine": "AR", "argentinian": "AR", "taiwan": "TW",
    "taiwanese": "TW", "thailand": "TH", "thai": "TH", "indonesia": "ID", "indonesian": "ID", "malaysia": "MY",
    "malaysian": "MY", "cambodia": "KH", "cambodian": "KH", "singapore": "SG", "uae": "AE", "emirates": "AE",
    "ukraine": "UA", "ukrainian": "UA", "iraq": "IQ", "iraqi": "IQ", "ireland": "IE", "irish": "IE",
    "serbia": "RS", "serbian": "RS", "australia": "AU", "australian": "AU", "colombia": "CO", "colombian": "CO",
    "peru": "PE", "peruvian": "PE", "philippines": "PH", "philippine": "PH", "pakistan": "PK", "pakistani": "PK",
    "bangladesh": "BD", "egypt": "EG", "egyptian": "EG",
}
_COUNTRY_WORDS = frozenset(COUNTRY_NAMES) | {"emirate", "people", "republic", "africa", "african", "turkey", "turkish"}
# one thing, many words: what the reports and the documents call it differently
_SAME = {
    "automobile": "auto", "automotive": "auto", "car": "auto", "passenger": "auto",
    "chip": "semiconductor", "microchip": "semiconductor", "chipmaking": "semiconductor",
    "drug": "pharmaceutical", "medicine": "pharmaceutical", "pharma": "pharmaceutical", "medication": "pharmaceutical",
    "timber": "lumber", "softwood": "lumber",
    "aluminium": "aluminum",
    "airplane": "aircraft", "plane": "aircraft", "jet": "aircraft", "airliner": "aircraft", "aerospace": "aircraft",
    "drone": "unmanned", "uas": "unmanned",
    "lorry": "truck",
    "robot": "robotic", "robotics": "robotic",
    "vessel": "ship", "shipbuilding": "ship", "shipbuilder": "ship", "maritime": "ship", "shipyard": "ship",
    "ban": "exclude", "banned": "exclude", "banning": "exclude", "prohibit": "exclude", "prohibition": "exclude",
    "prohibiting": "exclude", "embargo": "exclude", "excluding": "exclude",
    "fentanyl": "opioid",
    "alcoholic": "alcohol", "liquor": "alcohol", "whisky": "alcohol", "whiskey": "alcohol", "bourbon": "alcohol",
    "wine": "alcohol", "beer": "alcohol", "spirit": "alcohol",
    "whey": "dairy", "cheese": "dairy", "milk": "dairy", "butter": "dairy", "yogurt": "dairy", "cream": "dairy",
    "vehicle": "auto", "motorcycle": "motor", "motorbike": "motor",
    "refund": "refund", "refunded": "refund",
}


def _stem(w: str) -> str:
    """A word's stem, good enough to fold plurals and endings: both sides of a match go through it."""
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith(("ches", "shes", "xes", "sses")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    if len(w) >= 7 and w.endswith("ing"):
        return w[:-3]
    if len(w) >= 6 and w.endswith("ied"):
        return w[:-3] + "y"
    if len(w) >= 6 and w.endswith("ed"):
        return w[:-2]
    return w


@lru_cache(maxsize=65536)
def words_of(text: str) -> frozenset[str]:
    """The words that can single out a measure: lower case, plurals folded, synonyms merged; stop words, the words
    every trade measure uses, numbers and country names left out."""
    out = set()
    for w in _WORD.findall(text.lower().replace("u.s.", "us").replace("-", "")):
        if len(w) <= 2 or w.isdigit() or w in _STOP:
            continue
        s = _stem(w)
        s = _SAME.get(s, _SAME.get(w, s))
        if s in _STOP or s in _GENERIC_STEMS or w in _GENERIC or s in _COUNTRY_WORDS or w in _COUNTRY_WORDS:
            continue
        if OPT["plain"] and s in _PLAIN:
            continue
        out.add(s)
    return frozenset(out)


_GENERIC_STEMS = _GENERIC | frozenset(_stem(w) for w in _GENERIC)
# more of the same, found in step 6 (PLAN_V2.md): one measure's title has "Various Economies" and "proposed action",
# and reports on any other proposal shared those words with it alone
_PLAIN = frozenset({"various", "propose"})
# goods a report lists as left out ("many imports excluding beef, coffee and aircraft") are not the measure's goods
_EXEMPT = re.compile(r"\b(?:excluding|excludes?|except(?:ing)?|other than|not including|exempting|exempts?|"
                     r"with (?:certain |some )?(?:exemptions?|exclusions?|exceptions?))\b.*", re.I | re.S)


# --- linking --------------------------------------------------------------------------------------------------------

# a legal basis a report can name, as the record's instruments
BASIS = {
    "s232": re.compile(r"\bsection\s*232\b|\b232\s+(?:tariff|dut|investigation|probe|action|levies)"),
    "s301": re.compile(r"\bsection\s*301\b|\b301\s+(?:tariff|dut|investigation|probe|action|fee)"),
    "s338": re.compile(r"\bsection\s*338\b"),
    "s122": re.compile(r"\bsection\s*122\b|balance[- ]of[- ]payments"),
    "s201": re.compile(r"\bsection\s*201\b|\bsafeguard (?:tariff|dut|measure|action)"),
    "ieepa": re.compile(r"\bieepa\b|emergency (?:economic )?powers|reciprocal tariff|fentanyl tariff"),
    "adcvd": re.compile(r"anti-?dumping|countervailing|anti-?subsidy|\bad/cvd\b|dumping (?:dut|margin|investigation|case)"),
    "export_control": re.compile(r"entity list|export controls?\b|export licen[cs]|foreign direct product|\bbis\b"),
}
# layer 3's instrument -> the legal bases in the record that can carry it
BASIS_OF = {
    "import_barrier": frozenset({"s232", "s301", "s122", "s338", "s201", "ieepa", "other"}),
    "trade_defence": frozenset({"adcvd", "s201"}),
    "export_barrier": frozenset({"export_control", "other"}),
    "sanctions": frozenset({"export_control", "ieepa", "other"}),
    "trade_agreement": frozenset({"ieepa", "s232", "s301", "s122", "s338", "other"}),
}
UNREAD = (None, "", "unknown", "other")          # layer 3 did not say: no basis is ruled out
NAMED_GOODS = ("s232", "s201", "adcvd")          # measures that are about named goods by their nature

# The settings below were chosen on the development sets of tests/eval/links (tune and dev, 87 storylines), one
# change at a time (scripts/links_explore.py), and then scored once on its test set.
THRESHOLD = 4.5
MARGIN = 1.0             # a report links to its best measures: those within this of its best score
MANY = 5                 # a measure on every partner that lists more countries than this (rates by country) does not
                         # single out any of them
AFTER = timedelta(days=90)       # a measure's first document can come this long after a report about it
NEAR_BEFORE, NEAR_AFTER = timedelta(days=35), timedelta(days=30)
ENDED_BEFORE = timedelta(days=30)
W = {"basis_named": 3.0, "basis_kind": 0.5, "law": 3.0,
     "country": 2.0, "country_named": 1.0, "all_partners": 0.5,
     "general": 1.0,            # more, when the report names no country and the measure reaches every partner
     "general_vs_specific": -1.0,
     "hs": 2.0, "hs_shared": 1.0, "hs_chapter": 0.5,
     "hs_specific": 1.0,        # 1: a heading counts by how few headings the measure lists (2 more than 384)
     "goods_words": 2.0, "goods_max": 4.0, "goods_contradict": -3.0,
     "words": 3.0,
     "summary_share": 0.5,      # words only layer 3's summary of the report uses
     "other_share": 0.5,        # words only another document of the measure's timeline uses, not its own title
     "rate": 2.0,
     "rate_rarity": 1.0,        # 1: a rate counts by how few measures set it (12.5% more than 25%)
     "date": 2.0, "month": 1.0,
     "near": 0.0}               # a document within weeks of the report: timing is context, not evidence (kept at 0)
HS_FEW = 10              # a measure listing at most this many headings is specific; beyond, a heading counts for less
SIBLING_SHARE = 0.6      # of one legal basis: the measures a report names at least this well, against the best named
# the rules that can be switched off, to measure what each adds (scripts/links_explore.py)
OPT = {"kind": True,         # a report on dumping links to the AD case only, on subsidies to the CVD case only
       "siblings": True,     # of one legal basis, a report links the measures whose own name it uses best
       "law": "loose",       # naming the law a measure carries out links it: "strict" (a word only that law's name has)
                             # or "loose" (also a plain description of it beside a word for a bill or a law)
       "bill": True,         # a report on a bill or a law links only to the measure that carries out the law it names
       "evidence": True,     # a link needs evidence in the report itself; countries and timing alone never link
       "unique": True,       # a rate or a date alone links only when it singles out one measure
       "unit": True,         # a word only one measure uses counts in full: the two points goods' words can give
       "narrow": True,       # an export-control rule or an AD/CVD case needs more than its legal basis and a country
       # step 6 of PLAN_V2.md, chosen on tests/eval/links' development sets and the backfill's fitting weeks:
       "weak": True,         # a report on a trade agreement that names no law and no legal basis links to a measure on
                             # countries (not one about named goods by its nature) only by an HS heading, the day of
                             # one of its steps or a rate no other measure sets. Tried on every report that names
                             # neither: "any" (also by a word of its documents beyond the goods'), "word" (also by a
                             # goods' word no other measure has), "strict" (only by the heading or the word)
       "exempt": True,       # the goods a report lists as left out are not read as the measure's goods
       "plain": True}        # "various" and "propose" single out nothing
IDF_UNIT = 3.0           # the IDF a shared word must reach to count one point, when OPT["unit"] is off
MOVES = ("proposal", "passed", "in_force", "ended")      # a document at one of these stages moves a measure
_PCT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s?(?:%|percent\b|per cent\b)")
_AD = re.compile(r"anti-?dumping|\bdumping\b|\bdumped\b|less[- ]than[- ]fair[- ]value")
_CVD = re.compile(r"countervailing|anti-?subsidy|\bsubsid")
# a report on a bill or a law: who makes laws, and the word for one; or layer 3 names an Act not yet in force
_LAWMAKERS = re.compile(r"\b(?:senate|senators?|house|congress\w*|lawmakers?|legislators?|bipartisan|capitol)\b")
_BILL = re.compile(r"\b(?:bills?|legislation|act)\b")
_LAWWORD = re.compile(r"\b(?:bills?|acts?|laws?|legislation)\b")
_BASE_ACTS = re.compile(r"trade (?:expansion )?act|tariff act|emergency economic powers act")


@dataclass(eq=False)
class _Report:
    r: dict
    t: datetime
    basis: frozenset[str]
    instrument: str | None
    affected: frozenset[str]
    mentioned: frozenset[str]        # the affected countries and every country its title, summary or measure name names
    general: bool                    # the report says the measure covers every country
    hs4: frozenset[str]
    hs2: frozenset[str]
    goods: frozenset[str]
    words: frozenset[str]            # of its title, measure name and goods
    summary: frozenset[str]          # of layer 3's summary, the ones not already in `words`
    date: date | None
    month: str | None                # a date the report states only to the month, "2026-07"
    rates: frozenset[float]          # the duty rates it states (layer 3's announced_rate, percentages in its text)
    kinds: frozenset[str]            # AD, CVD: which kind of trade-defence duty its text names
    bill: bool                       # it reports on a bill or a law
    lawword: bool                    # its text has a word for one: bill, act, law, legislation
    law: frozenset[str]              # its text as law_tokens, to find a law's name in


def _report(r: dict) -> _Report:
    text = " ".join(str(r.get(k) or "") for k in ("title", "summary", "measure_name")).lower()
    hs = {str(h).replace(".", "") for h in r.get("hs_codes") or []}
    eff = str(r.get("effective_date") or "")
    try:
        d = date.fromisoformat(eff[:10]) if len(eff) >= 10 else None
    except ValueError:
        d = None
    aff = set(r.get("affected") or [])
    named = {COUNTRY_NAMES[w] for w in _WORD.findall(text.replace("u.s.", "us")) if w in COUNTRY_NAMES}
    products = str(r.get("products") or "")
    if OPT["exempt"]:
        products = _EXEMPT.sub(" ", products)
    words = words_of(" ".join((str(r.get("title") or ""), str(r.get("measure_name") or ""), products)))
    rates = {float(x) for x in _PCT.findall(text)}
    if r.get("announced_rate") is not None:
        rates.add(float(r["announced_rate"]))
    name = str(r.get("measure_name") or "").lower()
    plain = _BASE_ACTS.sub(" ", text)
    bill = bool(_LAWMAKERS.search(plain) and _BILL.search(plain)) or bool(
        re.search(r"\b(?:bill|act)\b", _BASE_ACTS.sub(" ", name)) and r.get("stage") in ("rumor", "proposal", None))
    return _Report(r=r, t=ts(r["crawl_time"]), basis=frozenset(k for k, rx in BASIS.items() if rx.search(text)),
                   instrument=r.get("instrument"), affected=frozenset(aff - {"US", "ALL"}),
                   mentioned=frozenset((aff | named) - {"US", "ALL"}), general="ALL" in aff,
                   hs4=frozenset(h[:4] for h in hs if len(h) >= 4), hs2=frozenset(h[:2] for h in hs if len(h) >= 2),
                   goods=words_of(" ".join((products, str(r.get("measure_name") or "")))),
                   words=words, summary=words_of(str(r.get("summary") or "")) - words, date=d,
                   month=eff[:7] if len(eff) == 7 and eff[4] == "-" else None, rates=frozenset(rates),
                   kinds=frozenset(k for k, rx in (("AD", _AD), ("CVD", _CVD)) if rx.search(text)), bill=bill,
                   lawword=bool(_LAWWORD.search(plain)), law=law_tokens(text))


def about_us(r: dict) -> bool:
    """A report the linker reads: policy, with the US among the implementers."""
    return r.get("category") == "policy" and "US" in (r.get("implementers") or [])


@dataclass(eq=False)
class _Index:
    views: list[View]
    idf: dict[str, float]
    rate_idf: dict[float, float] = field(default_factory=dict)    # how rare each duty rate is, 0 to 1
    unit: float = IDF_UNIT           # half the IDF of a word only one measure uses
    memo: dict[tuple, list] = field(default_factory=dict)    # a report's links, by its fields and the threshold
    by_id: dict[str, View] | None = None                     # the views by measure id, made when a stored link asks


_INDEX_LOCK = threading.Lock()


def _index(data: dict, as_of: datetime) -> _Index:
    """The measures visible at as_of and how rare each of their words is. Kept on the record itself for the last few
    times asked (a card asks with the data's now, again and again), so it goes when a new build replaces the record."""
    key = as_of.isoformat()
    with _INDEX_LOCK:
        cache = data.setdefault("_links", {})
        if key in cache:
            return cache[key]
    built = data.get("as_of")
    views = []
    for m in data.get("measures", []):
        v = view({**m, "_as_of": built} if built else m, as_of)
        if v is not None:
            views.append(v)
    df = Counter(w for v in views for w in v.words | v.goods)
    n = max(len(views), 1)
    top = math.log((n + 1) / 1.5)
    rates = Counter(r for v in views for r in v.rates | v.rates_shared)
    idx = _Index(views=views, idf={w: math.log((n + 1) / (c + 0.5)) for w, c in df.items()},
                 rate_idf={r: math.log((n + 1) / (c + 0.5)) / top for r, c in rates.items()}, unit=top / 2)
    with _INDEX_LOCK:
        if len(cache) >= 32:
            cache.clear()
        cache[key] = idx
    return idx


def _idf_sum(shared: frozenset[str] | set[str], idf: dict[str, float]) -> tuple[float, list[str]]:
    ws = sorted(shared, key=lambda w: -idf.get(w, 0.0))
    return sum(idf.get(w, 0.0) for w in ws), ws


def names_law(rep: _Report, v: View) -> bool:
    """Does the report name the law the measure carries out (GUIDELINE.md)? Strict: a word of the law's own name that
    is not a country or a word every measure uses ("Graham"). Loose: or a plain description of it, two words of its
    name with one not a country, beside a word for a bill or a law ("the Russia sanctions bill")."""
    shared = rep.law & v.law
    plain = {w for w in shared if not w.isupper()}
    if any(w not in _GENERIC and w not in _STOP for w in plain):
        return True
    if OPT["law"] != "loose" or not rep.lawword or not shared:
        return False
    # ... or one word of it and a duty rate the law's action sets ("a new law: 100% tariffs on buyers of Russian oil")
    return (len(shared) >= 2 and bool(plain)) or bool(rep.rates & v.rates)


@dataclass(eq=False)
class Hit:
    """One report pointing to one measure."""

    view: View
    score: float
    reasons: list[str]
    own: float       # how much of the measure's own name the report uses, 0 to 1 (by the words' IDF)
    weak: bool = False     # only a rate or a date points to it
    x: dict[str, float] = field(default_factory=dict)     # each piece of evidence, before its weight


def score(rep: _Report, v: View, idx: _Index, opt: dict | None = None) -> Hit | None:
    """How strongly one report points to one measure, with the reasons; None when something rules it out. `opt`
    replaces the switches (OPT) for this call alone: a shortlist that turns rules off must not change them for the
    served linker, which other requests are running at the same time."""
    o = OPT if opt is None else opt
    idf, unit = idx.idf, idx.unit if o["unit"] else IDF_UNIT
    if v.times[0] > rep.t + AFTER:
        return None                                           # the measure came too long after the report
    ended = ts(v.m.get("ended_at")) if v.ended else None
    if ended and ended < rep.t - ENDED_BEFORE and rep.r.get("stage") != "suspended_or_lifted":
        return None               # news of a new step is not about a measure long ended; of its end or refunds, it can be
    inst = v.instrument
    reasons: list[str] = []
    x: dict[str, float] = {}
    law = bool(o["law"] and v.law and names_law(rep, v))
    if o["bill"] and rep.bill and not law:
        return None                # a bill or a law is about the measure that carries it out, and only by name
    if law:
        s = W["law"]
        x["law"] = 1.0
        reasons.append("names the law it carries out")
    elif rep.basis:
        if inst not in rep.basis:
            return None                                       # the report names another legal basis
        s = W["basis_named"]
        x["basis_named"] = 1.0
        reasons.append("legal basis named")
    elif rep.instrument in UNREAD:
        s = 0.0
    elif inst in BASIS_OF.get(rep.instrument, frozenset()):
        s = W["basis_kind"]
        x["basis_kind"] = 1.0
    else:
        return None                                           # a kind of measure this basis does not carry
    if o["kind"] and inst == "adcvd" and len(rep.kinds) == 1 and v.m.get("kind") and v.m["kind"] not in rep.kinds:
        return None                                           # dumping is the AD case; subsidies, the CVD case
    # countries: the measure's own decide; a country only its documents name, or only the report's text names, helps
    if rep.affected & v.countries and not (v.all_partners and len(v.countries) > MANY):
        s += W["country"]
        x["country"] = 1.0
        reasons.append("countries: " + ", ".join(sorted(rep.affected & v.countries)))
    elif v.all_partners:
        s += W["all_partners"] + (0.0 if rep.affected else W["general"])
        x["all_partners"] = 1.0
        x["general"] = 0.0 if rep.affected else 1.0
        reasons.append("applies to all partners")
    elif v.countries and rep.affected and not rep.mentioned & v.countries and not law:
        return None                                           # other countries (a law named is named, whoever it hits)
    elif rep.mentioned & (v.countries | v.named):
        s += W["country_named"]
        x["country_named"] = 1.0
        reasons.append("countries: " + ", ".join(sorted(rep.mentioned & (v.countries | v.named))))
    elif rep.general and v.countries:
        s += W["general_vs_specific"]
        x["general_vs_specific"] = 1.0
    # a deal is about the measure that carries it out for that partner, not every measure it discusses
    if rep.instrument == "trade_agreement" and not law and not rep.affected & v.countries and not any(
            set(d.get("countries") or []) & rep.affected and rep.t - NEAR_BEFORE <= t <= rep.t + AFTER
            for d, t in zip(v.docs, v.times)):
        return None
    # goods: an HS heading in common and the goods' words add up; words only another of its documents uses count less
    hs = 0.0
    few = min(1.0, math.sqrt(HS_FEW / max(len(v.hs4 | v.hs4_shared), 1))) if W["hs_specific"] else 1.0
    if rep.hs4 & v.hs4:
        hs = W["hs"] * few
        reasons.append("HS " + ", ".join(sorted(rep.hs4 & v.hs4)[:3]))
    elif rep.hs4 & v.hs4_shared:
        hs = W["hs_shared"] * few
        reasons.append("HS " + ", ".join(sorted(rep.hs4 & v.hs4_shared)[:3]) + " (shared document)")
    elif rep.hs2 & {h[:2] for h in v.hs4 | v.hs4_shared}:
        hs = W["hs_chapter"]
    mine = v.own | v.goods
    gown, gw = _idf_sum(rep.goods & mine, idf)
    goth, gw2 = _idf_sum((rep.goods & v.words) - mine, idf)
    if gw or gw2:
        reasons.append("goods: " + ", ".join((gw + gw2)[:3]))
    goods = min(W["goods_max"], hs + min(W["goods_words"], (gown + W["other_share"] * goth) / unit))
    x.update({"hs": few * bool(rep.hs4 & v.hs4), "hs_shared": few * (not rep.hs4 & v.hs4 and bool(rep.hs4 & v.hs4_shared)),
              "hs_chapter": float(hs == W["hs_chapter"] and hs > 0), "goods_own": gown / unit,
              "goods_other": goth / unit})
    if not goods and (rep.hs4 or rep.goods) and (v.hs4 or v.goods):
        goods = W["goods_contradict"]                         # both name goods, and nothing in common
        x["goods_contradict"] = 1.0
    s += goods
    # the rarer words it shares with the documents' titles; layer 3's summary counts for less than the report's own
    counted = set(gw) | set(gw2)
    wown, ws = _idf_sum((rep.words & mine) - counted, idf)
    woth, ws2 = _idf_sum((rep.words & v.words) - mine - counted, idf)
    ssum, ss = _idf_sum((rep.summary & v.words) - counted - set(ws) - set(ws2), idf)
    x.update({"words_own": wown / unit, "words_other": woth / unit, "words_summary": ssum / unit})
    if ws or ws2 or ss:
        s += min(W["words"], (wown + W["other_share"] * woth + W["summary_share"] * ssum) / unit)
        reasons.append("words: " + ", ".join((ws + ws2 + ss)[:4]))
    # a duty rate the report states and the measure's documents set
    rate = rep.rates & v.rates or rep.rates & v.rates_shared
    rare = max((idx.rate_idf.get(r, 1.0) for r in rate), default=0.0) if W["rate_rarity"] else 1.0
    x["rate"] = (1.0 if rep.rates & v.rates else 0.5 if rate else 0.0) * rare
    if rate and W["rate"]:
        s += W["rate"] * x["rate"]
        reasons.append("rate: " + ", ".join(f"{r:g}%" for r in sorted(rate)[:3]))
    # dates: one the report states; a document near the report is context, not evidence
    eff = v.start
    dated = False
    if rep.date and ((eff and abs((eff.date() - rep.date).days) <= 1)
                     or any(abs((t.date() - rep.date).days) <= 1 for t in v.times)):
        s += W["date"]
        dated = True
        x["date"] = 1.0
        reasons.append(f"the date the report states, {rep.date.isoformat()}")
    elif rep.month and ((eff and eff.isoformat()[:7] == rep.month) or any(t.isoformat()[:7] == rep.month
                                                                           for t in v.times)):
        s += W["month"]
        dated = True
        x["month"] = 1.0
        reasons.append(f"the month the report states, {rep.month}")
    near = any(rep.t - NEAR_BEFORE <= t <= rep.t + NEAR_AFTER and d.get("stage") in MOVES
               for d, t in zip(v.docs, v.times))
    x["near"] = float(near)
    if near and W["near"]:
        s += W["near"]
        reasons.append("a document within weeks of the report")
    heading = bool(rep.hs4 & (v.hs4 | v.hs4_shared))
    named = bool(law or heading or gw or gw2 or ws or ws2 or ss)          # its name, its goods, its documents' words
    timed = bool(dated or (rate and W["rate"]))
    if o["evidence"] and not (named or rep.basis or timed):
        return None             # nothing in the report itself points to it: its countries and its timing are not enough
    if o["narrow"] and inst in ("export_control", "adcvd") and not (named or timed):
        return None             # one of many rules or cases: the legal basis and a country do not single it out
    if o["weak"] and not (law or rep.basis) and inst not in NAMED_GOODS:
        # A report that names no law and no legal basis, a measure on countries. When the report is about a trade
        # agreement (its talks, its review, a deal), the country and the goods it shares with the measure fit every
        # measure on that partner: the reports on the USMCA review named Canada, dairy and autos, and so do the
        # Section 338 duties. Something must single the measure out: an HS heading, the day of one of its steps or a
        # rate no other measure sets. Asked of every such report ("any", "word", "strict"), the same test also drops
        # the reports of the day a measure is signed, which state its country, its goods and its rate and no more
        mode = o["weak"]
        single = bool(heading or x.get("date") or (rate and rare >= 1.0 - 1e-9))
        word = bool(ws or ws2 or ss)
        if mode is True:
            drop = rep.instrument == "trade_agreement" and not single
        elif mode == "strict":
            drop = not (heading or word)
        else:
            drop = not (single or word or (mode == "word" and any(
                idf.get(w, 0.0) >= 2 * idx.unit - 1e-9 for w in gw + gw2)))
        if drop:
            return None
    # how much of the measure's own name the report uses: all of it when a heading of its own documents is named
    whole = _idf_sum(mine, idf)[0]
    own = 1.0 if rep.hs4 & v.hs4 else _idf_sum((rep.goods | rep.words | rep.summary) & mine, idf)[0] / whole if whole else 0.0
    return Hit(view=v, score=s, reasons=reasons, own=own, weak=timed and not (named or rep.basis), x=x)


@dataclass
class Link:
    """A measure a storyline is about: the best score one of its reports gives it, how many of its reports link to
    it, why, and the measure as it stood at as_of. `by`: "model" when a stored answer of the linking job names it for
    one of the reports (v2/link_store.py; its reason is then the answer's sentence of evidence), else "rules"."""

    view: View
    score: float
    support: int
    reasons: list[str] = field(default_factory=list)
    reports: list[str] = field(default_factory=list)
    by: str = "rules"

    @property
    def measure_id(self) -> str:
        return self.view.id

    def public(self) -> dict:
        return {**self.view.public(), "score": round(self.score, 2), "support": self.support,
                "reasons": self.reasons, "by": self.by}


def link_report(r: dict, data: dict, as_of: datetime, threshold: float | None = None) -> list[Hit]:
    """The measures one report is about, best first: those scoring at least the threshold and within MARGIN of its
    best."""
    th = THRESHOLD if threshold is None else threshold
    if not about_us(r) or ts(r["crawl_time"]) > as_of:
        return []
    idx = _index(data, as_of)
    # the live path re-reads a story from its full text under the same id: the fields read are part of the key
    key = (th, MARGIN, *OPT.values(), *W.values(), *(json.dumps(r.get(k), sort_keys=True, default=str) for k in _READ))
    got = idx.memo.get(key)
    if got is not None:
        return got
    rep = _report(r)
    hits = [h for v in idx.views if (h := score(rep, v, idx)) and h.score >= th]
    if OPT["siblings"]:        # of one legal basis, the measures the report names best, when it names any of them
        top: dict[str, float] = {}
        for h in hits:
            top[h.view.instrument] = max(top.get(h.view.instrument, 0.0), h.own)
        hits = [h for h in hits if h.own >= SIBLING_SHARE * top[h.view.instrument]]
    best = max((h.score for h in hits), default=0.0)
    out = sorted([h for h in hits if h.score >= best - MARGIN], key=lambda h: (-h.score, h.view.id))
    if OPT["unique"] and len(out) > 1:      # a rate or a date that several measures fit singles out none of them
        out = [h for h in out if not h.weak]
    with _INDEX_LOCK:
        if len(idx.memo) > 50_000:
            idx.memo.clear()
        idx.memo[key] = out
    return out


_READ = ("id", "crawl_time", "category", "title", "summary", "measure_name", "products", "hs_codes", "implementers",
         "affected", "instrument", "effective_date", "stage", "announced_rate")      # the report fields the linker reads


# the rules a shortlist switches off (v2/verify.RELAX): a stored link is ordered by the score the shortlist gave it
_RELAXED = ("evidence", "narrow", "weak", "bill", "kind")


def _stored(r: dict, line: link_store.Line, data: dict, as_of: datetime) -> list[tuple[View, float]]:
    """The measures a stored answer names, as they stood at as_of, each with the rules' score for it (the order
    only: the answer decided the link). An id the record has since replaced is read as the measure that carries it
    as an alias; a measure gone from the record, or with no document by as_of, is left out."""
    idx = _index(data, as_of)
    key = ("stored", line.n, line.asked_at, line.fields)
    got = idx.memo.get(key)
    if got is not None:
        return got
    with _INDEX_LOCK:
        if idx.by_id is None:
            idx.by_id = {v.id: v for v in idx.views}
    canon = data.get("by_id") or {}
    rep, out, seen = None, [], set()
    for mid in line.measures:
        m = canon.get(mid)
        v = idx.by_id.get(m["measure_id"] if m else mid)
        if v is None or v.id in seen:
            continue
        seen.add(v.id)
        rep = rep or _report(r)
        h = score(rep, v, idx, {**OPT, **dict.fromkeys(_RELAXED, False)})
        out.append((v, h.score if h else 0.0))
    with _INDEX_LOCK:
        if len(idx.memo) > 50_000:
            idx.memo.clear()
        idx.memo[key] = out
    return out


def link(reports: list[dict], data: dict | None, as_of: datetime, threshold: float | None = None) -> list[Link]:
    """The official measures a storyline is about, as of `as_of`, best first; empty when it is news-only. Only the
    reports seen by as_of and the documents public by then are read (PLAN.md step 2: the card calls it with now,
    forecasting with the time a forecast is issued or settled, a replay with each past day).

    Per report: the stored answer of the linking job when the store holds one that rests on nothing later than
    as_of (v2/link_store.py; docs/official-verification/PLAN_LINKS.md), else the rules (link_report). An answer that
    names no measure stands: the rules are not asked again for that report. With no store (API_LINKS_DIR unset or
    empty), or when a threshold is given (the rules being measured), every report is linked by the rules."""
    if not data:
        return []
    store = link_store.STORE if threshold is None and link_store.STORE.on() else None
    out: dict[str, Link] = {}
    for r in reports:
        line = None
        if store is not None and about_us(r) and ts(r["crawl_time"]) <= as_of:
            line = store.of(str(r.get("id")), link_store.fingerprint(r, _READ), as_of)
        if line is not None:
            why = [line.evidence] if line.evidence else []
            got = [(v, s, why, "model") for v, s in _stored(r, line, data, as_of)]
        else:
            got = [(h.view, h.score, h.reasons, "rules") for h in link_report(r, data, as_of, threshold)]
        for v, s, reasons, by in got:
            k = out.get(v.id)
            if k is None:
                out[v.id] = Link(view=v, score=s, support=1, reasons=reasons, reports=[r["id"]], by=by)
            else:
                k.support += 1
                k.reports.append(r["id"])
                # a stored answer speaks for the link before the rules do; of one kind, the better score
                if (by == "model" and k.by != "model") or (by == k.by and s > k.score):
                    k.score, k.reasons, k.by = s, reasons, by
    return sorted(out.values(), key=lambda k: (-k.score, -k.support, k.measure_id))


# --- announced against decided (step 6 of docs/official-verification/PLAN_V2.md) -------------------------------------

DECISION_SPAN = timedelta(days=7)      # one decision's documents: the action, its notice, the agency's release
ANNOUNCING = ("rumor", "proposal")     # a report of something still ahead; "passed" is the decision's own news


def announces(r: dict) -> bool:
    """A report worth remembering for the day its measure is decided: about a US measure still ahead, stating a duty
    rate or the day it would start."""
    return (about_us(r) and r.get("stage") in ANNOUNCING
            and (r.get("announced_rate") is not None or len(str(r.get("effective_date") or "")) >= 10))


def decided_at(v: View) -> datetime | None:
    """When the measure was decided: its first decided document. None for a proposal, and for an AD/CVD case (the
    record holds no margins to put beside an announced rate)."""
    if v.stage == "proposal" or v.instrument == "adcvd":
        return None
    return next((t for d, t in zip(v.docs, v.times) if d.get("stage") in ("passed", "in_force")), None)


def _agreed(values: list, speaking: int) -> list:
    """What the reports state: the value most of them give and any other that at least half as many give, each by
    two reports at least (one, when fewer than four speak). One report in many is as likely an error, and a report on
    one measure often cites another's rate."""
    c = Counter(values)
    floor = max(2 if speaking >= 4 else 1, max(c.values(), default=0) / 2)
    return sorted(v for v, k in c.items() if k >= floor)


def _rates_text(rates: list[float]) -> str:
    rs = [f"{r:g}%" for r in rates]
    return rs[0] if len(rs) == 1 else f"{rs[0]} and {rs[1]}" if len(rs) == 2 else f"{rs[0]} to {rs[-1]}"


def _day_text(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.day} {d:%B %Y}"


def landings(reports: list[dict], data: dict | None, as_of: datetime, since: datetime | None = None) -> list[dict]:
    """How each measure decided since `since` landed against what the news had announced, as of `as_of`.

    The decision is the measure's first decided document; a later change to a measure already decided is not one
    (the generic-drug tariffs of July 2026 were announced as a schedule years ahead, on a measure in force). The
    announcement: the reports seen before it that `announces`, that the linker ties to this measure alone (a report
    tied to several says nothing about which rate is whose) and by its name, the law it carries out or its legal
    basis. Announced: the rates and the start day most of them state (`_agreed`). Decided: the rates that every
    document of the decision stating one agrees on (its documents are those of its first DECISION_SPAN; a notice
    also repeats the figures of the comments it answers, the action itself does not) and the start as the record
    knows it. An AD/CVD case is left out: the record holds no margins. `announced` is None when no such report
    states a rate or a day that the decision also gives; the entry still says the measure was looked at."""
    if not data:
        return []
    per: dict[str, list[dict]] = {}
    for r in reports:
        if not announces(r):
            continue
        hits = link_report(r, data, as_of)
        if len(hits) == 1 and (hits[0].x.get("law") or hits[0].x.get("basis_named")):
            per.setdefault(hits[0].view.id, []).append(r)
    out = []
    for v in _index(data, as_of).views:
        at = decided_at(v)
        if at is None or (since is not None and at < since):
            continue
        docs = [d for d, t in zip(v.docs, v.times) if d.get("stage") in ("passed", "in_force") and t <= at + DECISION_SPAN]
        stated = [{float(x) for x in d["rates"]} for d in docs if d.get("rates")]
        rates = sorted(set.intersection(*stated)) if stated else []
        start = v.effective_at()
        got = {"rates": rates, "date": start.date().isoformat() if start else None,
               "document": {"date": docs[0].get("date"), "title": docs[0].get("title"), "url": docs[0].get("url"),
                            "source": docs[0].get("source_label")}}
        before = sorted((r for r in per.get(v.id, []) if ts(r["crawl_time"]) < at), key=lambda r: str(r["crawl_time"]))
        said_rates = _agreed([float(r["announced_rate"]) for r in before
                              if r.get("announced_rate") is not None and float(r["announced_rate"]) > 0], len(before))
        days = []
        for r in before:
            try:
                days.append(date.fromisoformat(str(r.get("effective_date") or "")[:10]).isoformat())
            except ValueError:
                continue
        day = max(_agreed(days, len(before)), key=lambda d: (days.count(d), d), default=None)
        said = None
        if (said_rates and rates) or (day and got["date"]):       # something of each side to put beside the other
            said = {"rates": said_rates if rates else [], "date": day if got["date"] else None,
                    "reports": len(before), "first_seen": str(before[0]["crawl_time"]),
                    "last_seen": str(before[-1]["crawl_time"]),
                    "sources": [{"title": r.get("title"), "source": r.get("source"), "url": r.get("url"),
                                 "crawl_time": str(r["crawl_time"])} for r in before[-3:]]}

            def side(word: str, x: dict) -> str:
                bits = ([_rates_text(x["rates"])] if x["rates"] and said["rates"] else []) + (
                    [f"from {_day_text(x['date'])}"] if x["date"] and said["date"] else [])
                return f"{word} {' '.join(bits)}"

            text = f"{side('Announced', said)}; {side('decided', got)}."
        out.append({"measure_id": v.id, "decided_at": at.astimezone(UTC).isoformat(timespec="seconds"),
                    "computed_at": as_of.astimezone(UTC).isoformat(timespec="seconds"),
                    "record_built_at": data.get("built_at"), "announced": said, "decided": got,
                    "text": text if said else None})
    return out

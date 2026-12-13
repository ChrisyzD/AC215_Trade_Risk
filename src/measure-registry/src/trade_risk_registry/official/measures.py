"""Documents -> measures (offline, rules only).

A measure is one action under one legal basis, with every official document about it on a dated timeline. The
documents are first merged into **acts** (a White House post and its Federal Register publication are one act; so
are an FR document and its republication). Acts are then grouped, by instrument:

| instrument | one measure per | how later acts join |
|---|---|---|
| adcvd | Commerce case number (A-570-198); a USITC number before Commerce opens a case | case numbers; ITC numbers, mapped to cases through USITC orders or by country, product and time |
| s301 | USTR docket (dockets filed together are one, and so are the dockets of a later step that cites the investigation's docket and names its subject); USTR's announcement of a new investigation until its notice is out | dockets; FR citations; a USTR release, the notice it announces; a document with no docket, the investigation of the same country it names |
| export_control | regulation (RIN), else docket, else the rule itself | the same keys |
| s232, s201 | product: the first act on a product starts it (for a safeguard, the USITC investigation) | product words (one set inside the other, or Jaccard >= 0.6); a Section 232 decision whose goods match nothing, the undecided investigation it says it rests on; the documents it cites only when it names no product |
| s338, s122, ieepa, other | signed action whose title says what it does to imports | the documents it cites; a modification citing nothing known, the same-country measure with the most title words in common |

A modification, suspension or ending joins **every** measure it cites (membership, not merging), so one order that
amends three proclamations appears on all three timelines without fusing them; a measure of another instrument only
if its own authority clause names that instrument. CBP messages (CSMS) and CBP notices only join (CBP's FR notices by
what their title and summary cite). An act that would start a measure must be a proposal or a decision; anything
else that cites nothing known stays unattached (counted in the manifest).

Earlier steps and ids. A measure starts at its first official step, and a later, fuller archive can find an
earlier one: USTR announces an investigation days before the Federal Register notice gives it a docket; a safeguard
proclamation follows a USITC investigation by months. The measure keeps every id it has had in `aliases` (the
announcement's, the decision's), so an id already published still resolves.

Documents shared by several measures. Section 338 on Canada is three proclamations (alcoholic beverages, dairy, motor
vehicles) with one suspension and CBP messages about all three. Two rules keep such a document from spreading one
measure's details to its siblings:

- Joining (`_directly`, the instruments grouped by citation): an act that cites a measure through a document only that
  measure holds joins it; a measure it reaches only through a shared document (the suspension) is dropped when
  another is reached directly. A modification of the motor-vehicle proclamation that also cites the suspension joins
  motor vehicles only. An act that reaches none directly joins all it cites, as before.
- Goods and rates (tariff instruments): `hs`, `ch99` and `rates` come from the documents only this measure holds. What a
  shared document lists goes to `hs_shared`, `ch99_shared` and `rates_shared`, since it does not say whose goods it
  names; a measure with codes only there is flagged for review. A shared document's codes listed under a chapter 99
  heading are the goods of the measure whose own documents write that heading's list (CBP's consolidated list of
  the Section 338 duties, by heading: `goods`). AD/CVD keeps them together: a document shared by an AD and a CVD
  case, or by several countries' cases of one investigation, covers the same goods.

The goods are a running list (`goods`): a document's codes go on, the codes its lists take off ('deleting the
following subheadings', 'Products No Longer Covered') come off, in the order the documents became public. `hs` is the
list at `as_of`; `hs_removed` what came off it and stayed off. Each timeline entry says what its document did to the
list, so that a reader can see the goods as they stood at any time.

Stage of a measure: the highest of proposal < passed < in_force it has reached by `as_of`. For duties set by
proclamation, order or USTR notice, in_force means the start time has passed (`schedule`); `in_force_evidence` says
whether CBP's own implementation record exists for it ('cbp': a CSMS message, or a CBP notice in the Federal
Register) or only the signed text gives the start ('text'). The CSMS archive starts in September 2026, so older
measures often have only 'text'. AD/CVD duties are in force from the publication of Commerce's order; a rule from its
effective date. A measure has ended at an ending document, a negative determination, or the end its decision states
(a Section 122 surcharge's 150 days) once that has passed.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from . import classify, countries, documents, readings

TARIFF = ("s232", "s301", "s122", "s338", "s201", "ieepa", "other")
LABELS = {
    "s232": "Section 232 (national security)", "s301": "Section 301 (unfair trade practices)",
    "s122": "Section 122 (balance of payments)", "s338": "Section 338 (discrimination)",
    "s201": "Section 201 (safeguard)", "ieepa": "IEEPA (emergency powers)",
    "adcvd": "Antidumping / countervailing duty", "export_control": "Export controls (BIS rule)",
    "other": "Other presidential tariff action",
}
SOURCE_LABELS = {"federal_register": "Federal Register", "public_inspection": "Federal Register (public inspection)",
                 "white_house": "White House", "csms": "CBP (CSMS)", "usitc": "USITC", "ustr_press": "USTR",
                 "derived": "From the documents"}
_FAMILY_GENERIC = frozenset(
    "section 232 201 national security investigation notice request public comment adoption procedure process tariff "
    "inclusion exclusion duty implementation guidance update updated information csms cert certification testing "
    "environment trade act adjusting adjust action measure presidential proclamation executive order safeguard "
    "regime further strengthening modifying amendment amendments competition facilitate positive adjustment "
    "addressing threat ensuring resilience economic through new rule interim final temporary".split())


def ts(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def iso(t: datetime | None) -> str | None:
    return t.astimezone(UTC).isoformat(timespec="seconds") if t else None


@dataclass(eq=False)                      # acts and measures are compared by identity
class Act:
    docs: list[dict]
    key: str
    instrument: str | None
    stage: str | None
    role: str | None
    available_at: datetime
    title: str
    product: str
    words: frozenset
    title_words: frozenset
    keys: set
    cites: set
    countries: list
    all_partners: bool
    agency: str
    instruments: frozenset = frozenset()     # every authority its documents name (an order may invoke IEEPA and 232)
    investigated: frozenset = frozenset()    # the goods a Section 232 decision says were investigated, as product words

    @property
    def is_release(self) -> bool:
        """A USTR press release on its own (not yet, or never, the same act as a notice)."""
        return all(d["source"] == "ustr_press" for d in self.docs)

    @property
    def is_cbp(self) -> bool:
        """CBP's implementation record: a CSMS message, or a CBP notice in the Federal Register."""
        return any(d["source"] == "csms" or d["agency"] == "cbp" for d in self.docs)

    @property
    def is_usitc(self) -> bool:
        """A USITC investigation record. It is dated by its first step and staged by its furthest, for every case
        in it: a measure reads the record's dated steps (`events`), never the act's own date and stage."""
        return all(d["source"] == "usitc" for d in self.docs)


@dataclass(eq=False)
class Measure:
    instrument: str
    key: str
    acts: list[Act] = field(default_factory=list)
    words: frozenset = frozenset()
    more_words: list = field(default_factory=list)   # other names of its goods (a decision's, joined to its investigation)
    keys: set = field(default_factory=set)
    aliases: set = field(default_factory=set)
    country: str | None = None
    kind: str | None = None          # AD or CVD
    joined_by_words: bool = False    # a modification joined by title words, not by a citation

    def add(self, act: Act) -> None:
        if act not in self.acts:
            self.acts.append(act)
            self.keys |= act.keys


# ---------------------------------------------------------------- acts

def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def acts_from(docs: list[dict]) -> list[Act]:
    """Merge documents that are the same act: `same_as` (White House <-> FR) and shared FR document numbers."""
    parent = {d["doc_id"]: d["doc_id"] for d in docs}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        if a in parent and b in parent:
            parent[find(a)] = find(b)

    by_frdoc: dict[str, str] = {}
    for d in docs:
        for o in d.get("same_as") or []:
            union(d["doc_id"], o)
        for k in d["keys"]:
            if k.startswith("FRDOC:"):
                if k in by_frdoc:
                    union(d["doc_id"], by_frdoc[k])
                by_frdoc[k] = d["doc_id"]
    groups: dict[str, list[dict]] = defaultdict(list)
    for d in docs:
        groups[find(d["doc_id"])].append(d)
    out = []
    for group in groups.values():
        group.sort(key=lambda d: (d["available_at"] or "", d["doc_id"]))
        fr = [d for d in group if d["source"] in ("federal_register", "public_inspection")]
        classified = [d for d in fr if d["instrument"]] + [d for d in group if d["instrument"] and d not in fr]
        primary = classified[0] if classified else (fr or group)[0]
        wh = next((d for d in group if d["source"] == "white_house"), None)
        key = (f"wh-{wh['number']}" if wh else f"fr-{fr[0]['number']}" if fr else _slug(group[0]["doc_id"]))
        keys = set().union(*(set(d["keys"]) for d in group))
        cites = set().union(*(set(d["cites"]) for d in group)) - keys
        title = (fr[0]["title"] if fr else primary["title"]) or ""
        product = primary.get("product") or ""
        out.append(Act(
            docs=group, key=_slug(key), instrument=primary["instrument"], stage=primary["stage"], role=primary["role"],
            available_at=min(ts(d["available_at"]) for d in group if d["available_at"]), title=title, product=product,
            words=classify.product_words(product) - _FAMILY_GENERIC,
            title_words=classify.product_words(title) - _FAMILY_GENERIC, keys=keys, cites=cites,
            countries=primary.get("countries") or [], all_partners=any(d.get("all_partners") for d in group),
            agency=primary["agency"], instruments=frozenset(i for d in group for i in d.get("instruments") or []),
            investigated=classify.product_words(next((d["investigated"] for d in group if d.get("investigated")), ""))
            - _FAMILY_GENERIC))
    return sorted(out, key=lambda a: (a.available_at, a.key))


# ---------------------------------------------------------------- grouping

def related(act: Act, words: frozenset) -> bool:
    """Product words: one set inside the other, or Jaccard >= 0.6. A phrase-less act uses its title's words, and
    then only a measure whose words all appear in that title matches."""
    if not words:
        return False
    if act.words:
        p = act.words
        if p <= words or words <= p:
            return True
        return len(p & words) / len(p | words) >= 0.6
    return bool(act.title_words) and words <= act.title_words


def _cited(act: Act, measures: list[Measure]) -> list[Measure]:
    return [m for m in measures if act.cites & m.keys]


CITATION_FAMILY = ("ieepa", "s122", "s338", "other")     # the instruments citation_family groups


def _directly(act: Act, cited: list[Measure], pool: list[Measure]) -> list[Measure]:
    """Of the measures an act cites, those it reaches through a document only that measure holds; all of them if it
    reaches none that way. `pool` is every measure so far, to count who holds each act. Only when every cited measure
    is one citation_family groups: AD/CVD cases, dockets and product families are matched by their own keys."""
    if len(cited) < 2 or any(m.instrument not in CITATION_FAMILY for m in cited):
        return cited
    held: dict[int, int] = defaultdict(int)
    for m in pool:
        for a in m.acts:
            held[id(a)] += 1
    direct = [m for m in cited if any(act.cites & a.keys for a in m.acts if held[id(a)] == 1)]
    return direct or cited


def product_joins(act: Act, candidates: list[Measure]) -> list[Measure]:
    """Product first: a proclamation on copper cites the steel proclamation in passing (stacking rules) and must
    not join steel. Citations decide only for a document that names no product."""
    by_product = [m for m in candidates if related(act, m.words) or any(related(act, w) for w in m.more_words)]
    if by_product or act.words:
        return by_product
    return _cited(act, candidates)


def _investigation_of(act: Act, candidates: list[Measure]) -> list[Measure]:
    """The investigation a decision says it rests on, when its own goods match no measure: the one undecided measure
    whose goods are all among those the decision says were investigated. The trucks investigation ('Imports of
    Trucks') ended in a proclamation on 'Medium- and Heavy-Duty Vehicles, ... and Buses', which reports 'his
    investigation into the effects of imports of medium- and heavy-duty vehicles (MHDVs) (such as trucks), ...'."""
    if act.stage != "passed" or not act.investigated:
        return []
    found = [m for m in candidates if m.words and m.words <= act.investigated
             and not any(a.stage == "passed" for a in m.acts)]
    return found if len(found) == 1 else []


def _safeguard_key(act: Act) -> str | None:
    """A safeguard case is known by its USITC number (TA-201-79), whichever of its documents is seen first."""
    return next((_slug(k[4:]) for k in sorted(act.keys) if k.startswith("INV:TA-201-")), None)


def product_family(acts: list[Act], instrument: str, measures: list[Measure], loose: list[Act]) -> None:
    mine: list[Measure] = []
    for act in acts:
        joined = product_joins(act, mine)
        if not joined and (found := _investigation_of(act, mine)):
            joined = found
            for m in found:
                m.more_words.append(act.words)
        if joined:
            for m in joined:
                m.add(act)
        elif act.role in ("root", "member") and act.stage in ("proposal", "passed") and act.words:
            m = Measure(instrument, (_safeguard_key(act) if instrument == "s201" else None) or act.key, words=act.words)
            m.add(act)
            mine.append(m)
        else:
            loose.append(act)
    for m in mine:
        # a measure that starts at an investigation was known by its decision while the record lacked that step
        decision = next((a for a in sorted(m.acts, key=lambda a: a.available_at)
                         if a.stage == "passed" and a.role == "root" and a.agency == "president"), None)
        if decision is not None and decision.key != m.key:
            m.aliases.add(decision.key)
    measures += mine


def _same_subject(act: Act, candidates: list[Measure]) -> Measure | None:
    """A modification that cites nothing known: the measure with the same countries whose first title shares the
    most words with it (Jaccard >= 0.25). Countries must be named on both sides."""
    if not act.countries:
        return None
    best, score = None, 0.25
    for m in candidates:
        root = m.acts[0]
        if set(root.countries) != set(act.countries):
            continue
        s = len(act.title_words & root.title_words) / max(1, len(act.title_words | root.title_words))
        if s >= score:
            best, score = m, s
    return best


def _may_join(act: Act, m: Measure) -> bool:
    """A signed document joins a measure of another instrument only if its own authority clause names that
    instrument (the UK deal's order invokes section 232 and amends the steel duties; the Israel agreement's
    proclamation only mentions them)."""
    return m.instrument == act.instrument or m.instrument in act.instruments


def citation_family(acts: list[Act], instrument: str, measures: list[Measure], loose: list[Act]) -> None:
    mine: list[Measure] = []
    for act in acts:
        cited = _directly(act, [m for m in _cited(act, measures + mine) if _may_join(act, m)], measures + mine)
        # a decision joins the proposal it cites; a modification, ending or notice joins what it cites
        undecided = [m for m in cited if m.instrument == instrument and not any(a.stage == "passed" for a in m.acts)]
        if act.role == "root" and act.stage in ("proposal", "passed") and not undecided:
            m = Measure(instrument, act.key, words=act.words)
            m.add(act)
            mine.append(m)
        elif cited:
            for m in (undecided or cited):
                m.add(act)
        elif act.role == "member" and (near := _same_subject(act, [x for x in measures + mine if x.instrument == instrument])):
            near.add(act)                 # 'Progress on the Situation at Our Northern Border' cites only by date
            near.joined_by_words = True
        elif act.stage in ("proposal", "passed") and act.role != "join_only":
            m = Measure(instrument, act.key, words=act.words)     # a modification of a pre-2025 action
            m.add(act)
            mine.append(m)
        else:
            loose.append(act)
    measures += mine


SAME_INVESTIGATION = 0.6


def _same_investigation(act: Act, candidates: list[Measure]) -> Measure | None:
    """The Section 301 investigation a document without a docket names: the one measure on the same countries whose
    subject shares the most words with the document's title (Jaccard >= 0.6 over classify.subject_words). USTR's
    notice of action on Nicaragua carries no docket; its title names the investigation word for word. A document
    that lists several economies (documents.economies_listed) names an investigation of all of them: the release on
    14 of the 16 investigations of structural excess capacity."""
    if not act.countries:
        return None
    words = classify.subject_words(act.title)
    several = len(act.countries) >= documents.ECONOMIES_MIN
    scored = []
    for m in candidates:
        root = next((a for a in m.acts if not a.is_release), m.acts[0])
        theirs = classify.subject_words(root.title)
        same = set(root.countries) == set(act.countries) or (several and set(act.countries) <= set(root.countries))
        if same and words and theirs:
            scored.append((len(words & theirs) / len(words | theirs), id(m), m))
    scored.sort(key=lambda x: (-x[0], x[1]))
    if scored and scored[0][0] >= SAME_INVESTIGATION and (len(scored) == 1 or scored[0][0] > scored[1][0]):
        return scored[0][2]
    return None


def _subject_shared(a: Act, b: Act) -> float:
    """How much of their subject two Section 301 titles share (Jaccard over classify.subject_words)."""
    x, y = classify.subject_words(a.title), classify.subject_words(b.title)
    return len(x & y) / len(x | y) if x and y else 0.0


def docket_family(acts: list[Act], prefix: str, instrument: str, measures: list[Measure], loose: list[Act]) -> None:
    """One measure per docket group: the dockets that appear on one document together, and the dockets of a later
    step that cites the investigation's docket and names its subject. USTR opened sixteen investigations of
    structural excess capacity under one docket and filed each economy's determination under a docket of its own,
    with one more for the hearing: all of it is one investigation.

    The measure is named by the first docket of its earliest document, so that its id does not move as documents
    arrive; the first docket of every other document is kept as an alias (an earlier build may have named it so)."""
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    docketed = [(act, ds) for act in acts if (ds := sorted(k for k in act.keys if k.startswith(prefix)))]
    first: dict[str, Act] = {}                 # a docket -> the earliest act filed under it
    for act, ds in docketed:
        for d in ds:
            find(d)
            if d not in first or (act.available_at, act.key) < (first[d].available_at, first[d].key):
                first[d] = act
        for d in ds[1:]:
            parent[find(d)] = find(ds[0])
    for act, ds in docketed:
        for c in sorted(k for k in act.cites if k.startswith(prefix) and k in first):
            if first[c].available_at < act.available_at and _subject_shared(act, first[c]) >= SAME_INVESTIGATION:
                parent[find(ds[0])] = find(c)
    by_root: dict[str, Measure] = {}
    for act, ds in sorted(docketed, key=lambda x: (x[0].available_at, x[0].key)):
        name = _slug(ds[0].split(":", 1)[1])
        if (r := find(ds[0])) not in by_root:
            by_root[r] = Measure(instrument, name)
        elif name != by_root[r].key:
            by_root[r].aliases.add(name)
    mine = list(by_root.values())
    cited_by: dict[str, Measure] = {}          # what the docketed documents cite -> their measure
    for act in acts:
        ds = [k for k in act.keys if k.startswith(prefix)]
        if ds:
            by_root[find(ds[0])].add(act)
            for c in act.cites:
                cited_by.setdefault(c, by_root[find(ds[0])])
    # the notices first: a release joins the measure of the notice it announces, which may itself have no docket
    for act in sorted(acts, key=lambda a: a.is_release):
        if any(k.startswith(prefix) for k in act.keys):
            continue
        # a document without a docket joins what it cites, or the docket whose documents cite it (an initiation
        # filed without a docket, cited by the determinations filed under one)
        cited = _cited(act, mine) or list({id(m): m for k in act.keys if (m := cited_by.get(k))}.values())
        # ... or, for a Section 301 step that is not the start of an investigation, the investigation it names
        if not cited and instrument == "s301" and not (act.role == "root" and act.stage == "proposal") and \
                (near := _same_investigation(act, [m for m in mine if m.acts])):
            cited = [near]
        if cited:
            for m in cited:
                m.add(act)
                if act.is_release and act.role == "root":
                    m.aliases.add(act.key)      # the id the measure had while only USTR's announcement was out
        elif act.stage in ("proposal", "passed") and act.role != "join_only":
            m = Measure(instrument, act.key, words=act.words)
            m.add(act)
            mine.append(m)
        else:
            loose.append(act)
    measures += [m for m in mine if m.acts]


def _commerce_countries(acts: list[Act]) -> dict[str, str]:
    """Commerce country codes learned from notices with one case number and one country, over the static table."""
    learned = dict(countries.COMMERCE)
    for act in acts:
        cases = [k[5:] for k in act.keys if k.startswith("CASE:")]
        if len(cases) == 1 and len(act.countries) == 1:
            learned[cases[0].split("-")[1]] = act.countries[0]
    return learned


def adcvd_family(acts: list[Act], measures: list[Measure], loose: list[Act]) -> None:
    commerce = [a for a in acts if a.agency == "ita"]
    prefixes = _commerce_countries(commerce)
    cases: dict[str, Measure] = {}
    for act in commerce:
        for k in sorted(k for k in act.keys if k.startswith("CASE:")):
            c = k[5:]
            if c not in cases:
                cases[c] = Measure("adcvd", _slug(c), words=act.words, country=prefixes.get(c.split("-")[1]),
                                   kind="AD" if c.startswith("A") else "CVD")
            cases[c].add(act)
            if not cases[c].words and act.words:
                cases[c].words = act.words
        for old, new in (pair for d in act.docs for pair in d.get("renumbered") or []):
            if new in cases:                 # the number the case was first published under still finds it
                cases[new].aliases.add(old)
    inv: dict[str, Measure] = {}

    def match(number: str, country: str | None, words: frozenset, when: datetime) -> Measure | None:
        kind = "CVD" if number.startswith("701") else "AD"
        best, score = None, 0.0
        for m in cases.values():
            if m.kind != kind or not country or m.country != country or not m.words:
                continue
            first = min(a.available_at for a in m.acts)
            if abs((first - when).days) > 400:
                continue
            s = len(words & m.words) / len(words | m.words) if words else 0.0
            if (words <= m.words or m.words <= words) and words:
                s = max(s, 0.75)
            if s >= 0.5 and s > score:
                best, score = m, s
        return best

    records = [a for a in acts if a.agency == "itc" and any(d["source"] == "usitc" for d in a.docs)]
    for act in records:
        rec = act.docs[0]
        by_case = {o.get("number"): o.get("case") for o in rec.get("orders") or []}
        for sub in rec.get("subs") or []:
            n = sub.get("number")
            if not n or n.startswith("TA-201"):
                continue
            raw_n = n.replace("-TA-", "-")
            m = cases.get(by_case.get(raw_n) or by_case.get(n) or "")
            if m is None:
                m = match(n, sub.get("country_code"), act.words, act.available_at)
            if m is None:
                m = inv.get(n) or Measure("adcvd", _slug(n), words=act.words, country=sub.get("country_code"),
                                          kind="CVD" if n.startswith("701") else "AD")
                inv[n] = m
            m.aliases.add(n)
            m.keys.add(f"INV:{n}")
            m.add(act)
    by_inv = {a: m for m in list(cases.values()) + list(inv.values()) for a in m.aliases}
    for act in acts:
        if act in commerce or act in records:
            continue
        hits = {id(m): m for k in act.keys if k.startswith("INV:") and (m := by_inv.get(k[4:]))}
        if not hits:
            for k in act.keys:
                if k.startswith("INV:"):
                    m = match(k[4:], (act.countries or [None])[0] if len(act.countries) == 1 else None, act.words,
                              act.available_at)
                    if m:
                        hits[id(m)] = m
        if hits:
            for m in hits.values():
                m.add(act)
        else:
            loose.append(act)
    measures += [m for m in list(cases.values()) + list(inv.values())
                 if any(a.stage not in (None, "procedural") for a in m.acts)]


def group(acts: list[Act]) -> tuple[list[Measure], list[Act]]:
    measures: list[Measure] = []
    loose: list[Act] = []
    joiners = [a for a in acts if a.role == "join_only" and a.agency in ("cbp",)]
    by_inst: dict[str, list[Act]] = defaultdict(list)
    for a in acts:
        if a.instrument and a not in joiners:
            by_inst[a.instrument].append(a)
    adcvd_family(by_inst.pop("adcvd", []), measures, loose)
    docket_family(by_inst.pop("s301", []), "DOCKET:USTR-", "s301", measures, loose)
    for inst in ("s232", "s201"):
        product_family(by_inst.pop(inst, []), inst, measures, loose)
    for inst in ("ieepa", "s122", "s338", "other"):
        citation_family(by_inst.pop(inst, []), inst, measures, loose)
    ec = by_inst.pop("export_control", [])
    keyed = []
    for a in ec:
        k = next((x for x in sorted(a.keys) if x.startswith("RIN:")), None) or \
            next((x for x in sorted(a.keys) if x.startswith("DOCKET:BIS-")), None)
        if k:
            a.keys.add(f"GROUP:{k}")
        keyed.append(a)
    docket_family(keyed, "GROUP:", "export_control", measures, loose)
    # CBP messages and notices, and anything left over: join what they cite, else (232/201) by product words
    for act in sorted(joiners + loose, key=lambda a: a.available_at):
        if act.instrument in ("s232", "s201"):
            cited = product_joins(act, [m for m in measures if m.instrument == act.instrument])
        elif act in joiners:
            cited = _cited(act, measures)
            same = [m for m in cited if m.instrument == act.instrument]
            cited = _directly(act, same or cited, measures)   # a CBP message about Section 338: the 338 measures it cites
        else:
            cited = _directly(act, [m for m in _cited(act, measures) if _may_join(act, m)], measures)
        for m in cited:
            m.add(act)
    attached = {id(a) for m in measures for a in m.acts}
    return measures, [a for a in joiners + loose if id(a) not in attached]


# ---------------------------------------------------------------- what a measure says

def own_event(m: Measure, e: dict) -> bool:
    """Whether a dated step of a USITC record is this measure's. A record covers every country's case of one
    investigation: an order names Commerce's case and the ITC number, one country's outcome the ITC number
    (documents.ids_events). A step that names neither is the whole investigation's: the petition, Commerce's dates,
    a vote with one outcome for all."""
    if m.instrument != "adcvd" or not (e.get("case") or e.get("inv")):
        return True
    names = {m.key} | {_slug(a) for a in m.aliases}
    return any(_slug(x) in names for x in (e.get("case"), e.get("inv")) if x)


def own_events(m: Measure) -> list[dict]:
    """The dated steps of the measure's USITC records that are its own."""
    return [e for a in m.acts for d in a.docs if d["source"] == "usitc" for e in d.get("events") or [] if own_event(m, e)]


def _starts(act: Act, floor: datetime | None = None) -> list[datetime]:
    """Start times an act states, from `floor` on. By default the floor is the act's own signing or publication:
    an earlier date in a signed text is a reference to an earlier action, not a start."""
    if floor is None:
        # implementing notices are often published a few days after the start they state (USTR's notice of July 28
        # for duties from July 24); a reference to an earlier action is months back
        floor = act.available_at - timedelta(days=10)
        signed = [ts(d["signed_on"] + "T00:00:00+00:00") for d in act.docs if d.get("signed_on")]
        if signed:
            floor = min(floor, min(signed) - timedelta(days=1))
    return sorted({t for d in act.docs for e in d.get("effective_times") or [] if (t := ts(e["at"])) >= floor})


def schedule(m: Measure) -> tuple[datetime | None, str | None, Act | None, bool]:
    """(start, 'cbp' or 'text', the act that states it, whether CBP has implementation records from the start on).

    The signed texts set the schedule: the first decision's start, moved later by a document published before that
    start (a suspension, a delay); never earlier. CBP's own start time wins when it falls on the same day or up to a week
    later (CBP states the implemented time; 'went into effect on ...' may report it after the fact). A CBP date
    before the schedule (a back-dated technical change) or long after it (a later change) does not move the start.
    With no start in the signed texts, CBP's earliest start is used."""
    passed = [a for a in m.acts if a.stage == "passed" and not a.is_cbp]
    floor = min((a.available_at for a in m.acts if a.stage == "passed"), default=None)
    if floor is None:
        return None, None, None, False
    when, src = None, None
    for a in sorted(passed, key=lambda a: a.available_at):
        starts = _starts(a)
        # a document published before the start can only delay it (a suspension, a pause): a rule carrying out
        # another part of the action ("Measures To Restrict Stockpiling of Polysilicon ...", in force at once) does
        # not bring the duties forward
        if starts and (when is None or (a.available_at < when and starts[0] > when)):
            when, src = starts[0], a
    cbp = sorted(((t, a) for a in m.acts if a.is_cbp for t in _starts(a, floor - timedelta(days=1))),
                 key=lambda x: x[0])
    week = timedelta(days=7)
    if when is None:
        return (cbp[0][0], "cbp", cbp[0][1], True) if cbp else (None, None, None, False)
    # same day, or a delay of up to a week; an earlier date in a CBP notice is a back-dated technical change
    near = sorted(((abs(t - when), t, a) for t, a in cbp if t.date() == when.date() or when <= t <= when + week),
                  key=lambda x: x[0])
    if near:
        return near[0][1], "cbp", near[0][2], True
    confirmed = any(a.is_cbp and a.available_at >= when - week for a in m.acts)
    return when, "text", src, confirmed


def _rule_effective(m: Measure) -> datetime | None:
    out = []
    for a in m.acts:
        if a.stage != "passed":
            continue
        for d in a.docs:
            if d.get("effective_on"):
                out.append(ts(d["effective_on"][:10] + "T05:00:00+00:00"))
            elif d.get("effective_times"):
                out.append(ts(d["effective_times"][0]["at"]))
            elif d.get("published_on"):
                out.append(ts(d["published_on"][:10] + "T12:00:00+00:00"))
    return min(out) if out else None


def _doc_starts(instrument: str, a: Act, d: dict) -> list[str]:
    """The start times a decided document sets: a tariff decision's or notice's stated effective times (from its own
    date on, as `_starts` reads them); an AD/CVD order's publication; an export-control rule's effective date."""
    if a.stage not in ("passed", "in_force"):
        return []
    if instrument in TARIFF:
        return [iso(t) for t in _starts(a)]
    if instrument == "adcvd" and a.stage == "in_force" and a.agency == "ita" and d.get("published_on"):
        return [d["published_on"][:10] + "T12:00:00+00:00"]
    if instrument == "export_control" and a.stage == "passed":
        if d.get("effective_on"):
            return [d["effective_on"][:10] + "T05:00:00+00:00"]
        if d.get("effective_times"):
            return [iso(ts(d["effective_times"][0]["at"]))]
    return []


def _effective(instrument: str, acts: list[Act], events: list[dict]) -> datetime | None:
    """When the duties (or the rule) start, as the given acts and USITC steps set it: `schedule` for tariffs, the
    first order for AD/CVD, the rule's effective date for export controls."""
    if instrument in TARIFF:
        return schedule(Measure(instrument, "", acts=list(acts)))[0]
    if instrument == "adcvd":
        orders = [ts(d["published_on"] + "T12:00:00+00:00") for a in acts if a.stage == "in_force" and a.agency == "ita"
                  for d in a.docs if d.get("published_on")]
        orders += [ts(e["date"] + "T12:00:00+00:00") for e in events if e["stage"] == "in_force"]
        return min(orders) if orders else None
    if instrument == "export_control":
        return _rule_effective(Measure(instrument, "", acts=list(acts)))
    return None


def schedule_history(m: Measure, events: list[dict]) -> list[dict]:
    """The start as it was known over time: when one first became known and each time it changed, oldest first,
    `[{"known_at", "effective_at"}]` (`effective_at` null when a later document dropped it). The API reads the
    measure's start as it stood at any time from it (step 3 of the plan: forecasts issued in the past, base rates)."""
    acts = sorted(m.acts, key=lambda a: a.available_at)
    dated = [(ts(e["date"] + "T12:00:00+00:00"), e) for e in events]
    out: list[dict] = []
    last = None
    for t in sorted({a.available_at for a in acts} | {t for t, _ in dated}):
        when = _effective(m.instrument, [a for a in acts if a.available_at <= t], [e for u, e in dated if u <= t])
        if when != last:
            out.append({"known_at": iso(t), "effective_at": iso(when)})
            last = when
    return out


def _says(d: dict, shared: bool, decided: bool, starts: list[str] | None = None, goods: dict | None = None) -> dict:
    """What one document says about whom and which goods, so that a reader of the timeline can see the measure as it
    stood at any time (the API's linker and forecasts, steps 2 and 3 of docs/official-verification/PLAN.md): the
    countries it names, whether it reaches every trading partner, the HS headings (4 digits) it lists, the duty rates
    it sets (a decision's or an implementation notice's, as `rates` counts them), the start times it sets, and whether
    it sits on other measures too (its goods and rates are then not this measure's alone). `goods`: what the
    document did to the measure's list (the `goods` function): `hs4` the headings it adds (a shared document: lists),
    `hs4_own` a shared document's headings listed under this measure's chapter 99 heading, `hs4_removed` the headings
    no code of which is left on the list after it."""
    if goods is None:
        hs = {h.replace(".", "")[:4] for h in d.get("hs") or []}
        goods = {"hs4": sorted(h for h in hs if len(h) == 4)}
    return {"countries": [c for c in d.get("countries") or [] if c != "US"], "all_partners": bool(d.get("all_partners")),
            **goods, "rates": sorted({float(r) for r in d.get("rates") or []}) if decided else [],
            "starts": starts or [], "shared": shared}


def _entries(m: Measure, shared: frozenset[int] = frozenset(), per_doc: dict[str, dict] | None = None) -> list[dict]:
    """One timeline entry per document; a USITC record gives one per dated step (an order only for its own case).
    `shared`: the ids of acts that sit on more than one measure (summarise); `per_doc`: what each document did to the
    measure's goods (`goods`)."""
    rows = []
    for a in m.acts:
        sh = m.instrument in TARIFF and id(a) in shared
        for d in a.docs:
            # an AD/CVD case states no rate by rule, whatever document it holds (documents.no_case_rates)
            says = _says(d, sh, a.stage in ("passed", "in_force") and m.instrument != "adcvd", _doc_starts(m.instrument, a, d),
                         (per_doc or {}).get(d["doc_id"]))
            if d["source"] == "usitc":
                for e in d.get("events") or []:
                    if not own_event(m, e):
                        continue
                    rows.append({"at": e["date"] + "T12:00:00+00:00", "date": e["date"], "stage": e["stage"],
                                 "source": "usitc", "source_label": SOURCE_LABELS["usitc"], "doc_id": d["doc_id"],
                                 "title": e["what"], "url": d.get("url"), "note": d.get("title"), **says})
                continue
            note = {"white_house": "Signed and posted", "csms": "CBP filing guidance",
                    "public_inspection": "Filed for public inspection",
                    "ustr_press": "Press release"}.get(d["source"])
            if d["source"] == "federal_register" and d["agency"] == "president":
                note = "Published in the Federal Register"
            # a release is dated by its day; `at`, the end of that day, is when it was public for certain
            day = d["published_on"] if d["source"] == "ustr_press" else (d["available_at"] or "")[:10]
            rows.append({"at": d["available_at"], "date": day, "stage": d["stage"],
                         "source": d["source"], "source_label": SOURCE_LABELS.get(d["source"], d["source"]),
                         "doc_id": d["doc_id"], "title": d["title"], "url": d.get("url"), "note": note, **says})
    return rows


_STEP_PREFIX = re.compile(r"^(?:Notice\s+of\s+|Initiation\s+of\s+|Request\s+for\s+|Determination|Proposed\s+Action|"
                          r"Section\s+301|Notice\b)", re.I)


_DOCKET_TAIL = re.compile(r"(?:;\s*(?:Notice\s+of\s+)?(?:Public\s+)?Hearings?|;\s*(?:and\s+)?Request\s+for\s+(?:Public\s+)?"
                          r"Comments?).*$", re.I)
_STEP_301 = re.compile(r"^(?:Initiation\s+of\s+(?:a\s+)?Section\s+301\s+Investigations?|Notice\s+of\s+Actions?\s+in\s+"
                       r"Section\s+301\s+Investigations?|"
                       # a measure known only by USTR's announcement: 'USTR Announces Initiation of Section 301 ...'
                       r"USTR\s+(?:Announces\s+(?:the\s+)?(?:Initiation\s+of\s+)?|Initiates\s+|Launches\s+)(?:\d+\s+)?"
                       r"Section\s+301\s+Investigations?)\s+(?:of|into|concerning|relating\s+to)\s+", re.I)


def measure_title(m: Measure, root: Act, acts: list[Act]) -> str:
    """What the measure is about, not its first step: the AD/CVD case, the signed action on a product, the subject
    of a USTR investigation."""
    if m.instrument == "adcvd":           # 'Pipe From Georgia and India: Initiation of ...' -> one case, one country
        kind = "antidumping" if m.kind == "AD" else "countervailing"
        product = re.split(r"\s+from\s+", root.title.split(":")[0].split(";")[0], maxsplit=1, flags=re.I)[0].strip()
        if m.country and product:
            return f"{product} from {countries.name_of(m.country)} ({kind} duty)"
        return f"{root.title.split(':')[0].split(';')[0].strip()} ({kind} duty)"
    if m.instrument in ("s232", "s201"):
        decision = next((a for a in acts if a.stage == "passed" and a.agency == "president"), None)
        if decision:
            return decision.title
        if root.product:
            return f"Section {m.instrument[1:]} investigation of imports of {root.product}"
    if m.instrument == "s301":
        t = root.title
        if ":" in t and _STEP_PREFIX.search(t):
            t = t.rsplit(":", 1)[1].strip()
        elif (rest := _STEP_301.sub("", t)) != t and len(rest) > 20:
            t = rest[0].upper() + rest[1:]
        return _DOCKET_TAIL.sub("", t)        # "...; Hearing; and Request for Public Comments"
    return root.title


def _rates_of(acts: list[Act]) -> set[float]:
    return {r for a in acts if a.stage in ("passed", "in_force") for d in a.docs for r in d.get("rates") or []}


def _codes_of(acts: list[Act], name: str) -> set[str]:
    return {h for a in acts for d in a.docs for h in d.get(name) or []}


def _digits(code: str) -> str:
    return code.replace(".", "")


def _cut(code: str) -> str:
    """'2208.30.6020' -> '2208.30', as `hs` lists codes; a heading ('8711') stays."""
    return code[:7] if len(code) > 4 else code


def defined_headings(m: Measure, shared: frozenset[int] = frozenset()) -> frozenset[str]:
    """The chapter 99 headings whose list of goods the measure's own documents write (documents.goods_of)."""
    split = m.instrument in TARIFF
    return frozenset(h for a in m.acts if not (split and id(a) in shared) for d in a.docs for h in d.get("ch99_defined") or [])


Owned = Callable[[int, str], tuple[frozenset[str], frozenset[str]]]


def owned_by(codes: dict[str, str], before: str) -> tuple[frozenset[str], frozenset[str]]:
    """The codes (digits) that came on a list by `before` (code -> when, from `goods`), and every prefix of them of
    four digits or more: what `is_theirs` looks codes up in."""
    full = frozenset(_digits(c) for c, at in codes.items() if at <= before)
    return full, frozenset(f[:k] for f in full for k in range(4, len(f) + 1))


def is_theirs(code: str, owned: tuple[frozenset[str], frozenset[str]]) -> bool:
    """A code is on a list when it is one of its lines, a heading over them, or a line under one of them."""
    full, prefixes = owned
    d = _digits(code)
    return d in prefixes or any(d[:k] in full for k in range(4, len(d)))


def goods(m: Measure, shared: frozenset[int] = frozenset(), mine: frozenset[str] = frozenset(),
          anyone: frozenset[str] = frozenset(), theirs: Owned | None = None
          ) -> tuple[dict[str, dict], list[str], list[str], list[str], dict[str, str]]:
    """The measure's goods as a running list, document by document in the order they became public: (what each
    document did to the list, for its timeline entry; the list at the end, as `hs` writes it; what shared documents
    list, `hs_shared`; the subheadings that came off the list, none of their lines left on it, as `hs` writes them;
    when each code first came on the list, for its siblings' `theirs`).

    A document's lists (documents.goods_of) first take codes off, then put codes on. A tariff line taken off (eight
    digits or more) takes every longer code under it ('2208.30.60' takes '2208.30.6020' too), so a line replaced by
    its ten-digit lines stays; a shorter code takes only itself (in an annex it is a product description's reference:
    'not specified under subheading 4412.33'). A code listed under a
    chapter 99 heading whose list another measure's own documents write (`anyone`, not `mine`) is that measure's.
    A document this measure shares with others (a tariff instrument's) puts on the list only the codes listed under a
    heading of `mine`; the rest of what it covers is listed as shared, and what it takes off is left to the measure
    whose list it is. A shared code that another measure holding the document already had on its own list by then
    (`theirs(id(act), when)`) is that measure's and is not lent: CBP's message on the three Section 338 bans lists
    'HTSUS headings 0404, 1702, 1703, 2202-2208, and 8711' once for all three, and each ban's annex says which are its
    own. A document without its codes (a USITC record) covers the codes in its `hs`."""
    split = m.instrument in TARIFF
    docs = sorted(((d, a, split and id(a) in shared) for a in m.acts for d in a.docs),
                  key=lambda x: (x[0].get("available_at") or "", x[0]["source"]))
    state: dict[str, None] = {}
    listed: dict[str, None] = {}
    taken: dict[str, None] = {}
    since: dict[str, str] = {}
    per_doc: dict[str, dict] = {}
    for d, a, is_shared in docs:
        lines = d["codes"] if d.get("codes") is not None else [[h, "covered", ""] for h in d.get("hs") or []]
        add, drop, other = [], [], []
        owned = theirs(id(a), d.get("available_at") or "") if is_shared and theirs else None
        for code, role, heading in lines:
            if heading and heading in anyone and heading not in mine:
                continue
            if is_shared and not (heading and heading in mine):
                if role == "covered" and not (owned and is_theirs(code, owned)):
                    other.append(code)
                continue
            (drop if role == "removed" else add).append(code)
        before = {_digits(c)[:4] for c in state}
        for r in drop:
            k = _digits(r)
            for c in [c for c in state if _digits(c) == k or (len(k) >= 8 and _digits(c).startswith(k))]:
                del state[c]
                taken[c] = None
        for c in add:
            state[c] = None
            since.setdefault(c, d.get("available_at") or "")
        listed.update(dict.fromkeys(other))
        e = {"hs4": sorted({_digits(c)[:4] for c in (other if is_shared else add)})}
        if is_shared and add:
            e["hs4_own"] = sorted({_digits(c)[:4] for c in add})
        if gone := before - {_digits(c)[:4] for c in state}:
            e["hs4_removed"] = sorted(gone)
        per_doc[d["doc_id"]] = e
    hs = sorted({_cut(c) for c in state})
    on_list = owned_by(dict.fromkeys(state, ""), "")       # a shared heading over the measure's own lines adds nothing
    shared_hs = sorted({_cut(c) for c in listed if not is_theirs(c, on_list)})
    left = [_digits(c) for c in state]       # a subheading counts as taken off only when none of its lines is left
    removed = sorted({_cut(c) for c in taken if not any(x.startswith(_digits(_cut(c))) for x in left)})
    return per_doc, hs, shared_hs, removed, since


# ---------------------------------------------------------------- the dates ahead

# kind -> how it reads while ahead ("Next: comments close 6 August"), and once passed with no document since
DATE_LABELS = {
    "scheduled_effective": ("duties start", "duties were to start"),
    "scheduled_end": ("duties end", "duties were to end"),
    "comments_close": ("comments close", "comments closed"),
    "hearing_requests_close": ("requests to appear at the hearing close", "requests to appear at the hearing closed"),
    "hearing": ("public hearing", "public hearing was scheduled"),
    "commerce_preliminary": ("Commerce's preliminary determination due", "Commerce's preliminary determination was due"),
    "commerce_final": ("Commerce's final determination due", "Commerce's final determination was due"),
    "itc_conference": ("USITC staff conference", "USITC staff conference"),
    "itc_hearing": ("USITC hearing", "USITC hearing"),
    "itc_vote": ("USITC vote", "USITC vote was scheduled"),
    "itc_determination": ("USITC determination due", "USITC determination was due"),
}
# kind -> how many days after its day the notice that settles it can still appear. Until then a date with no notice
# since is `due` ("no notice printed yet"), not passed: Commerce signs a determination on the day and the Federal
# Register prints it days later. Chosen from the record's own history (print_delays, which each build writes to the
# manifest): in the build of 2026-12-05, of the dates closed after their day by the agency's own notice, Commerce's
# 199 notices came 1 to 7.6 days late and the next only after 18.6 days (a decision taken late, as in the 2025
# shutdown); the USITC's 45 came 1 to 8.0 days late, the next after 47. The grace is the first whole day past the
# longest. A vote has no history of its own and takes the USITC's. A kind that awaits no notice (a comment
# deadline, a hearing) passes on its day.
GRACE_DAYS = {"commerce_preliminary": 8, "commerce_final": 8, "itc_vote": 9, "itc_determination": 9}
DUE_NOTES = {"commerce_preliminary": "no notice printed yet", "commerce_final": "no notice printed yet",
             "itc_vote": "no result printed yet", "itc_determination": "no notice printed yet"}
AGENCY_OF = {"commerce_preliminary": "ita", "commerce_final": "ita", "itc_vote": "itc", "itc_determination": "itc"}
PRINT_GAP_DAYS = 7          # print_delays: a gap this long after the last printing delay starts the late decisions
# Commerce's notices that settle a deadline: the determination itself, or anything that comes after it
_FINAL_DONE = ("ita.final_affirmative", "ita.order", "ita.termination", "ita.suspension_agreement")
_PRELIM_DONE = ("ita.preliminary", *_FINAL_DONE)
_OVER_ON_THE_DAY = ("itc_conference", "itc_hearing")        # nothing is awaited from them


def _day_end(day: str) -> datetime:
    return ts(day + "T23:59:00+00:00")


def commerce_final_dates(m: Measure) -> tuple[list[dict], list[datetime]]:
    """What an antidumping case's notices say about its final determination, for a countervailing companion aligned
    with it (measure_dates `borrowed`, `voided`): the deadlines they set, and when a notice that should set one (a
    preliminary determination) set none we could read."""
    found, silent = [], []
    for a in m.acts:
        for d in a.docs:
            if d.get("agency") != "ita" or not d.get("available_at"):
                continue
            mine = [x for x in d.get("deadlines") or [] if x["kind"] == "commerce_final"]
            found += [{**x, "doc_id": d["doc_id"], "known_at": d["available_at"]} for x in mine]
            if not mine and d.get("stage_rule") == "ita.preliminary":
                silent.append(ts(d["available_at"]))
    return found, silent


def measure_dates(m: Measure, as_of: datetime, borrowed: list[dict] | None = None,
                  voided: list[datetime] | None = None) -> list[dict]:
    """Every official date the measure's documents set, oldest first (step 3 of PLAN_V2.md). Each says when it became
    known (`known_at`) and when it stopped being awaited (`closed_at`, `closed_by`), so a reader can ask what was
    ahead at any time; `status` answers for `as_of`: `upcoming`, `due` (the day is over, no document has come, and
    the notice may still be printed: until `due_until`, GRACE_DAYS after the day), `passed` (the day is over and no
    document has come since, nor within the grace) or `closed`.

    A date is closed by a later document of the measure that sets the same kind of date again (a postponement), or
    by the step it waits for: Commerce's deadline by the determination, a comment deadline or a hearing by the next
    step in the case, USITC's vote and the day its determination is due by any later step (the file drops a vote
    from its schedule once it records the result). USITC's conference and hearing are over on the day.

    `borrowed`, `voided`: a countervailing case aligned with its antidumping companion takes the companion's later
    deadlines, and loses its own when the companion's notice set a new one we could not read."""
    found: dict[tuple[str, str], dict] = {}

    def add(kind: str, day: str, at: datetime, doc: dict, basis: str | None = None, what: str | None = None,
            aligned: bool = False) -> None:
        known = doc.get("known_at") or doc["available_at"]
        grace = GRACE_DAYS.get(kind)
        e = {"date": day, "at": iso(at), "kind": kind, "label": DATE_LABELS[kind][0],
             "label_passed": DATE_LABELS[kind][1], "note_due": DUE_NOTES.get(kind),
             "due_until": iso(at + timedelta(days=grace)) if grace else None, "doc_id": doc["doc_id"], "known_at": known,
             "basis": basis or "stated", "what": what, "aligned": bool(aligned)}
        old = found.get((kind, day))
        if old is None or (known, doc["doc_id"]) < (old["known_at"], old["doc_id"]):
            found[kind, day] = e

    steps: list[tuple[datetime, str, str | None]] = []       # (when, document, Commerce's stage rule)
    for a in m.acts:
        for d in a.docs:
            if d["source"] == "usitc":
                for e in d.get("events") or []:
                    if not own_event(m, e):          # another country's order or outcome closes nothing here
                        continue
                    if e["stage"] == "scheduled":
                        add("itc_vote", e["date"], ts(e["date"] + "T12:00:00+00:00"), d, what=e["what"])
                    else:
                        steps.append((ts(e["date"] + "T12:00:00+00:00"), d["doc_id"], None))
                for x in d.get("schedule") or []:
                    add(x["kind"], x["date"], ts(x["date"] + "T12:00:00+00:00"), d, what=x["what"])
                continue
            for x in d.get("deadlines") or []:
                add(x["kind"], x["date"], _day_end(x["date"]), d, x.get("basis"), x.get("what"), x.get("aligned"))
            if a.stage in ("proposal", "passed", "in_force", "ended") and not a.is_cbp and d.get("available_at"):
                steps.append((ts(d["available_at"]), d["doc_id"], d.get("stage_rule")))
    aligned_from = min((ts(e["known_at"]) for e in found.values() if e["aligned"]), default=None)
    if aligned_from is not None:
        for x in borrowed or []:
            if ts(x["known_at"]) > aligned_from:
                add(x["kind"], x["date"], _day_end(x["date"]), x, basis=f"with the antidumping case: {x.get('basis')}",
                    what=x.get("what"))
    steps.sort(key=lambda s: s[0])
    out = sorted(found.values(), key=lambda e: (e["at"], e["kind"]))
    for e in out:
        known, at = ts(e["known_at"]), ts(e["at"])
        ends: list[tuple[datetime, str | None]] = [
            (ts(o["known_at"]), o["doc_id"]) for o in out
            if o["kind"] == e["kind"] and o["doc_id"] != e["doc_id"] and ts(o["known_at"]) > known]
        if e["kind"] in ("commerce_preliminary", "commerce_final"):
            done = _PRELIM_DONE if e["kind"] == "commerce_preliminary" else _FINAL_DONE
            ends += [(t, doc) for t, doc, rule in steps if rule in done and t > known]
            if e["aligned"]:
                ends += [(t, None) for t in voided or [] if t > known]
        elif e["kind"] in _OVER_ON_THE_DAY:
            ends.append((at, None))
        else:
            ends += [(t, doc) for t, doc, _ in steps if t > max(at, known)]
        closed = min(ends, key=lambda x: x[0]) if ends else None
        e["closed_at"], e["closed_by"] = (iso(closed[0]), closed[1]) if closed else (None, None)
        due_until = ts(e["due_until"]) if e["due_until"] else None
        e["status"] = ("closed" if closed and closed[0] <= as_of else "upcoming" if at > as_of
                       else "due" if due_until and as_of < due_until else "passed")
        del e["aligned"]
    return out


def summarise(m: Measure, as_of: datetime, hts_first: dict[str, str], shared: frozenset[int] = frozenset(),
              borrowed: list[dict] | None = None, voided: list[datetime] | None = None,
              mine: frozenset[str] = frozenset(), anyone: frozenset[str] = frozenset(),
              theirs: Owned | None = None, read: dict[str, dict | None] | None = None,
              beside: dict[str, tuple[frozenset[str], frozenset[str]]] | None = None) -> dict:
    """One measure as a row. `shared`: the ids of acts that sit on more than one measure (see the module docstring).
    `borrowed`, `voided`: an aligned countervailing case's dates from its antidumping companion (measure_dates).
    `mine`, `anyone`: the chapter 99 headings whose list of goods this measure's own documents write, and any
    measure's; `theirs`: what the other measures holding a shared act had on their own lists by a time (`goods`).
    `read`: a model's readings of the documents (readings.load); with them the row gains `read`, the model's values
    beside the rules' (readings.block), and nothing else changes. `beside`: for an AD/CVD case, the other cases on
    each document it shares, their kinds and countries (readings.Case)."""
    acts = sorted(m.acts, key=lambda a: a.available_at)
    root = next((a for a in acts if a.role in ("root", "member") and a.stage in ("proposal", "passed")), acts[0])
    if m.instrument == "adcvd":
        commerce = [a for a in acts if a.agency == "ita"]
        root = commerce[0] if commerce else root
    if root.is_release:       # named by its notice once there is one, not by the announcement's headline
        root = next((a for a in acts if not a.is_release and a.role in ("root", "member")
                     and a.stage in ("proposal", "passed")), root)
    reasons: list[str] = ["member_joined_by_title_words"] if m.joined_by_words else []
    events = own_events(m)       # a case reads its own order and outcome, not another country's (own_event)

    def first(stages: tuple[str, ...]) -> datetime | None:
        # a USITC record speaks through its dated steps: the act is dated by its first step, whatever its stage
        t = [a.available_at for a in acts if a.stage in stages and not a.is_cbp and not a.is_usitc]
        t += [ts(e["date"] + "T12:00:00+00:00") for e in events if e["stage"] in stages]
        return min(t) if t else None

    proposed_at, passed_at = first(("proposal",)), first(("passed",))
    effective_at, evidence, sched_act = None, None, None
    in_force_at = None
    effective_source = None
    if m.instrument in TARIFF:
        effective_at, effective_source, sched_act, confirmed = schedule(m)
        evidence = "cbp" if confirmed else "text"
        if effective_at and effective_at <= as_of:
            in_force_at = effective_at
        if sched_act is not None and len({e["at"] for d in sched_act.docs for e in d.get("effective_times") or []}) > 1:
            reasons.append("several_effective_times")
        if passed_at and not effective_at:
            reasons.append("passed_without_effective_time")
    elif m.instrument == "adcvd":
        # an order takes effect when it is published (its public-inspection filing is the day before)
        orders = [ts(d["published_on"] + "T12:00:00+00:00") for a in acts if a.stage == "in_force" and a.agency == "ita"
                  for d in a.docs if d.get("published_on")]
        orders += [ts(e["date"] + "T12:00:00+00:00") for e in events if e["stage"] == "in_force"]
        effective_at = min(orders) if orders else None
        evidence = "order" if orders else None
        in_force_at = effective_at if effective_at and effective_at <= as_of else None
        if m.country is None:
            reasons.append("country_unknown")
    elif m.instrument == "export_control":
        effective_at = _rule_effective(m)
        evidence = "rule" if effective_at else None
        in_force_at = effective_at if effective_at and effective_at <= as_of else None
    history = schedule_history(m, events)
    if history and history[-1]["effective_at"] != iso(effective_at):
        reasons.append("schedule_history_disagrees")
    if in_force_at:
        stage = "in_force"
    elif passed_at:
        stage = "passed"
    else:
        stage = "proposal"
    if stage != "in_force":
        evidence = None
    ended = [a.available_at for a in acts if a.stage == "ended" and not a.is_usitc] + \
            [ts(e["date"] + "T12:00:00+00:00") for e in events if e["stage"] == "ended"]
    later = [a.available_at for a in acts if a.stage in ("passed", "in_force") and not a.is_cbp and not a.is_usitc]
    if m.instrument == "adcvd":
        # what undoes a case's ending is Commerce's own decision or the case's order. The Commission's notice of a
        # joint determination is printed after the vote and does not say which country it found for: it is
        # affirmative for Australia and Norway in the same lines that find Thailand's imports negligible
        later = [a.available_at for a in acts if a.stage in ("passed", "in_force") and a.agency == "ita"] + \
                [ts(e["date"] + "T12:00:00+00:00") for e in events if e["stage"] == "in_force"]
    # an ending wins over a decision of the same day ("Ending Certain Tariff Actions" and an order signed with it)
    ended_at = max(ended) if ended and max(ended).date() >= max(later, default=max(ended)).date() else None
    if ended_at and m.instrument == "adcvd":
        # a case ends at its first ending that no decision follows: Commerce's negative final, not the Commission's
        # notice two weeks later that its own investigation is terminated
        last = max(later, default=None)
        ended_at = min(t for t in ended if last is None or t.date() >= last.date())
    # a stated end (a Section 122 surcharge's 150 days): the latest one the decisions state, if it has passed
    expiries = [ts(d["expires_at"]) for a in acts if a.stage == "passed" for d in a.docs if d.get("expires_at")]
    expires_at = max(expiries) if expiries else None
    if ended_at is None and expires_at and expires_at <= as_of:
        ended_at = expires_at
        reasons.append("expired")
    for a in acts:
        if a.stage == "ended" and sum(1 for c in a.cites if c.startswith(("EO:", "PROC:"))) > 3:
            reasons.append("ended_by_broad_act")
            break
    # goods and rates: a tariff measure's own documents only; what documents shared with other measures list is kept
    # apart. AD/CVD pools them: its shared documents cover the same goods (module docstring)
    split = m.instrument in TARIFF
    own = [a for a in acts if not (split and id(a) in shared)]
    others = [a for a in acts if split and id(a) in shared]
    rates = [] if m.instrument == "adcvd" else sorted(_rates_of(own), reverse=True)     # no rule reads a case's margins
    per_doc, hs, hs_shared, hs_removed, _ = goods(m, shared, mine, anyone, theirs)
    ch99 = sorted(_codes_of(own, "ch99"))
    rates_shared = sorted(_rates_of(others) - set(rates), reverse=True)
    ch99_shared = sorted(_codes_of(others, "ch99") - set(ch99))
    if not hs and hs_shared:
        reasons.append("goods_only_in_shared_documents")
    if m.instrument == "adcvd":
        cs = [m.country] if m.country else []
        general = False
    else:
        cs = list(dict.fromkeys(c for c in root.countries if c != "US"))
        general = root.all_partners or (not cs and m.instrument in ("s232", "s122", "s201"))
    dates = measure_dates(m, as_of, borrowed, voided)
    settled = ended_at or in_force_at
    for e in dates:              # a measure in force or ended awaits nothing from its earlier dates
        if e["status"] in ("passed", "due") and settled:
            e["status"], e["closed_at"] = "closed", iso(max(settled, ts(e["at"])))
    upcoming = [(ts(e["at"]), e["kind"]) for e in dates if e["status"] == "upcoming" and not ended_at]
    if effective_at and effective_at > as_of:
        upcoming.append((effective_at, "scheduled_effective"))
    if expires_at and expires_at > as_of and not ended_at:
        upcoming.append((expires_at, "scheduled_end"))
    nxt = min(upcoming) if upcoming else None
    # the latest date that has passed with no document since: shown as passed, not dropped; and the latest whose day is
    # over while its notice may still be printed: shown as due, with no notice printed yet
    gone = max(((ts(e["at"]), e["kind"]) for e in dates if e["status"] == "passed"), default=None)
    due = max((e for e in dates if e["status"] == "due"), key=lambda e: (e["at"], e["kind"]), default=None)
    timeline = _entries(m, shared, per_doc)
    if effective_at:
        timeline.append({"at": iso(effective_at), "date": iso(effective_at)[:10],
                         "stage": "in_force" if effective_at <= as_of else "scheduled", "source": "derived",
                         "source_label": SOURCE_LABELS["derived"], "doc_id": sched_act.docs[0]["doc_id"] if sched_act else None,
                         "title": ("Duties in force" if effective_at <= as_of else "Duties scheduled to start") +
                         (" (12:01 a.m. Eastern)" if effective_at.minute == 1 else ""),
                         "url": None, "note": {"cbp": "as CBP's implementation notice states", "text": "as the signed text states",
                                               "order": "Commerce's order", "rule": "the rule's effective date"}.get(
                             effective_source or evidence or "")})
    timeline.sort(key=lambda e: (e["at"] or "", e["source"]))
    last_event = max((e["at"] for e in timeline if e["at"] and e["at"] <= iso(as_of)), default=None)
    mid = f"{m.instrument}-{m.key}"
    aliases = sorted(f"{m.instrument}-{_slug(a)}" for a in m.aliases if f"{m.instrument}-{_slug(a)}" != mid)
    hts_seen = sorted(hts_first[h] for h in ch99 if h in hts_first)
    sources_count: dict[str, int] = defaultdict(int)
    for a in acts:
        for d in a.docs:
            sources_count[d["source"]] += 1
    title = measure_title(m, root, acts)
    row = {
        "measure_id": mid, "aliases": aliases, "instrument": m.instrument, "instrument_label": LABELS[m.instrument],
        "title": title, "product": root.product, "kind": m.kind, "countries": cs, "all_partners": bool(general),
        "stage": stage, "status": "ended" if ended_at else "active", "in_force_evidence": evidence,
        "first_seen_at": iso(acts[0].available_at), "last_event_at": last_event, "proposed_at": iso(proposed_at),
        "passed_at": iso(passed_at),
        "effective_at": iso(effective_at), "effective_source": sched_act.docs[0]["doc_id"] if sched_act else None,
        "in_transit_until": next((d["in_transit_until"] for d in (sched_act.docs if sched_act else [])
                                  if d.get("in_transit_until")), None),
        "in_force_at": iso(in_force_at), "expires_at": iso(expires_at), "ended_at": iso(ended_at),
        "schedule": history,
        "next_date": iso(nxt[0]) if nxt else None, "next_date_kind": nxt[1] if nxt else None,
        "next_date_label": DATE_LABELS[nxt[1]][0] if nxt else None,
        "passed_date": iso(gone[0]) if gone else None, "passed_date_kind": gone[1] if gone else None,
        "passed_date_label": DATE_LABELS[gone[1]][1] if gone else None,
        "due_date": due["at"] if due else None, "due_date_kind": due["kind"] if due else None,
        "due_date_label": due["label"] if due else None, "due_date_note": due["note_due"] if due else None,
        "due_until": due["due_until"] if due else None, "dates": dates,
        "rates": rates[:12], "hs": hs[:3000], "ch99": ch99[:500], "hts_release": hts_seen[0] if hts_seen else None,
        "rates_shared": rates_shared[:12], "hs_shared": hs_shared[:3000], "ch99_shared": ch99_shared[:500],
        "hs_removed": hs_removed[:500],
        "doc_ids": [d["doc_id"] for a in acts for d in a.docs], "n_documents": sum(len(a.docs) for a in acts),
        "sources": dict(sources_count), "needs_review": bool(reasons), "review_reasons": reasons,
        "timeline": timeline,
    }
    if read is not None:
        # the documents each field of the row is drawn from by the rules above: rates from the own documents of
        # decided acts (_rates_of), countries from the root act (an AD/CVD case: its case number's country), dates
        # from every document (measure_dates). An AD/CVD case's rates come only from acts that are its alone: a
        # notice shared by several cases (AD and CVD orders in one notice, several countries' orders) lists each
        # case's rates and the reading does not say whose (readings module docstring)
        adcvd = m.instrument == "adcvd"
        drawn = {"rates": {d["doc_id"] for a in own if a.stage in ("passed", "in_force")
                           and not (adcvd and id(a) in shared) for d in a.docs},
                 "countries": set() if adcvd and m.country else {d["doc_id"] for d in root.docs},
                 "dates": {d["doc_id"] for a in acts for d in a.docs}}
        # a date a shared document gives for another case (the other kind's provisional measures, another country's
        # questionnaires) is not this case's: readings.Case
        case = readings.Case(m.kind, m.country, beside or {}) if adcvd else None
        row["read"] = readings.block([d for a in acts for d in a.docs], drawn, readings.measure_rules(row, rates), read,
                                     one_country=adcvd and not m.country, every_partner=row["all_partners"], case=case)
    return row


def _companions(measures: list[Measure]) -> dict[int, list[Measure]]:
    """A countervailing case -> the antidumping cases on the same goods from the same country: the ones that share a
    USITC document with it."""
    holders: dict[int, list[Measure]] = defaultdict(list)
    for m in measures:
        if m.instrument == "adcvd":
            for a in m.acts:
                if a.agency == "itc":
                    holders[id(a)].append(m)
    out: dict[int, list[Measure]] = defaultdict(list)
    for ms in holders.values():
        for m in ms:
            for o in ms:
                if m.kind == "CVD" and o.kind == "AD" and o.country == m.country and o not in out[id(m)]:
                    out[id(m)].append(o)
    return out


def print_delays(rows: list[dict], docs: list[dict]) -> dict:
    """How long after its day the agency's own notice closed a date, per agency: what GRACE_DAYS is chosen from. Of
    the dates closed after their day by a notice of the agency that owes it (Commerce, the USITC), the delays up to
    the first gap of PRINT_GAP_DAYS are the printing; the ones after it are decisions taken late. `grace_days` is the
    first whole day past the longest printing delay, `in_use` what GRACE_DAYS says. A document that closes the same
    date of several cases (one notice on four countries) counts once."""
    agency = {d["doc_id"]: d.get("agency") for d in docs}
    seen: set[tuple[str, str, str]] = set()
    delays: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        for e in r.get("dates") or []:
            want = AGENCY_OF.get(e["kind"])
            if not want or e["status"] != "closed" or not e.get("closed_by") or agency.get(e["closed_by"]) != want:
                continue
            key = (e["kind"], e["date"], e["closed_by"])          # a document closing the same date of several cases
            days = (ts(e["closed_at"]) - ts(e["at"])).total_seconds() / 86400
            if days > 0 and key not in seen:
                seen.add(key)
                delays[want].append(days)
    out = {}
    for who, v in sorted(delays.items()):
        v.sort()
        cut = next((i for i in range(1, len(v)) if v[i] - v[i - 1] >= PRINT_GAP_DAYS), len(v))
        printing = v[:cut]
        out[who] = {"closed_after_the_day": len(v), "printing": len(printing),
                    "longest_printing_days": round(printing[-1], 1) if printing else None,
                    "next_after_the_gap_days": round(v[cut], 1) if cut < len(v) else None,
                    "grace_days": math.floor(printing[-1]) + 1 if printing else None,
                    "in_use": sorted({GRACE_DAYS[k] for k, a in AGENCY_OF.items() if a == who})}
    return out


def build(docs: list[dict], as_of: datetime, hts_first: dict[str, str] | None = None,
          read: dict[str, dict | None] | None = None) -> tuple[list[dict], dict]:
    """(measures, counts). Only documents that are in scope (an instrument, or a CBP message about duties) take part.
    `read`: a model's readings of the documents (readings.load), set beside the rules' values (summarise)."""
    inside = {d["doc_id"] for d in docs if (d.get("rule") or "").startswith("in.")}
    # a document in scope brings its other appearances, even unclassified ones (an FR publication whose body has
    # not been fetched yet still carries the proclamation number that later documents cite)
    inside |= {o for d in docs if d["doc_id"] in inside for o in d.get("same_as") or []}
    acts = acts_from([d for d in docs if d["doc_id"] in inside])
    measures, loose = group(acts)
    held: dict[int, int] = defaultdict(int)
    for m in measures:
        for a in m.acts:
            held[id(a)] += 1
    shared = frozenset(k for k, n in held.items() if n > 1)
    companions = _companions(measures)
    defined = {id(m): defined_headings(m, shared) for m in measures}
    anyone = frozenset().union(*defined.values())
    # each measure's own list first (when each code came on it), so a shared document lends a measure only the codes
    # none of the others holding it had on their own lists by then (`goods`)
    since = {id(m): goods(m, shared, defined[id(m)], anyone)[4] for m in measures}
    holders: dict[int, list[Measure]] = defaultdict(list)
    for m in measures:
        for a in m.acts:
            if id(a) in shared:
                holders[id(a)].append(m)

    def beside_of(m: Measure) -> dict[str, tuple[frozenset[str], frozenset[str]]]:
        """For an AD/CVD case: document id -> the kinds and countries of the other AD/CVD cases holding it."""
        out: dict[str, tuple[frozenset[str], frozenset[str]]] = {}
        for a in m.acts:
            others = [o for o in holders.get(id(a), []) if o is not m and o.instrument == "adcvd"]
            if others:
                them = (frozenset(o.kind for o in others if o.kind), frozenset(o.country for o in others if o.country))
                out.update({d["doc_id"]: them for d in a.docs})
        return out

    def theirs_of(m: Measure) -> Owned:
        def theirs(act: int, before: str) -> tuple[frozenset[str], frozenset[str]]:
            return owned_by({c: t for o in holders.get(act, []) if o is not m for c, t in since[id(o)].items()}, before)
        return theirs

    out = []
    for m in measures:
        lent = [commerce_final_dates(o) for o in companions.get(id(m), [])]
        out.append(summarise(m, as_of, hts_first or {}, shared, [x for found, _ in lent for x in found],
                             [t for _, silent in lent for t in silent], defined[id(m)], anyone, theirs_of(m), read,
                             beside_of(m) if read is not None and m.instrument == "adcvd" else None))
    seen: dict[str, int] = defaultdict(int)
    for r in out:                       # two measures with one id (rare: a slug collision) get a suffix
        seen[r["measure_id"]] += 1
        if seen[r["measure_id"]] > 1:
            r["measure_id"] += f"-{seen[r['measure_id']]}"
    claimed: dict[str, int] = defaultdict(int)
    for r in out:
        for a in r["aliases"]:
            claimed[a] += 1
    ids = {r["measure_id"] for r in out}
    for r in out:                       # an alias names one measure: not another's id, not shared
        r["aliases"] = [a for a in r["aliases"] if a not in ids and claimed[a] == 1]
    out.sort(key=lambda r: (r["last_event_at"] or r["first_seen_at"] or "", r["measure_id"]), reverse=True)
    counts = {"acts": len(acts), "measures": len(out), "unattached_acts": len(loose),
              "by_instrument": dict(sorted(defaultdict(int, {k: sum(1 for r in out if r["instrument"] == k)
                                                             for k in {r["instrument"] for r in out}}).items())),
              "by_stage": {s: sum(1 for r in out if r["stage"] == s) for s in ("proposal", "passed", "in_force")},
              "ended": sum(1 for r in out if r["status"] == "ended"),
              "needs_review": sum(1 for r in out if r["needs_review"])}
    return out, counts

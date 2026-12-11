"""Check one news report against the official record: the verify agent's task.

docs/official-verification/PLAN_VERIFY.md. A report (one our feed holds, a page the user linked or text they pasted)
goes through the agent loop (trade_risk_api/agent) with five tools that only read the record, and comes out as a
checked answer: which official measures the report is about, where each stands, and whether the rate, the start
date and the stage the report gives agree with the record; or that nothing official stands behind it.

Who says what:

- The model decides which measures the report is about, under the labellers' guideline (verify_prompt.GUIDELINE), and
  reads from the report the rate, the date and the stage it gives for each, with the report's own words.
- Code checks the answer (Session._check): every measure id is in the record as it stood at the time asked; every
  quote is in the text it claims to come from. A failed check goes back to the model once; what still fails is
  dropped and listed (`dropped`).
- Code builds the answer (Session.result): the measures' facts come from the record (official.View.public), the
  comparison of rate, date and stage sets the model's reading of the report beside the record's own fields, the
  sentence of history comes from the base rates the cards use. A reported-only answer also lists the measures the
  run opened (`looked_at`, from the trail). The model's sentence of reasoning is kept apart (`reason`) and no
  probability is given.

Candidates are the linker experiment's shortlist (scripts/links_llm.py): official.score with the five rules that drop
a measure for want of evidence switched off, score 0 or more, the best 12. The switches are passed to official.score
for the call alone; the served linker's are not touched.

Point in time: everything is read from the record as it stood at `as_of` (official.view), so the same code runs on a
past day for the evaluation (scripts/verify_eval.py).
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from urllib.parse import urlsplit

from trade_risk_api import config
from trade_risk_api.agent import loop
from trade_risk_api.agent.loop import Tool, ToolError
from trade_risk_api.v2 import forecast, landed, official, official_docs, verify_prompt

VERDICTS = ("official", "reported_only", "outside_record", "not_us", "no_specific_measure")
STAGE_CLAIMS = ("threatened", "proposed", "decided", "in_force", "suspended", "ended")
INSTRUMENTS = ("import_barrier", "trade_defence", "export_barrier", "sanctions", "trade_agreement", "subsidy", "other",
               "unknown")
READ_STAGES = ("rumor", "proposal", "passed", "in_force", "suspended_or_lifted", "unknown")
BASES = ("s232", "s301", "s338", "s122", "s201", "ieepa", "adcvd", "export_control", "other")
# the rules official.score uses to drop a measure for want of evidence in the report: the model decides that here
RELAX = {"evidence": False, "narrow": False, "weak": False, "bill": False, "kind": False}
FLOOR, TOP_K = 0.0, 12
TEXT_MAX = 12_000           # characters of a report's text sent to the model
FOUND_MAX = 8               # measures a search returns
SEARCHES = 2                # searches in one run: a model that finds nothing keeps trying other words (4 to 7 times
                            # on the first development sample), and each try resends the whole conversation
DOC_HEAD = 5_000            # characters of a document returned when no words are asked for
DOCS_LISTED = 24            # documents of a measure listed by get_measure
NOTES_MAX = 3
SAME_EVENT_DAYS = 31        # a start the report gives this close to the record's is the same start, told differently
# a search for what a report calls a thing finds what the documents call it: British spellings, and the words the
# press uses for forced labour (the first sample missed the Section 301 forced-labor measure on "slave labour")
SEARCH_SAME = {"labour": "labor", "slave": "forced", "slavery": "forced", "tyre": "tire", "tyres": "tires",
               "defence": "defense", "fibre": "fiber", "sulphur": "sulfur", "programme": "program",
               "organisation": "organization"}


# --- the report -------------------------------------------------------------------------------------------------------

@dataclass
class Report:
    """What is checked. `fields` is a reading we already hold (layer 3's, in the feed's names); without it the model
    reads the report itself and hands its reading to find_candidates."""

    title: str
    text: str = ""                      # the article's text; for a report of our feed, its summary
    url: str | None = None
    source: str | None = None
    seen: datetime | None = None        # when it was published or first seen
    fields: dict | None = None
    id: str | None = None
    origin: str = "text"                # feed, link or text

    def block(self) -> str:
        """The report as the model reads it. A feed report is shown as the labellers saw it
        (scripts/links_eval.storyline_text), with the duty rate layer 3 read added to the reading."""
        r = self.fields
        if r is not None:
            out = [f"[{r.get('id') or self.id or 'report'}] {str(r.get('crawl_time') or '')[:16]} | "
                   f"{r.get('source') or self.source or '-'} | {r.get('title') or self.title}",
                   f"    url: {r.get('url') or self.url or '-'}"]
            if r.get("summary"):
                out.append(f"    summary: {r['summary']}")
            if r.get("category") == "policy":
                rate = r.get("announced_rate")
                f = [("by", ", ".join(r.get("implementers") or [])), ("on", ", ".join(r.get("affected") or [])),
                     ("kind", r.get("instrument")), ("stage", r.get("stage")), ("goods", r.get("products")),
                     ("HS", ", ".join(r.get("hs_codes") or [])), ("date", r.get("effective_date")),
                     ("rate", f"{rate:g}%" if isinstance(rate, (int, float)) else None),
                     ("measure", r.get("measure_name"))]
                out.append("    model's reading: " + "; ".join(f"{k} {v}" for k, v in f if v))
            else:
                out.append(f"    model's reading: {r.get('category')} ({r.get('label')})")
            return "\n".join(out)
        head = [f"title: {self.title}" if self.title else None, f"source: {self.source}" if self.source else None,
                f"url: {self.url}" if self.url else None,
                f"published or seen: {self.seen.isoformat()[:16]} UTC" if self.seen else None]
        return "\n".join([*(h for h in head if h), "text:", self.text[:TEXT_MAX]])

    def haystack(self) -> str:
        """Everything a quote from the report may come from, normalised: the block, and the URL's words."""
        url = (self.fields or {}).get("url") or self.url or ""
        return norm(self.block() + "\n" + re.sub(r"[-_/+.]", " ", urlsplit(url).path))


def from_feed(r: dict) -> Report:
    """A report as our feed (or the labelled sets) holds it."""
    return Report(title=str(r.get("title") or ""), text=str(r.get("summary") or ""), url=r.get("url"),
                  source=r.get("source"), seen=official.ts(r.get("crawl_time")), fields=r, id=r.get("id"),
                  origin="feed")


# --- quotes -----------------------------------------------------------------------------------------------------------

_FOLD = str.maketrans({"“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "‚": "'", "–": "-", "—": "-", "‑": "-",
                       "−": "-", " ": " ", "​": ""})
_GAP = re.compile(r"\s*(?:\[\s*(?:\.\.\.|…)\s*\]|\.\.\.+|…)\s*")
_EDGE = " \"'.,;:()[]"


def norm(s: str) -> str:
    """Text as quotes are compared: case, spacing and the kind of quote mark or dash do not count."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s or "").translate(_FOLD).lower()).strip()


def found(quote: str | None, haystack: str) -> bool:
    """Is the quote in the (normalised) text? Words left out with " ... " split it into pieces that must all be
    there; a piece shorter than three characters proves nothing."""
    pieces = [p.strip(_EDGE) for p in _GAP.split(norm(quote or ""))]
    pieces = [p for p in pieces if p]
    return bool(pieces) and all(len(p) >= 3 and p in haystack for p in pieces)


def _number_in(quote: str, value: float) -> bool:
    return any(abs(float(x) - value) < 1e-6 for x in re.findall(r"\d+(?:\.\d+)?", (quote or "").replace(",", "")))


# --- the record, in words ---------------------------------------------------------------------------------------------

def _day(s: str | datetime | None) -> str:
    return (s.isoformat() if isinstance(s, datetime) else (s or ""))[:10] or "-"


def measure_line(v: official.View) -> str:
    """One measure as the record stood at v.as_of, in the form the linker experiment gave the model: an AD/CVD case
    on one line, any other measure with the titles of its documents, oldest first."""
    m, pub = v.m, v.public()
    cs = ", ".join(sorted(v.countries)) or ("all partners" if v.all_partners else "-")
    dates = (f"first document {v.times[0].date()}; decided {_day(pub['passed_at'])}; effective "
             f"{_day(pub['effective_at'])}; ended {_day(pub['ended_at'])}; stage then {v.stage}"
             f"{' (ended)' if v.ended else ''}")
    if v.instrument == "adcvd":
        return f"[{v.id}] {m['instrument_label']} | {cs} | {m['title']} | {dates}"
    seen, lines = set(), []
    for e in v.docs:
        key = (e.get("title") or "").lower()[:90]
        if key in seen:
            continue
        seen.add(key)
        lines.append(f"    {e.get('date')} {e.get('source_label')}: {(e.get('title') or '')[:200]}")
    cut = len(lines) - 12
    lines = lines[:6] + [f"    ... {cut} more documents ..."] + lines[-6:] if cut > 0 else lines
    rates = sorted(v.rates | v.rates_shared)
    return "\n".join([f"[{v.id}] {m['instrument_label']} | {cs} | {m['title']}",
                      f"    {dates}" + (f"; product: {m['product']}" if m.get("product") else "") +
                      (f"; duty rates in its documents: {', '.join(f'{r:g}%' for r in rates)}" if rates else ""),
                      *lines])


LINE_FORM = ("Each: [id] legal basis | countries | title; its dates; the titles of its documents, oldest first. "
             "'all partners' means it applies to imports from every country.")


def shortlist(r: dict, data: dict, as_of: datetime) -> list[official.Hit]:
    """The measures rules draw for a report: every measure visible at as_of that official.score does not rule out
    with the evidence rules off, at a score of FLOOR or more, the best TOP_K."""
    if not official.about_us(r) or official.ts(r["crawl_time"]) > as_of:
        return []
    idx, rep = official._index(data, as_of), official._report(r)
    opt = {**official.OPT, **RELAX}
    hits = [h for v in idx.views if (h := official.score(rep, v, idx, opt)) is not None and h.score >= FLOOR]
    return sorted(hits, key=lambda h: (-h.score, h.view.id))[:TOP_K]


# what makes a measure of each legal basis official, for a report with no document behind it: a fixed text per basis,
# never the model's
FIRST_DOCUMENT = {
    "s232": "A Section 232 measure starts with a Commerce Department notice of investigation in the Federal Register "
            "and is decided by a presidential proclamation.",
    "s301": "A Section 301 measure starts when USTR announces an investigation, then publishes the notice in the "
            "Federal Register; duties follow a later USTR notice.",
    "s201": "A safeguard starts with a US International Trade Commission investigation and is decided by a "
            "presidential proclamation.",
    "adcvd": "An antidumping or countervailing duty case starts with a petition and Commerce's notice of initiation "
             "in the Federal Register; the US International Trade Commission opens its own investigation.",
    "export_control": "An export control is a rule of the Bureau of Industry and Security, published in the Federal "
                      "Register.",
    "presidential": "A tariff under emergency powers (IEEPA), Section 122 or Section 338 is made by an executive "
                    "order or a proclamation, posted on whitehouse.gov and then printed in the Federal Register.",
    "any": "A US trade measure becomes official with a document of the President, USTR, the Commerce Department, "
           "Customs and Border Protection or the US International Trade Commission.",
}
OUTSIDE = ("The record holds measures of the President, USTR, the Commerce Department (export controls, antidumping "
           "and countervailing duties), Customs and Border Protection and the US International Trade Commission. "
           "It does not hold Treasury (OFAC) sanctions designations, FDA or USDA import rules, FCC lists, visa rules "
           "or bills in Congress: those are published by the agency concerned, or on congress.gov.")
HEADLINES = {
    "official": "An official document stands behind this report.",
    "reported_only": "No official document yet.",
    "outside_record": "Not a kind of measure the official record holds.",
    "not_us": "Not a US measure.",
    "no_specific_measure": "No specific measure to check.",
    "unclear": "The check did not finish.",
}
# what each verdict means for the reader, in fixed words (the model's own sentence is kept for the trail)
EXPLAIN = {
    "official": "",
    "official_rules": "The model's check did not finish. The measures below are the ones our rules link to the "
                      "report; no quote was checked for them.",
    "reported_only": "The report describes a specific US measure, and the official record holds no document for it: "
                     "nothing in the Federal Register, from the White House, USTR, CBP or the US International "
                     "Trade Commission.",
    "outside_record": "The record can neither confirm nor deny this report.",
    "not_us": "The official record holds measures of the US government only, so it can neither confirm nor deny a "
              "measure of another government.",
    "no_specific_measure": "The report names no single measure a document could confirm: tariffs in general, "
                           "commentary, a forecast, or an intention that names no measure.",
    "unclear": "The check stopped before it reached an answer, and our rules link the report to no measure. Check "
               "it again, or paste the report's text.",
}
RECORD_STAGE = {"proposal": "proposed or under investigation", "passed": "decided", "in_force": "in force"}
_RANK = {"threatened": 0, "proposed": 1, "decided": 2, "in_force": 3}
_RECORD_RANK = {"proposal": 1, "passed": 2, "in_force": 3}


def _first_document(r: dict | None) -> str:
    """The fixed sentence for the legal basis a reported-only report names, or the general one."""
    if not r:
        return FIRST_DOCUMENT["any"]
    text = " ".join(str(r.get(k) or "") for k in ("title", "summary", "measure_name")).lower()
    named = [k for k, rx in official.BASIS.items() if rx.search(text)]
    if len(named) == 1:
        k = named[0]
        return FIRST_DOCUMENT.get(k) or FIRST_DOCUMENT["presidential" if k in ("ieepa", "s122", "s338") else "any"]
    if not named and r.get("instrument") == "trade_defence":
        return FIRST_DOCUMENT["adcvd"]
    if not named and r.get("instrument") == "export_barrier":
        return FIRST_DOCUMENT["export_control"]
    return FIRST_DOCUMENT["any"]


def history() -> dict | None:
    """The cards' sentence of history: of past storylines with no official document, how many got one within 90
    days (forecast.history; counts, never a probability)."""
    try:
        rates = forecast.BaseRates.load(config.BASE_RATES_PATH)
    except (OSError, ValueError, KeyError):
        return None
    if rates is None:
        return None
    key = forecast.chain("q1", instrument="all", window=forecast.HISTORY_WINDOW)[-1]
    c = rates.cells.get(key) or {}
    if not c.get("n"):
        return None
    return {"k": c["k"], "n": c["n"], "window_days": forecast.HISTORY_WINDOW,
            "similar": "past groups of reports about US measures of any kind that had no official document"}


def looked_at(trail: list[dict]) -> list[str]:
    """The measures a run opened (its get_measure steps that answered), once each, in the order it opened them."""
    out: list[str] = []
    for st in trail:
        mid = st.get("measure_id")
        if st.get("tool") == "get_measure" and st.get("ok") and mid and mid not in out:
            out.append(mid)
    return out


# --- one run ----------------------------------------------------------------------------------------------------------

class Session:
    """One check: the report, the record as of a time, the tools the model gets, and the answer once it is given."""

    def __init__(self, report: Report, data: dict, as_of: datetime) -> None:
        self.report, self.data, self.as_of = report, data, as_of
        self.idx = official._index(data, as_of)
        self.views = {v.id: v for v in self.idx.views}
        self.order = {m["measure_id"]: i for i, m in enumerate(data.get("measures", []))}
        self.seen = report.seen if report.seen and report.seen <= as_of else as_of
        self.dated = bool(report.seen)              # whether the day comes from the report, or is the day of asking
        self.reading: dict | None = dict(report.fields) if report.fields is not None else None
        self.haystack = report.haystack()
        self.shown: set[str] = set()
        self.docs: dict[str, str] = {}              # documents opened: id -> normalised text
        self.attempts = 0
        self.searches = 0
        self.answer: dict | None = None             # the accepted answer, checked
        self.dropped: list[str] = []

    # ---- looking things up

    def _view(self, measure_id: str | None) -> official.View | None:
        """The measure as of the time asked, by its id or an alias; an id copied with a slip is read as the shown
        measure it is nearest to, when only one is that near."""
        mid = str(measure_id or "").strip().strip("[]")
        m = self.data["by_id"].get(mid)
        if m is not None:
            return self.views.get(m["measure_id"])
        near = [s for s in self.shown if s.rsplit("-", 1)[-1] == mid.rsplit("-", 1)[-1] and len(mid) > 12]
        if len(near) != 1:
            near = [s for s in self.shown if difflib.SequenceMatcher(None, s, mid).ratio() >= 0.95]
        return self.views.get(near[0]) if len(near) == 1 else None

    def _lines(self, views: list[official.View]) -> str:
        views = sorted(views, key=lambda v: self.order.get(v.id, 0))      # the record's order, not the rules'
        self.shown.update(v.id for v in views)
        return "\n\n".join(measure_line(v) for v in views)

    def _documents(self, v: official.View) -> dict[str, dict]:
        return {d["doc_id"]: d for d in v.docs if d.get("doc_id")}

    # ---- the tools

    def _find_candidates(self, a: dict) -> dict:
        about = a.get("about")
        seen, dated = self.seen, False
        try:
            if a.get("published"):
                day = datetime.fromisoformat(str(a["published"])[:10]).replace(tzinfo=UTC)
                if day <= self.as_of:
                    seen, dated = min(self.as_of, max(day.replace(hour=12), day)), True
        except ValueError:
            pass
        if self.report.seen is None:
            self.seen, self.dated = seen, dated
        stage = a.get("stage") if a.get("stage") in READ_STAGES else "unknown"
        rate = a.get("rate_percent")
        basis = str(a.get("legal_basis") or "").strip()
        name = str(a.get("measure_name") or "").strip()
        r = {"id": self.report.id or "report", "crawl_time": self.seen.isoformat(), "title": self.report.title,
             "source": self.report.source, "url": self.report.url,
             "category": "policy" if about in ("us_measure", "other_government") else "none",
             "label": "relevant" if about in ("us_measure", "other_government") else "none",
             "summary": str(a.get("summary") or "")[:600],
             "implementers": ["US"] if about == "us_measure" else [],
             "affected": [str(c).upper()[:3] for c in a.get("affected") or []][:12],
             "instrument": a.get("instrument") if a.get("instrument") in INSTRUMENTS else "unknown",
             "stage": stage, "products": str(a.get("products") or "")[:300] or None,
             "hs_codes": [str(h)[:13] for h in a.get("hs_codes") or []][:20],
             "effective_date": str(a.get("start_date") or "")[:10] or None,
             # the legal basis the report names is matched in the measure's name, where official._report looks for it
             "measure_name": " ".join(x for x in (name, basis if basis.lower() not in name.lower() else "") if x)
             or None,
             "announced_rate": float(rate) if isinstance(rate, (int, float)) else None}
        self.reading = r
        if about != "us_measure":
            return {"candidates": 0, "note": "Rules draw candidates only for a report on a US measure. If this "
                                             "report is also about a US measure, use search_measures."}
        hits = shortlist(r, self.data, self.as_of)
        if not hits:
            return {"candidates": 0, "note": "The rules drew no candidate. If the report names a measure, a law, a "
                                             "legal basis or specific goods, try search_measures before concluding."}
        return {"candidates": len(hits), "form": LINE_FORM, "measures": self._lines([h.view for h in hits]),
                "note": "In the record's order, not ranked. Most are not what the report is about."}

    def _search(self, a: dict) -> dict:
        q = str(a.get("query") or "").strip()
        basis = a.get("legal_basis") if a.get("legal_basis") in BASES else None
        country = str(a.get("country") or "").upper().strip() or None
        if not (q or basis or country):
            raise ToolError("Give words to look for, a legal basis or a country.")
        if self.searches >= SEARCHES:
            raise ToolError(f"You have searched {SEARCHES} times, which is all a check gets. Decide with what you "
                            "have: when neither the candidates nor the searches hold the measure, the record does "
                            "not hold it. Call finish.")
        self.searches += 1
        q = " ".join(SEARCH_SAME.get(w.lower(), w) for w in q.split())
        words = official.words_of(q)
        heads = {h.replace(".", "")[:4] for h in re.findall(r"\b\d{4}(?:\.\d{2}){0,3}\b|\b\d{6,10}\b", q)}
        # a country named in the words counts as that country: official.words_of leaves country names out
        named = {official.COUNTRY_NAMES[w] for w in official._WORD.findall(q.lower().replace("u.s.", "us"))
                 if w in official.COUNTRY_NAMES} - {"US"}
        ql, ranked = q.lower(), []
        for v in self.idx.views:
            if basis and v.instrument != basis:
                continue
            if country and not (country in v.countries or country in v.named or v.all_partners):
                continue
            mine = v.words | v.goods | v.own | official.words_of(v.m.get("title") or "")
            s = sum(self.idx.idf.get(w, 1.0) for w in words & mine)
            if heads & (v.hs4 | v.hs4_shared):
                s += 3.0
            if named & (v.countries | v.named):
                s += 2.0
            ids = " ".join([v.id, *(v.m.get("aliases") or []), *(d for d in self._documents(v))]).lower()
            if len(ql) >= 5 and ql in ids:
                s += 6.0
            if (words or heads or named or len(ql) >= 5) and s <= 0:
                continue
            ranked.append((s, v.times[-1], v))
        ranked.sort(key=lambda x: (-x[0], -x[1].timestamp(), x[2].id))
        top = [v for _, _, v in ranked[:FOUND_MAX]]
        if not top:
            left = SEARCHES - self.searches
            return {"found": 0, "note": "No measure in the record matches." + (
                " One more search is allowed: fewer or other words, or without a filter." if left else
                " That was the last search: decide with what you have.")}
        left = SEARCHES - self.searches
        return {"found": len(ranked), "shown": len(top), "form": LINE_FORM, "measures": self._lines(top),
                "note": "Best match first by the words asked for; a match is not evidence that the report is about "
                        f"the measure. {left} more search{'es' if left != 1 else ''} allowed."}

    def _get_measure(self, a: dict) -> dict:
        v = self._view(a.get("measure_id"))
        if v is None:
            raise ToolError(f"No measure {a.get('measure_id')!r} in the record as of {_day(self.as_of)}. Use an id "
                            "exactly as a tool gave it.")
        self.shown.add(v.id)
        pub, docs = v.public(), [d for d in v.docs if d.get("doc_id")]
        cut = len(docs) - DOCS_LISTED
        listed = docs[: DOCS_LISTED // 3] + docs[-(DOCS_LISTED - DOCS_LISTED // 3):] if cut > 0 else docs
        return {
            "id": v.id, "title": v.m.get("title"), "legal_basis": v.m.get("instrument_label"),
            "product": v.m.get("product") or None, "kind": v.m.get("kind") or None,
            "countries": sorted(v.countries), "all_partners": v.all_partners,
            "stage": RECORD_STAGE[v.stage] + (" (ended)" if v.ended else ""),
            "decided": _day(pub["passed_at"]), "duties_start": _day(pub["effective_at"]),
            "ended": _day(pub["ended_at"]),
            "every_start_its_documents_set": [_day(t) for t in v.starts()],
            "next_official_date": {"date": _day(pub["next_date"]), "what": pub["next_date_label"]}
            if pub["next_date"] else None,
            "duty_rates_percent": sorted(v.rates), "duty_rates_in_shared_documents": sorted(v.rates_shared),
            "hs_headings": sorted(v.hs4)[:60], "hs_headings_in_shared_documents": sorted(v.hs4_shared)[:30],
            "n_hs_headings": len(v.hs4),
            "documents": [{"doc_id": d["doc_id"], "date": d.get("date"), "source": d.get("source_label"),
                           "title": (d.get("title") or "")[:180], "note": d.get("note"),
                           "has_text": official_docs.text(d["doc_id"]) is not None} for d in listed],
            "n_documents": len(docs),
            "note": "Documents oldest first" + (f"; {cut} in the middle are left out." if cut > 0 else "."),
        }

    def _read_document(self, a: dict) -> dict:
        doc_id = str(a.get("doc_id") or "").strip()
        owner = next((v for v in (self.views[i] for i in sorted(self.shown) if i in self.views)
                      if doc_id in self._documents(v)), None)
        if owner is None:
            raise ToolError(f"{doc_id!r} is not a document of a measure you were shown. Call get_measure for the "
                            "measure and use a doc_id from its documents.")
        d = self._documents(owner)[doc_id]
        body = official_docs.text(doc_id)
        head = {"doc_id": doc_id, "date": d.get("date"), "source": d.get("source_label"), "title": d.get("title"),
                "url": d.get("url")}
        if not body:
            return {**head, "text": None, "note": "The record holds only this document's title and link."}
        self.docs[doc_id] = norm(body)
        find = str(a.get("find") or "").strip()
        if find:
            places = official_docs.passages(body, find)
            if places:
                return {**head, "length": len(body), "passages": places,
                        "note": "The places where the words occur. Quote only words you see here."}
            return {**head, "length": len(body), "passages": [],
                    "note": f"None of the words asked for occur. The document starts: {body[:600]}"}
        start = a.get("start") if isinstance(a.get("start"), int) and a["start"] > 0 else 0
        return {**head, "length": len(body), "from": start, "text": body[start:start + DOC_HEAD],
                "note": "Give `find` (words or phrases, separated by commas) to see where they occur, or `start` to "
                        "read on."}

    def _finish(self, a: dict) -> dict:
        clean, problems = self._check(a)
        self.attempts += 1
        if problems and self.attempts == 1:
            return {"accepted": False, "problems": problems,
                    "note": "Correct these and call finish again. Leave out what you cannot quote exactly."}
        self.answer, self.dropped = clean, problems
        return {"accepted": True}

    def tools(self) -> list[Tool]:
        s, a = {"type": "string"}, {"type": "array", "items": {"type": "string"}}
        out = []
        if self.report.fields is None:
            out.append(Tool(
                "find_candidates",
                "Hand in what the report itself says, and get the measures of the official record that rules draw "
                "for it (at most 12, drawn loosely). Call it once, first.",
                {"type": "object", "required": ["about", "summary"], "properties": {
                    "about": {"type": "string", "enum": ["us_measure", "other_government", "no_measure"],
                              "description": "What the report is about: a trade measure of the US government "
                                             "(threatened, proposed, decided or changed), a measure of another "
                                             "government, or no trade measure."},
                    "summary": {**s, "description": "What the report says happened or will happen, in one or two "
                                                    "sentences, with the names and numbers it gives."},
                    "published": {**s, "description": "The day the report was published, YYYY-MM-DD, if it says."},
                    "affected": {**a, "description": "ISO 3166 two-letter codes of the countries the measure falls "
                                                     "on; ALL when it applies to every country."},
                    "instrument": {"type": "string", "enum": list(INSTRUMENTS),
                                   "description": "import_barrier: tariffs, duties, quotas, import bans. "
                                                  "trade_defence: antidumping, countervailing, safeguards. "
                                                  "export_barrier: export controls and bans. trade_agreement: a "
                                                  "deal, its talks or its review."},
                    "legal_basis": {**s, "description": "Only if the report names it: Section 232, Section 301, "
                                                        "Section 338, Section 122, Section 201, IEEPA, antidumping, "
                                                        "countervailing, Entity List, export controls."},
                    "measure_name": {**s, "description": "The measure's or the law's own name, only if the report "
                                                         "gives one."},
                    "products": {**s, "description": "The goods, in the report's words."},
                    "hs_codes": {**a, "description": "HS or HTS codes the report gives."},
                    "rate_percent": {"type": "number", "description": "The duty rate the report gives, in percent."},
                    "start_date": {**s, "description": "The day the measure starts or started, YYYY-MM-DD (or "
                                                       "YYYY-MM), if the report says."},
                    "stage": {"type": "string", "enum": list(READ_STAGES),
                              "description": "rumor: a threat, a plan, a leak. proposal: formally proposed or under "
                                             "investigation. passed: signed or decided. in_force: being applied."},
                }}, self._find_candidates))
        out += [
            Tool("search_measures",
                 "Search the official record for measures, by words of their titles, products and documents (a "
                 "product, a law's name, a case number, an HS heading), and optionally by legal basis and by country. "
                 f"Returns the best {FOUND_MAX}.",
                 {"type": "object", "properties": {
                     "query": {**s, "description": "Words to look for. Leave out words every measure has (tariff, "
                                                   "duty, imports)."},
                     "legal_basis": {"type": "string", "enum": list(BASES),
                                     "description": "s232, s301, s338, s122, s201: sections of US trade law. ieepa: "
                                                    "emergency powers. adcvd: antidumping and countervailing cases. "
                                                    "export_control: BIS rules."},
                     "country": {**s, "description": "An ISO 3166 two-letter code: measures that name the country, "
                                                     "and those on all partners."}}},
                 self._search),
            Tool("get_measure",
                 "One measure of the record in full: its stage, its dates, the duty rates and HS headings its "
                 "documents set, and its documents with their ids.",
                 {"type": "object", "required": ["measure_id"], "properties": {"measure_id": s}}, self._get_measure),
            Tool("read_document",
                 "The text of one official document of a measure you were shown (a doc_id from get_measure). With "
                 "`find`, the places where those words occur; without, the start of the document.",
                 {"type": "object", "required": ["doc_id"], "properties": {
                     "doc_id": s,
                     "find": {**s, "description": "Words or phrases to look for, separated by commas: '50 percent, "
                                                  "effective, exempt'."},
                     "start": {"type": "integer", "description": "Read from this character on."}}},
                 self._read_document),
            Tool("finish",
                 "Give the answer. It is checked: ids against the record, quotes against the report and the "
                 "documents you opened.",
                 {"type": "object", "required": ["verdict", "reason"], "properties": {
                     "verdict": {"type": "string", "enum": list(VERDICTS)},
                     "reason": {**s, "description": "One sentence: why this verdict."},
                     "claim": {**s, "description": "What the report says will happen or happened, in one plain "
                                                   "sentence."},
                     "claim_quote": {**s, "description": "The words of the report that say it, copied exactly."},
                     "measures": {"type": "array", "description": "Only with the verdict official.", "items": {
                         "type": "object", "required": ["id", "evidence"], "properties": {
                             "id": {**s, "description": "The measure's id, exactly as a tool gave it."},
                             "evidence": {**s, "description": "The words of the report that tie it to this measure, "
                                                              "copied exactly."},
                             "rate_percent": {"type": "number"}, "rate_quote": s,
                             "start_date": {**s, "description": "YYYY-MM-DD"}, "start_quote": s,
                             "stage": {"type": "string", "enum": list(STAGE_CLAIMS)}, "stage_quote": s}}},
                     "notes": {"type": "array", "description": f"At most {NOTES_MAX}; none if you opened no "
                                                               "document.", "items": {
                         "type": "object", "required": ["measure_id", "doc_id", "quote", "says"], "properties": {
                             "measure_id": s, "doc_id": s,
                             "quote": {**s, "description": "The words of the document, copied exactly."},
                             "says": {**s, "description": "What it means for the report, in one sentence."}}}}}},
                 self._finish, final=True)]
        return out

    # ---- the message

    def message(self) -> str:
        out = ["# The report", "", "<report>", self.report.block(), "</report>", "",
               f"# The official record: as it stood on {self.as_of.isoformat()[:16]} UTC, {len(self.views)} measures"]
        if self.report.fields is not None:
            hits = shortlist(self.report.fields, self.data, self.as_of)
            out += ["", "# Candidate measures: drawn by loose rules for this report, in the record's order (not "
                    "ranked)", ""]
            out += [LINE_FORM, "", self._lines([h.view for h in hits])] if hits else [
                "None: the rules drew no candidate for this report."]
        return "\n".join(out)

    # ---- the check

    def _check(self, a: dict) -> tuple[dict, list[str]]:
        """The answer with everything that fails a check taken out, and the failures in words the model can act on."""
        problems: list[str] = []
        verdict = a.get("verdict") if a.get("verdict") in VERDICTS else None
        if verdict is None:
            problems.append(f"The verdict must be one of: {', '.join(VERDICTS)}.")
        measures, seen = [], set()
        for m in a.get("measures") or []:
            if not isinstance(m, dict):
                continue
            v = self._view(m.get("id"))
            if v is None:
                problems.append(f"{m.get('id')!r} is not a measure of the record as of {_day(self.as_of)}. Use an id "
                                "exactly as a tool gave it, or leave the measure out.")
                continue
            if v.id in seen:
                continue
            seen.add(v.id)
            item: dict = {"id": v.id, "evidence": None}
            if found(m.get("evidence"), self.haystack):
                item["evidence"] = str(m["evidence"]).strip()
            else:
                problems.append(f"The evidence for {v.id} is not in the report: copy the report's own words.")
            rate = m.get("rate_percent")
            if isinstance(rate, (int, float)) and not isinstance(rate, bool):
                if found(m.get("rate_quote"), self.haystack) and _number_in(str(m["rate_quote"]), float(rate)):
                    item["rate"] = {"percent": float(rate), "quote": str(m["rate_quote"]).strip()}
                else:
                    problems.append(f"The rate for {v.id}: rate_quote must be the report's own words and hold the "
                                    f"number {rate:g}. Correct it or leave the rate out.")
            if m.get("start_date"):
                try:
                    day = date.fromisoformat(str(m["start_date"])[:10])
                except ValueError:
                    day = None
                if day and found(m.get("start_quote"), self.haystack):
                    item["start"] = {"date": day.isoformat(), "quote": str(m["start_quote"]).strip()}
                else:
                    problems.append(f"The start date for {v.id}: give YYYY-MM-DD and, in start_quote, the report's "
                                    "own words. Correct it or leave the date out.")
            if m.get("stage"):
                if m["stage"] in STAGE_CLAIMS and found(m.get("stage_quote"), self.haystack):
                    item["stage"] = {"stage": m["stage"], "quote": str(m["stage_quote"]).strip()}
                else:
                    problems.append(f"The stage for {v.id}: stage_quote must be the report's own words. Correct it "
                                    "or leave the stage out.")
            measures.append(item)
        if verdict == "official" and not measures:
            problems.append("The verdict official needs at least one measure of the record.")
        if verdict not in (None, "official") and measures:
            problems.append(f"With the verdict {verdict} no measure is listed. If the report is about a measure of "
                            "the record, the verdict is official; if not, leave the measures out.")
            measures = []
        claim = None
        if a.get("claim"):
            claim = {"what": str(a["claim"]).strip()[:400], "quote": None}
            if a.get("claim_quote"):
                if found(a["claim_quote"], self.haystack):
                    claim["quote"] = str(a["claim_quote"]).strip()
                else:
                    problems.append("claim_quote is not in the report: copy the report's own words, or leave it out.")
        notes = []
        for n in (a.get("notes") or [])[:NOTES_MAX]:
            if not isinstance(n, dict):
                continue
            v, doc_id = self._view(n.get("measure_id")), str(n.get("doc_id") or "")
            if v is None or doc_id not in self._documents(v):
                problems.append(f"A note names {doc_id!r}, which is not a document of {n.get('measure_id')!r}.")
            elif doc_id not in self.docs:
                problems.append(f"A note quotes {doc_id}, which you did not open with read_document.")
            elif not found(n.get("quote"), self.docs[doc_id]):
                problems.append(f"A note's quote is not in {doc_id}: copy the document's own words, or drop the note.")
            else:
                notes.append({"measure_id": v.id, "doc_id": doc_id, "quote": str(n["quote"]).strip(),
                              "says": str(n.get("says") or "").strip()[:400]})
        return ({"verdict": verdict, "reason": str(a.get("reason") or "").strip()[:500], "claim": claim,
                 "measures": measures, "notes": notes}, problems)

    # ---- the answer

    def _compare(self, v: official.View, item: dict) -> list[dict]:
        """The report's rate, start and stage for a measure, each beside what the record holds.

        A report is often about a new step on a measure that already exists (a rate changed, a start moved, a plan
        to widen it), so its rate, date or stage need not be the measure's own. "differs" is kept for what does
        compete with the record: a rate none of its documents sets, a start within SAME_EVENT_DAYS of the record's,
        in a report that gives the measure the stage the record holds or a later one. A date one of its documents
        sets agrees; a date far from its start is one the record does not hold; an earlier stage than the record's
        is said with what it may mean, and a rate or a date in such a report is one the record does not hold either
        (hand checks: tests/eval/verify/README.md).

        The record may also be further along only because the report is old: it wrote of a plan, and the measure
        took effect since. The report's day tells the two apart (`was`): the measure as the record held it on that
        day. A step taken after the report is the one the report wrote of, so its rate and date are compared as
        usual; a report with no day leaves the question open, and the wording says so."""
        out = []
        pub = v.public()
        said = (item.get("stage") or {}).get("stage")

        def behind(x: official.View | None) -> bool:
            """The report gives the measure an earlier stage than the record held in view x."""
            return x is not None and said in _RANK and (x.ended or max(_RANK[said], 1) < _RECORD_RANK[x.stage])

        # was: the record was already further along on the report's day (None: the report has no day)
        was = None if not self.dated else behind(official.view(v.m, self.seen))
        new_step = behind(v) and was is not False
        step = (" The report gives the measure an earlier stage than the record does, so this {what} may be for a "
                "new step, which the record shows once a document sets it.")
        if "rate" in item:
            p = item["rate"]["percent"]
            own, shared = sorted(v.rates), sorted(v.rates_shared)
            listed = ", ".join(f"{r:g}%" for r in own)
            if not own and not shared:
                result, record = "record_silent", "The record holds no duty rate for this measure."
            elif any(abs(r - p) < 0.01 for r in own):
                result, record = "agrees", f"Its documents set {listed}."
            elif any(abs(r - p) < 0.01 for r in shared):
                result = "agrees"
                record = (f"A document it shares with other measures sets {p:g}%."
                          + (f" Its own documents set {listed}." if own else ""))
            else:
                held = (f"Its documents set {listed}" if own else "The documents it shares with other measures set "
                        + ", ".join(f"{r:g}%" for r in shared))
                result, record = "differs", held + "."
                if new_step:
                    result, record = "record_silent", f"{held}; none sets {p:g}%." + step.format(what="rate")
            out.append({"what": "rate", "report": f"{p:g}%", "quote": item["rate"]["quote"], "record": record,
                        "result": result})
        if "start" in item:
            d = item["start"]["date"]
            now, every = v.effective_at(), [t.date().isoformat() for t in v.starts()]
            own_start = now.date().isoformat() if now is not None else None
            if own_start is None and not every:
                result, record = "record_silent", "The record holds no start date for this measure."
            elif own_start == d:
                result, record = "agrees", f"Its start is {d}."
            elif d in every:
                result = "agrees"
                record = f"One of its documents sets {d}." + (f" The measure itself started {own_start}."
                                                               if own_start else "")
            else:
                held = own_start or every[-1]
                near = abs((date.fromisoformat(d) - date.fromisoformat(held)).days) <= SAME_EVENT_DAYS
                if new_step:
                    result = "record_silent"
                    record = f"Its start is {held}; none of its documents sets {d}." + step.format(what="date")
                elif near:
                    result, record = "differs", f"Its start is {held}."
                else:
                    result = "record_silent"
                    record = (f"Its start is {held}, and none of its documents sets {d}: a date this far from its "
                              "start is usually a later step on the measure, which the record shows once a document "
                              "sets it.")
            out.append({"what": "start", "report": d, "quote": item["start"]["quote"], "record": record,
                        "result": result})
        if "stage" in item:
            record = RECORD_STAGE[v.stage].capitalize()
            if v.stage == "passed":
                record += f", duties start {_day(pub['effective_at'])}" if pub["effective_at"] else ", no start set"
            elif v.stage == "in_force" and pub["effective_at"]:
                record += f" since {_day(pub['effective_at'])}"
            if v.ended:
                record += f"; ended {_day(pub['ended_at'])}"
            record += "."
            if said in ("suspended", "ended"):
                result = "agrees" if v.ended else "record_silent" if said == "suspended" else "report_ahead"
                if said == "suspended" and not v.ended:
                    record += " A suspension is a document on its timeline, not a stage of its own."
            elif v.ended:
                result = "record_ahead"
                if was is False:
                    record += f" It ended after the report's date, {_day(self.seen)}."
            else:
                a, b = _RANK[said], _RECORD_RANK[v.stage]
                a = max(a, 1)                 # a threat about a measure the record holds is at least a proposal there
                result = "agrees" if a == b else "report_ahead" if a > b else "record_ahead"
                if a > b:
                    record += " The record holds no document yet for the step the report gives."
                elif a < b and was is False:
                    record += f" It reached that after the report's date, {_day(self.seen)}."
                elif a < b and was:
                    record += (" The measure is further along than the stage the report gives; a new plan or "
                               "decision on it would be a new step, which the record shows once a document sets it.")
                elif a < b:
                    record += (" The measure is further along than the stage the report gives: the report may be "
                               "older than that step, or about a new plan or decision, which the record shows once "
                               "a document sets it.")
            out.append({"what": "stage", "report": said.replace("_", " "), "quote": item["stage"]["quote"],
                        "record": record, "result": result})
        return out

    def _measure(self, v: official.View, item: dict | None, by: str) -> dict:
        item = item or {"evidence": None}
        return {**v.public(), "product": v.m.get("product") or None, "landed": landed.of(v),
                "read": official.read_shown(v),
                "evidence": item.get("evidence"), "evidence_checked": bool(item.get("evidence")), "by": by,
                "checks": self._compare(v, item) if config.VERIFY_COMPARE else []}

    def _trail(self, steps: list[loop.Step]) -> list[dict]:
        """The run's steps in words, for "How this was checked". A measure that was opened carries its id, as the
        record has it, so the answer can list what the run looked at (looked_at)."""
        out = []
        for s in steps:
            a, r = s.args, s.result
            opened = None
            if s.tool == "find_candidates":
                label = "Read the report"
                detail = f"{a.get('summary') or ''} Rules drew {r.get('candidates', 0)} candidate measures."
            elif s.tool == "search_measures":
                what = ", ".join(x for x in (f"“{a['query']}”" if a.get("query") else "", a.get("legal_basis") or "",
                                             a.get("country") or "") if x)
                label, detail = "Searched the record", f"{what}: {r.get('found', 0)} found."
            elif s.tool == "get_measure":
                label, detail = "Opened a measure", str(r.get("title") or a.get("measure_id") or "")
                if s.ok:            # the id the tool answered for; a reply cut for length has none, so ask again
                    v = self.views.get(str(r.get("id") or "")) or self._view(a.get("measure_id"))
                    opened = v.id if v is not None else None
            elif s.tool == "read_document":
                label = "Read an official document"
                detail = f"{r.get('source') or ''}, {r.get('date') or ''}: {r.get('title') or a.get('doc_id') or ''}"
                if a.get("find"):
                    detail += f" (looked for “{a['find']}”)"
            elif s.tool == "finish":
                label = "Gave the answer" if r.get("accepted") else "Answer sent back for correction"
                detail = "; ".join(r.get("problems") or [])
            else:
                label, detail = s.tool, ""
            if not s.ok:
                detail = str(r.get("error") or detail)
            out.append({"turn": s.turn, "tool": s.tool, "label": label, "detail": detail.strip()[:600], "ok": s.ok,
                        "ms": s.ms, **({"measure_id": opened} if opened else {})})
        return out

    def _looked(self, trail: list[dict], named: list[dict]) -> list[dict]:
        """The measures the run opened and did not name, each as the record holds it: shown on a reported-only
        answer. Built from the trail alone, no model call."""
        ids = {m["measure_id"] for m in named}
        return [{**self.views[i].public(), "product": self.views[i].m.get("product") or None,
                 "landed": landed.of(self.views[i]), "read": official.read_shown(self.views[i])}
                for i in looked_at(trail) if i in self.views and i not in ids]

    def result(self, run: loop.Run | None) -> dict:
        """The answer the page shows, built from the accepted answer and the record. When the run did not end with
        an accepted answer (a limit, a failed call), the rule linker's links are given, and the answer says so."""
        ans, by = self.answer, "model"
        fields = self.reading
        if ans is None or ans["verdict"] is None or (ans["verdict"] == "official" and not ans["measures"]):
            hits = official.link_report(fields, self.data, self.as_of) if fields and official.about_us(fields) else []
            by = "rules"
            ans = {"verdict": "official" if hits else "unclear", "reason": "", "claim": (ans or {}).get("claim"),
                   "measures": [{"id": h.view.id, "evidence": None} for h in hits], "notes": []}
        measures = [self._measure(self.views[m["id"]], m, by) for m in ans["measures"] if m["id"] in self.views]
        docs = {d: e for m in measures for d, e in self._documents(self.views[m["measure_id"]]).items()}
        notes = [{**n, "doc_title": docs.get(n["doc_id"], {}).get("title"),
                  "doc_url": docs.get(n["doc_id"], {}).get("url"),
                  "doc_date": docs.get(n["doc_id"], {}).get("date")} for n in ans["notes"]]
        verdict = ans["verdict"]
        reading = None
        if fields is not None:
            reading = {k: fields.get(k) for k in ("category", "summary", "implementers", "affected", "instrument",
                                                 "stage", "products", "hs_codes", "effective_date", "announced_rate",
                                                 "measure_name")}
        rep = self.report
        trail = self._trail(run.steps) if run else []
        return {
            "verdict": verdict, "verdict_by": by, "headline": HEADLINES[verdict],
            "explain": EXPLAIN["official_rules" if verdict == "official" and by == "rules" else verdict],
            "report": {"id": rep.id, "title": rep.title, "url": rep.url, "source": rep.source, "origin": rep.origin,
                       "seen": self.seen.isoformat() if self.dated else None, "claim": ans.get("claim"),
                       "reading": reading},
            "measures": measures, "notes": notes,
            "history": history() if verdict == "reported_only" else None,
            "first_document": _first_document(fields) if verdict == "reported_only" else None,
            "outside": OUTSIDE if verdict == "outside_record" else None,
            # what a reported-only run opened: a report of a new step on a measure that exists is answered reported
            # only, and the run had opened the measure the labels name for 18 of 23 such links on the test sets
            # (tests/eval/verify/README.md, "Measures the check looked at"). Not shown with other verdicts, where
            # what was opened was not the labelled measure
            "looked_at": self._looked(trail, measures) if verdict == "reported_only" else [],
            "reason": ans.get("reason") or "", "dropped": list(self.dropped),
            "record": {"as_of": self.as_of.isoformat(), "built_at": self.data.get("built_at"),
                       "measures": len(self.views)},
            "trail": trail,
            "run": {"stop": run.stop, "turns": run.turns, "seconds": run.seconds, "model": run.model,
                    "error": run.error, "usage": run.usage.public(), "model_ms": run.model_ms} if run else None,
        }


def by_reading(report: Report, data: dict, as_of: datetime) -> dict | None:
    """The answer for a report whose stored reading says it is not about a US measure: no model is asked. The page
    says whose reading that is, and the user can paste the text to have it read again."""
    r = report.fields
    if r is None or official.about_us(r):
        return None
    s = Session(report, data, as_of)
    other = r.get("category") == "policy" and bool(r.get("implementers"))
    s.answer = {"verdict": "not_us" if other else "no_specific_measure", "claim": None, "measures": [], "notes": [],
                "reason": "Our pipeline read this report as about another government's measure."
                if other else "Our pipeline read this report as not about a trade-policy measure of the US."}
    out = s.result(None)
    out["verdict_by"] = "reading"
    return out


ChatMaker = Callable[[str, list[Tool]], loop.Chat]


def _gemini(system: str, tools: list[Tool]) -> loop.Chat:
    from trade_risk_api.agent.gemini import GeminiChat

    return GeminiChat(system, tools, model=config.VERIFY_MODEL, location=config.VERIFY_LOCATION)


def limits() -> loop.Limits:
    return loop.Limits(turns=config.VERIFY_TURNS, usd=config.VERIFY_RUN_USD, seconds=config.VERIFY_RUN_SECONDS)


def check(report: Report, data: dict, as_of: datetime | None = None, chat: ChatMaker | None = None,
          lim: loop.Limits | None = None, on_trail: Callable[[dict], None] | None = None) -> dict:
    """Check one report against the record as it stood at as_of (default: the record's own time). `on_trail` gets
    each step in the page's words as it happens, so a waiting user sees the run move."""
    as_of = as_of or official.ts(data.get("as_of")) or datetime.now(UTC)
    quick = by_reading(report, data, as_of)
    if quick is not None:
        return quick
    s = Session(report, data, as_of)
    tools = s.tools()
    system = verify_prompt.system(reading_known=report.fields is not None)
    on_step = (lambda st: on_trail(s._trail([st])[0])) if on_trail else None
    run = loop.run((chat or _gemini)(system, tools), tools, s.message(), lim or limits(), on_step=on_step)
    out = s.result(run)
    out["prompt"] = verify_prompt.fingerprint(tools)
    return out

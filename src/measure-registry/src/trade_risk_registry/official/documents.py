"""The raw archive -> one row per official document (offline).

Sources and their `doc_id`s: Federal Register `fr:<document number>` (a public-inspection filing has the same id
until the FR publishes it), White House `wh:<id>`, CBP messages `csms:<number>`, USITC investigation records
`usitc:<number>:<phase>`, USTR press releases `ustr:<id>`. Each row has its classification (classify.py), what the
text states (text.py), the identifiers it is known by (`keys`) and the ones it cites (`cites`).

Goods: a White House post's annexes and a CSMS message's attachments (pulled into `attachments/`) are read with the
document, each on its own, for the codes they list (`goods_of`); the Federal Register prints such annexes as images.

`available_at` is when the document became public: a Federal Register filing's public-inspection time, else its
publication day at 12:00 UTC (late on purpose, as in the 2018-2024 registry); the White House post time; the CSMS
send time; for a USITC record, its first dated step; for a USTR release, the end of its day in Washington (the
site gives only the day), or the pull that first saw it when that was earlier.
"""

from __future__ import annotations

import gzip
import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from .. import parse
from ..adcvd import expand_numbers
from . import classify, countries, pull, sources
from . import text as tx

SOURCE_ORDER = [*sources.FR_AGENCIES, sources.PRESIDENT]
TITLE_CITERS = {sources.PRESIDENT, "cbp", "ustr", "bis"}   # FR sources whose texts cite presidential actions by title
MIN_TITLE = 30                                            # shorter titles are too generic to cite by
_SUBTYPE = {"Proclamations": "Proclamation", "Executive Orders": "Executive Order",
            "Presidential Memoranda": "Memorandum"}
_SMALL = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "into", "of", "on", "or", "the", "to", "with"}


def iso(t: datetime | None) -> str | None:
    return t.astimezone(UTC).isoformat(timespec="seconds") if t else None


def noon(d: str) -> datetime:
    x = date.fromisoformat(d[:10])
    return datetime(x.year, x.month, x.day, 12, tzinfo=UTC)


def title_case(t: str) -> str:
    """White House titles are sometimes in capitals: 'ADJUSTING IMPORTS OF ...' -> 'Adjusting Imports of ...'."""
    if not t or t.upper() != t:
        return t
    words = t.lower().split()
    return " ".join(w if i and w in _SMALL else w[:1].upper() + w[1:] for i, w in enumerate(words))


def norm_title(t: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""


def goods_of(full: str, attached: list[str] | tuple[str, ...] = ()) -> dict:
    """The goods codes of a document, from its text and the files it links, each read on its own (text.code_lines):
    `hs` the codes its lists cover, cut to six digits ('8708.29') or four ('8711'); `hs_removed` those a list takes off
    ('deleting the following subheadings'); `codes` each listed code as written, with that role and the chapter 99
    heading its list sits under ([code, role, heading]), for the measure's running list (measures.goods); `ch99` the
    chapter 99 headings its own text names, and `ch99_defined` those whose list of goods it or an annex writes
    ('Heading 9903.03.13 applies to articles classifiable in the following provisions'). A list a duty says it does
    not apply to ('exempt') is left out, and so is a code the document lists plainly as well as exempt: an amendment
    of the note that exempts goods ('inserting in the new subdivision (v)(iii)(a) the following provisions', whose
    codes the same order's annex lists as not covered by the duties). A code it lists under a chapter 99 heading
    stays (CBP's list of motor-vehicle parts under 9903.03.14, of which civil aircraft parts are exempt)."""
    texts = [t for t in (full, *attached) if t]
    read = [x for i, t in enumerate(texts) for x in tx.code_lines(t, annex=i > 0 or not full)]
    exempt = {c for c, role, _ in read if role == "exempt"}
    lines = list(dict.fromkeys(x for x in read if x[1] != "exempt" and not (x[1] == "covered" and not x[2] and x[0] in exempt)))
    defined = sorted({h for t in texts for h in tx.defined_headings(t)})
    return {"hs": sorted({tx.cut(c) for c, role, _ in lines if role == "covered"})[:3000],
            "hs_removed": sorted({tx.cut(c) for c, role, _ in lines if role == "removed"})[:3000],
            "ch99": sorted(set(tx.chapter99(full)) | set(defined))[:3000], "ch99_defined": defined,
            "codes": [list(x) for x in lines]}


def extract(body: str, title: str, abstract: str = "", attached: list[str] | tuple[str, ...] = (),
            signed: date | None = None) -> dict:
    """What a document's text states. Times are ISO strings (UTC) so rows serialise as they are. `attached`: the texts
    of the files it links, read for goods only. `signed`: the day a presidential document was signed, for a start its
    text counts from it ('7 days after the date of this order')."""
    full = " ".join(filter(None, [title, abstract, body]))
    starts = tx.effective_starts(full, signed)
    transit = tx.in_transit_until(full)
    ends = tx.expiry(full)
    goods = goods_of(full, attached)
    targets, general = tx.target_countries(body) if body else ([], False)
    investigated = tx.investigated(body)
    stated = tx.rates(full)
    return {
        "investigated": investigated["product"] if investigated else None,
        "effective_times": [{**s, "at": iso(s["at"])} for s in starts],
        "in_transit_until": iso(transit["at"]) if transit else None,
        "in_transit_span": transit["span"] if transit else None,
        "expires_at": iso(ends["at"]) if ends else None, "expires_span": ends["span"] if ends else None,
        "rates": [r["rate"] for r in stated],
        "rate_spans": [r["span"] for r in stated[:3]],
        **goods,
        "cites": sorted(tx.citations(full)),
        "target_countries": targets, "all_partners": general,
    }


def no_case_rates(ext: dict, instrument: str | None) -> dict:
    """An antidumping or countervailing document gives no rate by rule. Its margins sit in tables, with no 'percent'
    after each number; the percentages its text does carry are the product's make-up in the scope ('less than 99.99
    percent silicon') and export-subsidy offsets in footnotes: on the record of 2026-12-10 all 40 cases with a
    rule-read rate showed a wrong one (docs/official-verification/KNOWN_ISSUES.md, issue 1). The margins shown are the
    ones a model read (readings)."""
    if instrument == "adcvd":
        ext["rates"], ext["rate_spans"] = [], []
    return ext


# ---------------------------------------------------------------- Federal Register and public inspection

def _fr_keys(doc: dict, source: str, body: str) -> list[str]:
    dn = doc["document_number"]
    keys = [f"FRDOC:{dn}"]
    m = re.match(r"^R\d+-(.+)$", dn)            # a republication is the same document
    if m:
        keys.append(f"FRDOC:{m.group(1)}")
    cit = re.match(r"^\s*(\d+)\s+FR\s+(\d+)", doc.get("citation") or "")
    if cit:
        keys.append(tx.fr_key(cit.group(1), cit.group(2)))
    num = doc.get("presidential_document_number") or doc.get("proclamation_number") or doc.get("executive_order_number")
    if num and str(num).isdigit():
        sub = doc.get("subtype") or ""
        keys.append(f"PROC:{num}" if sub == "Proclamation" else f"EO:{num}" if sub == "Executive Order" else f"PRES:{num}")
    keys += [f"DOCKET:{d}" for d in parse.normalise_dockets(doc.get("docket_ids"))]
    keys += [f"DOCKET:{a.upper()}-{y}-{int(n):04d}" for a, y, n in
             re.findall(r"\b(BIS|ITA|CBP)-(\d{4})-(\d{1,4})\b", " ".join(map(str, doc.get("docket_ids") or [])), re.I)]
    cases = tx.case_numbers(doc.get("docket_ids"))
    if not cases and source == "ita":
        cases = tx.case_numbers(body[:3000])           # some notices carry the case number only in the body
    keys += [f"CASE:{c}" for c in cases]
    keys += [f"RIN:{r}" for r in doc.get("regulation_id_numbers") or [] if isinstance(r, str)]
    if source == "itc" and body:
        h = classify.ITC_HEADER.search(body)
        if h:
            keys += [f"INV:{n}" for n in expand_numbers(h.group(1))]
    if source == "itc":       # a safeguard notice: 'Investigation No. TA-201-79' in the docket field
        keys += sorted(k for k in tx.citations(" ".join(map(str, doc.get("docket_ids") or []))) if k.startswith("INV:TA-201"))
    return list(dict.fromkeys(keys))


# USTR investigates several economies in one notice. Its title names none ("Certain Economies", "Various Economies");
# the list is in the summary after a colon ("... will focus on economies that appear to ...: China, the European
# Union, Singapore, ..."), in an annex headed "Economies subject to these investigations:", or, in a release, in the
# sentence "The 14 economies covered by today's determinations are China, ..."
_ECONOMIES_SUBJECT = re.compile(r"\beconomies\s+(?:subject\s+to|covered\s+by)\s+(?:these|the|today['\u2019]s)\s+"
                                r"(?:investigations?|determinations?)\s*(?:are\b\s*)?:?", re.I)
_ECONOMIES_LIST = re.compile(r"\beconomies\b[^.:;]{0,300}:\s*([^.;]{20,2000})", re.I)
_NUMBERED = re.compile(r"\s*1\.\s")                 # an annex numbers its economies: "1. Algeria 2. Angola"
_ANNEX_END = re.compile(r"\[FR\s+Doc\b|\bBILLING\s+CODE\b|\bAnnex\s+[B-Z]\b")
ECONOMIES_MIN = 4               # fewer is a sentence that happens to hold a colon, not a list


def economies_listed(abstract: str, body: str) -> list[str]:
    """The economies a notice or a release on several of them lists, in its own order: every one, however many.
    Empty when it prints no such list."""
    for m in _ECONOMIES_SUBJECT.finditer(body or ""):
        rest = body[m.end():m.end() + 6000]
        end = _ANNEX_END.search(rest) if _NUMBERED.match(rest) else re.search(r"\.(?:\s|$)", rest)
        listed = countries.countries_in(rest[:end.start()] if end else rest)
        if len(listed) >= ECONOMIES_MIN:
            return listed
    m = _ECONOMIES_LIST.search(abstract or "")
    listed = countries.countries_in(m.group(1)) if m else []
    return listed if len(listed) >= ECONOMIES_MIN else []


# An export-control rule is titled by what it does ("Additions to the Entity List"); its summary names the
# destinations ("adding 16 entities to the Entity List, under the destinations of China (14) and Singapore (2)"). A
# sentence about entries that are only corrected or revised is left out ("amends 27 existing entries on the Entity
# List to correct typographical errors under the following destinations: Belarus (3), ...")
_UPKEEP = re.compile(r"\bexisting\s+entr(?:y|ies)\b|\brevis\w*\s+(?:an|one|\w+)\s+entr(?:y|ies)\b|\btypographical\b", re.I)


def destinations(abstract: str) -> list[str]:
    """The destinations an export-control rule's summary names, in its order."""
    kept = [x for x in re.split(r"(?<=\.)\s+(?=[A-Z])", abstract or "") if not _UPKEEP.search(x)]
    return countries.countries_in(" ".join(kept))


def _countries(source: str, title: str, abstract: str, ext: dict, body: str = "",
               instrument: str | None = None) -> list[str]:
    if source in ("ita", "itc") and " from " in title.lower():
        after = re.split(r"\s+from\s+", title, maxsplit=1, flags=re.I)[1]
        return countries.countries_in(re.split(r"[:;]", after)[0])
    named = countries.countries_in(title)
    if source in (sources.PRESIDENT, "cbp") and ext["target_countries"]:
        return ext["target_countries"]
    if source == "ustr":
        # no country in the title: the economies the notice lists, else the first three its summary names
        return named or economies_listed(abstract, body) or countries.countries_in(abstract)[:3]
    if source == "bis" and instrument == "export_control":      # never a Section 232 notice: it is on every partner
        return named or destinations(abstract)
    return named


def reach(source: str, instrument: str | None, named: list[str], general: bool) -> bool:
    """Whether a document reaches every partner, given what its text says (`general`: text.target_countries) and the
    countries it names. An export-control rule that names its destination does not, whatever its text says of 'all
    countries': the regulations it amends speak of them throughout ('General Prohibitions One, Two and Three for all
    countries except: Cuba, Iran, and North Korea', in the rule on Syria's country group, which was shown to every
    exporter for it: docs/official-verification/KNOWN_ISSUES.md, issue 4)."""
    return general and not (source == "bis" and instrument == "export_control" and bool(named))


def _product(source: str, title: str, instrument: str | None = None) -> str:
    if source in ("ita", "itc") and " from " in title.lower():
        return re.split(r"\s+from\s+", title, maxsplit=1, flags=re.I)[0].strip()
    if source == "itc" and instrument == "s201":       # 'Quartz Surface Products; Institution of Investigation, ...'
        return re.split(r"[;:]", title, maxsplit=1)[0].strip()
    return classify.product_phrase(title)


_COMMERCE_SETS = {"ita.initiation": ("commerce_preliminary",), "ita.preliminary": ("commerce_final",),
                  "ita.procedural": ("commerce_preliminary", "commerce_final")}


def deadlines(source: str, doc: dict, body: str, cls: dict) -> list[dict]:
    """The official dates still ahead that a document in scope sets (step 3 of PLAN_V2.md): the hearing and the
    comment deadlines its DATES section lists (the text's own section; the API's `dates` field keeps only the first
    entry), else the API's `comments_close_on`; and, for Commerce's investigation notices, the day by which the next
    determination is due. An initiation sets the preliminary determination's, a preliminary determination the
    final's, a postponement either."""
    if not (cls.get("rule") or "").startswith("in."):
        return []
    out = tx.listed_dates(tx.dates_section(body) or doc.get("dates") or "")
    close = doc.get("comments_close_on")
    if close and not any(d["kind"] == "comments_close" for d in out):
        out.append({"date": close[:10], "kind": "comments_close", "basis": "stated", "what": "Comments close"})
    if source == "ita" and cls.get("instrument") == "adcvd":
        wanted = _COMMERCE_SETS.get(cls.get("stage_rule") or "", ())
        published = date.fromisoformat(doc["publication_date"]) if doc.get("publication_date") else None
        out += [d for d in tx.commerce_deadlines(body, tx.day_in(doc.get("dates")), published) if d["kind"] in wanted]
    return sorted(out, key=lambda d: (d["date"], d["kind"]))


def fr_row(source: str, doc: dict, body: str, pi: dict | None) -> dict:
    dn = doc["document_number"]
    title = re.sub(r"\s+", " ", doc.get("title") or "").strip()
    abstract = doc.get("abstract") or ""
    published = doc.get("publication_date")
    pi_at = parse.public_inspection_at(doc) if published else None
    if pi and pi["item"].get("filed_at"):
        filed = datetime.fromisoformat(pi["item"]["filed_at"]).astimezone(UTC)
        pi_at = min(pi_at, filed) if pi_at else filed
    available = min(x for x in [pi_at, noon(published) if published else None] if x)
    cls = classify.fr(doc, source, body)
    head = " ".join(filter(None, [abstract, doc.get("dates") or ""]))
    signed = (date.fromisoformat(doc["signing_date"][:10]) if doc.get("signing_date") else tx.signed_day(body)) \
        if source == sources.PRESIDENT else None
    ext = no_case_rates(extract(body, title, head, signed=signed), cls.get("instrument"))
    keys = _fr_keys(doc, source, body)
    if source == "cbp":   # CBP's notices list every proclamation they touch in passing; what they implement is up front
        ext["cites"] = sorted(tx.citations(" ".join([title, head])))
    cites = [c for c in ext.pop("cites") if c not in keys]
    m = re.match(r"^C\d+-(.+)$", dn)               # a correction cites the document it corrects
    if m:
        cites.append(f"FRDOC:{m.group(1)}")
    named = _countries(source, title, abstract, ext, body, cls.get("instrument"))
    ext["all_partners"] = reach(source, cls.get("instrument"), named, ext["all_partners"])
    return {
        "doc_id": f"fr:{dn}", "source": "federal_register" if published else "public_inspection", "agency": source,
        "number": dn, "citation": doc.get("citation"), "type": doc.get("type"), "subtype": doc.get("subtype"),
        "title": title, "url": doc.get("html_url"), "pdf_url": doc.get("pdf_url"),
        "published_on": published, "signed_on": doc.get("signing_date"), "public_inspection_at": iso(pi_at),
        "available_at": iso(available), "first_seen_at": pi["first_seen_at"] if pi else None,
        "effective_on": doc.get("effective_on"), "comments_close_on": doc.get("comments_close_on"),
        "instrument": cls.get("instrument"), "instruments": cls.get("instruments") or
        ([cls["instrument"]] if cls.get("instrument") else []), "stage": cls.get("stage"), "role": cls.get("role"),
        "rule": cls.get("rule"), "stage_rule": cls.get("stage_rule"),
        "product": _product(source, title, cls.get("instrument")),
        "countries": named,
        "keys": keys, "cites": sorted(set(cites)), "text_chars": len(body), **ext,
        "deadlines": deadlines(source, doc, body, cls),
        "renumbers": tx.case_renumbers(body) if source == "ita" and "Correction" in title else [],
        "_search": norm_title(" ".join([title, head] + ([] if source == "cbp" else [body])))
        if source in TITLE_CITERS else None,
    }


def fr_rows(raw: Path) -> list[dict]:
    pi = {}
    for p in sorted((raw / "public_inspection").glob("*.json")):
        rec = json.loads(p.read_text(encoding="utf-8"))
        pi[rec["item"]["document_number"]] = rec
    rows: dict[str, dict] = {}
    for source, doc in sorted(pull.fr_documents(raw), key=lambda sd: SOURCE_ORDER.index(sd[0])):
        dn = doc["document_number"]
        if dn in rows and rows[dn]["instrument"] is not None:
            continue                                # filed by two agencies: the first that classifies it wins
        body = tx.clean(_read(raw / "fr" / "text" / f"{dn}.txt") or _read(raw / "public_inspection" / "text" / f"{dn}.txt"))
        row = fr_row(source, doc, body, pi.get(dn))
        if dn not in rows or row["instrument"] is not None:
            rows[dn] = row
    for dn, rec in pi.items():
        if dn in rows:
            continue
        doc, source = pull.pi_as_fr(rec["item"]), pull.pi_source(rec["item"])
        doc["publication_date"] = None              # not published yet: availability is the filing time
        body = tx.clean(_read(raw / "public_inspection" / "text" / f"{dn}.txt"))
        row = fr_row(source, {**doc, "html_url": rec["item"].get("html_url")}, body, rec)
        row["published_on"] = None
        row["scheduled_publication"] = rec["item"].get("publication_date")
        rows[dn] = row
    return list(rows.values())


# ---------------------------------------------------------------- White House

_BODY_START = re.compile(r"BY THE PRESIDENT OF THE UNITED STATES|By the authority vested in me|MEMORANDUM FOR", re.I)
_BODY_END = re.compile(r"The post .{0,400}? appeared first on The White House", re.S)


def wh_body(html: str) -> str:
    t = tx.clean(html)
    m = _BODY_START.search(t)
    if m:
        t = t[m.start():]
    return _BODY_END.split(t)[0].strip()


def infer_subtype(body: str) -> str | None:
    """Early 2025 posts carry no category: the text says what the document is."""
    if re.search(r"\bA PROCLAMATION\b", body[:400]):
        return "Proclamation"
    if re.search(r"\bMEMORANDUM FOR\b", body[:400]):
        return "Memorandum"
    if re.match(r"By the authority vested in me as President", body) or \
            re.search(r"it\s+is\s+hereby\s+ordered", body[:3000], re.I):
        return "Executive Order"
    return None


def attachments(raw: Path) -> dict[str, list[dict]]:
    """Document id ('wh:<id>', 'csms:<number>') -> the files it links that the pull stored (pull.pull_attachments),
    each with its name and text."""
    out: dict[str, list[dict]] = {}
    for p in sorted((raw / "attachments").glob("*.meta.json")):
        meta = json.loads(p.read_text(encoding="utf-8"))
        text = _read(p.with_name(p.name[:-len(".meta.json")] + ".txt"))
        for doc in meta.get("linked_from") or []:
            out.setdefault(doc, []).append({"name": meta["name"], "url": meta["url"], "text": text})
    return out


def posted_day(at: str | None) -> date | None:
    """The day in Washington a post went up: a document posted at 23:08 UTC and one posted at 01:10 UTC the next day
    were signed on the same Eastern day."""
    if not at:
        return None
    t = datetime.fromisoformat(at).astimezone(UTC)
    for hours in (4, 5):                    # daylight time first: the offset that maps back to this instant
        local = t - timedelta(hours=hours)
        if tx.eastern_to_utc(local.date(), local.hour, local.minute) == t.replace(second=0, microsecond=0):
            return local.date()
    return (t - timedelta(hours=5)).date()


def wh_rows(raw: Path, attached: dict[str, list[dict]] | None = None) -> list[dict]:
    attached = attachments(raw) if attached is None else attached
    rows = []
    for p in sorted((raw / "white_house").glob("*.json")):
        it = json.loads(p.read_text(encoding="utf-8"))
        title = title_case(re.sub(r"\s+", " ", it.get("title") or "").strip())
        body = wh_body(it.get("html") or "")
        subtype = next((_SUBTYPE[c] for c in it.get("categories") or [] if c in _SUBTYPE), None) or infer_subtype(body)
        cls = classify.presidential(subtype, title, body)
        files = attached.get(f"wh:{p.stem}", [])
        ext = no_case_rates(extract(body, title, attached=[f["text"] for f in files],
                                    signed=tx.signed_day(body) or posted_day(it.get("published_at"))),
                            cls.get("instrument"))
        key = f"WH:{p.stem}"
        rows.append({
            "doc_id": f"wh:{p.stem}", "source": "white_house", "agency": sources.PRESIDENT, "number": p.stem,
            "citation": None, "type": "Presidential Document", "subtype": subtype, "title": title,
            "url": it.get("link"), "pdf_url": None, "published_on": (it.get("published_at") or "")[:10] or None,
            "signed_on": (it.get("published_at") or "")[:10] or None, "public_inspection_at": None,
            "available_at": it.get("published_at"), "first_seen_at": it.get("first_seen_at"),
            "effective_on": None, "comments_close_on": None,
            "instrument": cls.get("instrument"), "instruments": cls.get("instruments") or [],
            "stage": cls.get("stage"), "role": cls.get("role"), "rule": cls.get("rule"),
            "stage_rule": cls.get("stage_rule"), "product": classify.product_phrase(title),
            "countries": ext["target_countries"] or countries.countries_in(title),
            "keys": [key], "cites": [c for c in ext.pop("cites") if c != key], "text_chars": len(body), **ext,
            "attachments": [f["name"] for f in files], "_search": norm_title(body),
        })
    return rows


# ---------------------------------------------------------------- CBP messages

def csms_rows(raw: Path, attached: dict[str, list[dict]] | None = None) -> list[dict]:
    attached = attachments(raw) if attached is None else attached
    rows = []
    for p in sorted((raw / "csms").glob("*.json")):
        it = json.loads(p.read_text(encoding="utf-8"))
        title = re.sub(r"\s+", " ", it.get("title") or "").strip()
        body = tx.clean(it.get("html") or "")
        cls = classify.csms(title, body)
        files = attached.get(f"csms:{it['number']}", [])
        ext = no_case_rates(extract(body, title, attached=[f["text"] for f in files]), cls.get("instrument"))
        key = f"CSMS:{it['number']}"
        short = re.sub(r"^CSMS\s*#\s*\d+\s*-\s*", "", title)
        rows.append({
            "doc_id": f"csms:{it['number']}", "source": "csms", "agency": "cbp", "number": it["number"],
            "citation": None, "type": "CSMS", "subtype": None, "title": title, "url": it.get("link"),
            "pdf_url": None, "published_on": (it.get("published_at") or "")[:10] or None, "signed_on": None,
            "public_inspection_at": None, "available_at": it.get("published_at"),
            "first_seen_at": it.get("first_seen_at"), "effective_on": None, "comments_close_on": None,
            "instrument": cls.get("instrument"), "instruments": [cls["instrument"]] if cls.get("instrument") else [],
            "stage": cls.get("stage"), "role": cls.get("role"), "rule": cls.get("rule"),
            "stage_rule": cls.get("stage_rule"), "product": classify.product_phrase(short) or short,
            "countries": ext["target_countries"] or countries.countries_in(short),
            "keys": [key], "cites": [c for c in ext.pop("cites") if c != key], "text_chars": len(body), **ext,
            "attachments": [f["name"] for f in files], "_search": norm_title(" ".join([title, body])),
        })
    return rows


# ---------------------------------------------------------------- USTR press releases

_RELEASE_BODY = re.compile(r'<div[^>]*field--name-body[^>]*>(.*?)</article>', re.S | re.I)
TIE_BEFORE, TIE_AFTER = timedelta(days=1), timedelta(days=14)
TIE_SHARE = 0.5


def release_body(page: str) -> str:
    """The text of a release from its page: the body field of the article, else nothing (menus are not text)."""
    m = _RELEASE_BODY.search(page or "")
    return tx.clean(m.group(1)) if m else ""


def release_available(day: str, first_seen: str | None) -> str:
    """When a release was public for certain: the end of its day in Washington, or our first sighting when earlier."""
    end = tx.eastern_to_utc(date.fromisoformat(day) + timedelta(days=1), 0, 0)
    seen = datetime.fromisoformat(first_seen) if first_seen else None
    return iso(min(end, seen) if seen else end)


def ustr_rows(raw: Path) -> list[dict]:
    rows = []
    for p in sorted((raw / "ustr_press").glob("*.json")):
        it = json.loads(p.read_text(encoding="utf-8"))
        title = re.sub(r"\s+", " ", it.get("title") or "").strip()
        body = release_body(_read(raw / "ustr_press" / "text" / f"{p.stem}.html"))
        cls = classify.ustr_release(title)
        key = f"USTR:{p.stem}"
        # a release is an announcement, not a legal text: the dates, rates and goods it mentions are not read
        rows.append({
            "doc_id": f"ustr:{p.stem}", "source": "ustr_press", "agency": "ustr", "number": p.stem, "citation": None,
            "type": "Press Release", "subtype": None, "title": title, "url": it.get("link"), "pdf_url": None,
            "published_on": it["date"], "signed_on": None, "public_inspection_at": None,
            "available_at": release_available(it["date"], it.get("first_seen_at")),
            "first_seen_at": it.get("first_seen_at"), "effective_on": None, "comments_close_on": None,
            "instrument": cls.get("instrument"), "instruments": [cls["instrument"]] if cls.get("instrument") else [],
            "stage": cls.get("stage"), "role": cls.get("role"), "rule": cls.get("rule"),
            "stage_rule": cls.get("stage_rule"), "product": "",
            # ... but whom it is about is: the title's countries, else the economies the release lists
            "countries": countries.countries_in(title) or economies_listed("", body),
            "keys": [key], "cites": sorted(c for c in tx.citations(body) if c != key), "text_chars": len(body),
            "effective_times": [], "in_transit_until": None, "in_transit_span": None, "expires_at": None,
            "expires_span": None, "rates": [], "rate_spans": [], "hs": [], "ch99": [], "target_countries": [],
            "all_partners": False, "investigated": None, "kinds": cls.get("kinds") or [],
        })
    return rows


def tie_releases(rows: list[dict]) -> None:
    """A USTR release announces a step days before its Federal Register notice. The release is tied to that notice:
    the first Section 301 notice of USTR's, filed from a day before the release to two weeks after it, that is the
    same kind of step (an initiation, a determination, an action, ...), names no other country, and shares at least
    half of the shorter title's subject words. The release then cites the notice (so it joins the notice's measure)
    and takes its stage; `announces` names the notice."""
    notices = sorted((r for r in rows if r["agency"] == "ustr" and r["instrument"] == "s301"
                      and r["source"] in ("federal_register", "public_inspection") and r["available_at"]),
                     key=lambda r: (r["available_at"], r["doc_id"]))
    for rel in rows:
        if rel["source"] != "ustr_press" or rel["instrument"] != "s301":
            continue
        day = noon(rel["published_on"]).replace(hour=0)
        words, kinds, named = classify.subject_words(rel["title"]), set(rel.get("kinds") or []), set(rel["countries"])
        for n in notices:
            at = datetime.fromisoformat(n["available_at"])
            if not day - TIE_BEFORE <= at <= day + TIE_AFTER + timedelta(days=1):
                continue
            theirs = classify.subject_words(n["title"])
            if not kinds & set(classify.notice_kinds(n["title"])) or (named and n["countries"] and
                                                                       not named & set(n["countries"])):
                continue
            if words and theirs and len(words & theirs) / min(len(words), len(theirs)) >= TIE_SHARE:
                rel["cites"] = sorted(set(rel["cites"]) | {f"FRDOC:{n['number']}"})
                rel["announces"] = n["doc_id"]
                if n["stage"] in classify.LADDER or n["stage"] == "procedural":
                    rel["stage"] = n["stage"]
                break


# ---------------------------------------------------------------- USITC investigation records

def inv_number(n: str | None) -> str | None:
    """'731-1732' or '731-TA-1732' -> '731-TA-1732'; 'TA-201-079' or '201-79' -> 'TA-201-79'."""
    if not n:
        return None
    m = re.match(r"^\s*(701|731)-(?:TA-)?(\d+)", n)
    if m:
        return f"{m.group(1)}-TA-{int(m.group(2))}"
    m = re.match(r"^\s*(?:TA-)?201-(?:TA-)?(\d+)", n)
    if m:
        return f"TA-201-{int(m.group(1))}"
    return None


def latest_ids(raw: Path) -> dict | None:
    snaps = sorted((raw / "usitc").glob("ids-*.json.gz"))
    if not snaps:
        return None
    with gzip.open(snaps[-1], "rt", encoding="utf-8") as fh:
        return {**json.load(fh), "file": snaps[-1].name}


_ENDS_A_CASE = frozenset({"negative", "negligible", "terminated"})     # what the Commission finds that ends one case


def order_case(raw: str | None) -> str | None:
    """A Commerce case number as USITC's file writes it ('A–475– 845', '[A-533-924') -> 'A-475-845'."""
    found = tx.case_numbers(re.sub(r"\s*[‐-―-]\s*", "-", raw or ""))
    return found[0] if found else (raw or None)


def _outcome(sub: dict) -> list[str]:
    """One country's outcome in a USITC record: its determinations, else the Commission's votes (a record often has
    only the vote)."""
    return sorted(set(sub.get("determinations") or [])) or sorted(set(sub.get("votes") or []))


def _ends(outcome: list[str]) -> bool:
    """Every finding is negative, negligible imports or a termination: no order can follow."""
    return bool(outcome) and {x.lower() for x in outcome} <= _ENDS_A_CASE


def ids_events(rec: dict) -> list[dict]:
    """The dated steps of one USITC record, each with what it means for the measure.

    A record covers every country's case of one investigation, and they do not all end alike (silicon metal: orders
    on Angola and Laos in April 2026, on Australia and Norway in August, none on Thailand, whose imports were
    negligible). A step that is one case's alone says whose: an order names Commerce's case (`case`) and the ITC
    number (`inv`); where the countries' outcomes differ, each gets its own (`inv`). A step that names neither is the
    whole investigation's (measures.own_event reads them). A record with no vote date that is finished dates an
    outcome that ends a case by its determination, else by the end of the investigation."""
    d, phase, status = rec["dates"], (rec.get("phase") or "").lower(), (rec.get("status") or "").lower()
    subs = [(inv_number(s.get("number")), _outcome(s)) for s in rec["subs"]]
    ev = []
    if phase == "preliminary" and (d.get("Start Date") or d.get("Initiating Document Received Date")):
        ev.append({"date": d.get("Start Date") or d.get("Initiating Document Received Date"), "stage": "proposal",
                   "what": "Petition filed; ITC investigation instituted"})
    if d.get("Commerce Initiation Date"):
        ev.append({"date": d["Commerce Initiation Date"], "stage": "proposal", "what": "Commerce initiated its investigation"})
    for k, what in (("Commerce Preliminary AD Determination Date", "Commerce preliminary antidumping determination"),
                    ("Commerce Preliminary CVD Determination Date", "Commerce preliminary countervailing determination"),
                    ("Commerce Final AD Determination Date", "Commerce final antidumping determination"),
                    ("Commerce Final Determination Date", "Commerce final determination")):
        if d.get(k):
            ev.append({"date": d[k], "stage": "passed" if "Final" in k else "proposal", "what": what})
    voted, name = d.get("Vote Date"), f"ITC {phase or 'commission'}"
    closed = (d.get("Determination Date") or d.get("Investigation End Date")) if "completed" in status else None

    def outcome_step(outcome: list[str], inv: str | None = None) -> None:
        whose = {"inv": inv} if inv else {}
        said = ", ".join(outcome).lower()
        if voted and outcome:
            stage = "ended" if _ends(outcome) else ("passed" if phase == "final" else "proposal")
            ev.append({"date": voted, "stage": stage, "what": f"{name} vote: {said}", **whose})
        elif voted and not inv:
            ev.append({"date": voted, "stage": "scheduled", "what": f"{name} vote (scheduled)"})
        elif closed and _ends(outcome):
            ev.append({"date": closed, "stage": "ended", "what": f"{name} determination: {said}", **whose})

    if len({tuple(o) for _, o in subs}) <= 1:           # one outcome for every country, or none yet
        outcome_step(subs[0][1] if subs else [])
    else:
        for inv, outcome in subs:
            if inv and outcome:
                outcome_step(outcome, inv)
    for o in rec.get("orders") or []:
        if o.get("order_date"):
            case, inv = order_case(o.get("case")), inv_number(o.get("number"))
            ev.append({"date": o["order_date"], "stage": "in_force", "what": f"Commerce order {case or ''}".strip(),
                       "case": case, **({"inv": inv} if inv else {})})
    end = d.get("Investigation Termination Date") or (d.get("Investigation End Date") if "withdrawn" in status or
                                                       "terminated" in status else None)
    if end and ("terminated" in status or "withdrawn" in status):
        ev.append({"date": end, "stage": "ended", "what": f"ITC investigation {status}"})
    return sorted(ev, key=lambda e: e["date"])


def ids_events_201(rec: dict) -> list[dict]:
    """The dated steps of a safeguard (Section 201) record. Its injury phase opens the case and ends in a vote; its
    remedy phase ends in a vote and the report to the President. The Commission's vote as a whole is the outcome
    (pull.reduce_ids `votes`); a completed record whose vote was not captured still had it. A negative injury vote
    ends the case; a tie leaves the choice to the President."""
    d, phase, status = rec["dates"], (rec.get("phase") or "").lower(), (rec.get("status") or "").lower()
    votes = sorted({v for s in rec["subs"] for v in (s.get("votes") or []) + (s.get("determinations") or [])})
    ev = []
    start = d.get("Start Date") or d.get("Initiating Document Received Date")
    if phase == "injury" and start:
        ev.append({"date": start, "stage": "proposal", "what": "ITC safeguard investigation instituted"})
    if d.get("Vote Date"):
        held = bool(votes) or "completed" in status
        negative = phase == "injury" and votes == ["Negative"]
        ev.append({"date": d["Vote Date"], "stage": ("ended" if negative else "proposal") if held else "scheduled",
                   "what": f"ITC {phase} vote" + (f": {', '.join(votes).lower()}" if votes else "" if held else
                                                  " (scheduled)")})
    if phase == "remedy" and "completed" in status and d.get("Investigation End Date"):
        ev.append({"date": d["Investigation End Date"], "stage": "proposal", "what": "ITC report sent to the President"})
    if d.get("Investigation Termination Date") and ("terminated" in status or "withdrawn" in status):
        ev.append({"date": d["Investigation Termination Date"], "stage": "ended", "what": f"ITC investigation {status}"})
    return sorted(ev, key=lambda e: e["date"])


def ids_schedule(rec: dict) -> list[dict]:
    """The dates USITC's file schedules for a record besides its vote: the staff conference (preliminary phase) or
    the hearing, and the day its determination goes to Commerce. They are dates to come, not steps: a measure lists
    them while they are ahead (measures.measure_dates)."""
    d, phase = rec["dates"], (rec.get("phase") or "").lower()
    out = []
    if d.get("Hearing/Conf Start Date"):
        conference = phase == "preliminary"
        out.append({"date": d["Hearing/Conf Start Date"], "kind": "itc_conference" if conference else "itc_hearing",
                    "what": f"ITC {'staff conference' if conference else 'hearing'} ({phase} phase)"})
    if d.get("Determination Date") and phase in ("preliminary", "final") and \
            d["Determination Date"] > (d.get("Vote Date") or ""):
        out.append({"date": d["Determination Date"], "kind": "itc_determination",
                    "what": f"ITC {phase} determination due to Commerce"})
    return out


def usitc_rows(raw: Path, since: date) -> list[dict]:
    snap = latest_ids(raw)
    if not snap:
        return []
    rows = []
    for rec in snap["records"]:
        cats = set(rec.get("categories") or [])
        inst = "s201" if "Global Safeguard" in cats else "adcvd" if cats & {"AD", "CVD"} else None
        phase = (rec.get("phase") or "").lower()
        if inst is None or phase not in ("preliminary", "final", "injury", "remedy"):
            continue
        events = ids_events_201(rec) if inst == "s201" else ids_events(rec)
        dated = [e["date"] for e in events if e["stage"] != "scheduled"]
        if not dated or max(dated) < since.isoformat():
            continue
        numbers = [n for n in (inv_number(s["number"]) for s in rec["subs"]) if n] or \
            [n for n in [inv_number(rec.get("number"))] if n]
        subs = [{**s, "number": inv_number(s["number"]), "country_code": (countries.countries_in(s.get("country")) or
                                                                          [None])[0]} for s in rec["subs"]]
        stage = max((e["stage"] for e in events if e["stage"] in classify.LADDER),
                    key=lambda s: classify.LADDER[s], default="proposal")
        if any(e["stage"] == "ended" and not e.get("inv") for e in events):     # the whole record's, not one country's
            stage = "ended"
        orders = [{**o, "case": order_case(o.get("case"))} for o in rec.get("orders") or []]
        rows.append({
            "doc_id": f"usitc:{numbers[0] if numbers else rec['investigation_id']}:{phase}", "source": "usitc",
            "agency": "itc", "number": rec.get("number"), "citation": rec.get("fr_citation"), "type": "Investigation",
            "subtype": rec.get("phase"), "title": rec.get("title") or rec.get("topic"),
            "url": sources.USITC_CASE_URL.format(case=rec.get("case_id"), inv=rec.get("investigation_id")),
            "pdf_url": None, "published_on": min(dated), "signed_on": None, "public_inspection_at": None,
            "available_at": iso(noon(min(dated))), "first_seen_at": snap.get("fetched_at"), "effective_on": None,
            "comments_close_on": None, "instrument": inst, "instruments": [inst], "stage": stage,
            "role": "root" if inst == "s201" else "join_only", "rule": f"in.usitc_{inst}", "stage_rule": f"usitc.{phase}",
            "product": rec.get("topic") or "", "countries": sorted({c for s in subs for c in [s["country_code"]] if c}),
            "keys": [f"INV:{n}" for n in numbers] + [f"CASE:{o['case']}" for o in orders if o.get("case")],
            "cites": [], "text_chars": 0, "effective_times": [], "in_transit_until": None, "in_transit_span": None,
            "expires_at": None, "expires_span": None,
            "rates": [], "rate_spans": [], "hs": [h for h in rec.get("hts") or [] if isinstance(h, str)][:200],
            "ch99": [], "target_countries": [], "all_partners": False,
            "events": events, "subs": subs, "orders": orders, "ids_status": rec.get("status"),
            "schedule": ids_schedule(rec),
        })
    return rows


# ---------------------------------------------------------------- all of them

_TWIN_STOP = frozenset("a an and as at by for from in into of on or the to with".split())


def _title_words(t: str) -> set[str]:
    return set(norm_title(t).split()) - _TWIN_STOP


def link_twins(rows: list[dict]) -> None:
    """A White House post and the FR publication of the same presidential document get each other's id in
    `same_as`: the same normalised title, signed within two days of the post. The two sometimes word the title
    differently ('Excluding Certain Canadian Alcoholic Beverages from Importation ...' / 'Excluding Certain Canadian
    Products From Importation ... With Respect to Alcoholic Beverages'); then the FR document of the same kind signed
    within two days whose title shares the most words (Jaccard >= 0.6, clearly ahead of the next) is taken."""
    fr = [r for r in rows if r["source"] in ("federal_register", "public_inspection") and r["agency"] == sources.PRESIDENT]
    by_title: dict[str, list[dict]] = {}
    for r in fr:
        by_title.setdefault(norm_title(r["title"]), []).append(r)

    def near(f: dict, r: dict) -> bool:
        signed = f.get("signed_on") or f.get("published_on") or f.get("scheduled_publication")
        return bool(signed and r["signed_on"]) and \
            abs((date.fromisoformat(signed) - date.fromisoformat(r["signed_on"])).days) <= 2

    taken: set[str] = set()
    for r in rows:
        if r["source"] != "white_house":
            continue
        exact = [f for f in by_title.get(norm_title(r["title"]), []) if near(f, r)]
        if not exact:
            words = _title_words(r["title"])
            scored = sorted(((len(words & (w := _title_words(f["title"]))) / max(1, len(words | w)), f["doc_id"], f)
                             for f in fr if f["doc_id"] not in taken and near(f, r)
                             and (not r.get("subtype") or not f.get("subtype") or f["subtype"] == r["subtype"])),
                            key=lambda x: (-x[0], x[1]))
            if scored and scored[0][0] >= 0.6 and (len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.05):
                exact = [scored[0][2]]
        for f in exact:
            taken.add(f["doc_id"])
            r.setdefault("same_as", []).append(f["doc_id"])
            f.setdefault("same_as", []).append(r["doc_id"])


def cite_titles(rows: list[dict]) -> None:
    """Until the Federal Register numbers it (3 to 11 days after signing), a presidential action is cited by title:
    'the Executive Order of February 1, 2025 (Imposing Duties To Address ...)'. Every in-scope presidential action
    is known by its whole normalised title (`TITLE:` key); a text that contains that title cites it. Titles can share
    their first 120 characters and differ after them: the two modifications of 8 September 2026 of the Section 338
    duties end '... With Respect to Alcoholic Beverages' and '... With Respect to Motor Vehicles'."""
    titles = {}
    for r in rows:
        t = norm_title(r["title"])
        if r["agency"] == sources.PRESIDENT and (r.get("rule") or "").startswith("in.") and len(t) >= MIN_TITLE:
            titles[t] = f"TITLE:{t}"
            r["keys"] = list(dict.fromkeys([*r["keys"], titles[t]]))
    for r in rows:
        text = r.pop("_search", None)
        if not text:
            continue
        own = norm_title(r["title"])
        found = [k for t, k in titles.items() if t != own and t in text]
        if found:
            r["cites"] = sorted(set(r["cites"]) | set(found))


def cbp_cites_action(rows: list[dict]) -> None:
    """A CBP message that cites an in-scope presidential action (by number, or by title once cite_titles has read it)
    implements it, whatever its title says: a quota bulletin for a tariff-rate quota, an HTS update, cargo-release
    codes for an import ban. It joins that action's measure as CBP's implementation record, as a duty message does."""
    actions = {k for r in rows if r["agency"] == sources.PRESIDENT and (r.get("rule") or "").startswith("in.")
               for k in r["keys"] if k.startswith(("TITLE:", "PROC:", "EO:"))}
    for r in rows:
        if r["source"] == "csms" and r.get("rule") == "out.csms" and set(r["cites"]) & actions:
            r.update({"stage": "in_force", "role": "join_only", "rule": "in.csms_cites_action", "stage_rule": "stage.csms"})


def renumber_cases(rows: list[dict]) -> None:
    """Commerce sometimes corrects the case number of an initiation notice (the number was already in use). From
    then on the notice is known by the new number, so it joins the case's later documents; `renumbered` keeps the
    pair, and the measure keeps the old number as an alias (measures.adcvd_family)."""
    by_number = {r["number"]: r for r in rows if r["source"] == "federal_register"}
    for r in rows:
        for x in r.get("renumbers") or []:
            target = by_number.get(x["doc"])
            if target and f"CASE:{x['old']}" in target["keys"]:
                target["keys"] = [f"CASE:{x['new']}" if k == f"CASE:{x['old']}" else k for k in target["keys"]]
                target.setdefault("renumbered", []).append([x["old"], x["new"]])


def load(raw: Path, as_of: datetime | None = None, since: date = sources.SINCE) -> list[dict]:
    """Every document in the archive that was public by `as_of` (all of them when None)."""
    attached = attachments(raw)
    rows = fr_rows(raw) + wh_rows(raw, attached) + csms_rows(raw, attached) + usitc_rows(raw, since) + ustr_rows(raw)
    for r in rows:
        r.setdefault("same_as", [])
    if as_of is not None:
        cut = iso(as_of)
        rows = [r for r in rows if r["available_at"] and r["available_at"] <= cut]
        for r in rows:
            if r.get("events"):
                r["events"] = [e for e in r["events"] if e["date"] <= cut[:10] or e["stage"] == "scheduled"]
    cite_titles(rows)
    cbp_cites_action(rows)
    tie_releases(rows)
    renumber_cases(rows)
    for r in rows:
        r.pop("_search", None)
    link_twins(rows)
    return rows

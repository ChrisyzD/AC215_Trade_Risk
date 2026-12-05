"""Pure extraction from the text of an official document: effective times, the in-transit cutoff, duty rates, HTS
codes, the documents it cites, the legal authorities it invokes and the countries its duties fall on.

Every extractor returns its evidence (the matched words) with the value, so each table cell can be checked by hand.
"""

from __future__ import annotations

import html
import re
from datetime import UTC, date, datetime, timedelta

from ..parse import _MONTH, _to_date
from . import countries

# ---------------------------------------------------------------- cleaning

_SCRIPT = re.compile(r"(?is)<(script|style)[^>]*>.*?</\1>")
_BLOCK = re.compile(r"(?i)<br\s*/?>|</(?:p|li|tr|td|div|h\d)>")
_TAG = re.compile(r"<[^>]+>")


def clean(raw: str | None) -> str:
    """HTML (or the FR's HTML-wrapped plain text) -> one line of text: tags, scripts and entities removed."""
    if not raw:
        return ""
    t = _BLOCK.sub(" \n ", _SCRIPT.sub(" ", raw))
    t = html.unescape(_TAG.sub(" ", t)).replace("\xa0", " ")
    return re.sub(r"\s+", " ", t).strip()


def window(text: str, start: int, end: int, pad: int = 160) -> str:
    return text[max(0, start - pad):end + pad].strip()


# ---------------------------------------------------------------- Eastern time

def _nth_sunday(year: int, month: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def eastern_to_utc(d: date, hour: int = 0, minute: int = 1) -> datetime:
    """A wall-clock time in Washington -> UTC. US rules since 2007: daylight time from 02:00 on the second Sunday of
    March to 02:00 on the first Sunday of November (no tz database needed; the slim image may not have one)."""
    start, end = _nth_sunday(d.year, 3, 2), _nth_sunday(d.year, 11, 1)
    daylight = (start < d < end) or (d == start and hour >= 2) or (d == end and hour < 2)
    return datetime(d.year, d.month, d.day, hour, minute, tzinfo=UTC) + timedelta(hours=4 if daylight else 5)


# ---------------------------------------------------------------- effective times

_ET = r"(?:\(?\s*(?:eastern\s+(?:daylight|standard)\s+time|eastern\s+time|e\.?\s?[ds]\.?\s?t\.?|et)\s*\)?)?"
_AM = r"12:01\s*a\.?\s*m\.?"
_AT_1201 = re.compile(_AM + r"\s*,?\s*" + _ET + r"\s*,?\s*(?:on\s+)?(?:\w+day,?\s+)?" + _MONTH + r"\s+(\d{1,2}),?\s+(\d{4})",
                      re.I)
_DATE_AT_1201 = re.compile(_MONTH + r"\s+(\d{1,2}),?\s+(\d{4}),?\s+at\s+" + _AM, re.I)   # "March 4, 2025, at 12:01 a.m."
_START_WORDS = re.compile(r"(?:on\s+or\s+after|after|beginning|begins|effective|as\s+of|starting|commencing|from|"
                          r"went\s+into\s+effect|go(?:es)?\s+into\s+effect|takes?\s+effect|took\s+effect|"
                          # a pause or delay names the new start: "will not take effect until March 4, 2025"
                          r"not\s+(?:take|go\s+into)\s+effect\s+until|(?:paused|suspended|delayed|postponed)\s+until)"
                          r"\s*(?:(?:on|at)\s+)?$", re.I)
_END_WORDS = re.compile(r"(?:before|prior\s+to|until|through|no\s+later\s+than|by)\s*$", re.I)
_EFFECT_DATE = re.compile(r"(?:\b(?:is|are|be|becomes?|shall\s+be|will\s+be)\s+effective|\btakes?\s+effect|"
                          r"\bgo(?:es)?\s+into\s+effect|\beffective\s+date\s+(?:of|is))\s+(?:on\s+|as\s+of\s+|beginning\s+)?"
                          + _MONTH + r"\s+(\d{1,2}),?\s+(\d{4})", re.I)


def _when(m: re.Match) -> date | None:
    return _to_date(m.group(1), m.group(2), m.group(3))


def times_1201(text: str) -> list[dict]:
    """Every '12:01 a.m. ... on <date>' (or '<date>, at 12:01 a.m.') with what kind of time it is: a start ('on or
    after', 'not take effect until'), a cutoff ('before') or other. The UTC time accounts for daylight saving."""
    out = []
    for rx in (_AT_1201, _DATE_AT_1201):
        for m in rx.finditer(text):
            d = _when(m)
            if d is None:
                continue
            before = text[max(0, m.start() - 45):m.start()]
            kind = "start" if _START_WORDS.search(before) else "cutoff" if _END_WORDS.search(before) else "other"
            out.append({"at": eastern_to_utc(d), "kind": kind, "span": window(text, m.start(), m.end(), 120)})
    return sorted(out, key=lambda t: t["at"])


def effective_starts(text: str) -> list[dict]:
    """Start times stated in the text, earliest first, each once: '12:01 a.m. ... on <date>' after 'on or after',
    'effective', 'beginning' and the like, then plain 'is effective <date>' (00:00 Eastern, `precision` 'day')."""
    seen: dict[datetime, dict] = {}
    for t in times_1201(text):
        if t["kind"] == "start" and t["at"] not in seen:
            seen[t["at"]] = {"at": t["at"], "precision": "minute", "span": t["span"]}
    for m in _EFFECT_DATE.finditer(text):
        d = _when(m)
        if d is None:
            continue
        at = eastern_to_utc(d, 0, 0)
        if not any(abs((at - k).total_seconds()) <= 120 for k in seen):
            seen[at] = {"at": at, "precision": "day", "span": window(text, m.start(), m.end(), 120)}
    return [seen[k] for k in sorted(seen)]


_EXPIRY_WORDS = re.compile(r"(?:continue|remain)\s+in\s+effect\s+(?:through|until)\s*$|\bexpires?\s+(?:at|on)?\s*$|"
                           r"\bterminate\s+(?:at|on)?\s*$", re.I)


def expiry(text: str) -> dict | None:
    """When the text says the action ends: 'shall continue in effect through 12:01 a.m. ... on July 24, 2026'
    (a Section 122 surcharge lasts 150 days unless Congress extends it). The latest such time, or None."""
    best = None
    for rx in (_AT_1201, _DATE_AT_1201):
        for m in rx.finditer(text):
            d = _when(m)
            if d and _EXPIRY_WORDS.search(text[max(0, m.start() - 45):m.start()]):
                at = eastern_to_utc(d)
                if best is None or at > best["at"]:
                    best = {"at": at, "span": window(text, m.start(), m.end(), 120)}
    return best


_IN_TRANSIT = re.compile(r"in\s+transit|loaded\s+onto\s+a\s+vessel|final\s+mode\s+of\s+transit", re.I)


def in_transit_until(text: str) -> dict | None:
    """The in-transit clause: goods loaded before one time and entered before a later one keep the old rate. The
    later cutoff (the last date the clause names) is returned, or None when there is no such clause."""
    best = None
    for m in _IN_TRANSIT.finditer(text):
        seg = text[max(0, m.start() - 400):m.end() + 500]
        cut = [t for t in times_1201(seg) if t["kind"] == "cutoff"]
        if len(cut) >= 1:
            last = max(cut, key=lambda t: t["at"])
            if best is None or last["at"] > best["at"]:
                best = {"at": last["at"], "span": window(text, m.start(), m.end(), 200)}
    return best


# ---------------------------------------------------------------- rates

_RATE = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{1,2})?)\s*(?:percent|per\s+cent|%)"
                   r"(?!\s*(?:of\b|or\s+(?:less|more)|by\s+(?:weight|volume)))", re.I)
_DUTY = re.compile(r"ad\s+valorem|rate\s+of\s+duty|dut(?:y|ies)|tariff|surcharge", re.I)


def rates(text: str, limit: int = 12) -> list[dict]:
    """Duty rates the text states: a percentage within 160 characters of duty words. Distinct values, highest first.
    A rate mentioned only as background (an earlier action's rate) is included too: the column is 'rates stated'."""
    found: dict[float, str] = {}
    for m in _RATE.finditer(text):
        v = float(m.group(1))
        if not 0 < v <= 1000 or v in found:
            continue
        ctx = text[max(0, m.start() - 160):m.end() + 160]
        if _DUTY.search(ctx):
            found[v] = window(text, m.start(), m.end(), 100)
    return [{"rate": v, "span": found[v]} for v in sorted(found, reverse=True)[:limit]]


# ---------------------------------------------------------------- HTS codes

_HTS = re.compile(r"(?<![\d.])(\d{4})\.(\d{2})(?:\.(\d{2,4}))?(?:\.(\d{2}))?(?![\d])")
_HEADING = re.compile(r"\b(?:sub)?headings?\s+(\d{4})(?![\d.])", re.I)


def hts_codes(text: str, limit: int = 3000) -> tuple[list[str], list[str]]:
    """(HS codes, chapter 99 headings). HS codes are cut to six digits ('8708.29') or kept at four ('heading 8703');
    chapter 99 headings keep eight ('9903.03.14'). Codes that appear only in an exemption annex are included: the
    column is 'codes the text names', not 'goods the measure covers'."""
    hs: dict[str, None] = {}
    ch99: dict[str, None] = {}
    for m in _HTS.finditer(text):
        head, sub, rest = m.group(1), m.group(2), m.group(3)
        if head.startswith("99"):
            if rest and len(rest) == 2:
                ch99[f"{head}.{sub}.{rest}"] = None
        elif 1 <= int(head[:2]) <= 97:
            hs[f"{head}.{sub}"] = None
    for m in _HEADING.finditer(text):
        h = m.group(1)
        if not h.startswith("99") and 1 <= int(h[:2]) <= 97:
            hs.setdefault(h, None)
    return sorted(hs)[:limit], sorted(ch99)[:limit]


# ---------------------------------------------------------------- citations and identifiers

_FR_CITE = re.compile(r"\b(\d{2,3})\s+(?:FR|Fed\s*\.\s*Reg\s*\.)\s+(\d{1,6})\b")   # "91 FR 12884", "91 Fed. Reg. 12884"
_PROC = re.compile(r"\bProclamations?\s+((?:No\.\s*)?\d{4,5}(?:(?:\s*,\s*|\s*,?\s*and\s+)(?:No\.\s*)?\d{4,5})*)", re.I)
_PROC_SHORT = re.compile(r"\bProc\.\s*(\d{4,5})\b", re.I)
_EO = re.compile(r"\b(?:Executive\s+Orders?|E\.O\.|EO)\s+((?:No\.\s*)?\d{5}(?:(?:\s*,\s*|\s*,?\s*and\s+)(?:No\.\s*)?\d{5})*)")
_CSMS = re.compile(r"\bCSMS\s*(?:#|No\.?|Number)?\s*(\d{8})\b", re.I)
_DOCKET = re.compile(r"\b(USTR|BIS|ITA|USITC|CBP)\s*[-‐-―]\s*(\d{4})\s*[-‐-―]\s*(\d{1,4})\b", re.I)
_INV = re.compile(r"\b(701|731)-TA-(\d{1,4})\b|\bTA-201-(\d{1,3})\b")
_CASE = re.compile(r"\b([AC])-(\d{3})-(\d{3})\b")
_RIN = re.compile(r"\bRIN\s+(\d{4}-[A-Z]{2}\d{2})\b")
_NUM = re.compile(r"\d{4,5}")


def fr_key(volume: str | int, page: str | int) -> str:
    return f"FR:{int(volume)}:{int(page)}"


def citations(text: str) -> set[str]:
    """Identifiers the text names: FR citations ('91 FR 51975' -> FR:91:51975), proclamation and executive-order
    numbers, CSMS numbers, dockets, ITC investigation numbers, Commerce case numbers and RINs."""
    out: set[str] = set()
    out |= {fr_key(v, p) for v, p in _FR_CITE.findall(text)}
    for m in _PROC.finditer(text):
        out |= {f"PROC:{n}" for n in _NUM.findall(m.group(1))}
    out |= {f"PROC:{n}" for n in _PROC_SHORT.findall(text)}
    for m in _EO.finditer(text):
        out |= {f"EO:{n}" for n in _NUM.findall(m.group(1)) if len(n) == 5}
    out |= {f"CSMS:{n}" for n in _CSMS.findall(text)}
    out |= {f"DOCKET:{a.upper()}-{y}-{int(n):04d}" for a, y, n in _DOCKET.findall(text)}
    for m in _INV.finditer(text):
        out.add(f"INV:{m.group(1)}-TA-{int(m.group(2))}" if m.group(1) else f"INV:TA-201-{int(m.group(3))}")
    out |= {f"CASE:{k}-{c}-{n}" for k, c, n in _CASE.findall(text)}
    out |= {f"RIN:{r}" for r in _RIN.findall(text)}
    return out


def case_numbers(raw: str | list | None) -> list[str]:
    if isinstance(raw, list):
        raw = " ; ".join(str(x) for x in raw)
    return list(dict.fromkeys(f"{k}-{c}-{n}" for k, c, n in _CASE.findall(raw or "")))


# ---------------------------------------------------------------- authorities

AUTHORITIES = [
    ("s232", re.compile(r"\bsections?\s+232\b|19\s+U\.?S\.?C\.?\s+1862", re.I)),
    ("s338", re.compile(r"\bsection\s+338\b|19\s+U\.?S\.?C\.?\s+1338", re.I)),
    # the clause often uses the short form defined earlier in the text: "including section 122, section 604, ..."
    ("s122", re.compile(r"\bsection\s+122\b(?!\s+of\s+(?:title\b|the\s+(?!Trade\b)))|19\s+U\.?S\.?C\.?\s+2132", re.I)),
    ("s201", re.compile(r"\bsections?\s+20[13]\s+of\s+the\s+Trade\s+Act|19\s+U\.?S\.?C\.?\s+225[13]", re.I)),
    # "section 301 of title 3, United States Code" is the President's delegation power, not the Trade Act
    ("s301", re.compile(r"\bsections?\s+301(?:\s*\([a-z]\))*(?!\s+of\s+title\s+3)(?![\d(])|19\s+U\.?S\.?C\.?\s+2411", re.I)),
    ("ieepa", re.compile(r"International\s+Emergency\s+Economic\s+Powers\s+Act|\bIEEPA\b|50\s+U\.?S\.?C\.?\s+1701", re.I)),
]
_AUTHORITY_SENTENCE = re.compile(r"authority\s+vested\s+in\s+me(.{0,1600}?)(?:do\s+hereby|it\s+is\s+hereby|I\s+hereby|hereby)",
                                 re.I | re.S)


def authorities(text: str) -> tuple[list[str], str]:
    """The trade authorities a presidential document invokes, in the order its 'by the authority vested in me'
    clause names them; ([], '') if it names none. Without such a clause the whole text is searched."""
    # The clause only, when there is one: the body also lists statutes the order merely does not stack with
    # ("duties imposed under sections 122, 201, or 301 of the Trade Act ... or section 232")
    m = _AUTHORITY_SENTENCE.search(text)
    scope, rule = (m.group(1), "authority.clause") if m else (text, "authority.text")
    hits = []
    for key, rx in AUTHORITIES:
        f = rx.search(scope)
        if f:
            hits.append((f.start(), key))
    return [k for _, k in sorted(hits)], (rule if hits else "")


DUTY_LANGUAGE = re.compile(r"ad\s+valorem|rate\s+of\s+duty|additional\s+dut|import\s+surcharge|\btariffs?\b|"
                           r"\bduties\b|prohibit\w*\s+(?:the\s+)?import|exclud\w*\s+from\s+importation|"
                           r"adjust\w*\s+(?:the\s+)?imports?", re.I)

# ---------------------------------------------------------------- the investigation a decision rests on

_INVESTIGATED = re.compile(r"\binvestigation\b.{0,160}?\binto\s+the\s+effects?\s+of\s+imports\s+of\s+(.{3,400}?)\s*,?\s+on\s+"
                           r"the\s+national\s+security", re.I | re.S)


def investigated(text: str) -> dict | None:
    """What a Section 232 proclamation says the Secretary investigated: '... a report on his investigation into the
    effects of imports of medium- and heavy-duty vehicles (MHDVs) (such as trucks), ... and buses on the national
    security'. The proclamation's title may name the goods differently from the investigation's notice ('Trucks')."""
    m = _INVESTIGATED.search(text[:6000])
    return {"product": re.sub(r"\s+", " ", m.group(1)).strip(), "span": window(text, m.start(), m.end(), 60)} if m else None


# ---------------------------------------------------------------- countries the duties fall on

_OF_COUNTRY = re.compile(r"\b(?:articles?|products?|goods|imports?)\s+(?:that\s+are\s+(?:the\s+)?products?\s+)?"
                         r"(?:of|from)\s+(?:the\s+)?", re.I)
_ALL = re.compile(r"\ball\s+(?:foreign\s+)?trading\s+partners\b|\ball\s+countries\b|\bfrom\s+all\s+countries", re.I)


def target_countries(text: str, limit: int = 8) -> tuple[list[str], bool]:
    """(countries, all_partners). Countries named right after 'articles of', 'products of', 'goods from' and the
    like; more than `limit` distinct ones, or 'all trading partners', means the measure is general."""
    seen: dict[str, int] = {}
    for m in _OF_COUNTRY.finditer(text):
        for c in countries.countries_in(text[m.end():m.end() + 45])[:1]:
            if c != "US":
                seen[c] = seen.get(c, 0) + 1
    if _ALL.search(text) or len(seen) > limit:
        return [], True
    # the countries the text keeps returning to; one passing mention (an exemption, a comparison) is dropped
    top = max(seen.values(), default=0)
    return [c for c, n in sorted(seen.items(), key=lambda kv: -kv[1]) if n * 2 >= top], False

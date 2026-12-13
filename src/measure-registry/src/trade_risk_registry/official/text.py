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


# ---------------------------------------------------------------- deadlines and hearing dates

_DAY = re.compile(_MONTH + r",?\s+(\d{1,2}),?\s+(\d{4})", re.I)          # 'August, 15, 2025' occurs
_CLOCK = (r"(?:,?\s+(?:at\s+)?\d{1,2}(?::\d{2})?\s*[ap]\.?\s?m\.?,?"
          r"(?:\s*(?:E[SD]?T|Eastern(?:\s+(?:Standard|Daylight))?\s+Time))?)?")
# an entry of a DATES section that lists its dates: 'June 1, 2026, at 11:59 p.m. EST: Deadline for ...'
_LISTED = re.compile(_MONTH + r"\s+(\d{1,2}),?\s+(\d{4})" + _CLOCK + r"\s*:\s+", re.I)
_DATES_SECTION = re.compile(r"\bDATES:\s*(.{0,4000}?)(?=\b(?:ADDRESSES|FOR\s+FURTHER\s+INFORMATION(?:\s+CONTACT)?|"
                            r"SUPPLEMENTARY\s+INFORMATION)\s*:)", re.S)
_OPENS = re.compile(r"\bcomment\s+period\s+opens\b|\bwill\s+open\b|\bopens?\s+the\s+docket\b", re.I)
_HEARING = re.compile(r"\b(?:convene|hold|conduct)\w*\s+(?:an?\s+)?(?:virtual\s+|in-person\s+)?(?:public\s+)?hearings?\b|"
                      r"\bpublic\s+hearings?\s+will\b", re.I)
_COMMENTS = re.compile(r"\bwritten\s+(?:comments|responses|submissions)\b|\brebuttal\b|\bcomments?\s+(?:are\s+)?due\b|"
                       r"\bsubmit\s+comments\b|\bcomment\s+period\s+(?:closes|ends)\b", re.I)
_REQUESTS = re.compile(r"\brequests?\s+to\s+(?:appear|testify)\b", re.I)


_PAGE = re.compile(r"\s*\[\[Page\s+\d+\]\]\s*")       # the Federal Register's page marks, anywhere in a sentence


def day_in(text: str | None) -> date | None:
    """The first 'May 27, 2026' in a text ('Applicable May 27, 2026.')."""
    m = _DAY.search(text or "")
    return _when(m) if m else None


def dates_section(body: str) -> str:
    """The DATES section of a Federal Register notice, from its text."""
    m = _DATES_SECTION.search(_PAGE.sub(" ", body or ""))
    return m.group(1).strip() if m else ""


def listed_dates(section: str) -> list[dict]:
    """The dates a DATES section lists one by one, each with what happens then: a public hearing (`hearing`), the
    last day for written comments or responses (`comments_close`), the last day to ask to appear at the hearing
    (`hearing_requests_close`). A date on which something opens, or that reports a past step, is not a deadline."""
    marks = list(_LISTED.finditer(section or ""))
    out = []
    for i, m in enumerate(marks):
        d = _when(m)
        what = section[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(section)].strip()
        if d is None or _OPENS.search(what):
            continue
        kind = ("hearing" if _HEARING.search(what) else "comments_close" if _COMMENTS.search(what) else
                "hearing_requests_close" if _REQUESTS.search(what) else None)
        if kind:
            out.append({"date": d.isoformat(), "kind": kind, "basis": "stated", "what": what[:200]})
    return out


# Commerce's deadlines in an antidumping or countervailing duty investigation, as its notices state them
_PRELIM_STATED = re.compile(r"\bwill\s+(?:issue|make)\s+(?:its|our|the)\s+preliminary\s+determinations?\b[^.;]{0,120}?"
                            r"\bno\s+later\s+(?:than\s+)?", re.I)
_PRELIM_IS = re.compile(r"\bpostponed\s+deadline\s+for\s+the\s+preliminary\s+determinations?\s+is\s+", re.I)
_PRELIM_IE = re.compile(r"\bpostponing\s+the\s+(?:deadline|due\s+date)\s+for\s+(?:issuing\s+)?the\s+preliminary\s+"
                        r"determinations?\b"
                        r".{0,400}?\bi\.\s?e\.,?\s+", re.I | re.S)
_PRELIM_DAYS = re.compile(r"\bwill\s+make\s+our\s+preliminary\s+determinations?\s+no\s+later\s+than\s+(\d{2,3})\s+days\s+"
                          r"after\s+the\s+date\s+of\s+(?:this|these)\s+initiations?", re.I)
_FINAL_STATED = re.compile(r"(?:\bwill\s+(?:issue|make)\s+(?:its|our|the)\s+final\s+determinations?\b[^.;]{0,80}?|"
                           r"\bfinal\s+(?:CVD\s+|AD\s+|LTFV\s+)?determinations?\b[^.;]{0,220}?\b(?:scheduled\s+to\s+be\s+"
                           r"(?:issued|due)|due)\b[^.;]{0,40}?)\bno\s+later\s+(?:than\s+)?", re.I)
_FINAL_UNTIL = re.compile(r"\bpostponing\s+the\s+(?:deadline\s+for\s+(?:issuing\s+)?the\s+)?final\s+determinations?\b"
                          r"[^.;]{0,400}?\buntil\s+(?:no\s+later\s+than\s+)?", re.I)
_FINAL_CORRECTED = re.compile(r"\bcorrects?\s+the\s+postponed\s+deadline\s+for\s+the\s+final\s+determinations?\s+from\s+"
                              + _MONTH + r"\s+\d{1,2},?\s+\d{4},?\s+to\s+", re.I)
_FINAL_DAYS = re.compile(r"\bfinal\s+determinations?\s+(?:will\s+be\s+issued\s+)?no\s+later\s+than\s+(\d{2,3})\s+days\s+"
                         r"after\s+the\s+(signature\s+date|date\s+of\s+(?:the\s+)?publication)\s+of\s+this\s+preliminary\s+"
                         r"determination", re.I)
_SIGNED = re.compile(r"\bDated:\s+", re.I)
_ALIGNED = re.compile(r"\bsame\s+date\s+as\s+the\s+final\b|\balign", re.I)


def next_business_day(d: date) -> date:
    """A deadline that falls on a weekend moves to Monday (19 CFR 351.303(b)). Federal holidays are not known here."""
    return d + timedelta(days={5: 2, 6: 1}.get(d.weekday(), 0))


def _after(rx: re.Pattern, text: str) -> list[tuple[date, str]]:
    """The date that follows each match of a lead-in, with the sentence around it."""
    out = []
    for m in rx.finditer(text):
        d = _DAY.match(text, m.end())
        if d and _when(d):
            out.append((_when(d), window(text, m.start(), d.end(), 60)))
    return out


def commerce_deadlines(body: str, applicable: date | None = None, published: date | None = None) -> list[dict]:
    """The dates by which Commerce must make its preliminary and its final determination, as one notice sets them:
    at most one of each `kind` ('commerce_preliminary', 'commerce_final').

    A stated date wins ('will issue its preliminary determination no later than January 20, 2027', 'postponing ...
    until October 5, 2026'). Otherwise the notice counts days: from the initiation (`applicable`, the DATES line of
    an initiation notice), or from the signature or the publication (`published`) of the preliminary determination;
    the result moves off a weekend. `aligned`: a countervailing case's final determination follows its antidumping
    companion's. Deadlines Commerce tolls for every case at once (a shutdown) are not in the notices."""
    text = _PAGE.sub(" ", body or "")
    out = []

    def add(kind: str, d: date, basis: str, span: str) -> None:
        out.append({"date": d.isoformat(), "kind": kind, "basis": basis, "what": span[:240],
                    "aligned": bool(kind == "commerce_final" and _ALIGNED.search(span))})

    stated = _after(_PRELIM_STATED, text) or _after(_PRELIM_IS, text) or _after(_PRELIM_IE, text)
    if stated:
        d, span = max(stated)
        add("commerce_preliminary", d, "stated", span)
    elif applicable and (m := _PRELIM_DAYS.search(text)):
        add("commerce_preliminary", next_business_day(applicable + timedelta(days=int(m.group(1)))),
            f"{m.group(1)} days after the initiation on {applicable.isoformat()}", window(text, m.start(), m.end(), 60))
    corrected = _after(_FINAL_CORRECTED, text)
    stated = corrected or _after(_FINAL_STATED, text) + _after(_FINAL_UNTIL, text)
    if stated:
        d, span = max(stated)
        add("commerce_final", d, "stated", span)
    else:
        counted = []
        for m in _FINAL_DAYS.finditer(text):
            signed = _SIGNED.search(text, m.end())
            day = _DAY.match(text, signed.end()) if signed else None
            base, word = ((_when(day) if day else None, "signature") if m.group(2).lower().startswith("signature")
                          else (published, "publication"))
            if base:
                counted.append((next_business_day(base + timedelta(days=int(m.group(1)))),
                                f"{m.group(1)} days after the {word} of the preliminary determination on "
                                f"{base.isoformat()}", window(text, m.start(), m.end(), 60)))
        if counted:
            d, basis, span = max(counted)
            add("commerce_final", d, basis, span)
    return out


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


# a start counted from the signing: 'on or after 12:01 a.m. eastern daylight time 7 days after the date of this order'
_AFTER_SIGNING = re.compile(_AM + r"\s*,?\s*" + _ET + r"\s*,?\s*(\d{1,3})\s+(?:calendar\s+)?days?\s+after\s+the\s+date\s+of\s+"
                            r"(?:this|the)\s+(?:executive\s+)?(?:order|proclamation|memorandum)\b", re.I)
# the day a presidential document was signed, as its text closes: 'THE WHITE HOUSE, July 30, 2025.'
_SIGNED_AT = re.compile(r"THE\s+WHITE\s+HOUSE,\s+" + _MONTH + r"\s+(\d{1,2}),?\s+(\d{4})")
# a time a suspension begins is not a start of duties: 'The actions taken in this investigation are suspended, as of
# 12:01 a.m. ... on November 10, 2025, through 11:59 p.m. ...'. Only the plain start words are read this way: what
# is 'suspended until' a time, or 'shall take effect' at it, starts then
_PLAIN_START = re.compile(r"(?:beginning|begins|effective|as\s+of|starting|commencing|from)\s*(?:(?:on|at)\s+)?$", re.I)
_SUSPENDS = re.compile(r"\bsuspend(?:s|ed|ing)?\b(?!\s+until\b)"
                       r"(?:(?!\b(?:effect|appl|resum|reinstat|terminat|lift|expir|end)\w*)[^.;])*$", re.I)


def _when(m: re.Match) -> date | None:
    return _to_date(m.group(1), m.group(2), m.group(3))


def signed_day(text: str) -> date | None:
    """The day a presidential document says it was signed ('THE WHITE HOUSE, July 30, 2025.'), or None."""
    m = _SIGNED_AT.search(text or "")
    return _when(m) if m else None


def times_1201(text: str, signed: date | None = None) -> list[dict]:
    """Every '12:01 a.m. ... on <date>' (or '<date>, at 12:01 a.m.') with what kind of time it is: a start ('on or
    after', 'not take effect until'), a cutoff ('before'), the time a suspension begins ('are suspended, as of') or
    other. The UTC time accounts for daylight saving. `signed`: the day the document was signed; with it a time
    counted from the signing is read too ('12:01 a.m. ... 7 days after the date of this order', `counted_from`)."""
    out = []
    found = [(m, _when(m), None) for rx in (_AT_1201, _DATE_AT_1201) for m in rx.finditer(text)]
    if signed is not None:
        found += [(m, signed + timedelta(days=int(m.group(1))), signed) for m in _AFTER_SIGNING.finditer(text)]
    for m, d, base in found:
        if d is None:
            continue
        before = text[max(0, m.start() - 45):m.start()]
        kind = "start" if _START_WORDS.search(before) else "cutoff" if _END_WORDS.search(before) else "other"
        lead = text[max(0, m.start() - 200):m.start()]
        word = _PLAIN_START.search(lead)
        if kind == "start" and word and _SUSPENDS.search(lead[:word.start()]):
            kind = "suspension"
        out.append({"at": eastern_to_utc(d), "kind": kind, "span": window(text, m.start(), m.end(), 120),
                    **({"counted_from": base.isoformat()} if base else {})})
    return sorted(out, key=lambda t: t["at"])


def effective_starts(text: str, signed: date | None = None) -> list[dict]:
    """Start times stated in the text, earliest first, each once: '12:01 a.m. ... on <date>' after 'on or after',
    'effective', 'beginning' and the like, then plain 'is effective <date>' (00:00 Eastern, `precision` 'day').
    `signed`: the signing day, for a start counted from it (times_1201)."""
    seen: dict[datetime, dict] = {}
    for t in times_1201(text, signed):
        if t["kind"] == "start" and t["at"] not in seen:
            seen[t["at"]] = {"at": t["at"], "precision": "minute", "span": t["span"],
                             **({"counted_from": t["counted_from"]} if t.get("counted_from") else {})}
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

# A duty rate is a percentage with a duty word attached to it in its own clause. Until 2026-12-12 any percentage within
# 160 characters of a duty word counted, which took import shares, capacity utilization, a product's make-up and other
# countries' tariffs (docs/official-verification/KNOWN_ISSUES.md, issue 1).
_NUM = r"(?<![\d.,$<>])(\d{1,3}(?:\.\d{1,2})?)"
_PCT = r"\s*(?:percent\b|per\s+cent\b|%)"                 # a whole word: "2.5 percentage points" is no rate
_NOT_A_SHARE = r"(?!\s*(?:of\b|or\s+(?:less|more)|by\s+(?:weight|volume)))"
_DUTY_WORD = r"(?:ad\s+valorem|rates?\s+of\s+duty|dut(?:y|ies)|tariffs?|surcharges?|lev(?:y|ies))"
# '25 percent ad valorem', 'a 25 percent tariff', 'a 10 percent import duty', 'the 50 percent Section 232 duties'
_RATE_DUTY = re.compile(_NUM + _PCT + r"\s+(?:(?:additional|import|global|universal|reciprocal|temporary|baseline|"
                        r"section\s+\d+|IEEPA)\s+){0,2}" + _DUTY_WORD, re.I)
# 'a rate of duty of 10 percent', 'an additional ad valorem duty of 50 percent', 'tariffs on such goods of 25 percent'
_DUTY_OF = re.compile(_DUTY_WORD + r"(?:\s+rates?)?(?:\s+on\s+[^.;:(),]{1,60}?)?\s+(?:of|at)\s+(?:up\s+to\s+)?"
                      + _NUM + _PCT + _NOT_A_SHARE, re.I)
# 'the tariff rate on ... shall be 10 percent', 'the duty rate in clause 2 shall increase to 30 percent', 'the ad
# valorem duty rate be 20 percent', 'the tariff rate that applies to ... shall not exceed 15 percent'. The words
# between name no other quantity: 'the tariffs, the capacity utilization rate rose to 80 percent' is no rate
_BETWEEN = (r"(?:(?!\b(?:shares?|levels?|penetration|utilization|capacity|volumes?|production|demand|consumption|"
            r"margins?|content|growth|deficit|prices?)\b)(?:[^.;:]|\.(?=\d))){0,160}?")
_DUTY_IS = re.compile(_DUTY_WORD + r"(?:\s+rates?)?\b" + _BETWEEN +
                      r"\b(?:(?:shall|will|would|may|must)\s+(?:not\s+)?(?:be\s+)?|is\s+|are\s+|be\s+|to\s+)"
                      r"(?:(?:increased?|reduced?|raised?|lowered?|set|fixed|equal)\s+)?(?:to\s+|at\s+|by\s+)?"
                      r"(?:no\s+higher\s+than\s+|exceed\s+)?" + _NUM + _PCT + _NOT_A_SHARE, re.I)
# the later rates of one clause: 'will increase to 10 percent on January 1, 2027, and to 15 percent on January 1, 2028'
_AND_TO = re.compile(r"(?:[^.;:()]|\.(?=\d)){0,80}?(?:\band|,)\s+(?:then\s+)?(?:to|at)\s+" + _NUM + _PCT + _NOT_A_SHARE,
                     re.I)
# What the clause's own words say is no rate set here: a recommendation, an example, a possibility, a statute's ceiling,
# a commenter's figure, an action already in place, an average or a range, and a foreign country's own tariff
_NOT_SET = re.compile(
    r"\brecommend|\bfor\s+example\b|\be\.g\.|\bwhether\s+(?:to\s+)?impos|\bup\s+to\b|\bnot\s+to\s+exceed\b|\bnot\s+exceeding\b|"
    r"\bas\s+high\s+as\b|\bcommenters?\b|\bcomments?\s+(?:argued|suggested|stated|asserted|contended|claimed|noted|urged|"
    r"requested|proposed)\b|\bexisting\b|\bmaintain(?:s|ed)\b|\blev(?:ies|ied)\b|\bappl(?:ies|ied)\s+an?\b|"
    r"\bits\s+(?:own\s+)?(?:\d[\d.]*\s*(?:percent|%)\s+)?tariffs?\b|\bMFN\b|\bmost[- ]favou?red\b|\bbound\s+rates?\b|"
    r"\baverage\b|\branges?\s+from\b|\bimposes?\s+(?:a\s+|much\s+)*higher\b", re.I)
_OLD_RATE = re.compile(r"\b(?:from|in\s+lieu\s+of|instead\s+of|rather\s+than)\s+(?:the\s+)?$", re.I)    # the rate replaced
_SENTENCE = re.compile(r"(?<!U\.S)(?<!\b[A-Z])(?<!\bNo)(?<!\bSec)[.;]\s+(?=[A-Z0-9(“\"])")
# a table of rates: at least five 'Name N%' entries in a row, under words that name a duty ('ANNEX I Countries and
# Territories Reciprocal Tariff, Adjusted Afghanistan 15% Algeria 30% ...')
_NAME = r"[A-ZÀ-Ý][\w'’`.\-]*(?:\s+(?:[A-ZÀ-Ý][\w'’`.\-]*|and|of|the|d[`'’]\w+))*"
_ENTRY = _NAME + r"\s+\d{1,3}(?:\.\d{1,2})?%"
_TABLE = re.compile(r"(?:" + _ENTRY + r"\s+){4,}" + _ENTRY)
_TABLE_RATE = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,2})?)%")
_TABLE_HEAD = re.compile(_DUTY_WORD, re.I)
TABLE_HEAD_CHARS = 300


def _clause_before(text: str, i: int, reach: int = 400) -> str:
    """The words of the sentence up to position i."""
    seg = text[max(0, i - reach):i]
    ends = [m.end() for m in _SENTENCE.finditer(seg)]
    return seg[ends[-1]:] if ends else seg


def rates(text: str, limit: int = 12) -> list[dict]:
    """The duty rates the text sets or proposes, as far as its words show: a percentage with a duty word attached to
    it in its own clause ('25 percent ad valorem', 'a duty of 50 percent', 'the tariff rate shall be 10 percent'), the
    later rates of the same clause ('and to 15 percent on January 1, 2028') and the entries of a table of rates.
    Distinct values, highest first. Left out by the clause's own words: a recommendation, an example, a ceiling ('up
    to', 'not to exceed'), a commenter's figure, a foreign country's own tariff, and the rate another replaces ('from
    10 percent', 'in lieu of 25 percent'). The rate of an earlier action that a recital repeats is still read: nothing
    in its words tells it from the rate set here."""
    found: dict[float, str] = {}

    def take(m: re.Match, group: int = 1) -> bool:
        v = float(m.group(group))
        if not 0 < v <= 1000:
            return False
        before = _clause_before(text, m.start(group))
        if _OLD_RATE.search(before) or _NOT_SET.search(before + text[m.start(group):m.end()]):
            return False
        found.setdefault(v, window(text, m.start(group), m.end(group), 100))
        return True

    for rx in (_RATE_DUTY, _DUTY_OF, _DUTY_IS):
        for m in rx.finditer(text):
            pos = m.end() if take(m) else None
            while pos is not None:                      # ... and the later rates of its clause
                nxt = _AND_TO.match(text, pos)
                pos = nxt.end() if nxt and take(nxt) else None
    last = None                                         # the end of the last table taken: a table can go on after a gap
    for m in _TABLE.finditer(text):
        head = text[max(0, m.start() - TABLE_HEAD_CHARS):m.start()]
        if _TABLE_HEAD.search(head) or (last is not None and m.start() - last <= TABLE_HEAD_CHARS):
            last = m.end()
            for r in _TABLE_RATE.finditer(m.group(0)):
                v = float(r.group(1))
                if 0 < v <= 1000:
                    found.setdefault(v, window(text, m.start() + r.start(), m.start() + r.end(), 100))
    return [{"rate": v, "span": found[v]} for v in sorted(found, reverse=True)[:limit]]


# ---------------------------------------------------------------- HTS codes

_HTS = re.compile(r"(?<![\d.])(\d{4})\.(\d{2})(?:\.(\d{2,4}))?(?:\.(\d{2}))?(?![\d])")
# a section of a regulation or a statute, not goods: the Paperwork Reduction Act's '5 CFR 1320.13', '§ 1320.13'
_CITED = re.compile(r"(?:\bC\.?F\.?R\.?|\bU\.?S\.?C\.?|§§?)\s*(?:parts?\s+)?$", re.I)
# 'heading 8703': the first heading named (a product description's 'of heading 8471' too); a list stated as HTSUS
# headings is read whole: 'Harmonized Tariff Schedule of the United States (HTSUS) headings 0404, 1702, ... and 8711',
# 'HTSUS headings 8701 through 8705'
_HEADING = re.compile(r"\b(?:sub)?headings?\s+(\d{4})(?![\d.])", re.I)
_HEADING_LIST = re.compile(r"(?:\bHTSUS\)?|\bHTS|Harmonized\s+Tariff\s+Schedule(?:\s+of\s+the\s+United\s+States)?)\s+"
                           r"(?:sub)?headings?\s+(?=\d{4}(?!\d|\.\d))", re.I)
_HEAD_ITEM = re.compile(r"(\d{4})(?!\d|\.\d)(?:\s*(?:-|–|—|through|to)\s*(\d{4})(?!\d|\.\d))?", re.I)
_LIST_SEP = re.compile(r"\s*(?:[,;]\s*(?:(?:and|or)\s+)?|(?:and|or)\s+)", re.I)
# what a list says of the codes that follow it: no longer covered ('Part A. – Products No Longer Covered', 'deleting
# the following subheadings', '... are no longer subject to the 50% ad valorem duties', 'Annex II: Removed from Scope
# ... Note: The following articles will not be subject to Section 232 ... tariffs'), left out ('the additional
# duties ... shall not apply to articles of civil aircraft ... classifiable in the following provisions'), or covered
# ('inserting the following subheadings', 'shall apply to the following articles', 'excluded from importation')
_EXEMPT = re.compile(r"\b(?:dut(?:y|ies)|tariffs?)\s+imposed\s+(?:by|under|in)\b(?:[^.;:]|\.(?=\d)){0,120}?\bshall\s+not\s+apply\s+"
                     r"to\b(?:[^.:]|\.(?=\d)){0,600}?\bthe\s+following\b", re.I)
_REMOVED = re.compile(r"\bno\s+longer\s+(?:be\s+)?(?:subject|covered|appl(?:y|ies)|included)\b|\bdeleting\s+the\s+following\b|"
                      r"\bremov(?:ed|ing)\s+(?:from\s+(?:the\s+)?(?:list|scope)|the\s+following)\b|"
                      r"\bthe\s+following\s+(?:articles|products)\s+(?:will|shall)\s+not\s+be\s+subject\s+to\b", re.I)
# a line that starts an annex ('Annex III: Temporary Reduction List ...', 'ANNEX II'): a new list, so what the last
# one said of its codes, and the heading they sat under, does not carry over
_ANNEX_HEAD = re.compile(r"(?m)^[ \t\f]*(?:ANNEX|Annex)(?:[ \t]+[A-Z]{1,4}(?:-[A-Z0-9]{1,3})?)?[ \t]*(?::[^\n]*)?$")
# an annex's note on all its entries, which holds to the next annex however long its notes on scope run: 'Note: All
# products ... that are listed in this Annex are not covered by the duties imposed by Executive Order 14257', '...
# are potentially eligible to be exempted from duties ...'
_ANNEX_NOTE = re.compile(r"\blisted\s+in\s+this\s+Annex\s+are\s+(?:not\s+covered\s+by|potentially\s+eligible\s+to\s+be\s+exempted)\b",
                         re.I)
_COVERED = re.compile(r"\binsert(?:ing)?\s+the\s+following\b|\bnew\s+products\s+covered\b|"
                      r"\b(?:shall|will|to)\s+apply\s+to\s+the\s+following\b|\bapplies\s+to\s+(?:the\s+following|articles)\b|"
                      r"\b(?:will\s+be|are|is|becomes?)\s+subject\s+to\b|\bexcluded\s+from\s+importation\b|"
                      r"\badditional\s+(?:HTSUS\s+)?classifications\b", re.I)
# the chapter 99 heading the codes that follow are listed under: a line holding only the heading (CBP's lists),
# 'Heading 9903.03.13 applies to articles classifiable in the following provisions', '... classifications
# corresponding to HTSUS 9903.03.14 are no longer subject ...'
_UNDER = re.compile(r"(?m)^[ \t]*(9903\.\d{2}\.\d{2})[ \t]*$|\bheading\s+(9903\.\d{2}\.\d{2})\s+applies\s+to\b|"
                    r"\bcorresponding\s+to\s+(?:HTSUS\s+)?(?:heading\s+)?(9903\.\d{2}\.\d{2})\b", re.I)
# in an annex, a number right after these words is a product description's reference, not an entry of the list:
# 'Men's or boys' trousers and breeches, other than of heading 6203.41.25', 'outerply of nonconiferous wood not in
# 4412.33'
_REFERENCE = re.compile(r"\b(?:(?:sub)?headings?\s*(?:No\.\s*)?|not\s+in|other\s+than)\s*$", re.I)
# the heading whose list of goods a document writes: an annex that sets up a duty's chapter 99 note
_DEFINES = re.compile(r"\bheading\s+(9903\.\d{2}\.\d{2})\s+applies\s+to\s+articles\b", re.I)
LIST_REACH = 1500     # a role or a heading reaches the codes of its list: none further than this past the last one


def _goods_code(head: str) -> bool:
    return not head.startswith("99") and 1 <= int(head[:2]) <= 97


def code_lines(text: str, annex: bool = False) -> list[tuple[str, str, str]]:
    """Every goods code the text lists, in order, as (code, role, heading): the code as written ('2208.30.6020', or
    '8711' from 'HTSUS headings 0404, ... and 8711', a range of headings of one chapter written out); `role` 'removed' when
    its list takes codes off ('deleting the following subheadings'), 'exempt' when its list is left out of the duty
    ('shall not apply to articles of civil aircraft ... classifiable in the following provisions', an annex noted 'listed
    in this Annex are not covered by the duties'), else 'covered'; `heading` the chapter 99 heading the list sits under
    ('9903.03.14'), else ''. A role or a heading holds for the codes of its list, up to the next one or a gap of
    LIST_REACH characters; an annex's note holds to the next annex, and a line starting an annex ends what came before.
    Codes of a cited regulation ('5 CFR 1320.13') are not goods. `annex`: the text is a list of tariff lines with
    descriptions (an annex, CBP's HTS list): a code written right after '(sub)heading' or 'not in' is a description's
    reference ('other than of heading 6203.41.25') and is skipped."""
    text = re.sub(r"[ \t]+", " ", text)          # a layout's column padding is not distance between list items
    marks: list[tuple[int, str, str]] = []
    for m in _REMOVED.finditer(text):
        marks.append((m.start(), "role", "removed"))
    for m in _EXEMPT.finditer(text):
        marks.append((m.start(), "role", "exempt"))
    for m in _COVERED.finditer(text):
        marks.append((m.start(), "role", "covered"))
    for m in _UNDER.finditer(text):
        marks.append((m.start(), "under", m.group(1) or m.group(2) or m.group(3)))
    for m in _ANNEX_HEAD.finditer(text):
        marks.append((m.start(), "head", ""))
    for m in _ANNEX_NOTE.finditer(text):
        marks.append((m.start(), "note", "exempt"))
    found: dict[tuple[int, str], None] = {}
    for m in _HTS.finditer(text):
        before = text[max(0, m.start() - 16):m.start()]
        # an entry starts its line, its description wrapped around it ('Black tea ..., other than\n0902.40.00 in
        # immediate packings'); a reference wrapped to a new line ends there ('of subheading\n8519.81.41, consisting')
        entry = not text[text.rfind("\n", 0, m.start()) + 1:m.start()].strip() and text[m.end():m.end() + 1] not in ",)"
        if (_goods_code(m.group(1)) and not _CITED.search(before[-12:])
                and not (annex and not entry and _REFERENCE.search(before))):
            found[(m.start(), m.group(0))] = None
    for m in [] if annex else _HEADING.finditer(text):
        if _goods_code(m.group(1)):
            found[(m.start(1), m.group(1))] = None
    for m in _HEADING_LIST.finditer(text):
        at = m.end()
        while (item := _HEAD_ITEM.match(text, at)) is not None:
            first, last = item.group(1), item.group(2)
            heads = [first, last] if last else [first]
            if last and first[:2] == last[:2] and first < last:
                heads = [f"{h:04d}" for h in range(int(first), int(last) + 1)]
            found.update(((item.start(), h), None) for h in heads if _goods_code(h))
            sep = _LIST_SEP.match(text, item.end())
            if sep is None:
                break
            at = sep.end()
    marks.sort()
    out: list[tuple[str, str, str]] = []
    role, role_at, held, under, under_at, last_at, i = "covered", -1, False, "", -1, -1, 0
    for at, code in sorted(found):
        while i < len(marks) and marks[i][0] <= at:
            pos, kind, value = marks[i]
            if kind == "head":                       # a new annex
                role, role_at, held, under, under_at = "covered", -1, False, "", -1
            elif kind == "note":                     # the annex's note: its descriptions' wording does not undo it
                role, role_at, held = value, pos, True
            elif kind == "role" and not held:
                role, role_at = value, pos
            elif kind == "under":
                under, under_at = value, pos
            i += 1
        if role_at >= 0 and not held and at - max(last_at, role_at) > LIST_REACH:   # the list ended: plain naming
            role, role_at = "covered", -1
        if under_at >= 0 and at - max(last_at, under_at) > LIST_REACH:
            under, under_at = "", -1
        out.append((code, role, under))
        last_at = at
    return out


def defined_headings(text: str) -> list[str]:
    """The chapter 99 headings whose list of goods the text writes ('Heading 9903.03.13 applies to articles
    classifiable in the following provisions'): the heading of the duty the document sets up."""
    return sorted({m.group(1) for m in _DEFINES.finditer(text)})


def cut(code: str) -> str:
    """'2208.30.6020' -> '2208.30'; a heading ('8711') stays as it is."""
    return code[:7] if len(code) > 4 else code


def hts_codes(text: str, limit: int = 3000) -> tuple[list[str], list[str]]:
    """(HS codes, chapter 99 headings). HS codes are cut to six digits ('8708.29') or kept at four ('heading 8703');
    chapter 99 headings keep eight ('9903.03.14'). Codes a list takes off ('deleting the following subheadings') or
    leaves out ('shall not apply to ... the following provisions', an annex noted 'not covered by the action') are not
    included (code_lines); an exemption list that does not say so still is: the column is 'codes the text lists as
    covered', not 'goods the measure covers'."""
    hs = {cut(c): None for c, role, _ in code_lines(text) if role == "covered"}
    return sorted(hs)[:limit], chapter99(text)[:limit]


def chapter99(text: str) -> list[str]:
    """The chapter 99 headings the text names ('9903.03.14')."""
    return sorted({f"{m.group(1)}.{m.group(2)}.{m.group(3)}" for m in _HTS.finditer(text)
                   if m.group(1).startswith("99") and m.group(3) and len(m.group(3)) == 2})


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


_RENUMBER = re.compile(r"\bin\s+FR\s+Doc\.?\s+(\d{4}-\d{4,6})\b[^.]{0,200}?\bcorrect\s+the\s+case\s+number\s+from\s+\W*"
                       r"([AC])-(\d{3})-\s*(\d{3})\W*\s+to\s+\W*([AC])-(\d{3})-\s*(\d{3})", re.I)


def case_renumbers(text: str) -> list[dict]:
    """Commerce's correction of a case number it gave in an earlier notice: "in FR Doc 2025-06285, ... correct the
    case number from ``A-570-203'' to ``A-570-207''" -> the notice and both numbers."""
    return [{"doc": m.group(1), "old": f"{m.group(2).upper()}-{m.group(3)}-{m.group(4)}",
             "new": f"{m.group(5).upper()}-{m.group(6)}-{m.group(7)}"} for m in _RENUMBER.finditer(text or "")]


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


# "duties" counts only in a customs phrase: the bare word is also a person's or an agency's ("separation of duties" in
# an order on cybersecurity, "any rights or duties that matured" in the order that ended the Syria sanctions)
DUTY_LANGUAGE = re.compile(r"ad\s+valorem|rate\s+of\s+duty|additional\s+dut|import\s+surcharge|\btariffs?\b|"
                           r"\bduties\s+(?:on|upon|imposed|proclaimed|applicable\s+to|assessed|collected)\b|"
                           r"\b(?:import|customs|antidumping|countervailing|safeguard)\s+duties\b|"
                           r"\bsubject\s+to\s+(?:the\s+|any\s+|such\s+)?duties\b|"
                           r"prohibit\w*\s+(?:the\s+)?import|exclud\w*\s+from\s+importation|"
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

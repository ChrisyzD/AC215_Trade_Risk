"""Pure parsing of FR records: scope, investigation, docket numbers, filing time, scheduled effective dates.

No I/O here. Every function that makes a call returns the id of the rule that made it, so each output row can
say why it is what it is.
"""

import html
import re
from datetime import UTC, date, datetime, timedelta

# ---------------------------------------------------------------- scope

# Special 301 (the annual IP review under section 182) and the notorious-markets review are not Section 301 actions
_OUT_OF_SCOPE = [
    ("out.special_301", re.compile(r"Special 301|Notorious Markets|Section 182", re.I)),
    ("out.paperwork", re.compile(r"Collection of Information|Information Collection|Paperwork Reduction", re.I)),
    # Section 301 of the Trade Agreements Act of 1979 (government procurement), not of the Trade Act of 1974
    ("out.procurement_waiver", re.compile(r"Waiver of Discriminatory Purchasing", re.I)),
]
_IN_SCOPE = [
    ("in.mentions_301", re.compile(r"\bSection 301\b|\b301 (?:Action|Investigation|Exclusion)", re.I)),
    # Exclusion notices often name the investigation but not the section
    ("in.china_301_title", re.compile(r"Technology Transfer, Intellectual Property,? and Innovation", re.I)),
]


def scope(doc: dict, term_hit: bool) -> tuple[bool, str]:
    """Is this USTR document about a Section 301 action? Title, action and abstract only; then the FR search."""
    text = " ".join(filter(None, [doc.get("title"), doc.get("action"), doc.get("abstract")]))
    for rule, rx in _OUT_OF_SCOPE:
        if rx.search(doc.get("title") or ""):
            return False, rule
    for rule, rx in _IN_SCOPE:
        if rx.search(text):
            return True, rule
    if term_hit:
        return True, "in.fr_search_only"
    return False, "out.no_301_signal"


# ---------------------------------------------------------------- investigation

_DST_COUNTRIES = ("France", "Austria", "Italy", "Spain", "Turkey", "United Kingdom", "India", "Brazil",
                  "Czech Republic", "European Union", "Indonesia")
_INVESTIGATIONS = [
    ("china_tech_transfer", re.compile(r"Technology Transfer, Intellectual Property,? and Innovation", re.I)),
    ("china_shipbuilding", re.compile(r"Maritime, Logistics,? and Shipbuilding", re.I)),
    ("china_semiconductors", re.compile(r"Semiconductor", re.I)),
    ("large_civil_aircraft", re.compile(r"Large Civil Aircraft", re.I)),
    ("vietnam_currency", re.compile(r"Vietnam\S*\s.{0,60}Currency", re.I)),
    ("vietnam_timber", re.compile(r"Vietnam\S*\s.{0,120}Timber", re.I)),
    ("eu_beef_hormones", re.compile(r"Meat and Meat Products|Hormone", re.I)),
    ("nicaragua_labor_rights", re.compile(r"Nicaragua", re.I)),
    ("mexico_seasonal_produce", re.compile(r"Mexico\S*\s.{0,80}(?:Seasonal|Perishable)", re.I)),
]
_DST_ONE = re.compile(r"(" + "|".join(_DST_COUNTRIES) + r")'?s? Digital Services Tax\b", re.I)
_DST_ANY = re.compile(r"Digital Services Tax", re.I)


def investigation(doc: dict) -> tuple[str, str]:
    """Which Section 301 investigation a document belongs to: the title first, then the abstract."""
    for field in ("title", "abstract"):
        text = doc.get(field) or ""
        for key, rx in _INVESTIGATIONS:
            if rx.search(text):
                return key, f"inv.{field}.{key}"
        if _DST_ANY.search(text):
            countries = {m.group(1).lower().replace(" ", "_") for m in _DST_ONE.finditer(text)}
            if len(countries) == 1:
                return f"dst_{countries.pop()}", f"inv.{field}.dst_country"
            return "dst_multi", f"inv.{field}.dst_multi"
    return "other", "inv.none"


# ---------------------------------------------------------------- dockets

_DOCKET = re.compile(r"USTR\s*[-‐-―]\s*(\d{4})\s*[-‐-―]\s*(\d{1,4})", re.I)


def normalise_dockets(raw: str | list[str] | None) -> list[str]:
    """'Docket Nos. USTR-2024-0004, USTR-2024-0005' -> ['USTR-2024-0004', 'USTR-2024-0005'], in order, unique."""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        raw = " ; ".join(str(r) for r in raw)
    out: list[str] = []
    for y, n in _DOCKET.findall(raw):
        d = f"USTR-{y}-{int(n):04d}"
        if d not in out:
            out.append(d)
    return out


def clean_text(raw: str) -> str:
    """The FR plain-text body is HTML-wrapped; strip tags and entities."""
    return html.unescape(re.sub(r"<[^>]+>", " ", raw))


# ---------------------------------------------------------------- availability

_PI_EPOCH = re.compile(r"\.pdf\?(\d{9,11})$")


def public_inspection_at(doc: dict) -> datetime | None:
    """Filing time on public inspection, read from the epoch on `public_inspection_pdf_url`.

    Checked against the public-inspection endpoint's `filed_at` on four documents (2018-17709, 2019-09681,
    2021-11863, 2024-31306): equal within a minute. Kept only if it is on or before the publication day and no
    more than 30 days earlier; otherwise None.
    """
    m = _PI_EPOCH.search(doc.get("public_inspection_pdf_url") or "")
    pub = doc.get("publication_date")
    if not m or not pub:
        return None
    at = datetime.fromtimestamp(int(m.group(1)), tz=UTC)
    pub_day = date.fromisoformat(pub)
    if not (pub_day - timedelta(days=30) <= at.date() <= pub_day):
        return None
    return at


def available_at(doc: dict) -> tuple[datetime, str]:
    """When the document became knowable: public inspection if known, else the publication day at 12:00 UTC.

    The fallback is deliberately late: the FR is online by 06:00 Eastern, which is 10:00 or 11:00 UTC.
    """
    pi = public_inspection_at(doc)
    if pi is not None:
        return pi, "public_inspection"
    d = date.fromisoformat(doc["publication_date"])
    return datetime(d.year, d.month, d.day, 12, tzinfo=UTC), "publication_date_noon_utc"


# ---------------------------------------------------------------- scheduled effective dates

_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
_MONTH = (r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|"
          r"Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?")
DATE_RX = re.compile(_MONTH + r"\s+(\d{1,2}),?\s+(\d{4})")

# A sentence about a duty taking effect...
_EFFECT = re.compile(
    r"\beffective\b|\bapplicable\b|\bappl(?:y|ies)\b|entered for consumption|\btakes? effect|\bincrease|"
    r"\bimpos|\bin effect\b|\bbegin|\bcommenc|\bsubject to (?:the )?additional|\b(?:is|are) (?:modified|amended)",
    re.I)
# ...and not about comments, hearings or submissions
_NOT_EFFECT = re.compile(r"comment|submi|hearing|rebuttal|\bdue\b|deadline|appear|testimony|written|portal|docket",
                         re.I)
# A date right after these words is a reference, a deadline or an end date, not a start
_DATE_PREFIX_SKIP = re.compile(
    r"(?:published|notice of|dated|on or before|no later than|through|until|ending|expire[sd]?|extended to|"
    r"signed|issued|announced|terminat\w*|remain in effect)\W*(?:on\W*)?$", re.I)
# ...or right before these: "the August 20, 2019 notice", "the July 6, 2018 action", "(84 FR 43304)"
_DATE_SUFFIX_SKIP = re.compile(r"^\W{0,3}(?:notice|(?:trade )?action|proclamation|determination|\(\d+ FR)", re.I)
_EXCLUSION = re.compile(r"exclu", re.I)
_SUSPEND = re.compile(r"suspend", re.I)


_DATE_NO_YEAR = re.compile(_MONTH + r"\s+\d{1,2}\b(?!,?\s*\d{4})(?!\d)")


def dates_without_year(text: str | None) -> list[str]:
    """'January 1 of the corresponding year': a schedule the extractor cannot date. Returned for the queue."""
    return [m.group(0) for m in _DATE_NO_YEAR.finditer(text or "")]


def _sentences(text: str) -> list[str]:
    t = re.sub(r"\b([ap])\.\s?m\.", r"\1m", text, flags=re.I)  # 12:01 a.m. would end a sentence
    t = re.sub(r"\bU\.S\.", "US", t)
    t = re.sub(r"\s+", " ", t)
    return [s.strip() for s in re.split(r"(?<=[.;])\s+(?=[A-Z0-9])", t) if s.strip()]


def _to_date(mon: str, day: str, year: str) -> date | None:
    try:
        return date(int(year), _MONTHS[mon[:3].lower()], int(day))
    except (KeyError, ValueError):
        return None


def extract_effective_dates(text: str | None, source: str) -> list[dict]:
    """Dates that the text says a duty or action takes effect on, each with the sentence it came from.

    Rule `date.<source>.effect_sentence`: a sentence with effect language (effective, applicable, entered for
    consumption, increase, impose...) and no comment/hearing language; every date in it except those right after
    a reference or end-date word (published, on or before, through, until, expires...) and those right before
    'notice', 'action' or an FR citation (a reference to an earlier document).
    """
    if not text:
        return []
    return [{"date": d, "span": sent[:400], "source": source, "rule": f"date.{source}.effect_sentence",
             "about_exclusion": bool(_EXCLUSION.search(sent)), "suspended": bool(_SUSPEND.search(sent))}
            for sent in _sentences(text) if _is_effect_sentence(sent)
            for d in _start_dates(sent)]


def _is_effect_sentence(sent: str) -> bool:
    return bool(_EFFECT.search(sent)) and not _NOT_EFFECT.search(sent)


def _is_reference(sent: str, m: re.Match) -> bool:
    """A date right after a reference or end-date word, or right before 'notice', 'action' or an FR citation."""
    return bool(_DATE_PREFIX_SKIP.search(sent[max(0, m.start() - 40):m.start()])
                or _DATE_SUFFIX_SKIP.search(sent[m.end():m.end() + 20]))


def _start_dates(sent: str) -> list[date]:
    """The valid dates in a sentence that are not references."""
    dates = (_to_date(*m.groups()) for m in DATE_RX.finditer(sent) if not _is_reference(sent, m))
    return [d for d in dates if d is not None]


# ---------------------------------------------------------------- tranche markers

_TRANCHE = re.compile(r"\bList(?:s)? ?[1-4]A?\b|\$\s?\d+ billion|\bTranche|\bAnnex(?:es)? [B-Z]\b|"
                      r"\bLists? 1, 2|\bList 4A\b", re.I)


def tranche_markers(*texts: str | None) -> list[str]:
    """Words suggesting the document acts on several lists or tranches (Lists 1-4A, $34/$16/$200/$300 billion)."""
    found: list[str] = []
    for t in texts:
        for m in _TRANCHE.finditer(t or ""):
            s = re.sub(r"\s+", " ", m.group(0))
            if s not in found:
                found.append(s)
    return found

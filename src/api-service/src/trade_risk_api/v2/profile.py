"""One sentence to a profile: role, home market, origins, products with HS headings, and the next order date.

Gemini, when configured, reads goods (with HS headings), origins and the order date, quoting the words each came
from; quotes are checked against the text. Without Gemini, or when the call fails, the rule-based parser in ``nl``
reads countries and role. Either way products are also matched against the products of the cases we follow
(``Store.product_index``), so "pressure washers" finds the HS heading the ITC notices give.
"""

from __future__ import annotations

import logging
import re
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from trade_risk_api import config, hs, nl
from trade_risk_api.v2.data import Store, stem, words
from trade_risk_api.vocab import COUNTRY_NAMES, normalise_country

MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DMY = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+" + _MON + r"(?:,?\s+(\d{4}))?", re.I)
_MDY = re.compile(r"\b" + _MON + r"\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?", re.I)
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_WEEKS = re.compile(r"\b(?:about|around|roughly|~)?\s*(\d{1,2})\s*(weeks?|wks?|months?)\b", re.I)
_WORD = re.compile(r"[a-z0-9]+")
log = logging.getLogger(__name__)
CODE_NAMES = {}
for _n, _c in COUNTRY_NAMES.items():
    CODE_NAMES.setdefault(_c, _n.title() if len(_n) > 3 else _n.upper())
CODE_NAMES.update({"US": "the US", "EU": "the EU", "GB": "the UK", "VN": "Vietnam", "KR": "South Korea"})


def _year_for(month: int, day: int, as_of: date) -> date:
    d = date(as_of.year, month, day)
    return d if d >= as_of else date(as_of.year + 1, month, day)


def parse_order(text: str, as_of: date) -> dict:
    """'15 Nov', 'Nov 15 2023', '2023-11-15' -> a date; 'about 10 weeks' -> a lead time. Empty dict if neither."""
    t = (text or "").strip()
    if not t:
        return {}
    try:
        if m := _ISO.search(t):
            return {"date": date(int(m[1]), int(m[2]), int(m[3])).isoformat()}
        if m := _DMY.search(t):
            mon, day = MONTHS[m[2][:3].lower()], int(m[1])
            d = date(int(m[3]), mon, day) if m[3] else _year_for(mon, day, as_of)
            return {"date": d.isoformat()}
        if m := _MDY.search(t):
            mon, day = MONTHS[m[1][:3].lower()], int(m[2])
            d = date(int(m[3]), mon, day) if m[3] else _year_for(mon, day, as_of)
            return {"date": d.isoformat()}
    except ValueError:
        return {}
    if m := _WEEKS.search(t):
        n = int(m[1])
        return {"lead_weeks": n * 4 + n // 3 if m[2].lower().startswith("month") else n}
    return {}


def _span(text: str, label: str) -> str | None:
    """The words of ``label`` as the user wrote them ("pressure washers" in "Pressure-washers"), or None."""
    ws = [stem(w) for w in _WORD.findall(label.lower())]
    if not ws:
        return None
    rx = r"\b" + r"[\s-]+".join(re.escape(w) + r"\w*" for w in ws) + r"\b"
    m = re.search(rx, text, re.I)
    return m.group(0) if m else None


def products_in(text: str, store: Store) -> list[dict]:
    """Products named in the text, from the followed cases first, then from the HS keyword table."""
    stems = [stem(w) for w in _WORD.findall(text.lower().replace("-", " "))]
    joined = " " + " ".join(stems) + " "
    found: list[dict] = []
    taken: list[tuple[str, ...]] = []
    for head, label, codes in store.product_index:
        phrase = " " + " ".join(head) + " "
        if phrase in joined and not any(set(head) <= set(t) for t in taken):
            taken.append(head)
            # named like a case we follow: match that name, not every case under the same heading
            found.append({"label": label, "hs": codes, "source": "cases", "match": "name", "from": _span(text, label)})
    for code in hs.codes_for_text(text) + hs.explicit_codes(text):
        if not any(x.startswith(code) or code.startswith(x) for p in found for x in p["hs"]):
            label = hs.label(code).split(" (")[0].lower()
            found.append({"label": label, "hs": [code], "source": "keywords",
                          "from": _span(text, label) or (f"HS {code}" if code in text else None)})
    return found


class LLMDraft(BaseModel):
    """Gemini's response schema for the v2 profile: every item quotes the words it came from."""

    class Good(BaseModel):
        phrase: str = Field(description="The words for this product exactly as written in the text")
        label: str = Field(description="A short plain-English name for the product, lower case, plural")
        hs4: str = Field(description="The 4-digit HS heading of the product")

    class Origin(BaseModel):
        phrase: str = Field(description="The country name exactly as written in the text")
        code: str = Field(description="ISO 3166-1 alpha-2 code")

    role: Literal["importer", "exporter", "both"] = "importer"
    home: str | None = Field(default=None, description="ISO alpha-2 code of the market the goods go into; null if unstated")
    goods: list[Good] = Field(default_factory=list)
    origins: list[Origin] = Field(default_factory=list, description="Countries the goods come from")
    order_phrase: str | None = Field(default=None, description="The words about the next order or lead time, exactly as written")
    order_date: str | None = Field(default=None, description="The next order date as YYYY-MM-DD, if one is stated or implied")
    lead_weeks: int | None = Field(default=None, description="The usual lead time in weeks, if stated")


DRAFT_PROMPT = """You read how a business describes what it imports, for Trade Risk Weekly, a service that warns \
importers about US anti-dumping and countervailing duty cases. Today is {today}.

Return only what the text says or clearly implies:
- goods: each product the business buys, with the words used for it (phrase, copied exactly), a short plain-English \
label, and its 4-digit HS heading. Split lists ("washers and engines") into separate goods.
- origins: each country the goods come from, with the words used (phrase, copied exactly) and the ISO alpha-2 code.
- home: the market the goods go into, or null if not stated.
- order_phrase, order_date, lead_weeks: the next order date (resolve "early March" to the first such date after \
today, the 5th for "early", 15th for "mid", 25th for "late") and/or the usual lead time in weeks. Null when absent.
Do not guess goods or countries that are not mentioned.

Text:
{text}"""


def _gemini_draft(text: str, as_of: date) -> LLMDraft | None:
    if config.gemini_backend() is None:
        return None
    key = (text, as_of)
    if key in _CACHE:
        return _CACHE[key]
    try:
        out = nl._generate(DRAFT_PROMPT.format(today=as_of.isoformat(), text=text), LLMDraft)
    except Exception as exc:  # network, quota, schema: the rules still answer
        log.warning("Gemini draft failed, using rules: %s", exc)
        return None
    if len(_CACHE) > 256:
        _CACHE.clear()
    _CACHE[key] = out
    return out


_CACHE: dict[tuple[str, date], LLMDraft] = {}


def _quoted(text: str, phrase: str | None) -> str | None:
    """The phrase if it really is in the text (Gemini is asked to copy it, but is not trusted to)."""
    if not phrase:
        return None
    i = text.lower().find(phrase.lower().strip())
    return text[i:i + len(phrase.strip())] if i >= 0 else None


def _merge_llm(text: str, llm: LLMDraft, products: list[dict]) -> list[dict]:
    """Gemini's goods, each checked against the followed cases' products; then the rules' finds it missed."""
    out: list[dict] = []
    for g in llm.goods:
        code = re.sub(r"\D", "", g.hs4)[:4]
        if len(code) != 4 or code[:2] not in hs.CHAPTERS:
            continue
        span = _quoted(text, g.phrase)
        hit = next((p for p in products if p["source"] == "cases" and span
                    and set(words(p["label"])) <= set(words(span))), None)
        if hit:
            out.append({**hit, "hs": sorted(set(hit["hs"]) | {code}), "from": hit["from"] or span})
        else:
            out.append({"label": g.label.strip().lower()[:120] or hs.label(code).lower(), "hs": [code],
                        "source": "gemini", "from": span})
    for p in products:  # what the rules found that Gemini did not
        if not any(p["label"] == o["label"] or set(p["hs"]) & set(o["hs"]) for o in out):
            out.append(p)
    return out


_ASSUMED_US = "Where the goods go was not stated, so we assumed the US."


def _read_gemini(text: str, llm: LLMDraft, products: list[dict], as_of: date) -> dict:
    home = (llm.home or "US").upper()
    origins, seen = [], set()
    for o in llm.origins:
        c = normalise_country(o.code)
        if re.fullmatch(r"[A-Z]{2}", c) and c != home and c not in seen:
            seen.add(c)
            origins.append({"code": c, "name": CODE_NAMES.get(c, c), "from": _quoted(text, o.phrase)})
    order: dict = {}
    try:
        d = date.fromisoformat(llm.order_date) if llm.order_date else None
    except ValueError:
        d = None
    if d and as_of <= d <= as_of + timedelta(days=730):
        order = {"date": d.isoformat()}
    elif llm.lead_weeks and 1 <= llm.lead_weeks <= 52:
        order = {"lead_weeks": llm.lead_weeks}
    return {"method": "gemini", "role": "importer" if llm.role in ("importer", "both") else "exporter", "home": home,
            "origins": origins, "products": _merge_llm(text, llm, products), "order": order,
            "order_from": _quoted(text, llm.order_phrase) if order else None,
            "notes": [] if llm.home else [_ASSUMED_US]}


def _read_rules(text: str, products: list[dict], as_of: date) -> dict:
    draft = nl.parse_profile_rules(text)
    for h in draft.hs_codes:
        if not any(x.startswith(h.code) or h.code.startswith(x) for p in products for x in p["hs"]):
            products.append({"label": (h.label or hs.label(h.code)).split(" (")[0].lower(), "hs": [h.code],
                             "source": "rules", "from": None})
    home = draft.home_market if draft.home_market != "other" else "US"
    spans = {code: text[a:b] for a, b, code in reversed(nl._country_mentions(text))}
    part = _order_part(text)
    order = parse_order(part, as_of)
    stated = re.search(r"\b(into|in) the (us|u\.s\.|united states)\b|\bUS\b", text, re.I)
    return {"method": "rules", "role": draft.role, "home": home, "products": products,
            "origins": [{"code": c, "name": CODE_NAMES.get(c, c), "from": spans.get(c)}
                        for c in draft.counterpart_countries if c not in (home, "other", "unknown")],
            "order": order, "order_from": part if order else None,
            "notes": [_ASSUMED_US] if home == "US" and not stated else []}


def parse(text: str, order_text: str, as_of: date, store: Store) -> dict:
    """The profile as read from the text, each item with ``from``: the words it came from, when we can point at them.

    Gemini when configured and reachable, the rule-based parser otherwise; ``method`` says which one ran."""
    products = products_in(text, store)
    llm = _gemini_draft(text, as_of)
    r = _read_gemini(text, llm, products, as_of) if llm is not None else _read_rules(text, products, as_of)
    if order_text and (o := parse_order(order_text, as_of)):  # the date field, when given, wins
        r["order"], r["order_from"] = o, order_text
    notes = r.pop("notes")
    if not r["products"]:
        notes.append("We did not recognise a product yet. Name it as you would to a supplier, or give an HS code.")
    if r["home"] != "US":
        notes.append("We follow US measures only for now, so the brief will be empty for other home markets.")
    if not r["order"]:
        notes.append("No order date understood. We will use the next 8 weeks until you add one.")
    return {**r, "raw_text": text, "notes": notes}


def _order_part(text: str) -> str:
    m = re.search(r"(next order|order(?:s|ing)? (?:on|by|in)|lead time)[^.]*", text, re.I)
    return m.group(0) if m else ""



# --- The matching profile (docs/matching/SPEC.md) -------------------------------------------------------------------


class LLMRead(BaseModel):
    """Gemini's response schema for the matching profile, from the user's side of the trade."""

    class Place(BaseModel):
        phrase: str = Field(description="The words for this country or place exactly as written in the text")
        code: str = Field(description="ISO 3166-1 alpha-2 code of the country")

    class Bought(BaseModel):
        phrase: str = Field(description="The words for this product exactly as written in the text")
        label: str = Field(description="A short plain-English name for the product, lower case, plural")
        hs4: list[str] = Field(description="The 4-digit HS headings that cover it, most likely first, at most 3")
        origins: list[LLMRead.Place] = Field(default_factory=list, description="Countries it is bought from")
        use: Literal["resale", "input"] = Field(description="input: used to make what the business sells; "
                                                            "resale: sold on as it is")

    class Sold(BaseModel):
        phrase: str = Field(description="The words for this product exactly as written in the text")
        label: str = Field(description="A short plain-English name for the product, lower case, plural")
        hs4: list[str] = Field(description="The 4-digit HS headings that cover it, most likely first, at most 3")
        markets: list[LLMRead.Place] = Field(default_factory=list, description="Countries it is sold to; the home "
                                             "country too when it is sold there")

    home: LLMRead.Place | None = Field(default=None, description="The country the business operates from; a city "
                                       "or region gives its country. Null if the text does not say")
    buys: list[Bought] = Field(default_factory=list)
    sells: list[Sold] = Field(default_factory=list)
    order_phrase: str | None = Field(default=None, description="The words about the next order or lead time, exactly as written")
    order_date: str | None = Field(default=None, description="The next order date as YYYY-MM-DD, if one is stated or implied")
    lead_weeks: int | None = Field(default=None, description="The usual lead time in weeks, if stated")


LLMRead.model_rebuild()

READ_PROMPT = """You read how a business describes its trade, for a service that tells it which trade-policy news \
and supply disruptions anywhere in the world affect it. Today is {today}. The text may be in any language.

Return, from the business's own side:
- home: the country it operates from (where it is based, makes, or sells from). A city, state or port gives its \
country.
- buys: each product it buys from abroad, with the countries it comes from, and whether it is an input (used to \
make what it sells: raw materials, parts, components, ingredients) or for resale (sold on as it is).
- sells: each product it sells, with the countries it sells to. Include the home country when it sells there \
("we make furniture in the US" sells furniture to the US). A product bought for resale and sold abroad appears in \
both lists.
- order_phrase, order_date, lead_weeks: the next order date (resolve "mid-March" to the first such date after \
today: the 5th for "early", 15th for "mid", 25th for "late") and/or the usual lead time in weeks. Null when absent.
Copy every phrase exactly from the text. Split lists into separate products. Do not add products or countries the \
text does not mention or clearly imply."""


def _codes(raw: list[str]) -> list[str]:
    out = []
    for c in raw:
        c = re.sub(r"\D", "", c)[:4]
        if len(c) == 4 and c[:2] in hs.CHAPTERS and c not in out:
            out.append(c)
    return out[:3]


def _places(text: str, places: list[LLMRead.Place]) -> tuple[list[str], dict[str, str]]:
    codes, spans = [], {}
    for p in places:
        c = normalise_country(p.code.upper())
        if re.fullmatch(r"[A-Z]{2}", c) and c not in codes:
            codes.append(c)
            if q := _quoted(text, p.phrase):
                spans[c] = q
    return codes, spans


def _role(home: str, buys: list[dict], sells: list[dict]) -> str:
    imports = any(any(c != home for c in g["from"]) or not g["from"] for g in buys)
    exports = any(any(c != home for c in g["to"]) for g in sells)
    return "both" if imports and exports else "exporter" if exports else "importer"


def _read_llm(text: str, llm: LLMRead, as_of: date) -> dict:
    notes = []
    home = normalise_country(llm.home.code.upper()) if llm.home else None
    if not home or not re.fullmatch(r"[A-Z]{2}", home):
        home = "US"
        notes.append("Where the business is based was not stated, so we assumed the US.")
    spans: dict[str, str] = {}
    if llm.home and (q := _quoted(text, llm.home.phrase)):
        spans[home] = q
    buys, sells = [], []
    for b in llm.buys:
        codes = _codes(b.hs4)
        if not codes:
            continue
        frm, sp = _places(text, b.origins)
        spans |= sp
        buys.append({"label": b.label.strip().lower()[:120], "hs": codes, "from": [c for c in frm if c != home],
                     "use": b.use, "from_text": _quoted(text, b.phrase)})
    for s in llm.sells:
        codes = _codes(s.hs4)
        if not codes:
            continue
        to, sp = _places(text, s.markets)
        spans |= sp
        sells.append({"label": s.label.strip().lower()[:120], "hs": codes, "to": to, "from_text": _quoted(text, s.phrase)})
    resold = {h for b in buys if b["use"] == "resale" for h in b["hs"]}
    # a distributor selling at home what it imports: the import lane already covers it
    sells = [s for s in sells if not (s["to"] in ([home], []) and set(s["hs"]) & resold)]
    order: dict = {}
    try:
        d = date.fromisoformat(llm.order_date) if llm.order_date else None
    except ValueError:
        d = None
    if d and as_of <= d <= as_of + timedelta(days=730):
        order = {"date": d.isoformat()}
    elif llm.lead_weeks and 1 <= llm.lead_weeks <= 52:
        order = {"lead_weeks": llm.lead_weeks}
    return {"method": "gemini", "home": home, "buys": buys, "sells": sells, "horizon": order,
            "horizon_from": _quoted(text, llm.order_phrase) if order else None, "country_spans": spans, "notes": notes}


def _read_rules_profile(text: str, as_of: date, store: Store) -> dict:
    """The rule-based fallback: countries and role from ``nl``, products from the cases and the keyword table. It
    cannot tell inputs from resale, or which partner is a supplier and which a customer, when a business does both."""
    draft = nl.parse_profile_rules(text)
    home = draft.home_market if draft.home_market not in (None, "other") else "US"
    partners = [c for c in draft.counterpart_countries if c not in (home, "other", "unknown")]
    goods = [{"label": p["label"], "hs": p["hs"], "from_text": p["from"]} for p in products_in(text, store)]
    buys = [{**g, "from": partners, "use": "resale"} for g in goods] if draft.role in ("importer", "both") else []
    sells = [{**g, "to": partners} for g in goods] if draft.role in ("exporter", "both") else []
    part = _order_part(text)
    order = parse_order(part, as_of)
    spans = {code: text[a:b] for a, b, code in reversed(nl._country_mentions(text))}
    return {"method": "rules", "home": home, "buys": buys, "sells": sells, "horizon": order,
            "horizon_from": part if order else None, "country_spans": spans, "notes": list(draft.notes)}


def _gemini_read(text: str, as_of: date) -> LLMRead | None:
    if config.gemini_backend() is None:
        return None
    key = ("read", text, as_of)
    if key in _READ_CACHE:
        return _READ_CACHE[key]
    try:
        out = nl._generate(READ_PROMPT.format(today=as_of.isoformat()) + f"\n\nText:\n{text}", LLMRead)
    except Exception as exc:  # network, quota, schema: the rules still answer
        log.warning("Gemini read failed, using rules: %s", exc)
        return None
    if len(_READ_CACHE) > 256:
        _READ_CACHE.clear()
    _READ_CACHE[key] = out
    return out


_READ_CACHE: dict[tuple, LLMRead] = {}


def read(text: str, order_text: str, as_of: date, store: Store) -> dict:
    """The matching profile read from the user's words (docs/matching/SPEC.md): home, what they buy (from where, as an
    input or for resale) and sell (to where), and the decision horizon. Every item keeps the words it came from."""
    llm = _gemini_read(text, as_of)
    r = _read_llm(text, llm, as_of) if llm is not None else _read_rules_profile(text, as_of, store)
    if order_text and (o := parse_order(order_text, as_of)):
        r["horizon"], r["horizon_from"] = o, order_text
    r["role"] = _role(r["home"], r["buys"], r["sells"])
    if not r["buys"] and not r["sells"]:
        r["notes"].append("We did not recognise a product yet. Name it as you would to a supplier, or give an HS code.")
    if not r["horizon"]:
        r["notes"].append("No order date or lead time understood. We will look 8 weeks ahead until you add one.")
    return {**r, "raw_text": text}

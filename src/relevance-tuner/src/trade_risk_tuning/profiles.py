"""Synthetic users, grounded in the stream: who they are is drawn here, and a writer model words it as a user would.

The draw (role, home market, sector, partner countries) is the ground truth; the writer only adds the goods (with HS
headings) and the user's own words. Sectors and partner countries are drawn mostly from what the events of the week
are about, so many users have something in the stream, and partly at random, so some have nothing.
"""

from __future__ import annotations

import random
from collections import Counter

from pydantic import BaseModel, Field

from trade_risk_tuning.schema import Event, Good, Profile

SECTORS = ("agri_food", "energy_fuel", "metals", "critical_minerals", "chemicals_plastics", "electronics_semis",
           "machinery", "vehicles_parts", "textiles_apparel", "toys_consumer_goods", "pharma_medical",
           "wood_furniture")
HOMES = {"US": 45, "DE": 5, "FR": 3, "NL": 3, "IT": 2, "GB": 7, "CA": 7, "IN": 7, "MX": 4, "JP": 4, "AU": 3, "BR": 3,
         "VN": 2, "CN": 3, "KR": 2}
PARTNERS = ("CN", "VN", "IN", "MX", "CA", "US", "DE", "JP", "KR", "TW", "TH", "MY", "ID", "TR", "BR", "GB", "FR", "IT",
            "BD", "PK", "ZA", "AU", "RU", "UA", "SA", "AE", "CL", "AR", "EG", "NG")
STYLES = ("one short sentence, lower case, no punctuation", "two or three plain sentences",
          "a chatty paragraph that mentions the company's size and customers",
          "slightly broken English from a non-native speaker", "a terse list: goods, countries, timing",
          "a careful paragraph that also mentions the usual lead time")
ROLES = {"importer": 60, "exporter": 25, "both": 15}


class Written(BaseModel):
    """The writer's answer."""

    goods: list[Good] = Field(description="1 to 3 goods of the business in the given sector, each with its HS-4 heading")
    text: str = Field(description="How the user describes their business, in the given style")


def pools(events: list[Event]) -> tuple[Counter, dict[str, Counter]]:
    """How often each sector appears in the events, and per sector, how often each country does."""
    sec, by = Counter(), {}
    for e in events:
        for s in e.sectors:
            if s in SECTORS:
                sec[s] += 1
                by.setdefault(s, Counter()).update(e.countries())
    return sec, by


def draw(i: int, events: list[Event], rng: random.Random, grounded: float = 0.7) -> dict:
    sec, by = pools(events)
    role = rng.choices(list(ROLES), weights=list(ROLES.values()))[0]
    home = rng.choices(list(HOMES), weights=list(HOMES.values()))[0]
    if sec and rng.random() < grounded:
        # square-root weights: a day dominated by one story (a blockade) still yields users in every busy sector
        sector = rng.choices(list(sec), weights=[n ** 0.5 for n in sec.values()])[0]
        pool = [(c, n) for c, n in by.get(sector, Counter()).most_common(15) if c != home and len(c) == 2]
    else:
        sector, pool = rng.choice(SECTORS), []
    k = rng.choice((1, 1, 2, 2, 3))
    partners: list[str] = []
    while len(partners) < k:
        if pool and rng.random() < 0.7:
            c = rng.choices([c for c, _ in pool], weights=[n for _, n in pool])[0]
        else:
            c = rng.choice(PARTNERS)
        if c != home and c not in partners:
            partners.append(c)
    return {"id": f"u{i:04d}", "role": role, "home": home, "sector": sector, "partners": partners,
            "style": rng.choice(STYLES)}


WRITER_SYSTEM = """You write realistic test users for a trade-risk alert service. Given a business's role, home \
market, sector and partner countries, invent 1 to 3 specific goods it trades in that sector (concrete products a real \
small or mid-sized firm would name, with their correct 4-digit HS heading), and write how its owner or buyer would \
describe the business when signing up, in the given style. The text must name the goods (in their own words, not HS \
codes), say whether they import, export or both, name every partner country and the home market (an informal name is \
fine: "the States", "Germany"). Do not mention tariffs, news or risks."""


def writer_prompt(d: dict) -> str:
    verb = {"importer": "imports into", "exporter": "exports from", "both": "imports into and exports from"}[d["role"]]
    return (f"The business {verb} {d['home']}. Sector: {d['sector']}. Partner countries: {', '.join(d['partners'])}. "
            f"Style: {d['style']}.")


def build(d: dict, w: dict) -> Profile:
    return Profile(id=d["id"], text=w["text"].strip(), role=d["role"], home=d["home"],
                   goods=[Good(label=g["label"].strip().lower(), hs=g["hs"][:4]) for g in w["goods"][:3]
                          if len(g["hs"]) >= 4 and g["hs"][:4].isdigit()],
                   partners=d["partners"], sectors=[d["sector"]])

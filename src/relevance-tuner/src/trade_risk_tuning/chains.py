"""Users placed one step away from an event, to teach the student the indirect cases it misses.

Round 1 showed indirect is the hard class: about 4% of the teacher's labels, so the student saw few and mostly folded
them into direct or none. Here a writer model is given one event of a training day and one chain from the guideline
(an input, transshipment, retaliation or a deal, a general measure on the route) and invents a business that the chain
would reach. Some users are drawn as third-country cases instead, the boundary the guideline puts at none.

The writer only proposes the user. The teacher labels the pair like any other, so a user the writer meant as indirect
may well be direct or none: those answers teach the boundary too. Only training days are used, so the test set of the
first round stays as it was and the two rounds compare like for like.
"""

from __future__ import annotations

import random

from pydantic import BaseModel, Field

from trade_risk_tuning.events import render
from trade_risk_tuning.profiles import STYLES
from trade_risk_tuning.schema import Event, Good, Pair, Profile

CHAINS = {
    "input": "the event's goods are an input of the user's goods (their goods are made from them, or need them), and "
             "the user trades their own goods, not the event's goods",
    "transshipment": "the user trades the same goods as the event, but from or to a neighbouring origin the measure "
                     "does not name, so trade may shift towards or away from their route",
    "retaliation_or_deal": "the event is a dispute, retaliation or trade deal between the user's home market and a "
                           "partner, and the user's goods are in a sector it touches without being named exactly",
    "general_measure": "the event is a general measure or a disruption on the user's route (a universal tariff, a "
                       "customs change, a port strike in their home market), and the user's goods are not named",
    "third_country": "the event is a measure between two countries neither of which is the user's home market, and "
                     "the user buys the event's goods or similar ones from one of those countries",
}
INDIRECT = ("input", "transshipment", "retaliation_or_deal", "general_measure")


class ChainUser(BaseModel):
    """The writer's answer."""

    role: str = Field(description="importer, exporter or both")
    home: str = Field(description="ISO alpha-2 code of the home market")
    partners: list[str] = Field(description="1 to 3 ISO alpha-2 codes of the countries they buy from or sell to")
    goods: list[Good] = Field(description="1 to 3 goods of the business, each with its 4-digit HS heading")
    text: str = Field(description="How the user describes their business, in the given style")


SYSTEM = """You write realistic test users for a trade-risk alert service. You are given one news event and a chain. \
Invent a small or mid-sized business that the event would reach through that chain, not directly: it must not trade \
the event's exact goods on the event's exact route. Give its role, home market, 1 to 3 partner countries and 1 to 3 \
concrete goods with correct 4-digit HS headings, and write how its owner or buyer would describe the business when \
signing up, in the given style. The text names the goods in their own words, says whether they import, export or \
both, and names every partner country and the home market. It does not mention the event, tariffs, news or risks."""


def eligible(events: list[Event], days: set[str]) -> list[Event]:
    """Events of the given days with enough tags to build a chain on: countries, and goods or a disruption."""
    return [e for e in events if e.day in days and e.countries()
            and (e.products or e.hs_codes or e.category == "disruption")]


def draws(events: list[Event], rng: random.Random, third_share: float = 0.3) -> list[dict]:
    """Two indirect chains per event, and a third-country user for a share of them."""
    out = []
    for e in events:
        chosen = rng.sample(INDIRECT, 2)
        if rng.random() < third_share and e.category == "policy":
            chosen.append("third_country")
        for c in chosen:
            out.append({"id": f"c{len(out):05d}", "event_id": e.id, "chain": c, "style": rng.choice(STYLES)})
    return out


def prompt(d: dict, e: Event) -> str:
    return f"EVENT\n{render(e)}\n\nCHAIN: {d['chain']}: {CHAINS[d['chain']]}\n\nStyle: {d['style']}. [{d['id']}]"


def build(d: dict, w: dict) -> Profile | None:
    role = w["role"].strip().lower()
    home = w["home"].strip().upper()
    partners = [c.strip().upper() for c in w["partners"] if len(c.strip()) == 2 and c.strip().upper() != home][:3]
    goods = [Good(label=g["label"].strip().lower(), hs=g["hs"][:4]) for g in w["goods"][:3]
             if len(g["hs"]) >= 4 and g["hs"][:4].isdigit()]
    if role not in ("importer", "exporter", "both") or len(home) != 2 or not partners or not goods:
        return None
    return Profile(id=d["id"], text=w["text"].strip(), role=role, home=home, goods=goods, partners=partners)


def pair(p: Profile, d: dict) -> Pair:
    return Pair(id=f"{p.id}:{d['event_id']}", profile_id=p.id, event_id=d["event_id"], reason=f"chain_{d['chain']}")

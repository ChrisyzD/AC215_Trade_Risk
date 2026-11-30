"""Recall: which stories touch which of a user's lanes, in which direction (docs/matching/SPEC.md).

A user is a set of lanes, (goods, origin -> destination, side). A policy story touches a lane when its goods match and
the direction holds: who implements the measure, who it hits, and on which side of the user's trade. A disruption
touches a lane when it happens at one of the lane's ends, or on a chokepoint the lane's sea route passes. No model
call: this is the cheap step before the tuned relevance model, and its reason is shown to the user.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from trade_risk_api import hs
from trade_risk_api.v2.data import EU, words

Side = Literal["buy", "sell", "compete"]
GOODS_RANK = {"hs4": 0, "words": 1, "hs2": 2, "sector": 3, "all_goods": 4}
STRONG = {"hs4", "words", "hs2"}
IMPORT_SIDE = {"import_barrier", "trade_defence", "sps_tbt", "localisation_requirement", "other", "unknown", None}
OWN_SIDE = {"export_barrier", "subsidy", "export_promotion"}


@dataclass(frozen=True)
class Good:
    label: str
    hs: tuple[str, ...] = ()
    use: Literal["resale", "input", ""] = ""

    @property
    def sectors(self) -> set[str]:
        return {hs.sector_of(h) for h in self.hs} - {"other", "all_goods"}


@dataclass(frozen=True)
class Lane:
    good: Good
    origin: str | None    # None: from anywhere (the user's competitors, for `compete`)
    dest: str | None      # None: to markets not stated
    side: Side


@dataclass
class Profile:
    home: str
    lanes: list[Lane]
    text: str = ""
    role: str = "importer"
    horizon_days: int = 56   # the decision window: lead time or days to the next order; 8 weeks when not stated

    @classmethod
    def from_read(cls, r: dict) -> Profile:
        """`profile.read`'s output: buys are lanes into home; a product sold at home competes with imports of it."""
        home, lanes = r["home"], []
        for b in r["buys"]:
            g = Good(b["label"], tuple(b["hs"]), b.get("use", ""))
            lanes += [Lane(g, c, home, "buy") for c in b["from"] or [None]]
        bought = {b["label"] for b in r["buys"]}
        for x in r["sells"]:
            g = Good(x["label"], tuple(x["hs"]))
            for m in x["to"] or [None]:
                if m == home:
                    # sold at home: it competes with imports, unless the user imports it themselves (a distributor
                    # reselling what they buy abroad is on the importer's side of a duty, not the home producer's)
                    if x["label"] not in bought:
                        lanes.append(Lane(g, None, home, "compete"))
                else:
                    lanes.append(Lane(g, home, m, "sell"))
        return cls(home=home, lanes=lanes, text=r.get("raw_text", ""), role=r["role"],
                   horizon_days=horizon_days(r.get("horizon") or {}))

    @classmethod
    def from_parts(cls, role: str, home: str, partners: list[str], goods: list[tuple[str, list[str]]],
                   text: str = "") -> Profile:
        """A profile without directions per good (the measure app's, the tuner's): partners are where an importer
        buys and where an exporter sells."""
        return cls.from_read({
            "home": home, "role": role, "raw_text": text,
            "buys": [{"label": g, "hs": h, "from": partners, "use": "resale"} for g, h in goods] if role != "exporter" else [],
            "sells": [{"label": g, "hs": h, "to": partners or [None]} for g, h in goods] if role != "importer" else []})

    def partners(self) -> list[str]:
        out: list[str] = []
        for lane in self.lanes:
            for c in (lane.origin, lane.dest):
                if c and c != self.home and c not in out:
                    out.append(c)
        return out

    def goods(self) -> list[Good]:
        out: list[Good] = []
        for lane in self.lanes:
            if lane.good.label not in [g.label for g in out]:
                out.append(lane.good)
        return out

    @classmethod
    def from_tuner(cls, p: dict) -> Profile:
        """A relevance-tuner user."""
        return cls.from_parts(p["role"], p["home"], p["partners"],
                              [(g["label"], [g["hs"]] if g.get("hs") else []) for g in p["goods"]], p.get("text", ""))


@dataclass
class Hit:
    lane: Lane
    relevance: Literal["direct", "indirect"]
    channel: str          # landed_cost, supply, market_access, competitor, protection, own_government, compliance,
    #                       substitution, diversion, route, local_disruption, commodity
    goods: str | None     # how the goods matched (GOODS_RANK), None for a route disruption
    sign: str = ""        # what it does to the user: cost_up, cost_down, supply_cut, harder_to_sell, ...
    reason: str = field(default="", compare=False)

    def rank(self) -> tuple:
        return (self.relevance != "direct", GOODS_RANK.get(self.goods or "", 5))

    def public(self) -> dict:
        lane = self.lane
        return {"relevance": self.relevance, "channel": self.channel, "sign": self.sign, "goods": self.goods,
                "reason": self.reason, "lane": {"good": lane.good.label, "use": lane.good.use, "origin": lane.origin,
                                                "dest": lane.dest, "side": lane.side}}


def horizon_days(h: dict, today: date | None = None) -> int:
    """Days the user's decision looks ahead: the lead time, or the days to the next order; 8 weeks otherwise."""
    if h.get("lead_weeks"):
        return int(h["lead_weeks"]) * 7
    if h.get("date"):
        try:
            return max(1, (date.fromisoformat(h["date"]) - (today or date.today())).days)
        except ValueError:
            pass
    return 56


# --- goods ----------------------------------------------------------------------------------------------------------

def goods_match(g: Good, s: dict) -> str | None:
    """How a story's goods match one of the user's: HS-4, the product's words, HS-2 chapter, sector, all goods."""
    codes = s.get("hs_codes") or []
    if any(c[:4] == h[:4] for c in codes if len(c) >= 4 for h in g.hs):
        return "hs4"
    gw = set(words(g.label))
    if gw and gw <= set(words(s.get("products") or "")):
        return "words"
    if any(c[:2] == h[:2] for c in codes for h in g.hs):
        return "hs2"
    sectors = set(s.get("sectors") or [])
    if g.sectors & sectors:
        return "sector"
    if "all_goods" in sectors:
        return "all_goods"
    return None


# --- countries ------------------------------------------------------------------------------------------------------

def _in(code: str | None, group: set[str]) -> bool:
    """Is a country in a group of codes, the EU standing for its members and a member for the EU."""
    if code is None:
        return False
    return code in group or (code in EU and "EU" in group) or (code == "EU" and bool(group & EU))


def _others(group: set[str], *mine: str | None) -> bool:
    return any(not any(_in(c, {m}) or _in(m, {c}) for m in mine if m) for c in group - {"ALL"})


# --- policy ---------------------------------------------------------------------------------------------------------

def _sign(direction: str | None, restrictive: str, liberalising: str) -> str:
    return {"restrictive": restrictive, "liberalising": liberalising}.get(direction or "", "changes")


def policy_hit(lane: Lane, s: dict) -> Hit | None:
    gm = goods_match(lane.good, s)
    if gm is None:
        return None
    imp, aff = set(s.get("implementers") or []), set(s.get("affected") or [])
    instr, d = s.get("instrument"), s.get("direction")
    every = "ALL" in aff or (not aff and gm != "all_goods")   # no named target: any but an all-goods match counts
    o, h, m = lane.origin, lane.dest, lane.dest
    g = lane.good.label

    def hit(rel: str, channel: str, sign: str, why: str) -> Hit:
        return Hit(lane, rel, channel, gm, sign, why)  # type: ignore[arg-type]

    if instr == "sanctions" and (_in(o, imp | aff) or _in(h, imp | aff)):
        return hit("direct" if _in(o, aff) or _in(h, aff) else "indirect", "compliance", "screening",
                   f"sanctions involving {o or h}")
    if instr == "trade_agreement" and o and h and _in(o, imp | aff) and _in(h, imp | aff):
        return hit("direct", "landed_cost" if lane.side == "buy" else "market_access",
                   _sign(d, "cost_up", "cost_down"), f"a trade deal between {o} and {h}")
    if lane.side == "buy":   # goods g from o into the user's home h
        if _in(h, imp) and instr in IMPORT_SIDE and (_in(o, aff) or every):
            return hit("direct", "landed_cost", _sign(d, "cost_up", "cost_down"),
                       f"{h} on {g} from {o or 'all origins'}")
        if o and _in(o, imp) and instr == "export_barrier":
            return hit("direct", "supply", _sign(d, "supply_cut", "supply_eases"), f"{o} restricts exports of {g}")
        if _in(h, imp) and instr in IMPORT_SIDE and _others(aff, o, h):
            return hit("indirect", "substitution", "relative_price", f"{h} on {g} from other origins")
        if o and _in(o, aff) and not _in(h, imp) and imp:
            return hit("indirect", "diversion", "prices_and_follow_on", f"{', '.join(sorted(imp))} on {g} from {o}")
    if lane.side == "sell":  # goods g from the user's home o to market m
        if m and _in(m, imp) and instr in IMPORT_SIDE and (_in(o, aff) or every):
            return hit("direct", "market_access", _sign(d, "harder_to_sell", "easier_to_sell"),
                       f"{m} on {g} from {o}")
        if m and _in(m, imp) and instr in IMPORT_SIDE and _others(aff, o, m):
            return hit("indirect", "competitor", _sign(d, "rivals_hit", "rivals_helped"), f"{m} on rival {g}")
        if _in(o, imp) and instr in OWN_SIDE:
            return hit("direct", "own_government", _sign(d, "harder_to_sell", "support"), f"{o} on exports of {g}")
    if lane.side == "compete" and _in(h, imp) and instr in IMPORT_SIDE:
        return hit("direct", "protection", _sign(d, "rivals_hit", "rivals_helped"), f"{h} on imports of {g}")
    if gm in STRONG and instr == "export_barrier":
        return hit("indirect", "market_supply", _sign(d, "tighter_supply", "more_supply"),
                   f"{', '.join(sorted(imp)) or 'a country'} restricts exports of {g}")
    if gm in STRONG and any(_in(c, imp | aff) for c in (o, h)):
        return hit("indirect", "same_goods", "relative_price", f"a measure on {g} involving {o if _in(o, imp | aff) else h}")
    return None


# --- disruptions ----------------------------------------------------------------------------------------------------

_R = {
    "EAS": "CN HK MO TW JP KR KP MN", "SEA": "VN TH MY SG ID PH KH LA MM BN TL",
    "SAS": "IN PK BD LK NP BT MV AF", "GULF": "AE QA KW BH IR IQ OM SA",
    "RED": "SD ER DJ YE JO SO", "EAF": "KE TZ MZ ET MG MU UG RW",
    "EUR": "EU GB NO CH IS TR MA DZ TN LY EG IL LB SY RS BA AL MK ME XK UA RU BY MD GE",
    "NAM": "US CA MX", "OCE": "AU NZ PG FJ",
}
REGION = {c: r for r, cs in _R.items() for c in cs.split()} | {c: "EUR" for c in EU}
BLACK_SEA = {"UA", "RU", "GE", "RO", "BG", "MD"}
_ASIA = {"EAS", "SEA", "SAS"}


def chokepoints(a: str | None, b: str | None) -> set[str]:
    """The chokepoints a sea route between two countries usually passes. Coarse on purpose: regions, not ports."""
    if not a or not b or a == b:
        return set()
    ra, rb = REGION.get(a, "OTHER"), REGION.get(b, "OTHER")
    out = set()
    if (ra == "GULF") != (rb == "GULF"):
        out.add("hormuz")
    if (a in BLACK_SEA) != (b in BLACK_SEA):
        out.add("black_sea")
    pair = {ra, rb}
    if pair & (_ASIA | {"GULF", "EAF", "RED"}) and "EUR" in pair:
        out |= {"red_sea_bab_el_mandeb", "suez"}
    if "EAS" in pair and pair & {"SAS", "GULF", "EUR", "EAF", "RED"}:
        out.add("malacca")
    if "NAM" in pair and pair & _ASIA:
        out.add("panama")
        if pair & {"SEA", "SAS"}:
            out |= {"red_sea_bab_el_mandeb", "suez"}
    if "NAM" in pair and "GULF" in pair:
        out |= {"red_sea_bab_el_mandeb", "suez"}
    return out


def disruption_hit(lane: Lane, s: dict) -> Hit | None:
    gm = goods_match(lane.good, s)
    ends = {c for c in (lane.origin, lane.dest) if c}
    where = set(s.get("disruption_countries") or []) | set(s.get("implementers") or [])
    cp = s.get("chokepoint")
    if cp and cp not in ("none", "other") and cp in chokepoints(lane.origin, lane.dest):
        return Hit(lane, "direct", "route", gm, "delay_and_freight",
                   f"{cp} is on the sea route {lane.origin} to {lane.dest}")
    if any(_in(c, where) for c in ends):
        rel = "direct" if gm in STRONG or gm == "sector" else "indirect"
        return Hit(lane, rel, "local_disruption", gm, "delay", f"at {', '.join(sorted(where))}")  # type: ignore[arg-type]
    if gm in STRONG or (gm == "sector" and not where):
        return Hit(lane, "indirect", "commodity", gm, "price", f"a disruption to {lane.good.label} supply")
    return None


def hits(p: Profile, s: dict) -> list[Hit]:
    """Every lane of the user the story touches, strongest first, one per good and route."""
    f = disruption_hit if s.get("category") == "disruption" else policy_hit
    out, seen = [], set()
    for h in sorted((h for lane in p.lanes if (h := f(lane, s))), key=Hit.rank):
        k = (h.lane.good.label, h.lane.origin, h.lane.dest)
        if k not in seen:
            seen.add(k)
            out.append(h)
    return out


def recall(p: Profile, s: dict) -> Hit | None:
    """The strongest way the story touches the user, or None: direct before indirect, then the closest goods match."""
    f = disruption_hit if s.get("category") == "disruption" else policy_hit
    hits = [h for lane in p.lanes if (h := f(lane, s))]
    return min(hits, key=Hit.rank) if hits else None

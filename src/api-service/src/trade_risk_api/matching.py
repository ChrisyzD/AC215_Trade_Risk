"""Which events matter to a profile, and how much.

Two steps. A hard geography gate decides whether the measure touches the user's trade at all
and from which side. A soft product score then ranks or excludes on products.
"""

from trade_risk_api import hs
from trade_risk_api.actions import EITHER_SIDE, EXPORT_SIDE, IMPORT_SIDE
from trade_risk_api.models import Event, Match, ProfileFields
from trade_risk_api.vocab import LABELS, as_implementer

RELEVANCE_WEIGHT = {"direct": 1.0, "indirect": 0.6}
SEVERITY_WEIGHT = {"high": 1.0, "medium": 0.7, "low": 0.4}
PRODUCT_SCORE = {"hs": 1.0, "sector": 0.8, "all_products": 0.7, "undetermined": 0.3}
WEAK_SECTORS = frozenset({"other", "all_goods"})


def _name(code: str) -> str:
    return LABELS["country"].get(code, code)


def _touches(markets: list[str], codes: set[str]) -> bool:
    """Does the measure reach these countries? Empty or unknown affected markets count as yes,
    and so does a profile that names no countries."""
    if not codes or not markets or "unknown" in markets:
        return True
    return bool(set(markets) & codes)


def geography(profile: ProfileFields, e: Event) -> tuple[str, str, list[str]] | None:
    """(relevance, side, reasons) or None when the measure does not touch the user's trade."""
    home = profile.home_market
    partners = {as_implementer(c) for c in profile.counterpart_countries}
    ig, impl, affected = e.instrument_group, e.implementer, e.affected_markets
    found: list[tuple[str, str, list[str]]] = []

    if profile.role in ("importer", "both"):
        if impl == home and ig in IMPORT_SIDE | EITHER_SIDE and _touches(affected, partners):
            hit = sorted(set(affected) & partners)
            why = [f"{_name(impl)} is your home market"]
            why.append(f"covers goods from {', '.join(_name(c) for c in hit)}" if hit else "covers your suppliers' goods")
            found.append(("direct", "import", why))
        elif impl in partners and ig in EXPORT_SIDE | EITHER_SIDE and _touches(affected, {home}):
            found.append(("indirect", "import", [f"{_name(impl)} is one of your supplier countries",
                                                 "changes what leaves that country"]))
    if profile.role in ("exporter", "both"):
        if impl in partners and ig in IMPORT_SIDE | EITHER_SIDE and _touches(affected, {home}):
            found.append(("direct", "export", [f"{_name(impl)} is one of your customer markets",
                                               f"covers goods from {_name(home)}"]))
        elif impl == home and ig in EXPORT_SIDE | EITHER_SIDE and _touches(affected, partners):
            found.append(("indirect", "export", [f"{_name(impl)} is your home market",
                                                 "changes what you can ship out"]))
    if not found:
        return None
    found.sort(key=lambda f: f[0] != "direct")  # direct wins
    return found[0]


def product(profile: ProfileFields, e: Event) -> tuple[str, list[str]] | None:
    """(product_match, reasons) or None when the products clearly differ."""
    mine = [c.code for c in profile.hs_codes]
    if e.product_scope == "all_products":
        return "all_products", ["applies to all goods"]
    if mine and e.hs_codes:
        pairs = hs.overlap(mine, e.hs_codes)
        if pairs:
            a, _ = pairs[0]
            return "hs", [f"covers HS {a} ({hs.label(a)})"]
        return None
    my_sectors = set(profile.sectors) - WEAK_SECTORS
    ev_sectors = set(e.sectors) - WEAK_SECTORS
    if my_sectors and ev_sectors:
        both = sorted(my_sectors & ev_sectors)
        if both:
            return "sector", [f"same sector: {LABELS['sector'][both[0]].lower()}"]
        return None
    return "undetermined", ["products not identified in the sources"]


def match(profile: ProfileFields, e: Event) -> Match | None:
    geo = geography(profile, e)
    if geo is None:
        return None
    prod = product(profile, e)
    if prod is None:
        return None
    relevance, side, geo_why = geo
    kind, prod_why = prod
    v = e.latest
    p = 1.0 if v.stage == "in_force" else v.prob_in_force_within_8w
    score = PRODUCT_SCORE[kind] * RELEVANCE_WEIGHT[relevance] * SEVERITY_WEIGHT[v.severity] * (0.4 + 0.6 * p)
    return Match(score=round(score, 4), relevance=relevance, side=side, product_match=kind,
                 reasons=geo_why + prod_why)


def rank(profile: ProfileFields, events: list[Event]) -> list[tuple[Event, Match]]:
    hits = [(e, m) for e in events if (m := match(profile, e)) is not None]
    return sorted(hits, key=lambda em: (-em[1].score, -em[0].last_updated.toordinal(), em[0].event_id))

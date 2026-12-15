"""v2_scope: the frozen question set behind the 0.97 recall result (docs/archive/jev-preprocessing/README.md).

Copied verbatim from src/data-collector/dev/jev_v2_scope.py (which pulled instrument and stage from
gold_jev_variants.py and evidence from jev_preprocess.py). Do not edit: it is the baseline every other set is
compared with. Copy template.py to try your own questions.
"""

from typesafe_sdk import Choice, Noul

NAME = "v2_scope"
AUTHOR = "Yizhe"
DESCRIPTION = "Frozen baseline: category (policy/disruption/none) + trade_effect decide; 5 tag questions."
INPUTS = ("title", "source", "url_words", "locations", "organizations", "date")

QUESTIONS = {
    "category": Choice(
        instructions=(
            "Could this story change the cost, timing, legality or availability of goods or commodities "
            "traded across borders, for anyone in the world? If so, which kind of story is it?"
        ),
        criteria={
            "policy": (
                "A specific government trade-policy measure by ANY country, in any direction, or a "
                "concrete development in one: a threat, proposal, investigation, decision, a measure "
                "taking effect, its suspension, waiver or removal, a court ruling, a trade negotiation or"
                " deal, or reactions to and effects of a named measure (e.g. criticism of a deal, firms "
                "hit by tariffs). Covers tariffs, duties, import or export bans, quotas, licences, export"
                " controls, anti-dumping, trade deals, de minimis and customs rules, and sanctions that "
                "restrict trade in goods (embargoes, oil or diesel bans or waivers, secondary tariffs). "
                "Includes trade-related subsidies, local-content rules, and leader summits or talks "
                "between trading partners where tariffs or a trade deal are discussed (including analysis"
                " of what such a summit means for trade). Not: a single firm's sanctions-enforcement "
                "case, port or factory investment deals, EU-membership politics."
            ),
            "disruption": (
                "No trade measure, but an event that affects the physical or commercial flow of traded "
                "goods: closures, attacks or congestion at ports, canals or shipping lanes (Hormuz, Red "
                "Sea, Suez, Panama); attacks on ships, tankers, pipelines or refineries; port, rail, "
                "logistics or factory strikes; natural disasters, fires or accidents that hit production "
                "or transport of traded goods; shortages of traded inputs; a major producer halting "
                "output or exports; sharp commodity or freight price moves explained by a supply event. "
                "Military strikes count only when they hit ships, ports, pipelines, refineries, energy "
                "plants or trade routes, or threaten a shipping lane."
            ),
            "none": (
                "Neither: general macro or markets (inflation, interest rates, stocks, earnings) with no "
                "specific supply event or measure; purely domestic news; sports trades; sanctions that "
                "only list people or firms; enforcement cases against single firms; military attacks or "
                "threats not aimed at trade infrastructure; war or diplomacy with no effect on goods "
                "flows; port, shipping or factory investments, leases and growth plans; EU-membership "
                "politics; trade mentioned in passing."
            ),
        },
    ),
    "trade_effect": Noul(
        instructions=(
            "This story reports something that could plausibly change the cost, timing, legality or "
            "availability of goods traded across borders (for importers, exporters or buyers anywhere). "
            "False for general markets and macro news, purely domestic events, sports, and listings of "
            "sanctioned people."
        ),
    ),
    "sector": Choice(
        instructions="Which product sector is most affected?",
        criteria={
            "agri_food": "Food, crops, livestock, fish, fertiliser inputs sold as farm goods, beverages.",
            "energy_fuel": (
                "Crude oil, refined fuels (diesel, petrol, jet fuel), natural gas, LNG, coal, "
                "electricity."
            ),
            "metals": "Steel, aluminium, copper, iron ore, scrap and other base metals.",
            "critical_minerals": "Rare earths, lithium, cobalt, nickel, graphite, gallium, germanium, magnets.",
            "chemicals_plastics": "Chemicals, plastics and resins, fertilisers, rubber.",
            "electronics_semis": "Semiconductors, chips, chip tools, electronics, batteries, solar panels.",
            "machinery": "Industrial machinery and equipment, aircraft and parts.",
            "vehicles_parts": "Cars, trucks, EVs and auto parts.",
            "textiles_apparel": "Textiles, clothing, footwear.",
            "toys_consumer_goods": "Toys, household and consumer goods, small e-commerce parcels.",
            "pharma_medical": "Medicines, active ingredients, medical devices.",
            "wood_furniture": "Timber, lumber, furniture, paper.",
            "all_goods": (
                "Broad: all goods, a whole country's imports or exports, a shipping lane or port handling"
                " all cargo."
            ),
            "other": "Another sector, or no goods involved.",
        },
    ),
    "affected": Choice(
        instructions="Who is hurt or helped first by this story?",
        criteria={
            "importers": "Buyers of the goods: importers, manufacturers needing the input, consumers.",
            "exporters": "Sellers of the goods: exporters, producers selling abroad.",
            "both": "Both sides are clearly affected (e.g. a shipping lane closure, a bilateral tariff war).",
            "unclear": "Cannot tell, or the story is not about traded goods.",
        },
    ),
    "instrument": Choice(
        instructions="Which kind of trade measure is it?",
        criteria={
            "import_barrier": "Tariffs, import bans, quotas, licences, de minimis rules.",
            "export_barrier": "Export bans, taxes, quotas or export controls.",
            "trade_defence": "Anti-dumping, countervailing duties, safeguards.",
            "sanctions": "Trade-related sanctions or embargoes, including waivers of them.",
            "trade_agreement": "A trade deal or negotiation.",
            "subsidy_or_localisation": "Trade-related subsidies or local-content rules.",
            "other_measure": "Another trade measure, e.g. customs or rules of origin.",
            "none": "No trade measure.",
        },
    ),
    "stage": Choice(
        instructions=(
            "What stage is the measure at? For a reaction to or effect of a measure, use that measure's "
            "stage."
        ),
        criteria={
            "rumor": "Floated, threatened or speculated.",
            "proposal": "Formally proposed, under consultation, investigation opened, negotiation ongoing.",
            "passed": "Decided, signed or announced with a future start date.",
            "in_force": "Already applying.",
            "suspended_or_lifted": "Waived, paused, delayed, removed or struck down.",
            "not_applicable": "No trade measure.",
        },
    ),
    "evidence": Choice(
        instructions="What does the article mainly add about the measure? Pick the article's main contribution.",
        criteria={
            "signal": (
                "A concrete forward-looking step or threat: a proposal, a bill introduced, a formal "
                "letter or demand, an investigation opened, negotiations under way, a vote or court date "
                "ahead, an official saying a decision is coming. A government or official stating what it"
                " will do next is a signal."
            ),
            "decision": (
                "A new official status fact reported as news: the measure was decided, signed, announced,"
                " took effect, was suspended, waived or struck down."
            ),
            "effect_report": (
                "The measure already applies and the article reports what it is doing: prices, layoffs, "
                "trade flows, firms or farmers hit, market moves attributed to it. Reactions of affected "
                "firms, farmers, consumers or markets to a measure that already applies are "
                "effect_report, not commentary."
            ),
            "commentary": (
                "Opinion, analysis, explainers or interviews by commentators about a measure that is "
                "already known, with no new step and no reported effect. Politicians criticising a "
                "measure without a concrete step (no bill, letter or vote) is commentary."
            ),
        },
    ),
}


def score(a: dict) -> float:
    """P(relevant). Kept if >= threshold. Same as the frozen rule: P(category != none) >= t OR trade_effect >= t."""
    p_rel = 1 - a["category"]["probabilities"].get("none", 0.0)
    return max(p_rel, a["trade_effect"]["noul"])


def tags(a: dict) -> dict:
    return {k: a[k]["choice"] for k in ("category", "sector", "affected", "instrument", "stage", "evidence")}

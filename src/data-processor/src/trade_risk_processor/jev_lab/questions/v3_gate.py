"""v3_gate: v2_scope's seven questions plus one gating Noul, `goods_flow`: does the article name a specific, current
effect on cross-border goods (a measure with its instrument and goods or partner, or a supply event with its asset
and goods)? Scored as the mean of 1 - P(none), P(trade_effect) and the gate.

Targets what v2's category lets through as disruption or policy without a goods flow: storm and disaster forecasts
and tracking, strikes on military targets, passenger airports and power grids, domestic-only rules, company news,
enforcement; and the same kinds among the borderline articles. A purchase or import halt by a government, state
buyer or major importer counts as true even when no legal instrument is named. Criteria follow the TypeSafe guide:
true and false described with the same fields, examples as kinds of story, not events or places.
"""

from typesafe_sdk import Noul, NoulCriteria

from trade_risk_processor.jev_lab.questions import v2_scope as v2

NAME = "v3_gate"
AUTHOR = "Haolin"
DESCRIPTION = "v2_scope + a 'named goods-flow effect' gate Noul; score = mean(1 - P(none), P(trade_effect), gate)."
INPUTS = v2.INPUTS

GOODS_FLOW = Noul(
    instructions=(
        "Does the article report a specific, current effect on the cross-border flow of goods: a named trade measure "
        "(an instrument and the goods or trading partner it applies to) or a named supply or transport event (an "
        "asset and the goods it carries or makes)?"
    ),
    criteria=NoulCriteria(
        true={
            "what": "A named measure on imports or exports at any stage from threat to removal; a government, state "
                    "buyer or major importer halting, suspending or resuming its purchases or imports of a named "
                    "commodity, even with no legal instrument named; or a named event that has already stopped, cut "
                    "or rerouted traded goods or a named input to them.",
            "examples": [
                "a tariff, ban, quota, licence, export control or goods sanction on named goods or a named partner",
                "a government, state buyer or major importer stopping or resuming purchases or imports of a commodity",
                "a trade deal or negotiation over named goods or between named partners",
                "a port, canal, strait, pipeline, refinery, mine or plant stopped, damaged or blocked",
                "a ship or its cargo attacked, seized or stuck",
                "a harvest or output loss already reported by producers or buyers",
                "firms, farmers or prices reacting to a named measure or event",
            ],
        },
        false={
            "what": "No measure and no current event on goods: the article forecasts, warns, comments, reports prices "
                    "or statistics, covers a rule that stays inside one country, or covers people, firms, politics or "
                    "conflict with no goods named.",
            "examples": [
                "a storm, drought or outbreak forecast or warning with no damage to production or transport reported",
                "an attack or strike on military targets, passenger airports, power grids or cities with no goods named",
                "a price, market or exchange-rate move with no supply event or measure behind it",
                "a rule on domestic sale, use or safety with no import or export side",
                "a company's deal, earnings, investment or expansion",
                "enforcement, arrests or sanctions against named people or a single firm",
                "a summit, intention, pledge, opinion or analysis with no measure",
            ],
        },
    ),
)

QUESTIONS = {**v2.QUESTIONS, "goods_flow": GOODS_FLOW}


def score(a: dict) -> float:
    p_rel = 1 - a["category"]["probabilities"].get("none", 0.0)
    return (p_rel + a["trade_effect"]["noul"] + a["goods_flow"]["noul"]) / 3


def tags(a: dict) -> dict:
    return v2.tags(a) | {"goods_flow": "yes" if a["goods_flow"]["noul"] >= 0.5 else "no"}

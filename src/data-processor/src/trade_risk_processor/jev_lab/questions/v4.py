"""v4: the last question-set iteration before the design freeze. Built on the design week 20261005 only.

Three changes against v3, every criterion structured as the TypeSafe guide suggests (same fields per option, examples
are kinds of story, never a named event or place):

1. `trade_effect` gets structured true / false criteria. Its false examples name the kinds of none that v3's
   trade_effect let through at 0.55-0.85 on 10/05: currency, gold, bond and macro moves; company news; trade statistics
   and forecasts with nothing behind them; attacks on cities, bases and grids, and airport attacks told only through
   casualties or condemnation; ground fighting and diplomacy; customs seizures and criminal cases; sanctions or
   screening aimed at people or one deal; domestic rules (travellers' luggage, licensing, planning, courts); disease
   and weather reports; one local farm or plant; services, visas and capital flows; opinion, plans and projects.
   Its true examples keep what the labels count: an airport, port or crossing closed or its operations suspended,
   reports on the crew of an attacked ship, a fire at a plant that supplies traded goods, effects of a named measure.
2. The `background` option of the four-way `category` covers analysis, statistics and forecasts only when no named
   measure and no current supply event is behind them. v3_background put effect reports of current events there
   (exports back to pre-war levels, a shortage expected to last for years, imports doubling under a deal). Policy now
   also covers government programmes that secure supply of traded goods (reserve releases, critical-material project
   lists); disruption covers airport, rail and border closures and an attacked ship's crew.
3. `goods_flow` from v3_gate, verbatim, so the score has the form that worked best on 10/05 (v3_gate_half).

The tag questions (sector, affected, instrument, stage, evidence) are v2_scope's, verbatim.

score = mean of (P(policy) + P(disruption) + P(trade_effect)) / 2 and P(goods_flow). Fixed before the 10/05 run.
"""

from typesafe_sdk import Choice, Noul, NoulCriteria

from trade_risk_processor.jev_lab.questions import v2_scope as v2
from trade_risk_processor.jev_lab.questions import v3_gate as gate

NAME = "v4"
AUTHOR = "Haolin"
DESCRIPTION = ("4-way category with background limited to no named measure or event; structured trade_effect; "
               "goods_flow; score = mean((P(policy) + P(disruption) + te) / 2, goods_flow).")
INPUTS = v2.INPUTS

CATEGORY_QUESTION = ("Could this story change the cost, timing, legality or availability of goods or commodities "
                     "traded across borders, for anyone in the world? Which kind of story is it?")

CATEGORY = {
    "policy": {
        "what": "A government measure on cross-border trade in goods, by any country in any direction, at any stage: "
                "threatened, proposed, under investigation, decided, in force, suspended, waived, removed or struck "
                "down; a trade negotiation or deal; a government programme that secures supply of traded goods; or "
                "the reported reactions to, effects of, and statistics on such a named measure.",
        "not_for": "Rules that apply only inside one country and have no import or export side; sanctions that only "
                   "list people or firms; an enforcement case against one firm for drugs, contraband or fraud; "
                   "screening of one company takeover; port or factory investment; summits or talks with no trade "
                   "measure on the table.",
        "examples": [
            "a tariff raised, cut, threatened or suspended",
            "an import or export ban, quota or licence requirement, including a ban on a class of foreign-made devices",
            "a government or state buyer halting, suspending or resuming its purchases or imports of a commodity",
            "an anti-dumping, countervailing or safeguard case",
            "export controls on a class of goods, or a case for evading them",
            "a trade deal signed, negotiated or in dispute",
            "a customs, de minimis or rules-of-origin change",
            "an embargo or an oil or fuel sanction, its waiver or its lifting",
            "a strategic reserve released or built, or a government list of projects to secure a class of materials",
            "firms, farmers, prices or trade flows reacting to a named tariff, ban or deal",
        ],
    },
    "disruption": {
        "what": "No trade measure, but a current, specific event that has stopped, cut, delayed or rerouted the flow "
                "of traded goods or of a named input to them: at a port, canal, strait, airport, rail line, border "
                "crossing, pipeline, refinery, mine, farm or factory, or to ships and cargo in transit; or the "
                "measured effects of such an event on supplies, flows or prices.",
        "not_for": "Forecasts, warnings and tracking of a storm or disaster before damage to production or transport "
                   "is reported; attacks on military targets, cities or power grids, and airport attacks reported only "
                   "through casualties, condemnation or military response; price or market moves with no supply "
                   "event; investments, expansions, output guidance and production statistics; local fires, outbreaks "
                   "or closures with no traded goods involved.",
        "examples": [
            "a port, canal or strait closed, blocked or congested",
            "an airport, rail line or border crossing closed or its operations suspended",
            "a ship, tanker or pipeline attacked, hijacked, seized or damaged, including reports on its crew",
            "a refinery, mine or plant halted or hit by fire, accident or strike",
            "a dock, rail or logistics strike stopping cargo",
            "a flood, drought or storm that has cut a harvest, plantings or exports",
            "a producer or exporter halting output or shipments",
            "a shortage of a traded input, or flows and prices reported as changed by a named supply event",
        ],
    },
    "background": {
        "what": "Trade-adjacent news with no named measure and no current supply event behind it: the general trade "
                "context, intentions, numbers or opinions.",
        "not_for": "Anything that names a measure, even a threatened one, or a current supply event: that is policy "
                   "or disruption. This includes analysis, statistics, forecasts and effect reports about a named "
                   "measure or a current event, such as trade after a named deal or tariff, flows rebounding after a "
                   "named closure, a shortage expected to last because of a named event, or a harvest loss already "
                   "measured. News with no trade angle at all: that is none.",
        "examples": [
            "a summit, visit or meeting between governments with no trade measure announced or threatened",
            "a fuel or commodity price move with no named supply event or measure",
            "an opinion piece, analysis or explainer about trade with no named measure or current event",
            "a call, pledge, plan or intention to trade, invest or produce more, with no measure",
            "a trade statistic, ranking or forecast with no measure or event behind it",
            "market or macro commentary that mentions trade",
        ],
    },
    "none": {
        "what": "No connection to cross-border goods: domestic politics, crime, sports, culture, health, or companies "
                "and markets with no traded goods at stake.",
        "not_for": "Articles with a trade angle, however weak: those are policy, disruption or background.",
        "examples": [
            "a domestic law, court case, election or scandal",
            "sanctions on, or arrests of, named people",
            "a company's earnings, contract, hiring or expansion",
            "a military strike or war report that names no ship, port, pipeline, cargo or closed transport hub",
            "a storm or quake report with casualties but no production or transport named",
            "sports, entertainment, local news",
        ],
    },
}

TRADE_EFFECT = Noul(
    instructions=("Does this story report something that could plausibly change the cost, timing, legality or "
                  "availability of goods traded across borders, for importers, exporters or buyers anywhere?"),
    criteria=NoulCriteria(
        true={
            "what": "A trade measure on goods at any stage, or a current event that stops, cuts, delays or reroutes "
                    "traded goods or their inputs, or the reported effects of either on prices, flows, supplies, "
                    "firms or crews.",
            "examples": [
                "a tariff, ban, quota, licence, export control or goods sanction, threatened, decided, in force or "
                "lifted",
                "a trade deal or negotiation over goods",
                "a government, state buyer or major importer halting or resuming purchases or imports of a commodity",
                "a port, canal, strait, airport, rail line or border crossing closed or its operations suspended",
                "a ship, tanker or pipeline attacked, hijacked or damaged, including reports on its crew",
                "a fire, accident, strike, drought or flood that hit a plant, mine, farm, refinery or harvest that "
                "supplies traded goods",
                "a shortage of a traded input, or flows, prices or imports reported as changed by a named measure "
                "or event",
                "firms reacting to, or evading, a named measure",
            ],
        },
        false={
            "what": "Nothing that moves traded goods: the story is about money, people, politics, conflict, health "
                    "or one company, or a rule that stays inside one country, and names no measure on goods and no "
                    "event that stops or cuts goods.",
            "examples": [
                "currency, bond, stock, gold or macro moves, outlooks and surveys",
                "a commodity price move or forecast with no supply event or measure named",
                "a company's earnings, guidance, contract, product launch, expansion, takeover, licensing round or "
                "exploration result",
                "trade statistics, rankings and growth forecasts with no named measure or current event behind them",
                "attacks on cities, capitals, military bases or power grids, and airport attacks reported only "
                "through casualties, condemnation or military response",
                "ground fighting, troop moves, military losses, threats and diplomacy that name no goods, ships or "
                "trade routes",
                "customs seizures of drugs, weapons or contraband, smuggling arrests and fraud cases",
                "sanctions on named people or banks, and screening that blocks one company takeover",
                "rules on domestic use, safety, licensing, planning or travellers' personal luggage, and court "
                "rulings on them, with no import or export side",
                "disease outbreaks, weather and climate forecasts, and storms with no damage to production or "
                "transport reported",
                "an outbreak, fire or closure at one local farm, plant or road with no traded goods or exports named",
                "services, visas, migration, capital flows, payments, telecom and digital deals",
                "opinion, advocacy, conferences, plans, pledges and infrastructure projects with no measure or event",
            ],
        },
    ),
)

QUESTIONS = {
    "category": Choice(instructions=CATEGORY_QUESTION, criteria=CATEGORY),
    "trade_effect": TRADE_EFFECT,
    **{k: q for k, q in v2.QUESTIONS.items() if k not in ("category", "trade_effect")},
    "goods_flow": gate.GOODS_FLOW,
}


def score(a: dict) -> float:
    p = a["category"]["probabilities"]
    pd_ = p.get("policy", 0.0) + p.get("disruption", 0.0)
    return ((pd_ + a["trade_effect"]["noul"]) / 2 + a["goods_flow"]["noul"]) / 2


def tags(a: dict) -> dict:
    return v2.tags(a) | {"goods_flow": "yes" if a["goods_flow"]["noul"] >= 0.5 else "no"}

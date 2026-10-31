"""v3_background: v2_scope with the category question rewritten. Four options instead of three: policy, disruption,
**background** and none, each described with the same three fields (what / not_for / examples) as the TypeSafe guide
suggests; examples are kinds of story, never a named event or place. `background` takes what the label guide calls
borderline: summits and visits with no measure, price moves with no supply event, opinion and analysis, intentions
and pledges, bare trade statistics. The other six questions are v2_scope's, verbatim.

Scored as the mean of P(policy) + P(disruption) and P(trade_effect). Targets the borderline articles (a third of what
v2_scope keeps at recall 0.95) and the none that v2's disruption and policy options let through (forecasts, strikes
with no goods flow, domestic-only rules).
"""

from typesafe_sdk import Choice

from trade_risk_processor.jev_lab.questions import v2_scope as v2

NAME = "v3_background"
AUTHOR = "Haolin"
DESCRIPTION = "category = policy / disruption / background / none with structured criteria; score = mean(P(policy) + P(disruption), P(trade_effect))."
INPUTS = v2.INPUTS

QUESTION = ("Could this story change the cost, timing, legality or availability of goods or commodities traded across "
            "borders, for anyone in the world? Which kind of story is it?")

CRITERIA = {
    "policy": {
        "what": "A government measure on cross-border trade in goods, by any country in any direction, at any stage: "
                "threatened, proposed, under investigation, decided, in force, suspended, waived, removed or struck "
                "down; a trade negotiation or deal; or the reported reactions to, and effects of, such a named measure.",
        "not_for": "Rules that apply only inside one country and have no import or export side; sanctions that only "
                   "list people or firms; an enforcement case against one firm; investment screening, port or "
                   "factory investment; summits or talks with no trade measure on the table.",
        "examples": [
            "a tariff raised, cut, threatened or suspended",
            "an import or export ban, quota or licence requirement",
            "a government or state buyer halting, suspending or resuming its purchases or imports of a commodity",
            "an anti-dumping, countervailing or safeguard case",
            "export controls on a class of goods",
            "a trade deal signed, negotiated or in dispute",
            "a customs, de minimis or rules-of-origin change",
            "an embargo or an oil or fuel sanction, its waiver or its lifting",
            "firms, farmers or prices reacting to a named tariff or ban",
        ],
    },
    "disruption": {
        "what": "No trade measure, but a current, specific event that has stopped, cut or rerouted the physical flow "
                "of traded goods or of a named input to them: at a port, canal, strait, pipeline, refinery, mine, farm "
                "or factory, or to ships and cargo in transit.",
        "not_for": "Forecasts, warnings and tracking of a storm or disaster before damage to production or transport "
                   "is reported; attacks or strikes on military targets, passenger airports, power grids or cities "
                   "with no goods flow named; price or market moves with no supply event; investments, expansions, "
                   "output guidance and production statistics; local fires, accidents or outages with no traded goods "
                   "involved.",
        "examples": [
            "a port, canal or strait closed, blocked or congested",
            "a ship, tanker or pipeline attacked, seized or damaged",
            "a refinery, mine or plant halted by fire, accident or strike",
            "a dock, rail or logistics strike stopping cargo",
            "a flood, drought or storm that has destroyed a harvest or stopped exports",
            "a producer or exporter halting output or shipments",
            "buyers reporting a shortage of a traded input",
        ],
    },
    "background": {
        "what": "Trade-adjacent news with no measure and no supply event: it is about the trade context, intentions, "
                "numbers or opinions, not about a measure or an event that changes goods flows.",
        "not_for": "Anything that names a measure, even a threatened one, or a current supply event: that is policy "
                   "or disruption. News with no trade angle at all: that is none.",
        "examples": [
            "a summit, visit or meeting between governments with no trade measure announced or threatened",
            "a fuel or commodity price move with no named supply event or measure",
            "an opinion piece, analysis or explainer about trade with no new step",
            "a call, pledge, plan or intention to trade, invest or produce more, with no measure",
            "a trade statistic or record with no measure or event behind it",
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
            "a military strike or war report that names no ship, port, pipeline or cargo",
            "a storm or quake report with casualties but no production or transport named",
            "sports, entertainment, local news",
        ],
    },
}

QUESTIONS = {"category": Choice(instructions=QUESTION, criteria=CRITERIA),
             **{k: q for k, q in v2.QUESTIONS.items() if k != "category"}}


def score(a: dict) -> float:
    p = a["category"]["probabilities"]
    return (p.get("policy", 0.0) + p.get("disruption", 0.0) + a["trade_effect"]["noul"]) / 2


tags = v2.tags

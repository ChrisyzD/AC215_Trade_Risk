"""v3_gate_half: v3_gate's questions (same fingerprint, no calls), with the gate weighted like the whole v2 part:
score = mean(mean(1 - P(none), P(trade_effect)), goods_flow). On the design week the gate says no (< 0.5) to half of
the relevant articles (threats, talks, strike votes, sanctions rounds), so it cannot be a gate; as half of the score it
reorders the kept set towards relevant at the same recall.
"""

from trade_risk_processor.jev_lab.questions import v3_gate as g

NAME = "v3_gate_half"
AUTHOR = "Haolin"
DESCRIPTION = "v3_gate's questions; score = mean(mean(1 - P(none), P(trade_effect)), goods_flow)."
INPUTS = g.INPUTS
QUESTIONS = g.QUESTIONS


def score(a: dict) -> float:
    p_rel = 1 - a["category"]["probabilities"].get("none", 0.0)
    return ((p_rel + a["trade_effect"]["noul"]) / 2 + a["goods_flow"]["noul"]) / 2


tags = g.tags

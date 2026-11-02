"""v2_mean: v2_scope's questions and inputs, scored as the mean of 1 - P(none) and P(trade_effect) instead of their max.

Same fingerprint as v2_scope, so every cached answer is reused and the set costs nothing to evaluate. Targets the
articles v2_scope keeps on trade_effect alone while category says none (on 20261005, 65% of the none it kept at 0.55:
market and exchange-rate moves, trade statistics, company deals, enforcement, war news with no goods named).
"""

from trade_risk_processor.jev_lab.questions import v2_scope as v2

NAME = "v2_mean"
AUTHOR = "Haolin"
DESCRIPTION = "v2_scope's questions; score = mean(1 - P(none), P(trade_effect)) instead of max."
INPUTS = v2.INPUTS
QUESTIONS = v2.QUESTIONS


def score(a: dict) -> float:
    p_rel = 1 - a["category"]["probabilities"].get("none", 0.0)
    return (p_rel + a["trade_effect"]["noul"]) / 2


tags = v2.tags

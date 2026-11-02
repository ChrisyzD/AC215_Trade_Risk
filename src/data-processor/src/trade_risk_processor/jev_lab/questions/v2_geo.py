"""v2_geo: v2_scope's questions and inputs, scored as the geometric mean of 1 - P(none) and P(trade_effect).

Same fingerprint as v2_scope (no calls). Like v2_mean it needs both parts to agree, but punishes a near-zero part
harder: sqrt(0.9 x 0.1) = 0.30 where the mean gives 0.50.
"""

import math

from trade_risk_processor.jev_lab.questions import v2_scope as v2

NAME = "v2_geo"
AUTHOR = "Haolin"
DESCRIPTION = "v2_scope's questions; score = sqrt((1 - P(none)) x P(trade_effect))."
INPUTS = v2.INPUTS
QUESTIONS = v2.QUESTIONS


def score(a: dict) -> float:
    p_rel = 1 - a["category"]["probabilities"].get("none", 0.0)
    return math.sqrt(max(p_rel, 0.0) * max(a["trade_effect"]["noul"], 0.0))


tags = v2.tags

"""v4_nogate: v4's answers (same fingerprint, zero calls) scored without goods_flow, as v3_background was scored:
(P(policy) + P(disruption) + P(trade_effect)) / 2. Declared a diagnostic before the 10/05 run; chosen by the user as
the scoring after the tune-week results, so its tune-week numbers may be optimistic and the test week decides
(experiments/layer2/QUESTION_SETS.md, step 4)."""

from trade_risk_processor.jev_lab.questions import v4

NAME = "v4_nogate"
AUTHOR = "Haolin"
DESCRIPTION = "v4 answers scored as (P(policy) + P(disruption) + te) / 2 (diagnostic, no goods_flow)."
INPUTS = v4.INPUTS
QUESTIONS = v4.QUESTIONS


def score(a: dict) -> float:
    p = a["category"]["probabilities"]
    return (p.get("policy", 0.0) + p.get("disruption", 0.0) + a["trade_effect"]["noul"]) / 2


tags = v4.tags

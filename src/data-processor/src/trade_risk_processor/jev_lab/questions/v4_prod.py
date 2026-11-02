"""v4_prod: the production form of the chosen scoring, v4_nogate. v4's questions without goods_flow (the score does not
read it), so production does not pay for a question it ignores. Same inputs, every other question verbatim, same
score and tags as v4_nogate (minus the goods_flow tag).

Its answers count as v4's because dropping goods_flow left the other answers as they were: a 300-row check against
v4's cached answers, with v4 asked again on the same rows as the noise reference (layer2-eval subset-check, passed
2026-10-31; experiments/layer2/QUESTION_SETS.md, step 4). It is the production set and answers the test week.
"""

from trade_risk_processor.jev_lab.questions import v2_scope as v2
from trade_risk_processor.jev_lab.questions import v4, v4_nogate

NAME = "v4_prod"
AUTHOR = "Haolin"
DESCRIPTION = "v4's questions without goods_flow; score = (P(policy) + P(disruption) + te) / 2 (v4_nogate's)."
INPUTS = v4.INPUTS
QUESTIONS = {k: q for k, q in v4.QUESTIONS.items() if k != "goods_flow"}

score = v4_nogate.score
tags = v2.tags

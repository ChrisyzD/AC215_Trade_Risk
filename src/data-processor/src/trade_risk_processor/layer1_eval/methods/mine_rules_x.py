"""coarse OR the 20261005 positive rules, minus the exclusions."""

from trade_risk_processor.layer1_eval import mine_rules
from trade_risk_processor.layer1_eval.methods import coarse

NAME = "mine_rules_x"
DESCRIPTION = "coarse OR the 20261005 positive rules, minus the exclusions."
COLUMNS = mine_rules.COLUMNS
# coarse's weeks plus the mining week the rules and exclusions were written from.
DERIVED_FROM = tuple(sorted({*coarse.DERIVED_FROM, *mine_rules.DERIVED_FROM}))
SOURCES = (mine_rules,)


def layer1(frame):
    return mine_rules.keep(frame, exclude=True)

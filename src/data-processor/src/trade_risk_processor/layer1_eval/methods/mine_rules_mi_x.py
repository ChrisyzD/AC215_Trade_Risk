"""mine_rules_x plus the MARITIME_INCIDENT theme (one mention), minus the exclusions."""

from trade_risk_processor.layer1_eval import mine_rules
from trade_risk_processor.layer1_eval.methods import coarse

NAME = "mine_rules_mi_x"
DESCRIPTION = "mine_rules_x plus the MARITIME_INCIDENT theme (one mention), minus the exclusions."
COLUMNS = mine_rules.COLUMNS
# coarse's weeks plus the mining week the rules and exclusions were written from.
DERIVED_FROM = tuple(sorted({*coarse.DERIVED_FROM, *mine_rules.DERIVED_FROM}))
SOURCES = (mine_rules,)


def layer1(frame):
    return mine_rules.keep(frame, themes={"MARITIME_INCIDENT": 1}, exclude=True)

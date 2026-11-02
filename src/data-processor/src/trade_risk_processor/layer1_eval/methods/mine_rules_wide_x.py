"""mine_rules_x plus four themes (MARITIME_INCIDENT, MARITIME, WB_1804_AIRPORTS, WB_2298_REFINERIES), minus the exclusions: the recall ceiling probe."""

from trade_risk_processor.layer1_eval import mine_rules
from trade_risk_processor.layer1_eval.methods import coarse

NAME = "mine_rules_wide_x"
DESCRIPTION = "mine_rules_x plus four themes (MARITIME_INCIDENT, MARITIME, WB_1804_AIRPORTS, WB_2298_REFINERIES), minus the exclusions: the recall ceiling probe."
COLUMNS = mine_rules.COLUMNS
# coarse's weeks plus the mining week the rules and exclusions were written from.
DERIVED_FROM = tuple(sorted({*coarse.DERIVED_FROM, *mine_rules.DERIVED_FROM}))
SOURCES = (mine_rules,)


def layer1(frame):
    return mine_rules.keep(frame, themes={t: 1 for t in mine_rules.THEMES}, exclude=True)

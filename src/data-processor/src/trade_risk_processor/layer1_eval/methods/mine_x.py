"""coarse minus the 20261005 exclusions (stock notes, sports, lifestyle, junk): same recall, lower pass."""

from trade_risk_processor.layer1_eval import mine_rules
from trade_risk_processor.layer1_eval.methods import coarse

NAME = "mine_x"
DESCRIPTION = "coarse minus the 20261005 exclusions (stock notes, sports, lifestyle, junk): same recall, lower pass."
COLUMNS = mine_rules.COLUMNS
# coarse's weeks plus the mining week the rules and exclusions were written from.
DERIVED_FROM = tuple(sorted({*coarse.DERIVED_FROM, *mine_rules.DERIVED_FROM}))
SOURCES = (mine_rules,)


def layer1(frame):
    return mine_rules.rules.coarse(frame) & ~mine_rules.exclusions(frame)

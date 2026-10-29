"""mine_vocab_x plus the event kinds of the second mining week (mine_vocab2), minus the exclusions."""

from trade_risk_processor.layer1_eval import mine_rules, mine_vocab, mine_vocab2
from trade_risk_processor.layer1_eval.methods import coarse

NAME = "mine_vocab2_x"
DESCRIPTION = "mine_vocab_x plus the event kinds of the second mining week (mine_vocab2), minus the exclusions."
COLUMNS = mine_vocab2.COLUMNS
# coarse's weeks plus both mining weeks.
DERIVED_FROM = tuple(sorted({*coarse.DERIVED_FROM, *mine_vocab2.DERIVED_FROM}))
SOURCES = (mine_vocab2, mine_vocab, mine_rules)


def layer1(frame):
    return mine_vocab2.keep(frame, exclude=True)

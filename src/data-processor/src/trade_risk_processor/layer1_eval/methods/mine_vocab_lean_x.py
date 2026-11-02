"""mine_vocab_x without the three pairs that found no relevant title of their own on 20261005 (assets x gov, nation x goods, nation x gov)."""

from trade_risk_processor.layer1_eval import mine_rules, mine_vocab
from trade_risk_processor.layer1_eval.methods import coarse

NAME = "mine_vocab_lean_x"
DESCRIPTION = "mine_vocab_x without the three pairs that found no relevant title of their own on 20261005 (assets x gov, nation x goods, nation x gov)."
COLUMNS = mine_vocab.COLUMNS
# coarse's weeks plus the mining weeks the vocabularies were written and costed on.
DERIVED_FROM = tuple(sorted({*coarse.DERIVED_FROM, *mine_vocab.DERIVED_FROM}))
SOURCES = (mine_vocab, mine_rules)


def layer1(frame):
    return mine_vocab.keep(frame, names=[n for n in mine_vocab.RULES if n not in mine_vocab.NO_OWN_FIND], exclude=True)

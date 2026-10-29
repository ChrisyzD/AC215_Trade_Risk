"""coarse OR every vocabulary pair rule and the instrument terms (mine_vocab), minus the exclusions.

Restructured 2026-10-28 without changing what it passes on English titles: coarse's three theme lists are one table
and its LOOSE_KW and EXTRA_KW are part of the instrument list (mine_vocab.base, INSTRUMENTS). Pass sets before and
after, on the four frozen weeks before the test week: experiments/layer1/refactor_mine_vocab_x.json. The tune-week
result (fingerprint 2885a6a8f5df) was measured before the restructuring.
"""

from trade_risk_processor.layer1_eval import mine_rules, mine_vocab
from trade_risk_processor.layer1_eval.methods import coarse

NAME = "mine_vocab_x"
DESCRIPTION = ("coarse (one theme table, DISRUPTION_KW, LOOSE_KW and EXTRA_KW in the instrument list) OR every "
               "vocabulary pair rule and the instrument terms (mine_vocab), minus the exclusions.")
COLUMNS = mine_vocab.COLUMNS
# coarse's weeks (its parts live on in mine_vocab) plus the mining weeks the vocabularies were written and costed on.
DERIVED_FROM = tuple(sorted({*coarse.DERIVED_FROM, *mine_vocab.DERIVED_FROM}))
SOURCES = (mine_vocab, mine_rules)


def layer1(frame):
    return mine_vocab.keep(frame, exclude=True)

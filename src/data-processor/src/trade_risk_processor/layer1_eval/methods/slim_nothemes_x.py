"""Reference only: slim coarse without its theme table (LOOSE_KW, DISRUPTION_KW and the vocabulary rules, minus the
exclusions). Not adoptable under the slimming rule (themes are merged, never dropped); it measures out of sample what
the 32,000 rows a week only a theme passes are worth."""

from trade_risk_processor.layer1_eval import mine_rules, mine_vocab, slim

NAME = "slim_nothemes_x"
DESCRIPTION = ("Reference, not adoptable: slim coarse without any theme (LOOSE_KW, DISRUPTION_KW, vocabulary rules, "
               "minus the exclusions), to measure what the theme table is worth.")
COLUMNS = slim.COLUMNS
DERIVED_FROM = slim.DERIVED_FROM
SOURCES = (slim, mine_vocab, mine_rules)


def layer1(frame):
    return slim.keep(frame, use_themes=False)

"""Slim coarse (one merged theme table, LOOSE_KW, DISRUPTION_KW; EXTRA_KW dropped) OR the vocabulary rules, minus
the exclusions."""

from trade_risk_processor.layer1_eval import mine_rules, mine_vocab, slim

NAME = "slim_x"
DESCRIPTION = ("Slim coarse (one merged theme table, LOOSE_KW, DISRUPTION_KW; EXTRA_KW dropped) OR the vocabulary "
               "rules, minus the exclusions.")
COLUMNS = slim.COLUMNS
# DISRUPTION_KW's week, the week of the component analysis, and mine_vocab's weeks.
DERIVED_FROM = slim.DERIVED_FROM
SOURCES = (slim, mine_vocab, mine_rules)


def layer1(frame):
    return slim.keep(frame)

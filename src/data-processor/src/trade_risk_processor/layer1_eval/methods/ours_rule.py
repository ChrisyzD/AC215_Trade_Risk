"""Baseline: Loose trade rule: English title and a STRONG/WEAK GDELT theme, LOOSE_KW or EXTRA_KW in the title."""

from trade_risk_processor.layer1_eval.rules import COMPONENT_COLUMNS, components

NAME = "ours_rule"
DESCRIPTION = "Loose trade rule: English title and a STRONG/WEAK GDELT theme, LOOSE_KW or EXTRA_KW in the title."
COLUMNS = COMPONENT_COLUMNS
# EXTRA_KW was tuned on the 10/12 gold week (dev/gold_tune.py).
DERIVED_FROM = ('20261012',)


def layer1(frame):
    c = components(frame)
    return c["ours_rule"]

"""Baseline: ours_rule OR cqiao."""

from trade_risk_processor.layer1_eval.rules import COMPONENT_COLUMNS, components

NAME = "ours_or_cqiao"
DESCRIPTION = "ours_rule OR cqiao."
COLUMNS = COMPONENT_COLUMNS
# EXTRA_KW was tuned on the 10/12 gold week (dev/gold_tune.py); the theme list predates every gold week.
DERIVED_FROM = ('20261012',)


def layer1(frame):
    c = components(frame)
    return c["ours_rule"] | c["cqiao"]

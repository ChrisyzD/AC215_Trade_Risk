"""Baseline: Current layer 1: ours_rule OR cqiao OR disruption_kw. Defines the design strata."""

from trade_risk_processor.layer1_eval.rules import COMPONENT_COLUMNS, components

NAME = "coarse"
DESCRIPTION = "Current layer 1: ours_rule OR cqiao OR disruption_kw. Defines the design strata."
COLUMNS = COMPONENT_COLUMNS
# EXTRA_KW was tuned on the 10/12 gold week (dev/gold_tune.py); the theme list predates every gold week; DISRUPTION_KW
# was written from 9/21 titles (dev/jev_v2_scope.py).
DERIVED_FROM = ('20260921', '20261012')


def layer1(frame):
    c = components(frame)
    return c["ours_rule"] | c["cqiao"] | c["disruption_kw"]

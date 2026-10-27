"""Baseline: ours_rule OR disruption_kw."""

from trade_risk_processor.layer1_eval.rules import COMPONENT_COLUMNS, components

NAME = "ours_or_kw"
DESCRIPTION = "ours_rule OR disruption_kw."
COLUMNS = COMPONENT_COLUMNS
# EXTRA_KW was tuned on the 10/12 gold week (dev/gold_tune.py); DISRUPTION_KW was written from 9/21 titles
# (dev/jev_v2_scope.py).
DERIVED_FROM = ('20260921', '20261012')


def layer1(frame):
    c = components(frame)
    return c["ours_rule"] | c["disruption_kw"]

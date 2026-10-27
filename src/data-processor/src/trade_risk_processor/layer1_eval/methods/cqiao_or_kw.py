"""Baseline: cqiao OR disruption_kw."""

from trade_risk_processor.layer1_eval.rules import COMPONENT_COLUMNS, components

NAME = "cqiao_or_kw"
DESCRIPTION = "cqiao OR disruption_kw."
COLUMNS = COMPONENT_COLUMNS
# The theme list predates every gold week; DISRUPTION_KW was written from 9/21 titles (dev/jev_v2_scope.py).
DERIVED_FROM = ('20260921',)


def layer1(frame):
    c = components(frame)
    return c["cqiao"] | c["disruption_kw"]

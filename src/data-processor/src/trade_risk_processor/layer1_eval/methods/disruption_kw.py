"""Baseline: Supply-chain disruption words in the title or URL words (DISRUPTION_KW)."""

from trade_risk_processor.layer1_eval.rules import COMPONENT_COLUMNS, components

NAME = "disruption_kw"
DESCRIPTION = "Supply-chain disruption words in the title or URL words (DISRUPTION_KW)."
COLUMNS = COMPONENT_COLUMNS
# DISRUPTION_KW was written from 9/21 titles (dev/jev_v2_scope.py).
DERIVED_FROM = ('20260921',)


def layer1(frame):
    c = components(frame)
    return c["disruption_kw"]

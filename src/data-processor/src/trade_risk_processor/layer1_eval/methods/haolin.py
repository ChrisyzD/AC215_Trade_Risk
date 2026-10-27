"""Baseline: Old strict rule, for reference: STRONG theme or STRICT_KW, and a US/UK/JP/AU/EU location."""

from trade_risk_processor.layer1_eval.rules import COMPONENT_COLUMNS, components

NAME = "haolin"
DESCRIPTION = "Old strict rule, for reference: STRONG theme or STRICT_KW, and a US/UK/JP/AU/EU location."
COLUMNS = COMPONENT_COLUMNS
# The rag-baseline rule predates every gold week.
DERIVED_FROM = ()


def layer1(frame):
    c = components(frame)
    return c["haolin"]

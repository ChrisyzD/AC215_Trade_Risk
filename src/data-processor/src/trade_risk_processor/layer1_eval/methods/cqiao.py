"""Baseline: GDELT V2Themes filter (CQIAO_THEMES), the data-processor pipeline's filter."""

from trade_risk_processor.layer1_eval.rules import COMPONENT_COLUMNS, components

NAME = "cqiao"
DESCRIPTION = "GDELT V2Themes filter (CQIAO_THEMES), the data-processor pipeline's filter."
COLUMNS = COMPONENT_COLUMNS
# The theme list predates every gold week.
DERIVED_FROM = ()


def layer1(frame):
    c = components(frame)
    return c["cqiao"]

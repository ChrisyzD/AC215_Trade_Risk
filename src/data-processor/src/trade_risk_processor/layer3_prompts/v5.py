"""v5: v1 plus one policy field, announced_rate (docs/official-verification/PLAN.md, step 5): the duty rate the article
states for its main measure, so that an announced rate can later be compared with the rate the official texts set.
Everything else is v1's word for word: the label rules, the other fields, the order of the answer and the rendering.
The new field is one bullet after effective_date and one schema field in the same place."""

from typing import Literal

from pydantic import BaseModel

from trade_risk_processor.layer3_prompts import v1
from trade_risk_processor.layer3_vocab import (BORDERLINE_TYPES, CATEGORIES, DIRECTIONS, EVIDENCE, INSTRUMENTS, LABELS,
                                               SECTORS, STAGES)

NAME = "v5"
DESCRIPTION = "v1 + announced_rate: the duty rate in percent the article states for its main measure (plan step 5)."

_AFTER = 'Resolve relative dates such as "from Monday" against the date seen.\n'
RATE_RULE = """\
- announced_rate: the duty, tariff or tax rate the measure sets, in percent of the goods' value, as the text states \
it: 25 for 25%, 7.5 for 7.5%. For an additional duty its own rate, not the total; for a change the new rate ("from 10% \
to 25%" is 25). If the text gives several rates for the measure, the highest. null when the text states no such rate, \
or only an amount per unit, a quota, a change in percentage points, or another measure's rate.
"""
assert v1.INSTRUCTIONS.count(_AFTER) == 1, "v1's effective_date bullet moved: place RATE_RULE again"
INSTRUCTIONS = v1.INSTRUCTIONS.replace(_AFTER, _AFTER + RATE_RULE)


class Policy(BaseModel):
    implementers: list[str]
    affected: list[str]
    instrument: Literal[*INSTRUMENTS]
    direction: Literal[*DIRECTIONS]
    stage: Literal[*STAGES]
    evidence: Literal[*EVIDENCE]
    products: str | None
    hs_codes: list[str]
    effective_date: str | None
    announced_rate: float | None
    measure_name: str | None
    more_measures: bool


Disruption = v1.Disruption


class Answer(BaseModel):
    note: str
    text_ok: bool
    label: Literal[*LABELS]
    category: Literal[*CATEGORIES]
    borderline_type: Literal[*BORDERLINE_TYPES] | None
    sectors: list[Literal[*SECTORS]]
    summary: str | None
    policy: Policy | None
    disruption: Disruption | None


render = v1.render

"""Alert schema. Doubles as Gemini's ``response_schema`` and as the on-disk format.

Two layers on purpose:

* ``LLMAlert`` is what the model is asked for. It cites documents **by GKG record id only**.
* ``Alert`` is what we store. We hydrate each citation ourselves from the retrieval set,
  so a URL can never be hallucinated -- the model can only point at documents it was shown,
  and an id outside that set is dropped by ``generate.verify_citations``.
"""

import hashlib
import re
from datetime import date, datetime, timedelta
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from trade_risk_baseline import config
from trade_risk_baseline.vocab import (
    Direction,
    Implementer,
    InstrumentGroup,
    ProductScope,
    Severity,
    Stage,
    TextSource,
)

HS_PATTERN = r"^\d{2}(\d{2})?$"  # HS-2 or HS-4; GTA stores HS-6, so these are prefixes
HSCode = Annotated[str, StringConstraints(pattern=HS_PATTERN)]


def valid_hs(code: str) -> bool:
    import re

    return bool(re.fullmatch(HS_PATTERN, code))


class LLMAlert(BaseModel):
    """One alert as the model returns it."""

    implementer: Implementer
    affected_markets: list[Implementer] = Field(default_factory=list)
    instrument_group: InstrumentGroup
    direction: Direction
    stage: Stage

    product_text: str = Field(max_length=200, description="Goods in the source's own words")
    hs_codes: list[str] = Field(
        default_factory=list,
        description="HS-2 or HS-4 codes, digits only. Empty if the source does not support a code.",
    )
    product_scope: ProductScope

    severity: Severity
    measure_summary: str = Field(max_length=200)
    expected_effective_date: date | None = Field(
        default=None, description="Date the measure takes effect, if stated. Null otherwise."
    )
    prob_in_force_within_8w: float = Field(ge=0.0, le=1.0)
    probability_rationale: str = Field(max_length=300)
    already_in_force_at_issue: bool

    citation_ids: list[str] = Field(
        min_length=1, description="GKG record ids from the supplied documents. At least one."
    )


class LLMAlertBatch(BaseModel):
    """Gemini's top-level response. Empty ``alerts`` is a valid, expected answer."""

    alerts: list[LLMAlert] = Field(default_factory=list)


class Citation(BaseModel):
    gkg_record_id: str
    url: str
    source: str
    available_at: datetime  # == crawl_time: when GDELT made this record visible
    text_source: TextSource


class Alert(BaseModel):
    """A stored alert: the model's judgment plus everything we know independently."""

    alert_id: str
    as_of: date
    horizon_end: date
    run_index: int
    query_id: str

    implementer: Implementer
    affected_markets: list[Implementer]
    instrument_group: InstrumentGroup
    direction: Direction
    stage: Stage

    product_text: str
    hs_codes: list[HSCode]
    product_scope: ProductScope

    severity: Severity
    measure_summary: str
    expected_effective_date: date | None
    prob_in_force_within_8w: float = Field(ge=0.0, le=1.0)
    probability_rationale: str
    already_in_force_at_issue: bool

    citations: list[Citation] = Field(min_length=1)

    model: str
    model_version: str
    prompt_version: str
    embed_model: str
    generated_at: datetime


_WORD = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset({
    "the", "a", "an", "of", "and", "or", "for", "on", "in", "to", "from", "with",
    "imports", "import", "exports", "export", "goods", "products", "product",
})


def product_key(product_text: str, limit: int = 4) -> str:
    """A few stable content words from ``product_text``, for telling measures apart.

    Needed because the model almost never supplies HS codes from news text: measured 0 of
    25 alerts on the first real run. Without this the id degenerates to
    (implementer, instrument_group, direction, product_scope) and merges unrelated measures.
    """
    words = [w for w in _WORD.findall(product_text.lower()) if w not in _STOPWORDS]
    return "-".join(sorted(set(words))[:limit])


def make_alert_id(
    as_of: date,
    implementer: str,
    instrument_group: str,
    direction: str,
    hs_codes: list[str],
    product_scope: str,
    expected_effective_date: date | None = None,
    product_text: str = "",
) -> str:
    """Stable id for matching the same alert across repeat runs.

    ``measure_summary`` is deliberately excluded: its wording changes every run, and an id
    built from it would never match across repeats. ``product_text`` contributes only a few
    sorted content words, which survive rewording far better than a whole sentence.
    """
    key = "|".join([
        as_of.isoformat(), implementer, instrument_group, direction,
        ",".join(sorted(hs_codes)), product_scope,
        expected_effective_date.isoformat() if expected_effective_date else "",
        product_key(product_text),
    ])
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def horizon_end(as_of: date) -> date:
    return as_of + timedelta(days=config.HORIZON_DAYS)

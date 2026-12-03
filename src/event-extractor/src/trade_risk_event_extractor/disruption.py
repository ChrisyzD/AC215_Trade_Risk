"""Disruption event extraction from one article (extract-disruption-v1): the prompt and the response schema. Pure: no
I/O, no model SDK.

Everything else is the policy extractor's (extraction.py), unchanged: the article input and its labelled chunks
(Article, render, check_input, TEMPLATE), parsing, the validation rules on the shared fields, the retry feedback and the
canonical mention order. Mention ids are <article_id>:d<NN>, so they can never collide with a policy mention's
<article_id>:m<NN>.

Boundary with policy (docs/policy-and-disruption.md): a disruption is a non-policy development that hits the flow of
goods. A government measure, including one taken in response to a disruption (an export ban after a shortage), is a
policy event and is left to the policy extractor; the disruption itself is extracted here. Price moves without a named
supply event are not events.

The disruption vocabularies are layer 3's (trade_risk_processor.layer3_vocab), so a mention's type and chokepoint use
the same codes as the article-level fields of its input; tests/test_upstream_parity.py pins them.
"""

import hashlib
import json
import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from trade_risk_event_extractor import extraction
from trade_risk_event_extractor.extraction import (  # noqa: F401  the shared input and validation code
    TEMPLATE, Article, check_input, feedback, render, segments)

PROMPT_VERSION = "extract-disruption-v1"
EVENT_TYPE = "disruption"
ID_PREFIX = "d"

DISRUPTION_TYPES = ("shipping_attack", "route_or_port_closure", "congestion_delay", "strike", "natural_disaster",
                    "accident_fire_outage", "shortage", "output_or_export_halt", "other")
CHOKEPOINTS = ("hormuz", "red_sea_bab_el_mandeb", "suez", "panama", "malacca", "black_sea", "none", "other")
DISRUPTION_STATUSES = ("threatened", "ongoing", "resolved", "unknown")

SYSTEM = """You extract supply and transport disruption events from a single news article for a news-event clustering
system. Later steps group mentions of the same event across many articles, so each mention must describe one concrete
development precisely enough to tell it apart from similar ones.

WHAT IS A DISRUPTION EVENT
A concrete, non-policy development that interrupts or threatens the physical flow of traded goods: an attack on or
seizure of a ship, the closure or blockage of a port, canal, strait, border crossing, rail or road route, congestion or
delays at a named port or route, a strike or other labour action at ports, transport or producers, a natural disaster
or extreme weather that damages production or transport, a fire, explosion, accident or power outage at a plant,
mine, refinery, pipeline or terminal, a shortage of a named good, or a halt or cut in the output or exports of a named
producer, plant or field. A development that has happened, is under way, or is announced or threatened by a party able
to cause it is an event. An exact date is not required: a development the article reports without a date, or with only
a vague time ("recently", "this week"), is still an event, with its dates left null.

NOT A DISRUPTION EVENT
- Government measures: tariffs, export or import bans and controls, quotas, sanctions, trade agreements, laws and
  court rulings. They are policy events, extracted separately, even when a disruption caused them. When an article
  reports both (a shortage and the export ban it led to), extract only the disruption (the shortage).
- Price, market or freight-rate moves that name no underlying supply event ("oil rose 3%", "rates climbed").
- Developments the article only recalls in passing as background or history. A development the article covers as part
  of its news (described substantively, not in a clause) is an event even if it happened days earlier.
- General risk commentary, analysis, forecasts and trends without a concrete incident, and commentators' views.
- Military or political developments that the article does not connect to the movement of goods.
- The publication of the article itself.
If the article reports no disruption event, return an empty list and say why in no_event_reason. An empty list is a
correct answer, not a failure.

ONE EVENT PER INCIDENT
One mention is one incident: one disruption at one place or asset (or one connected set of attacks, closures or
outages reported as a single incident) at one time. Components of the same incident (several ships hit in one attack,
several terminals shut by one storm) belong in one mention: list them in its description. Make separate mentions for
separate incidents, separate places, or separate times (an attack and a later closure of the route, a strike and its
later end, an outage and a later restart).

FIELDS
- description: one self-contained sentence of at most 40 words: what happened, where, to which ship, port, route,
  plant or producer, which goods are affected, with the figures stated in the article (volumes, durations, losses).
  Name places, companies and countries; never write "the article", "the report", "he" or "they". Use only facts in the
  text.
- salience_score: 3 = the article is mainly about it; 2 = substantial coverage; 1 = a brief but new development.
- is_primary: true for the disruption event(s) the article is mainly about among the disruption events you list.
  Primary events have the highest salience_score in your list; mark several primary only when they are equally
  central. Every non-empty list has a primary event.
- evidence_confidence: high = stated as fact by the article or attributed to an official, the operator or a named
  source; medium = attributed to unnamed sources, reported secondhand, or only partly stated; low = implied or vague.
- modality: the status, as the article reports it, of the disruption the mention describes:
    actual       it has happened or is under way: a ship attacked, a port closed, a strike on, a plant shut, a
                 shortage reported
    announced    the party able to cause it has formally announced it, but it has not started: a union has called a
                 strike from a date, an operator has announced a shutdown or a port authority a closure
    planned      a party able to cause it is preparing it without a formal decision: a strike ballot, maintenance
                 being scheduled, an operator saying it intends to halt output
    speculative  nobody able to cause it has decided or announced it: warnings, risks, "could", "may", forecasts of a
                 shortage, threats that are conditional
- disruption_type: shipping_attack, route_or_port_closure, congestion_delay, strike, natural_disaster,
  accident_fire_outage, shortage, output_or_export_halt, or other.
- disruption_status: ongoing (still in effect as the article reports it), resolved (ended, reopened, restarted),
  threatened (announced, planned or speculative, not yet started), or unknown.
- place: the most specific place the article names for it (a port, strait, route, plant, field, region), or null.
- countries: ISO 3166-1 alpha-2 codes of the countries where it happens or whose goods are directly hit, at most four;
  an empty list when the article names none.
- chokepoint: hormuz, red_sea_bab_el_mandeb, suez, panama, malacca, black_sea, other (another strait or canal) or none.
- event_date: when the disruption happened, began or was announced, as YYYY-MM-DD, or YYYY-MM when only the month is
  stated. effective_date: when an announced or planned disruption is due to start, if the article says so. Give each
  date's wording exactly as written in the article in event_date_text / effective_date_text. Resolve weekdays and
  relative phrases ("on Tuesday", "last week") only against a date written in the article text; otherwise leave the
  date null. A null date is expected when the evidence does not support one; never guess a date from the metadata.
- supporting_chunks: the labels (C0, C1, ...) of the chunks that state the event, at least one, only labels shown.

Use only the article. Do not add facts from outside knowledge, and do not infer events the text does not report."""

COUNTRY = re.compile(r"^[A-Z]{2}$")


class LLMDisruptionMention(BaseModel):
    description: str = Field(min_length=10, max_length=400,
                             description="One self-contained sentence, at most 40 words")
    salience_score: int = Field(ge=1, le=3, description="3 main subject, 2 substantial, 1 brief")
    is_primary: bool
    evidence_confidence: Literal["high", "medium", "low"]
    modality: Literal["actual", "announced", "planned", "speculative"]
    disruption_type: Literal[DISRUPTION_TYPES]
    disruption_status: Literal[DISRUPTION_STATUSES]
    place: str | None = Field(default=None, max_length=120, description="Most specific place named, or null")
    countries: list[str] = Field(default_factory=list, max_length=4, description="ISO 3166-1 alpha-2 codes")
    chokepoint: Literal[CHOKEPOINTS]
    event_date: str | None = Field(default=None, description="YYYY-MM-DD or YYYY-MM; null if the text gives none")
    event_date_text: str | None = Field(default=None, description="event_date's wording, verbatim from the text")
    effective_date: str | None = Field(default=None, description="YYYY-MM-DD or YYYY-MM when it is due to start")
    effective_date_text: str | None = Field(default=None, description="effective_date's wording, verbatim")
    supporting_chunks: list[str] = Field(min_length=1, description="Chunk labels shown in the text, e.g. C0")

    @field_validator("event_date", "effective_date")
    @classmethod
    def _date(cls, v: str | None) -> str | None:
        return extraction.check_date(v)

    @field_validator("countries")
    @classmethod
    def _countries(cls, v: list[str]) -> list[str]:
        bad = [c for c in v if not COUNTRY.match(c)]
        if bad:
            raise ValueError(f"not ISO 3166-1 alpha-2 codes: {bad}")
        return v


class LLMDisruptionExtraction(BaseModel):
    """The model's answer for one article. An empty events list is valid."""
    events: list[LLMDisruptionMention] = Field(default_factory=list)
    no_event_reason: str | None = Field(default=None, description="Why there is no event; null when there are events")


LLMExtraction = LLMDisruptionExtraction          # the name extractrun asks every scope for


def schema_sha() -> str:
    return hashlib.sha256(json.dumps(LLMExtraction.model_json_schema(), sort_keys=True).encode()).hexdigest()


def prompt_sha() -> str:
    return hashlib.sha256((PROMPT_VERSION + SYSTEM + TEMPLATE).encode()).hexdigest()


def parse(text: str | None) -> tuple[LLMDisruptionExtraction | None, list[str]]:
    return extraction.parse(text, LLMDisruptionExtraction)


def validate(x: LLMDisruptionExtraction, a: Article) -> tuple[list[str], list[str]]:
    """The policy extractor's rules on the shared fields (chunk labels, date quotes, primary and salience, duplicate
    descriptions), plus the consistency of status and modality as warnings."""
    errors, warnings = extraction.validate(x, a)
    for i, e in enumerate(x.events):
        if e.modality == "actual" and e.disruption_status == "threatened":
            warnings.append(f"event {i}: actual but status threatened")
        if e.modality != "actual" and e.disruption_status in ("ongoing", "resolved"):
            warnings.append(f"event {i}: {e.modality} but status {e.disruption_status}")
    return errors, warnings


def mentions(x: LLMDisruptionExtraction, a: Article, warnings: list[str]) -> list[dict]:
    return extraction.mentions(x, a, warnings, prefix=ID_PREFIX)

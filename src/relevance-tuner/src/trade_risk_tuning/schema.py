"""What flows through the service: the user's profile, the event card, and the judgment the teacher and student give."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Relevance = Literal["direct", "indirect", "none"]
Urgency = Literal["high", "medium", "low"]


class Good(BaseModel):
    label: str = Field(description="The product in plain words, lower case")
    hs: str = Field(description="Its 4-digit HS heading")


class Profile(BaseModel):
    """A user as onboarding reads them: their own words, and the structured profile."""

    id: str
    text: str = Field(description="What the user wrote about their business, in their own words")
    role: Literal["importer", "exporter", "both"]
    home: str = Field(description="ISO alpha-2 code of the home market")
    goods: list[Good]
    partners: list[str] = Field(description="ISO alpha-2 codes of the countries they buy from or sell to")
    sectors: list[str] = Field(default_factory=list, description="Layer 3's sector codes of their goods")


class Event(BaseModel):
    """One story from layer 3 (the earliest article of its dedupe key), as the models see it."""

    id: str               # GKGRECORDID of the article
    dkey: str
    day: str              # UTC day of layer 3's run, YYYYMMDD
    crawl_time: str
    title: str
    source: str
    url: str
    label: str            # relevant or borderline
    category: str         # policy or disruption
    summary: str = ""
    sectors: list[str] = []
    implementers: list[str] = []
    affected: list[str] = []
    instrument: str | None = None
    direction: str | None = None
    stage: str | None = None
    products: str | None = None
    hs_codes: list[str] = []
    effective_date: str | None = None
    measure_name: str | None = None
    disruption_type: str | None = None
    disruption_countries: list[str] = []
    place: str | None = None
    chokepoint: str | None = None
    disruption_status: str | None = None

    def countries(self) -> set[str]:
        return set(self.implementers) | set(self.affected) | set(self.disruption_countries)


class Judgment(BaseModel):
    """The answer for one (user, event) pair. The student's training target, as JSON."""

    relevance: Relevance
    urgency: Urgency
    touches: str = Field(description="What of theirs it touches, in their terms; empty when relevance is none")
    why: str = Field(description="One or two sentences to the user, at most 45 words; empty when relevance is none")


class Pair(BaseModel):
    id: str               # profile id + event id
    profile_id: str
    event_id: str
    reason: str           # how the pair was picked: overlap, near_miss or random

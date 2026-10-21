"""Pydantic models: what the store holds and what the API returns.

Naming follows ``rag-baseline/src/trade_risk_baseline/schema.py`` wherever the concept is the same
(implementer, instrument_group, stage, prob_in_force_within_8w, citations as evidence ...).

One deliberate rename: a baseline ``Alert`` is one model judgment at one as-of date. Here that is
an ``EventVersion``. ``Alert`` in this package is the profile-facing notification sent when a
matched event changes state seriously.
"""

from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, computed_field, field_validator

from trade_risk_api.vocab import (
    ActionCode,
    ChangeKind,
    Direction,
    ImpactChannel,
    Implementer,
    InstrumentGroup,
    Market,
    ParseMethod,
    ProductScope,
    Role,
    Sector,
    SettlementOutcome,
    SettlementSource,
    Severity,
    Stage,
    TextSource,
    Trigger,
    normalise_country,
)

HS_PATTERN = r"^\d{2}(\d{2})?$"  # HS-2 or HS-4, as in the baseline schema
HSCode = Annotated[str, StringConstraints(pattern=HS_PATTERN)]
CountryCode = Annotated[str, StringConstraints(pattern=r"^([A-Z]{2}|other)$")]


def end_of_day(d: date) -> datetime:
    """The first instant after date ``d`` (UTC). Data with available_at before this is visible on d."""
    return datetime.combine(d + timedelta(days=1), time.min, tzinfo=UTC)


def start_of_day(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=UTC)


# --- Events ------------------------------------------------------------------------


class EvidenceItem(BaseModel):
    """One news source behind an event. Same fields as the baseline ``Citation``, plus a title."""

    gkg_record_id: str
    url: str
    source: str
    title: str | None = None
    available_at: datetime  # crawl_time: when GDELT made the record visible
    text_source: TextSource
    synthetic: bool = False


class EventVersion(BaseModel):
    """The event's state as judged on one as-of date. Immutable once published."""

    version_no: int = Field(ge=1)
    as_of: date
    horizon_end: date
    stage: Stage
    severity: Severity
    prob_in_force_within_8w: float = Field(ge=0.0, le=1.0)
    probability_rationale: str
    expected_effective_date: date | None = None
    already_in_force_at_issue: bool
    measure_summary: str
    evidence_ids: list[str] = Field(default_factory=list)
    source_alert_ids: list[str] = Field(default_factory=list)  # baseline alert ids; [] if synthetic
    synthetic: bool = False


class GTALink(BaseModel):
    """Placeholder until events are linked to Global Trade Alert interventions."""

    status: Literal["unlinked", "linked"] = "unlinked"
    intervention_id: str | None = None
    url: str | None = None


class Settlement(BaseModel):
    settled_at: date
    outcome: SettlementOutcome
    actual_effective_date: date | None = None
    source: SettlementSource
    note: str = ""


class Provenance(BaseModel):
    kind: Literal["baseline", "synthetic"]
    baseline_run: str | None = None
    source_alert_ids: list[str] = Field(default_factory=list)
    hs_source: Literal["model", "keywords", "none"] = "none"
    built_at: datetime
    builder_version: str


class Event(BaseModel):
    """One policy measure, built from many stories over time. The unit users see."""

    event_id: str
    title: str
    implementer: Implementer
    affected_markets: list[Implementer] = Field(default_factory=list)
    instrument_group: InstrumentGroup
    direction: Direction
    product_text: str
    hs_codes: list[HSCode] = Field(default_factory=list)
    product_scope: ProductScope
    sectors: list[Sector] = Field(default_factory=list)
    impact_channel: ImpactChannel | None = None  # default view (importer); briefs use the user's side
    versions: list[EventVersion] = Field(min_length=1)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    gta: GTALink = Field(default_factory=GTALink)
    settlement: Settlement | None = None
    synthetic: bool = False
    provenance: Provenance

    @computed_field
    @property
    def first_seen(self) -> date:
        return self.versions[0].as_of

    @computed_field
    @property
    def last_updated(self) -> date:
        return self.versions[-1].as_of

    @property
    def latest(self) -> EventVersion:
        return self.versions[-1]

    def visible_at(self, t: date) -> "Event | None":
        """The event as it looked at the end of day ``t``: later versions, sources and settlement cut."""
        versions = [v for v in self.versions if v.as_of <= t]
        if not versions:
            return None
        cutoff = end_of_day(t)
        evidence = [e for e in self.evidence if e.available_at < cutoff]
        settlement = self.settlement if self.settlement and self.settlement.settled_at <= t else None
        return self.model_copy(update={"versions": versions, "evidence": evidence, "settlement": settlement})

    def has_synthetic_part(self) -> bool:
        return self.synthetic or any(v.synthetic for v in self.versions)


class EventSummary(BaseModel):
    """One row in a list: the latest visible state of an event."""

    event_id: str
    title: str
    implementer: Implementer
    affected_markets: list[Implementer]
    instrument_group: InstrumentGroup
    direction: Direction
    product_text: str
    hs_codes: list[str]
    product_scope: ProductScope
    sectors: list[Sector]
    impact_channel: ImpactChannel | None
    stage: Stage
    severity: Severity
    prob_in_force_within_8w: float
    expected_effective_date: date | None
    measure_summary: str
    first_seen: date
    last_updated: date
    version_count: int
    evidence_count: int
    settled: bool
    synthetic: bool  # the event, or any of its visible versions, is fabricated demo data

    @classmethod
    def of(cls, e: Event) -> "EventSummary":
        v = e.latest
        return cls(
            event_id=e.event_id, title=e.title, implementer=e.implementer,
            affected_markets=e.affected_markets, instrument_group=e.instrument_group,
            direction=e.direction, product_text=e.product_text, hs_codes=e.hs_codes,
            product_scope=e.product_scope, sectors=e.sectors, impact_channel=e.impact_channel,
            stage=v.stage, severity=v.severity, prob_in_force_within_8w=v.prob_in_force_within_8w,
            expected_effective_date=v.expected_effective_date, measure_summary=v.measure_summary,
            first_seen=e.first_seen, last_updated=e.last_updated, version_count=len(e.versions),
            evidence_count=len(e.evidence), settled=e.settlement is not None,
            synthetic=e.has_synthetic_part(),
        )


class TimelineItem(BaseModel):
    at: datetime
    kind: Literal["evidence", "version", "settlement"]
    ref_id: str
    label: str
    synthetic: bool = False


class EventDetail(EventSummary):
    versions: list[EventVersion]
    evidence: list[EvidenceItem]
    gta: GTALink
    settlement: Settlement | None
    provenance: Provenance
    timeline: list[TimelineItem]
    as_of: date


# --- Profiles ------------------------------------------------------------------------


class HSCodeLabel(BaseModel):
    code: HSCode
    label: str = ""
    sector: Sector | None = None


class ProfileFields(BaseModel):
    role: Role = "importer"
    home_market: Market = "US"
    counterpart_countries: list[CountryCode] = Field(default_factory=list)
    hs_codes: list[HSCodeLabel] = Field(default_factory=list)
    sectors: list[Sector] = Field(default_factory=list)

    @field_validator("counterpart_countries", mode="before")
    @classmethod
    def _norm_countries(cls, v):
        if v is None:
            return []
        out: list[str] = []
        for c in v:
            n = normalise_country(str(c))
            if n not in out:
                out.append(n)
        return out


class ProfileDraft(ProfileFields):
    """What the parser understood. The user checks and edits it before creating a profile."""

    raw_text: str
    parse_method: ParseMethod
    notes: list[str] = Field(default_factory=list)


class ParseRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class ProfileCreate(ProfileFields):
    raw_text: str = Field(default="", max_length=2000)
    confirmed: bool = False
    parse_method: ParseMethod | None = None


class ProfileUpdate(BaseModel):
    """PATCH body: only the fields given change."""

    raw_text: str | None = Field(default=None, max_length=2000)
    role: Role | None = None
    home_market: Market | None = None
    counterpart_countries: list[CountryCode] | None = None
    hs_codes: list[HSCodeLabel] | None = None
    sectors: list[Sector] | None = None
    confirmed: bool | None = None

    @field_validator("counterpart_countries", mode="before")
    @classmethod
    def _norm_countries(cls, v):
        return None if v is None else ProfileFields._norm_countries(v)


class Profile(ProfileCreate):
    profile_id: str
    created_at: datetime
    updated_at: datetime


class LLMProfile(BaseModel):
    """Gemini's response schema for profile parsing. Labels and validation are added by us."""

    role: Role
    home_market: Market | None = None
    counterpart_countries: list[str] = Field(default_factory=list, description="ISO 3166-1 alpha-2 codes; EU members as EU")
    hs_codes: list[str] = Field(default_factory=list, description="HS-4 codes, 4 digits, for the goods the business trades")
    sectors: list[Sector] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list, description="Short notes on anything assumed or unclear")


# --- Brief and alerts --------------------------------------------------------------------


class Match(BaseModel):
    score: float
    relevance: Literal["direct", "indirect"]
    side: Literal["import", "export"]  # which side of the user's trade the measure hits
    product_match: Literal["hs", "sector", "all_products", "undetermined"]
    reasons: list[str]


class SuggestedAction(BaseModel):
    code: ActionCode
    title: str
    text: str


class VersionChange(BaseModel):
    kind: ChangeKind
    kinds: list[ChangeKind]
    label: str
    from_version: int | None = None
    to_version: int
    from_stage: Stage | None = None
    to_stage: Stage
    from_prob: float | None = None
    to_prob: float
    from_effective_date: date | None = None
    to_effective_date: date | None = None


class BriefItem(BaseModel):
    event: EventSummary
    match: Match
    change: VersionChange
    impact_channel: ImpactChannel | None
    action: SuggestedAction
    evidence: list[EvidenceItem]


class Meta(BaseModel):
    demo_data: bool
    seed: str
    note: str = ""


class BriefCounts(BaseModel):
    matched: int
    new: int
    changed: int
    watching: int


class Brief(BaseModel):
    profile_id: str
    profile_confirmed: bool
    as_of: date
    brief_date: date  # the Monday the brief is published
    window_start: date
    window_end: date  # inclusive: news through this day
    new_or_changed: list[BriefItem]
    still_watching: list[BriefItem]
    counts: BriefCounts
    meta: Meta


class Alert(BaseModel):
    alert_id: str
    profile_id: str
    event_id: str
    title: str
    trigger: Trigger
    trigger_label: str
    issued_at: date
    from_version: int | None
    to_version: int
    from_stage: Stage | None
    to_stage: Stage
    from_prob: float | None
    to_prob: float
    expected_effective_date: date | None
    days_to_effective: int | None
    severity: Severity
    impact_channel: ImpactChannel | None
    match: Match
    action: SuggestedAction
    measure_summary: str
    synthetic: bool


class AlertList(BaseModel):
    profile_id: str
    as_of: date
    since: date | None
    items: list[Alert]
    meta: Meta


# --- Explorer ------------------------------------------------------------------------


class EventFilter(BaseModel):
    """Structured search. Also Gemini's response schema for natural-language search."""

    market: Implementer | None = Field(default=None, description="Matches the implementer or any affected market")
    implementer: Implementer | None = None
    instrument_group: InstrumentGroup | None = None
    stage: Stage | None = None
    severity: Severity | None = None
    direction: Direction | None = None
    hs: str | None = Field(default=None, description="HS-2 or HS-4 prefix, digits only")
    sector: Sector | None = None
    q: str | None = Field(default=None, description="Remaining free-text keywords")


class EventList(BaseModel):
    items: list[EventSummary]
    total: int
    limit: int
    offset: int
    as_of: date
    meta: Meta


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    as_of: date | None = None
    limit: int = Field(default=50, ge=1, le=200)


class SearchResult(EventList):
    query: str
    interpreted: EventFilter
    method: Literal["gemini", "rules", "rules_fallback"]


# --- Report card ------------------------------------------------------------------------


class ReportCardCell(BaseModel):
    key: str
    issued: int
    eligible: int
    materialized: int
    hit_rate: float | None
    mean_predicted_prob: float | None
    brier: float | None
    baseline_brier: float | None
    median_lead_time_days: float | None


class CalibrationBin(BaseModel):
    lo: float
    hi: float
    n: int
    mean_predicted: float | None
    observed_rate: float | None


class Calibration(BaseModel):
    model: list[CalibrationBin]
    baseline: list[CalibrationBin]
    model_brier: float | None
    baseline_brier: float | None
    baseline_description: str


class Pending(BaseModel):
    events: int
    warnings: int
    eligible: int
    earliest_settlement: date | None


class ReportCard(BaseModel):
    as_of: date
    settled_events: int
    totals: ReportCardCell
    by_market: list[ReportCardCell]
    by_instrument: list[ReportCardCell]
    calibration: Calibration
    pending: Pending
    eligibility_rule: str
    demo_data: Literal[True] = True
    note: str

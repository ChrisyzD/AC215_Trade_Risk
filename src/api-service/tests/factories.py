"""Builders for hand-made events, so each test states only what it cares about."""

from datetime import UTC, date, datetime, timedelta

from trade_risk_api.models import (
    Event,
    EventVersion,
    EvidenceItem,
    HSCodeLabel,
    Profile,
    Provenance,
    Settlement,
)

BUILT = datetime(2026, 10, 19, tzinfo=UTC)


def d(s: str) -> date:
    return date.fromisoformat(s)


def version(no: int, as_of: str, stage: str = "proposal", prob: float = 0.3, *, severity: str = "medium",
            eff: str | None = None, synthetic: bool = False, in_force_at_issue: bool | None = None) -> EventVersion:
    t = d(as_of)
    return EventVersion(
        version_no=no, as_of=t, horizon_end=t + timedelta(days=56), stage=stage, severity=severity,
        prob_in_force_within_8w=prob, probability_rationale="test", expected_effective_date=d(eff) if eff else None,
        already_in_force_at_issue=(stage == "in_force") if in_force_at_issue is None else in_force_at_issue,
        measure_summary=f"test summary, {stage}", synthetic=synthetic,
    )


def evidence(rid: str, at: str, synthetic: bool = False) -> EvidenceItem:
    return EvidenceItem(gkg_record_id=rid, url=f"https://example.com/{rid}", source="example.com",
                        title=f"Story {rid}", available_at=datetime.fromisoformat(at), text_source="gkg_card",
                        synthetic=synthetic)


def event(event_id: str, versions: list[EventVersion], **over) -> Event:
    fields = dict(
        event_id=event_id, title=f"Event {event_id}", implementer="US", affected_markets=["CN"],
        instrument_group="import_barrier", direction="restrictive", product_text="flat-rolled steel",
        hs_codes=["72"], product_scope="specific", sectors=["metals"], impact_channel="landed_cost",
        versions=versions, evidence=[],
        provenance=Provenance(kind="baseline", built_at=BUILT, builder_version="test"),
    )
    fields.update(over)
    return Event(**fields)


def settled(event_id: str, versions: list[EventVersion], outcome: str, actual: str | None, **over) -> Event:
    return event(
        event_id, versions, synthetic=True,
        settlement=Settlement(settled_at=versions[-1].horizon_end, outcome=outcome,
                              actual_effective_date=d(actual) if actual else None, source="synthetic"),
        provenance=Provenance(kind="synthetic", built_at=BUILT, builder_version="test"), **over,
    )


def profile(**over) -> Profile:
    fields = dict(
        profile_id="pf-test", created_at=BUILT, updated_at=BUILT, raw_text="test", role="importer",
        home_market="US", counterpart_countries=["CN"],
        hs_codes=[HSCodeLabel(code="7208", label="Flat-rolled steel", sector="metals")],
        sectors=["metals"], confirmed=True,
    )
    fields.update(over)
    return Profile(**fields)

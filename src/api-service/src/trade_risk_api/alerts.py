"""Alerts: sent only when a matched event changes state seriously. Severity alone never alerts."""

import hashlib
from datetime import date

from trade_risk_api import actions, config
from trade_risk_api.brief import meta_for
from trade_risk_api.matching import match
from trade_risk_api.models import Alert, AlertList, Event, EventVersion, Profile
from trade_risk_api.store import Store
from trade_risk_api.vocab import LABELS, STAGE_ORDER


def _near(v: EventVersion | None) -> bool:
    if v is None or v.expected_effective_date is None:
        return False
    days = (v.expected_effective_date - v.as_of).days
    return 0 <= days <= config.ALERT_EFFECTIVE_WITHIN_DAYS


def triggers(before: EventVersion | None, after: EventVersion) -> list[str]:
    """The serious changes between two consecutive versions (``before`` None: first version)."""
    out: list[str] = []
    if before is None:
        if after.stage in ("passed", "in_force"):
            out.append("new_late_stage")
    else:
        s0, s1 = STAGE_ORDER[before.stage], STAGE_ORDER[after.stage]
        if s1 > s0:
            out.append("stage_advanced")
        elif s1 < s0:
            out.append("stage_reverted")
        t = config.ALERT_PROB_THRESHOLD
        if before.prob_in_force_within_8w < t <= after.prob_in_force_within_8w:
            out.append("probability_crossed")
    if _near(after) and not _near(before):
        out.append("effective_date_near")
    return out


def alert_id(profile_id: str, event_id: str, version_no: int, trigger: str) -> str:
    key = f"{profile_id}|{event_id}|{version_no}|{trigger}"
    return "al-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def alerts_for_event(profile: Profile, e: Event) -> list[Alert]:
    m = match(profile, e)
    if m is None:
        return []
    out: list[Alert] = []
    prev: EventVersion | None = None
    for v in e.versions:
        for trig in triggers(prev, v):
            eff = v.expected_effective_date
            out.append(Alert(
                alert_id=alert_id(profile.profile_id, e.event_id, v.version_no, trig),
                profile_id=profile.profile_id,
                event_id=e.event_id,
                title=e.title,
                trigger=trig,
                trigger_label=LABELS["trigger"][trig],
                issued_at=v.as_of,
                from_version=prev.version_no if prev else None,
                to_version=v.version_no,
                from_stage=prev.stage if prev else None,
                to_stage=v.stage,
                from_prob=prev.prob_in_force_within_8w if prev else None,
                to_prob=v.prob_in_force_within_8w,
                expected_effective_date=eff,
                days_to_effective=(eff - v.as_of).days if eff else None,
                severity=v.severity,
                impact_channel=actions.impact_channel_for(e.instrument_group, m.side),
                match=m,
                action=actions.suggested_action(
                    e.instrument_group, e.direction, v.stage, m.side,
                    implementer=e.implementer, product_text=e.product_text, expected_effective_date=eff,
                    product_scope=e.product_scope,
                ),
                measure_summary=v.measure_summary,
                synthetic=v.synthetic or e.synthetic,
            ))
        prev = v
    return out


def build_alerts(store: Store, profile: Profile, as_of: date, since: date | None = None) -> AlertList:
    items: list[Alert] = []
    for e in store.visible(as_of):
        items.extend(a for a in alerts_for_event(profile, e) if since is None or a.issued_at >= since)
    items.sort(key=lambda a: (a.issued_at, a.event_id, a.trigger), reverse=True)
    return AlertList(profile_id=profile.profile_id, as_of=as_of, since=since, items=items,
                     meta=meta_for(store, any(a.synthetic for a in items)))

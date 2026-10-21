"""The Monday brief: matched events split into "new or changed" and "still watching"."""

from datetime import date, timedelta

from trade_risk_api import actions, config
from trade_risk_api.matching import rank
from trade_risk_api.models import (
    Brief,
    BriefCounts,
    BriefItem,
    EventSummary,
    EventVersion,
    Meta,
    Profile,
    VersionChange,
)
from trade_risk_api.store import Store
from trade_risk_api.vocab import LABELS, STAGE_ORDER


def brief_window(as_of: date) -> tuple[date, date, date]:
    """(brief_date, window_start, window_end). The brief is published on the Monday on or before
    ``as_of`` and covers the seven days before it, Monday to Sunday."""
    brief_date = as_of - timedelta(days=as_of.weekday())
    return brief_date, brief_date - timedelta(days=7), brief_date - timedelta(days=1)


def _pct(p: float) -> str:
    return f"{round(p * 100)}%"


def diff(before: EventVersion | None, after: EventVersion) -> VersionChange:
    """What changed between two versions of one event."""
    if before is None:
        return VersionChange(kind="new", kinds=["new"], label="New", to_version=after.version_no,
                             to_stage=after.stage, to_prob=after.prob_in_force_within_8w,
                             to_effective_date=after.expected_effective_date)
    kinds: list[str] = []
    labels: list[str] = []
    s0, s1 = STAGE_ORDER[before.stage], STAGE_ORDER[after.stage]
    if s1 > s0:
        kinds.append("stage_advanced")
        labels.append(f"Stage ↑ {LABELS['stage'][before.stage]} → {LABELS['stage'][after.stage]}")
    elif s1 < s0:
        kinds.append("stage_reverted")
        labels.append(f"Stage ↓ {LABELS['stage'][before.stage]} → {LABELS['stage'][after.stage]}")
    dp = after.prob_in_force_within_8w - before.prob_in_force_within_8w
    if abs(dp) >= config.BRIEF_PROB_DELTA - 1e-9:
        kinds.append("probability_changed")
        labels.append(f"Probability {_pct(before.prob_in_force_within_8w)} → {_pct(after.prob_in_force_within_8w)}")
    if before.expected_effective_date != after.expected_effective_date:
        kinds.append("effective_date_changed")
        d = after.expected_effective_date
        labels.append(f"Effective date {d.isoformat()}" if d else "Effective date withdrawn")
    if before.severity != after.severity:
        kinds.append("severity_changed")
        labels.append(f"Severity {before.severity} → {after.severity}")
    if not kinds:
        kinds, labels = ["unchanged"], ["No change"]
    return VersionChange(
        kind=kinds[0], kinds=kinds, label=" · ".join(labels),
        from_version=before.version_no, to_version=after.version_no,
        from_stage=before.stage, to_stage=after.stage,
        from_prob=before.prob_in_force_within_8w, to_prob=after.prob_in_force_within_8w,
        from_effective_date=before.expected_effective_date, to_effective_date=after.expected_effective_date,
    )


def build_brief(store: Store, profile: Profile, as_of: date) -> Brief:
    brief_date, start, end = brief_window(as_of)
    # Point in time: the brief sees only versions published before its Monday.
    events = [e for e in store.visible(end) if e.settlement is None and e.latest.horizon_end >= brief_date]
    new_or_changed: list[BriefItem] = []
    watching: list[BriefItem] = []
    n_new = n_changed = 0
    for e, m in rank(profile, events):
        latest = e.latest
        before = [v for v in e.versions if v.as_of < start]
        change = diff(before[-1] if before else None, latest)
        channel = actions.impact_channel_for(e.instrument_group, m.side)
        item = BriefItem(
            event=EventSummary.of(e),
            match=m,
            change=change,
            impact_channel=channel,
            action=actions.suggested_action(
                e.instrument_group, e.direction, latest.stage, m.side,
                implementer=e.implementer, product_text=e.product_text,
                expected_effective_date=latest.expected_effective_date, product_scope=e.product_scope,
            ),
            evidence=sorted(e.evidence, key=lambda x: x.available_at, reverse=True)[:3],
        )
        if change.kind == "new":
            n_new += 1
            new_or_changed.append(item)
        elif change.kind != "unchanged":
            n_changed += 1
            new_or_changed.append(item)
        else:
            watching.append(item)
    items = new_or_changed + watching
    return Brief(
        profile_id=profile.profile_id,
        profile_confirmed=profile.confirmed,
        as_of=as_of,
        brief_date=brief_date,
        window_start=start,
        window_end=end,
        new_or_changed=new_or_changed,
        still_watching=watching,
        counts=BriefCounts(matched=len(items), new=n_new, changed=n_changed, watching=len(watching)),
        meta=meta_for(store, any(i.event.synthetic for i in items)),
    )


def meta_for(store: Store, synthetic: bool) -> Meta:
    note = ("Includes synthetic demo data: earlier event versions and settled [DEMO] events are "
            "fabricated for the skeleton. Latest versions and sources are from the 2026-10-18 baseline run."
            if synthetic else "")
    return Meta(demo_data=synthetic, seed=store.seed, note=note)

"""The report card: how settled warnings turned out.

A warning is one published event version. Per CLAUDE.md, warnings issued when the measure had
already passed or was in force are excluded from calibration statistics ("eligible" below).
A warning materialized if the measure was in force on or before its 8-week horizon.
"""

from dataclasses import dataclass
from datetime import date
from statistics import mean, median

from trade_risk_api import config
from trade_risk_api.models import (
    Calibration,
    CalibrationBin,
    Event,
    Pending,
    ReportCard,
    ReportCardCell,
)
from trade_risk_api.store import Store

# Naive baseline: a fixed prior by stage, no news reading at all.
STAGE_PRIOR = {"rumor": 0.10, "proposal": 0.35, "passed": 0.80, "in_force": 0.95}
BASELINE_DESCRIPTION = "A fixed prior by stage: rumor 10%, proposal 35%. It ignores the news."
ELIGIBILITY_RULE = (
    "Only warnings issued at the rumor or proposal stage count. Warnings issued when the measure "
    "had already passed or was in force are excluded."
)


@dataclass
class Warning:
    market: str
    instrument_group: str
    as_of: date
    stage: str
    prob: float
    eligible: bool
    materialized: bool
    lead_days: int | None

    @property
    def baseline(self) -> float:
        return STAGE_PRIOR[self.stage]


def warnings_of(e: Event) -> list[Warning]:
    s = e.settlement
    assert s is not None
    out = []
    for v in e.versions:
        eligible = v.stage in config.ELIGIBLE_STAGES and not v.already_in_force_at_issue
        hit = (
            s.outcome == "in_force"
            and s.actual_effective_date is not None
            and s.actual_effective_date <= v.horizon_end
        )
        lead = (s.actual_effective_date - v.as_of).days if hit and s.actual_effective_date else None
        market = e.implementer if e.implementer in config.MARKETS else "other"
        out.append(Warning(market, e.instrument_group, v.as_of, v.stage, v.prob_in_force_within_8w,
                           eligible, hit, lead))
    return out


def _brier(pairs: list[tuple[float, bool]]) -> float | None:
    return round(mean((p - y) ** 2 for p, y in pairs), 4) if pairs else None


def cell(key: str, ws: list[Warning]) -> ReportCardCell:
    el = [w for w in ws if w.eligible]
    hits = [w for w in el if w.materialized]
    leads = [w.lead_days for w in hits if w.lead_days is not None]
    return ReportCardCell(
        key=key,
        issued=len(ws),
        eligible=len(el),
        materialized=len(hits),
        hit_rate=round(len(hits) / len(el), 4) if el else None,
        mean_predicted_prob=round(mean(w.prob for w in el), 4) if el else None,
        brier=_brier([(w.prob, w.materialized) for w in el]),
        baseline_brier=_brier([(w.baseline, w.materialized) for w in el]),
        median_lead_time_days=float(median(leads)) if leads else None,
    )


def bins(pairs: list[tuple[float, bool]]) -> list[CalibrationBin]:
    edges = config.CALIBRATION_BINS
    out = []
    for i, (lo, hi) in enumerate(zip(edges, edges[1:])):
        last = i == len(edges) - 2
        inside = [(p, y) for p, y in pairs if lo <= p < hi or (last and p == hi)]
        out.append(CalibrationBin(
            lo=lo, hi=hi, n=len(inside),
            mean_predicted=round(mean(p for p, _ in inside), 4) if inside else None,
            observed_rate=round(mean(1.0 if y else 0.0 for _, y in inside), 4) if inside else None,
        ))
    return out


def build_report_card(
    store: Store, as_of: date, market: str | None = None, instrument_group: str | None = None
) -> ReportCard:
    visible = store.visible(as_of)

    def keep(e: Event) -> bool:
        return (market is None or e.implementer == market) and (
            instrument_group is None or e.instrument_group == instrument_group
        )

    settled = [e for e in visible if e.settlement is not None and keep(e)]
    open_ = [e for e in visible if e.settlement is None and keep(e)]
    ws = [w for e in settled for w in warnings_of(e)]
    el = [w for w in ws if w.eligible]

    markets = sorted({w.market for w in ws}, key=lambda m: (m not in config.MARKETS, config.MARKETS.index(m) if m in config.MARKETS else 0, m))
    instruments = sorted({w.instrument_group for w in ws})

    pending_eligible = [
        v for e in open_ for v in e.versions
        if v.stage in config.ELIGIBLE_STAGES and not v.already_in_force_at_issue
    ]
    return ReportCard(
        as_of=as_of,
        settled_events=len(settled),
        totals=cell("all", ws),
        by_market=[cell(m, [w for w in ws if w.market == m]) for m in markets],
        by_instrument=[cell(i, [w for w in ws if w.instrument_group == i]) for i in instruments],
        calibration=Calibration(
            model=bins([(w.prob, w.materialized) for w in el]),
            baseline=bins([(w.baseline, w.materialized) for w in el]),
            model_brier=_brier([(w.prob, w.materialized) for w in el]),
            baseline_brier=_brier([(w.baseline, w.materialized) for w in el]),
            baseline_description=BASELINE_DESCRIPTION,
        ),
        pending=Pending(
            events=len(open_),
            warnings=sum(len(e.versions) for e in open_),
            eligible=len(pending_eligible),
            earliest_settlement=min((v.horizon_end for v in pending_eligible), default=None),
        ),
        eligibility_rule=ELIGIBILITY_RULE,
        note=("Demo data. Settlement labels from Global Trade Alert and WTO ePing are not collected yet, "
              "so every settled warning here is synthetic. Pending counts are real baseline events."),
    )

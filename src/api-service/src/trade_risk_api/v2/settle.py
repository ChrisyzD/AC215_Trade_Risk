"""Settling a frozen forecast against the official record (step 3 of docs/official-verification/PLAN.md).

`settle(forecast, record, as_of, reports)` is a pure function: the forecast as frozen by forecast.freeze, the record as
built (official.prepare), the time it is settled at, and for a forecast that rests on news alone the frozen reports
(forecast.snapshot). It gives one of

- `not_due`: too early (before the forecast's due time, or the record was built before it);
- `happened` (y = 1) or `did_not_happen` (y = 0), with the evidence: the documents, dates and rates it rests on;
- `void` (y = None): the record cannot answer (the measure is gone from it, or it holds no rate to compare).

What each question asks of the record:

- q1: a measure the frozen reports link to as of the due time (official.link, documents public by then) has a document
  dated after the forecast was issued and by the due time.
- q2: the measure, as it stood one grace week after the date D, was in force with a start on or before D (the start
  as the signed text or CBP states it, as the registry's schedule reads them). Void when CBP's messages show the
  measure applied but the record holds no start for it (a quota opened in tranches): the record cannot say when.
- q3_date: no decided document of the measure (the linked one; else whatever the frozen reports link to by the due
  time) sets a start between the day before the forecast and the announced day: it took effect later, or not at all.
  A start set before the forecast belongs to an earlier step and does not count.
- q3_rate: the highest duty rate the measure's documents decided since the forecast set, by the due time, is below
  the announced rate (by more than half a point). With no measure, or no decision since the forecast, the announced
  rate was not imposed: lower. A decision whose documents state no rate, or an AD/CVD case (the record holds no
  margins): void.

The record used is whatever build is current when settling; a document published after a forecast was settled does not
reopen it (forecast.settle_all never rewrites a settled line).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from trade_risk_api.v2 import official

ts = official.ts
RATE_TOLERANCE = 0.5          # percentage points


def iso(t: datetime | None) -> str | None:
    return t.astimezone(UTC).isoformat(timespec="seconds") if t else None


def _out(outcome: str, as_of: datetime, data: dict, **evidence) -> dict:
    y = {"happened": 1, "did_not_happen": 0}.get(outcome)
    return {"outcome": outcome, "y": y, "settled_at": iso(as_of), "record_built_at": data.get("built_at"),
            "evidence": evidence}


def document(d: dict, t: datetime) -> dict:
    """A timeline entry as a settlement (and the track record) cites it."""
    return {"date": d.get("date") or t.date().isoformat(), "title": d.get("title"), "url": d.get("url"),
            "source": d.get("source_label"), "stage": d.get("stage")}


def _measures(f: dict, data: dict, due: datetime, reports: list[dict] | None) -> list[dict] | None:
    """The measures a Q3 forecast is about: its linked measure, else what the frozen reports link to by due. None when
    its measure is gone from the record."""
    mid = f["event"].get("measure_id")
    if mid:
        m = data["by_id"].get(mid)
        return [m] if m else None
    return [k.view.m for k in official.link(reports or [], data, due)]


def q2_outcome(m: dict, by: datetime, due: datetime) -> tuple[int | None, dict]:
    """Was the measure in force by `by`, as the record stood at `due`? (1, 0 or None when the record cannot say, and
    the evidence.) Shared with scripts/base_rates.py, so the base rates count what settlement settles."""
    v = official.view(m, due)
    start = v.effective_at() if v else None
    ev = {"measure_id": m["measure_id"], "stage": v.stage if v else None, "start": iso(start), "by": iso(by)}
    if v and v.stage == "in_force" and start and start <= by:
        return 1, {**ev, "in_force_evidence": m.get("in_force_evidence")}
    if v and start is None and any(d.get("source") == "csms" for d in v.docs):
        return None, {**ev, "reason": "CBP's messages show the measure applied, but the record holds no start for it"}
    return 0, ev


def settle(f: dict, data: dict, as_of: datetime, reports: list[dict] | None = None) -> dict:
    """One frozen forecast, settled as of as_of (module docstring)."""
    due = ts(f["due"])
    built = ts(data.get("as_of"))
    if as_of < due or (built is not None and built < due):
        return {"outcome": "not_due"}
    issued = ts(f["issued_at"])
    ev = f["event"]
    q = f["question"]
    if q == "q1":
        if reports is None:
            return _out("void", as_of, data, reason="the frozen reports are missing")
        new = []
        for k in official.link(reports, data, due):
            new += [(t, k.view, d) for d, t in zip(k.view.docs, k.view.times) if issued < t <= due]
        if not new:
            return _out("did_not_happen", as_of, data, linked=[])
        t, v, d = min(new, key=lambda x: x[0])
        return _out("happened", as_of, data, measure_id=v.id, measure_title=v.m.get("title"), first=document(d, t),
                    linked=sorted({x[1].id for x in new}))
    if q == "q2":
        m = data["by_id"].get(ev["measure_id"])
        if m is None:
            return _out("void", as_of, data, reason="the measure is no longer in the record")
        y, evidence = q2_outcome(m, ts(ev["by"]), due)
        return _out({1: "happened", 0: "did_not_happen", None: "void"}[y], as_of, data, **evidence)
    if q == "q3_date":
        ms = _measures(f, data, due, reports)
        if ms is None:
            return _out("void", as_of, data, reason="the measure is no longer in the record")
        announced = datetime.fromisoformat(ev["announced"]).replace(tzinfo=UTC)
        lo, hi = issued - timedelta(days=1), announced + timedelta(days=1, hours=12)
        starts = sorted((t, m["measure_id"]) for m in ms if (v := official.view(m, due)) for t in v.starts())
        on_time = [(t, mid) for t, mid in starts if lo <= t <= hi]
        if on_time:
            return _out("did_not_happen", as_of, data, measure_id=on_time[0][1], start=iso(on_time[0][0]),
                        announced=ev["announced"])
        later = [(t, mid) for t, mid in starts if t > hi]
        return _out("happened", as_of, data, announced=ev["announced"],
                    measure_id=later[0][1] if later else (ms[0]["measure_id"] if ms else None),
                    start=iso(later[0][0]) if later else None, measures=[m["measure_id"] for m in ms])
    if q == "q3_rate":
        ms = _measures(f, data, due, reports)
        if ms is None:
            return _out("void", as_of, data, reason="the measure is no longer in the record")
        announced = float(ev["announced_rate"])
        if any(m["instrument"] == "adcvd" for m in ms):
            return _out("void", as_of, data, reason="the record holds no AD/CVD margins",
                        measures=[m["measure_id"] for m in ms])
        since = issued - timedelta(days=1)
        decided = [(t, d) for m in ms if (v := official.view(m, due)) for d, t in zip(v.docs, v.times)
                   if t >= since and d.get("stage") in ("passed", "in_force")]
        if not decided:
            return _out("happened", as_of, data, announced_rate=announced, rates=[],
                        measures=[m["measure_id"] for m in ms],
                        reason="no official decision since the forecast: the announced rate was not imposed")
        rates = sorted({float(r) for _, d in decided for r in d.get("rates") or []})
        if not rates:
            return _out("void", as_of, data, reason="the decision's documents state no rate",
                        measures=[m["measure_id"] for m in ms], decided=[document(d, t) for t, d in decided[:3]])
        lower = max(rates) < announced - RATE_TOLERANCE
        return _out("happened" if lower else "did_not_happen", as_of, data, announced_rate=announced, rates=rates,
                    measures=[m["measure_id"] for m in ms])
    return _out("void", as_of, data, reason=f"unknown question {q}")

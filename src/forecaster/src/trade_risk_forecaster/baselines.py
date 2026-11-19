"""The three baselines path (a) and path (b) must beat (PLAN sections 0 and 3.6), on a weekly panel.

Panel: one row per action candidate per Monday ``t``, from the week its first official document
became available until it took effect, was terminated, or the data ends. Each row holds only what
was knowable at ``t`` (stage events with ``available_at <= t``) and the outcome: whether a
scheduled effective date falls in ``(t, t + horizon]``.

Settlement here is **provisional**: it uses the effective date the notice scheduled, not one
verified against the HTS (PLAN 4.2). That makes the "announced date" baseline look better than it
will once verification exists, because a scheduled date is never wrong by construction here.

Baselines, all fitted on the rows they are given (call them on development rows only):
1. ``stage``: P(effective within horizon | stage at t).
2. ``stage_duration``: the same, by stage and weeks in stage (0-4, 5-12, 13+).
3. ``announced``: if a scheduled effective date known at t falls within the horizon, the rate at
   which such rows took effect; otherwise the stage rate.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

HORIZON_DAYS = 56
DOC_STAGES = ["petition", "initiated", "proposed", "determination", "final", "modified"]
END_STAGES = {"terminated"}


def _events(stage_events: pd.DataFrame) -> pd.DataFrame:
    ev = stage_events.copy()
    ev["known_at"] = pd.to_datetime(ev["available_at"], utc=True).dt.tz_localize(None)
    ev["date"] = pd.to_datetime(ev["date"])
    return ev


def build_panel(stage_events: pd.DataFrame, candidates: list[str], end: pd.Timestamp,
                horizon_days: int = HORIZON_DAYS, doc_stages: list[str] | None = None) -> pd.DataFrame:
    """Weekly as-of rows for ``candidates``. Uses only events known by each row's Monday.

    ``doc_stages`` are the stage names that set a candidate's stage (default: the Section 301 ladder).
    """
    ev = _events(stage_events[stage_events["candidate_id"].isin(candidates)])
    doc_stages = doc_stages or DOC_STAGES
    rows = []
    for cid, g in ev.groupby("candidate_id"):
        docs = g[g["stage"].isin(list(doc_stages) + sorted(END_STAGES))].sort_values("known_at")
        if docs.empty:
            continue
        sched = g[g["stage"] == "scheduled_effective"]
        effective = sched["date"].min() if not sched.empty else pd.NaT
        terminated = g.loc[g["stage"].isin(END_STAGES), "known_at"].min()
        stop = min(x for x in [end, effective, terminated] if pd.notna(x))
        first_doc = docs["known_at"].min()
        t = first_doc.normalize()
        t = t + pd.Timedelta(days=(7 - t.weekday()) % 7)  # first Monday on or after the first document
        while t < stop:
            known = docs[docs["known_at"] <= t]
            if not known.empty:
                last = known.iloc[-1]
                stage_since = known[known["stage"] == last["stage"]]["known_at"].min()
                k_sched = sched[sched["known_at"] <= t]
                announced = k_sched["date"].min() if not k_sched.empty else pd.NaT
                rows.append({
                    "candidate_id": cid, "t": t, "stage": last["stage"],
                    "weeks_in_stage": int((t - stage_since).days // 7),
                    "announced_in_horizon": bool(pd.notna(announced) and t < announced <= t + pd.Timedelta(days=horizon_days)),
                    "y": int(pd.notna(effective) and t < effective <= t + pd.Timedelta(days=horizon_days)),
                    # for the hazard model (hazard.py): what was known at t, and when the outcomes happened
                    "weeks_since_first_doc": int((t - first_doc.normalize()).days // 7),
                    "n_docs_known": len(known),
                    "announced_date": announced,
                    "effective_date": effective,
                    "terminated_at": terminated,
                })
            t += pd.Timedelta(days=7)
    return pd.DataFrame(rows)


def _duration_bucket(w: pd.Series) -> pd.Series:
    return pd.cut(w, [-1, 4, 12, np.inf], labels=["0-4", "5-12", "13+"]).astype(str)


class Baselines:
    """Fitted rates; ``predict`` falls back to the overall rate for unseen cells."""

    def __init__(self, train: pd.DataFrame):
        self.overall = float(train["y"].mean()) if len(train) else 0.0
        self.by_stage = train.groupby("stage")["y"].mean().to_dict()
        tb = train.assign(bucket=_duration_bucket(train["weeks_in_stage"]))
        self.by_stage_dur = tb.groupby(["stage", "bucket"])["y"].mean().to_dict()
        ann = train[train["announced_in_horizon"]]
        self.announced_rate = float(ann["y"].mean()) if len(ann) else None

    def predict(self, rows: pd.DataFrame) -> pd.DataFrame:
        stage = rows["stage"].map(self.by_stage).fillna(self.overall)
        buckets = _duration_bucket(rows["weeks_in_stage"])
        dur = pd.Series([self.by_stage_dur.get((s, b), np.nan) for s, b in zip(rows["stage"], buckets)],
                        index=rows.index).fillna(stage)
        ann = stage.copy()
        if self.announced_rate is not None:
            ann[rows["announced_in_horizon"]] = self.announced_rate
        return pd.DataFrame({"stage": stage, "stage_duration": dur, "announced": ann}, index=rows.index)


def brier(p: pd.Series, y: pd.Series) -> float:
    return float(((p - y) ** 2).mean())


def log_loss(p: pd.Series, y: pd.Series, eps: float = 1e-3) -> float:
    """Mean negative log-likelihood, probabilities clipped to [eps, 1 - eps] (PLAN section 7)."""
    q = np.clip(np.asarray(p, dtype=float), eps, 1 - eps)
    t = np.asarray(y, dtype=float)
    return float(-(t * np.log(q) + (1 - t) * np.log(1 - q)).mean())


def run(registry_dir: Path, dev_end: str = "2023-07-01") -> dict:
    """Fit and score the baselines in-sample on development rows (a description, not a test)."""
    cands = pd.read_parquet(registry_dir / "candidates.parquet")
    events = pd.read_parquet(registry_dir / "stage_events.parquet")
    actions = cands.loc[cands["kind"] == "action", "candidate_id"].tolist()
    panel = build_panel(events, actions, end=pd.Timestamp(dev_end))
    b = Baselines(panel)
    preds = b.predict(panel)
    return {
        "rows": len(panel), "candidates": int(panel["candidate_id"].nunique()), "base_rate": round(b.overall, 3),
        "stage_rates": {k: round(v, 3) for k, v in b.by_stage.items()},
        "announced_rate": None if b.announced_rate is None else round(b.announced_rate, 3),
        "brier_in_sample": {k: round(brier(preds[k], panel["y"]), 4) for k in preds},
        "log_loss_in_sample": {k: round(log_loss(preds[k], panel["y"]), 4) for k in preds},
        # reference rows (PLAN 7): at a ~1.7% event rate Brier alone flatters "never happens"
        "brier_constant": round(brier(pd.Series(b.overall, index=panel.index), panel["y"]), 4),
        "brier_never": round(brier(pd.Series(0.0, index=panel.index), panel["y"]), 4),
        "log_loss_constant": round(log_loss(pd.Series(b.overall, index=panel.index), panel["y"]), 4),
        "log_loss_never": round(log_loss(pd.Series(0.0, index=panel.index), panel["y"]), 4),
        "settlement": "provisional (scheduled dates, not HTS-verified)",
    }

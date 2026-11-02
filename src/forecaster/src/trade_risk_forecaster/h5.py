"""H5: how long do Section 301 actions take to move between stages? (PLAN section 5)

Reads the measure registry's outputs and reports, per action candidate, the days from its first
official document to each later stage, then the distribution. Development period only
(candidates first seen before 2023-07-01): validation and sealed periods are not explored.

Dates: a document stage is dated by when the document became available (public inspection or
publication); ``scheduled_effective`` is dated by the effective date the notice states. Effective
dates are *scheduled*, not verified, until the HTS check exists.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

DEV_END = pd.Timestamp("2023-07-01")
LADDER = ["petition", "initiated", "proposed", "determination", "final", "modified", "scheduled_effective",
          "terminated"]


def first_dates(stage_events: pd.DataFrame) -> pd.DataFrame:
    """One row per candidate, one column per stage: the first date that stage was reached."""
    ev = stage_events.copy()
    ev["when"] = pd.to_datetime(ev["date"])
    doc = ev["stage"] != "scheduled_effective"
    ev.loc[doc, "when"] = pd.to_datetime(ev.loc[doc, "available_at"], utc=True).dt.tz_localize(None).dt.normalize()
    wide = ev[ev["stage"].isin(LADDER)].pivot_table(index="candidate_id", columns="stage", values="when",
                                                    aggfunc="min")
    first_doc = ev[doc].groupby("candidate_id")["when"].min().rename("first_document")
    return wide.join(first_doc, how="right")


def durations(registry_dir: Path) -> pd.DataFrame:
    cands = pd.read_parquet(registry_dir / "candidates.parquet")
    events = pd.read_parquet(registry_dir / "stage_events.parquet")
    actions = cands[cands["kind"] == "action"].set_index("candidate_id")
    wide = first_dates(events[events["candidate_id"].isin(actions.index)])
    wide = wide[wide["first_document"] < DEV_END]
    out = pd.DataFrame(index=wide.index)
    for stage in ["proposed", "final", "scheduled_effective", "terminated"]:
        if stage in wide:
            out[f"days_to_{stage}"] = (wide[stage] - wide["first_document"]).dt.days
    if {"final", "scheduled_effective"} <= set(wide.columns):
        out["days_final_to_effective"] = (wide["scheduled_effective"] - wide["final"]).dt.days
    if {"proposed", "final"} <= set(wide.columns):
        out["days_proposed_to_final"] = (wide["final"] - wide["proposed"]).dt.days
    out["status"] = actions.loc[out.index, "status"]
    return out


def summary(d: pd.DataFrame) -> pd.DataFrame:
    cols = [c for c in d.columns if c.startswith("days_")]
    rows = []
    for c in cols:
        x = d[c].dropna()
        rows.append({"interval": c, "n": len(x), "min": x.min() if len(x) else None,
                     "median": x.median() if len(x) else None, "p75": x.quantile(0.75) if len(x) else None,
                     "max": x.max() if len(x) else None,
                     "share_within_56d": round((x <= 56).mean(), 2) if len(x) else None})
    return pd.DataFrame(rows)

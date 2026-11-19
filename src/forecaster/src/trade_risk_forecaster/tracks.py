"""Weekly panels per track: Section 301, AD/CVD, or both (``instrument`` column tells them apart).

AD/CVD rows carry Commerce features known at ``t`` (``f_*`` flags, ``fw_*`` weeks since), from
``registry_adcvd/commerce_events.parquet``: Commerce's preliminary and final dumping/subsidy findings and
postponements, linked to the ITC case. All are dated by publication, so each row sees only what was published by
its Monday. The outcome (ITC final affirmative, or every number closed) comes from the ITC notices.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd

from .baselines import build_panel

PANEL_END = pd.Timestamp("2025-01-01")  # the sealed period starts here; no row is built on or after it
ADCVD_STAGES = ["itc_instituted", "itc_prelim_aff", "itc_final_phase"]
COMMERCE_FLAGS = ["doc_prelim_aff", "doc_prelim_neg", "doc_final_aff", "doc_final_neg", "doc_prelim_postponed"]
COMMERCE_SINCE = ["doc_initiated", "doc_prelim_aff", "doc_final_aff"]


def registry_dirs() -> tuple[Path, Path]:
    base = Path(os.environ.get("FORECASTER_REGISTRY_DIR", "../measure-registry/data/registry"))
    return base, Path(os.environ.get("FORECASTER_ADCVD_DIR", str(base.parent / "registry_adcvd")))


def panel_301(registry_dir: Path) -> pd.DataFrame:
    c = pd.read_parquet(registry_dir / "candidates.parquet")
    e = pd.read_parquet(registry_dir / "stage_events.parquet")
    p = build_panel(e, c.loc[c["kind"] == "action", "candidate_id"].tolist(), end=PANEL_END)
    return p.assign(instrument="s301")


def commerce_features(panel: pd.DataFrame, commerce: pd.DataFrame) -> pd.DataFrame:
    """Add f_* and fw_* columns: what Commerce had published about each row's case by its Monday."""
    out = panel.copy()
    for s in COMMERCE_FLAGS:
        out[f"f_{s}"] = 0.0
    out["f_doc_final_postponed"] = 0.0
    for s in COMMERCE_SINCE:
        out[f"fw_since_{s}"] = np.nan
    if commerce.empty:
        return out
    ce = commerce.copy()
    ce["known"] = pd.to_datetime(ce["available_at"], utc=True).dt.tz_localize(None)
    ce["final_postponed"] = ce["title"].str.contains("postponement of final", case=False)
    by_case = dict(tuple(ce.groupby("candidate_id")))
    for cid, idx in out.groupby("candidate_id").groups.items():
        g = by_case.get(cid)
        if g is None:
            continue
        ts = out.loc[idx, "t"].to_numpy()
        for s in COMMERCE_FLAGS:
            k = np.sort(g.loc[g["stage"] == s, "known"].to_numpy())
            out.loc[idx, f"f_{s}"] = (np.searchsorted(k, ts, side="right") > 0).astype(float)
        k = np.sort(g.loc[g["final_postponed"], "known"].to_numpy())
        out.loc[idx, "f_doc_final_postponed"] = (np.searchsorted(k, ts, side="right") > 0).astype(float)
        for s in COMMERCE_SINCE:
            k = np.sort(g.loc[g["stage"] == s, "known"].to_numpy())
            if not len(k):
                continue
            pos = np.searchsorted(k, ts, side="right")
            last = np.where(pos > 0, k[np.maximum(pos - 1, 0)], np.datetime64("NaT"))
            weeks = (ts - last) / np.timedelta64(7, "D")
            out.loc[idx, f"fw_since_{s}"] = np.where(pos > 0, np.floor(weeks), np.nan)
    return out


def panel_adcvd(adcvd_dir: Path) -> pd.DataFrame:
    c = pd.read_parquet(adcvd_dir / "candidates.parquet")
    e = pd.read_parquet(adcvd_dir / "stage_events.parquet")
    p = build_panel(e, c["candidate_id"].tolist(), end=PANEL_END, doc_stages=ADCVD_STAGES)
    p = p.merge(c[["candidate_id", "instrument", "mixed"]], on="candidate_id", how="left")
    p["instrument"] = "adcvd"  # one instrument for pooling; the AD/CVD split is a feature, not a track
    p["f_has_cvd"] = p["candidate_id"].map(dict(zip(c["candidate_id"], c["numbers"].map(
        lambda ns: float(any(n.startswith("701") for n in ns))), strict=True)))
    commerce_path = adcvd_dir / "commerce_events.parquet"
    commerce = pd.read_parquet(commerce_path) if commerce_path.exists() else pd.DataFrame()
    return commerce_features(p, commerce)


def load(track: str) -> pd.DataFrame:
    r301, radcvd = registry_dirs()
    if track == "301":
        return panel_301(r301)
    if track == "adcvd":
        return panel_adcvd(radcvd)
    if track == "all":
        both = pd.concat([panel_301(r301), panel_adcvd(radcvd)], ignore_index=True)
        flags = [c for c in both.columns if c.startswith("f_")]
        both[flags] = both[flags].fillna(0.0)
        return both
    raise ValueError(f"unknown track {track!r}: 301, adcvd or all")

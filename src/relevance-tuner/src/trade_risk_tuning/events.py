"""Event cards from layer 3: every relevant or borderline story of the given days, one card per dedupe key.

Layer 3's selected run of each day (processed/layer3/<day>/CURRENT.json) gives the label and tags; the layer-1 run its
manifest names gives the title, source and URL. Rows layer 3 could not judge, and rows labelled none, are left out.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from trade_risk_tuning import config
from trade_risk_tuning.schema import Event

LIST_COLS = ("sectors", "implementers", "affected", "hs_codes", "disruption_countries")
TEXT_COLS = ("summary", "instrument", "direction", "stage", "products", "effective_date", "measure_name",
             "disruption_type", "place", "chokepoint", "disruption_status")


def selected_run(layer_dir: Path) -> Path | None:
    cur = layer_dir / "CURRENT.json"
    if not cur.exists():
        return None
    return layer_dir / "runs" / json.loads(cur.read_text())["run_id"]


def day_frame(day: str, processed: Path | None = None) -> pd.DataFrame:
    """Layer 3's judgments of one day joined with layer 1's titles; empty when layer 3 has not run that day."""
    processed = processed or config.PROCESSED
    run = selected_run(processed / "layer3" / day)
    if run is None:
        return pd.DataFrame()
    m = json.loads((run / "manifest.json").read_text())
    J = pd.read_parquet(run / "judgments.parquet")
    # manifest paths are relative to the processor's data folder, the parent of processed/
    A = pd.read_parquet(processed.parent / m["layer1"]["path"] / "articles.parquet",
                        columns=["GKGRECORDID", "title", "SourceCommonName", "DocumentIdentifier"])
    J = J.merge(A, on="GKGRECORDID", how="left")
    J["day"] = day
    return J


def _list(v) -> list[str]:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return []
    return [str(x) for x in list(v)]


def _text(v) -> str | None:
    return None if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NA else str(v)


def cards(frame: pd.DataFrame) -> list[Event]:
    """Relevant and borderline policy or disruption rows, the earliest article of each dedupe key."""
    if frame.empty:
        return []
    f = frame[(frame["judge_status"] == "ok") & frame["label"].isin(["relevant", "borderline"])
              & frame["category"].isin(["policy", "disruption"])]
    f = f.sort_values("crawl_time", kind="stable").drop_duplicates("dkey")
    out = []
    for r in f.itertuples(index=False):
        d = r._asdict()
        out.append(Event(
            id=d["GKGRECORDID"], dkey=d["dkey"], day=d["day"], crawl_time=str(d["crawl_time"]),
            title=_text(d.get("title")) or "", source=_text(d.get("SourceCommonName")) or "",
            url=_text(d.get("DocumentIdentifier")) or "", label=d["label"], category=d["category"],
            **{c: _list(d.get(c)) for c in LIST_COLS},
            **{c: _text(d.get(c)) for c in TEXT_COLS if c != "summary"}, summary=_text(d.get("summary")) or ""))
    return out


def load(days: list[str], processed: Path | None = None) -> list[Event]:
    seen, out = set(), []
    for day in days:
        for e in cards(day_frame(day, processed)):
            if e.dkey not in seen:   # a story kept again on a later day of the week stays with its first day
                seen.add(e.dkey)
                out.append(e)
    return out


def render(e: Event) -> str:
    """The event as the models read it: title, time, layer 3's summary and the tags that are set."""
    lines = [f"Title: {e.title}", f"Source: {e.source}, seen {e.crawl_time[:16]} UTC",
             f"Kind: {e.category} ({e.label})"]
    if e.summary:
        lines.append(f"Summary: {e.summary}")
    if e.sectors:
        lines.append(f"Sectors: {', '.join(e.sectors)}")
    if e.category == "policy":
        for name, v in (("Implemented by", ", ".join(e.implementers)), ("Affects", ", ".join(e.affected)),
                        ("Instrument", e.instrument), ("Direction", e.direction), ("Stage", e.stage),
                        ("Products", e.products), ("HS codes", ", ".join(e.hs_codes)),
                        ("Effective date", e.effective_date), ("Measure", e.measure_name)):
            if v:
                lines.append(f"{name}: {v}")
    else:
        for name, v in (("Disruption", e.disruption_type), ("Countries", ", ".join(e.disruption_countries)),
                        ("Place", e.place), ("Chokepoint", e.chokepoint if e.chokepoint != "none" else None),
                        ("Status", e.disruption_status)):
            if v:
                lines.append(f"{name}: {v}")
    return "\n".join(lines)

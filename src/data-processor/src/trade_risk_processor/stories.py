"""The stories the app shows, from layer 3: every relevant or borderline policy or disruption article of a day, one per
dedupe key, each with the card the relevance model reads.

A row has the fields of the relevance tuner's export (src/relevance-tuner, `tuner export`), which the API's /v2/stories
was built on, so the API reads a live day and that export the same way. The card must be the text the tuned model was
trained on: render() is the tuner's events.render, copied because the two services do not share code, and
tests/test_live.py compares the two on every kind of row. Three fields are added: available_at, the time from which
the row could be shown (layer 3's point-in-time field), text_source (full_text or gkg_card), and announced_rate (the
duty rate the article states, from prompt v5 on; never in the card).
"""

import json
from pathlib import Path

import pandas as pd

from trade_risk_processor import config, steps_layer3

LIST_COLS = ("sectors", "implementers", "affected", "hs_codes", "disruption_countries")
TEXT_COLS = ("instrument", "direction", "stage", "products", "effective_date", "measure_name", "disruption_type",
             "place", "chokepoint", "disruption_status")


def _list(v) -> list[str]:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return []
    return [str(x) for x in list(v)]


def _text(v) -> str | None:
    return None if v is None or v is pd.NA or (isinstance(v, float) and pd.isna(v)) else str(v)


def _number(v) -> float | None:
    return None if v is None or v is pd.NA or pd.isna(v) else float(v)


def frame(day: str) -> pd.DataFrame:
    """Layer 3's selected judgments of the day with layer 1's title, source and URL; empty when layer 3 has no run."""
    cur = steps_layer3.current(day)
    if cur is None:
        return pd.DataFrame()
    d, m = cur
    J = pd.read_parquet(d / "judgments.parquet")
    A = pd.read_parquet(config.DATA_DIR / m["layer1"]["path"] / "articles.parquet",
                        columns=["GKGRECORDID", "title", "SourceCommonName", "DocumentIdentifier"])
    return J.merge(A, on="GKGRECORDID", how="left")


def countries(e: dict) -> list[str]:
    """Every country code the story names, the tuner's Event.countries(): the acting and affected countries of a
    policy story, the countries of a disruption."""
    return sorted({*e["implementers"], *e["affected"], *e["disruption_countries"]})


def render(e: dict) -> str:
    """The story as the models read it: title, time, layer 3's summary and the tags that are set."""
    lines = [f"Title: {e['title']}", f"Source: {e['source']}, seen {e['crawl_time'][:16]} UTC",
             f"Kind: {e['category']} ({e['label']})"]
    if e["summary"]:
        lines.append(f"Summary: {e['summary']}")
    if e["sectors"]:
        lines.append(f"Sectors: {', '.join(e['sectors'])}")
    if e["category"] == "policy":
        pairs = (("Implemented by", ", ".join(e["implementers"])), ("Affects", ", ".join(e["affected"])),
                 ("Instrument", e["instrument"]), ("Direction", e["direction"]), ("Stage", e["stage"]),
                 ("Products", e["products"]), ("HS codes", ", ".join(e["hs_codes"])),
                 ("Effective date", e["effective_date"]), ("Measure", e["measure_name"]))
    else:
        pairs = (("Disruption", e["disruption_type"]), ("Countries", ", ".join(e["disruption_countries"])),
                 ("Place", e["place"]), ("Chokepoint", e["chokepoint"] if e["chokepoint"] != "none" else None),
                 ("Status", e["disruption_status"]))
    lines += [f"{name}: {v}" for name, v in pairs if v]
    return "\n".join(lines)


def rows(day: str) -> list[dict]:
    """The day's stories, earliest first: judged rows labelled relevant or borderline, in policy or disruption, the
    earliest article of each dedupe key."""
    f = frame(day)
    if f.empty:
        return []
    f = f[(f["judge_status"] == "ok") & f["label"].isin(["relevant", "borderline"])
          & f["category"].isin(["policy", "disruption"])]
    f = f.sort_values("crawl_time", kind="stable").drop_duplicates("dkey")
    out = []
    for d in f.to_dict("records"):
        e = {"id": d["GKGRECORDID"], "dkey": d["dkey"], "day": day, "crawl_time": str(d["crawl_time"]),
             "title": _text(d.get("title")) or "", "source": _text(d.get("SourceCommonName")) or "",
             "url": _text(d.get("DocumentIdentifier")) or "", "label": d["label"], "category": d["category"],
             "summary": _text(d.get("summary")) or "", **{c: _list(d.get(c)) for c in LIST_COLS},
             **{c: _text(d.get(c)) for c in TEXT_COLS}}
        out.append({
            "id": e["id"], "day": day, "crawl_time": e["crawl_time"], "title": e["title"], "source": e["source"],
            "url": e["url"], "category": e["category"], "label": e["label"], "summary": e["summary"],
            "sectors": e["sectors"], "countries": countries(e), "hs_codes": e["hs_codes"],
            "stage": e["stage"] or e["disruption_status"],
            "chokepoint": e["chokepoint"] if e["chokepoint"] not in (None, "none") else None,
            "dkey": e["dkey"], "implementers": e["implementers"], "affected": e["affected"],
            "instrument": e["instrument"], "direction": e["direction"], "products": e["products"],
            "effective_date": e["effective_date"], "measure_name": e["measure_name"],
            "disruption_type": e["disruption_type"], "disruption_countries": e["disruption_countries"],
            "place": e["place"], "card": render(e),
            # not in the card: the card is the text the relevance model was trained on (render)
            "announced_rate": _number(d.get("announced_rate")),
            "available_at": str(d["available_at"]), "text_source": _text(d.get("text_source"))})
    return out


def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return [json.loads(x) for x in fh if x.strip()]

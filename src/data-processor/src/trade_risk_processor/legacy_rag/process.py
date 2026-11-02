"""Clean GKG rows -> trade-related documents -> chunks. Pure functions, no I/O."""

import html

import pandas as pd

from trade_risk_processor.legacy_rag import config


def snapshot_id(start: str, end: str) -> str:
    """The data version: every batch from start to end (inclusive), e.g. gkg-20260901000000-20260901014500."""
    return f"gkg-{start}-{end}"


def themes(v2themes: str | None) -> set[str]:
    """'WB_698_TRADE,123;SANCTIONS,456' -> {'WB_698_TRADE', 'SANCTIONS'}"""
    if not isinstance(v2themes, str):
        return set()
    return {t.split(",")[0] for t in v2themes.split(";") if t}


def countries(v2locations: str | None) -> list[str]:
    """Country names in mention order, one per country code. Each location is type#full name#country code#...;
    the country is the last part of the full name ('Florida, United States' -> 'United States'). Deduplicating by
    code drops demonym matches ('Iranian' and 'Iran' share code IR)."""
    if not isinstance(v2locations, str):
        return []
    seen = {}
    for loc in v2locations.split(";"):
        parts = loc.split("#")
        if len(parts) > 2 and parts[1]:
            seen.setdefault(parts[2] or parts[1], parts[1].split(", ")[-1])
    return list(seen.values())[: config.MAX_LIST_ITEMS]


def organizations(v2orgs: str | None) -> list[str]:
    """'Wto,120;World Bank,560' -> ['Wto', 'World Bank']"""
    if not isinstance(v2orgs, str):
        return []
    out = []
    for o in v2orgs.split(";"):
        name = o.rsplit(",", 1)[0]
        if name and name not in out:
            out.append(name)
    return out[: config.MAX_LIST_ITEMS]


def tone(v2tone: str | None) -> float:
    """The first V2Tone value (average tone, about -10 negative to +10 positive); 0.0 if missing."""
    try:
        return float(v2tone.split(",")[0])
    except (AttributeError, ValueError):
        return 0.0


def build_docs(df: pd.DataFrame) -> pd.DataFrame:
    """Keep trade-related articles (one row per URL) and turn each into a text document plus metadata."""
    rows = []
    for r in df.itertuples(index=False):
        trade = sorted(themes(r.V2Themes) & config.TRADE_THEMES)
        title = html.unescape(r.title).strip() if isinstance(r.title, str) else ""  # GKG keeps entities like &#x2013;
        if not trade or not title:
            continue
        published = r.pub_time if pd.notna(r.pub_time) else r.crawl_time
        cs, orgs = countries(r.V2Locations), organizations(r.V2Organizations)
        text = "\n".join(line for line in [
            title,
            f"Source: {r.SourceCommonName}, published {published:%Y-%m-%d %H:%M} UTC",
            f"Countries: {', '.join(cs)}" if cs else "",
            f"Organizations: {', '.join(orgs)}" if orgs else "",
            f"Trade topics: {', '.join(trade)}",
        ] if line)
        rows.append({
            "doc_id": r.GKGRECORDID,
            "url": r.DocumentIdentifier,
            "source": r.SourceCommonName,
            "title": title,
            "published": published,
            "countries": ", ".join(cs),
            "trade_themes": ", ".join(trade),
            "tone": tone(r.V2Tone),
            "batch_ts": r.batch_ts,
            "text": text,
        })
    docs = pd.DataFrame(rows, columns=["doc_id", "url", "source", "title", "published", "countries",
                                       "trade_themes", "tone", "batch_ts", "text"])
    # The same article can appear in several batches, and syndicated stories run on many sites under one title:
    # keep the first appearance of each URL and of each title
    docs = docs.sort_values(["batch_ts", "doc_id"]).drop_duplicates("url")
    return docs[~docs["title"].str.lower().str.split().str.join(" ").duplicated()].reset_index(drop=True)


def chunk_text(text: str, size: int = config.CHUNK_WORDS, overlap: int = config.CHUNK_OVERLAP) -> list[str]:
    """Split text into windows of `size` words, each overlapping the previous by `overlap` words."""
    if overlap >= size:
        raise ValueError("overlap must be smaller than size")
    words = text.split()
    if len(words) <= size:
        return [text] if words else []
    step = size - overlap
    return [" ".join(words[i:i + size]) for i in range(0, len(words) - overlap, step)]


def chunk_docs(docs: pd.DataFrame) -> pd.DataFrame:
    """One row per chunk, carrying its document's metadata. chunk_id = <doc_id>-<n>, stable across reruns."""
    rows = []
    for d in docs.to_dict("records"):
        for i, piece in enumerate(chunk_text(d["text"])):
            rows.append({**d, "chunk_id": f"{d['doc_id']}-{i}", "chunk_index": i, "text": piece})
    return pd.DataFrame(rows, columns=["chunk_id", "chunk_index", *docs.columns])

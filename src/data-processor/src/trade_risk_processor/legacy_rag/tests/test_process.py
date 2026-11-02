import pandas as pd
import pytest

from trade_risk_processor.legacy_rag import process


def _row(**kw):
    base = {
        "GKGRECORDID": "20260901001500-1",
        "DocumentIdentifier": "https://example.com/a",
        "SourceCommonName": "example.com",
        "V2Themes": "WB_698_TRADE,10;ECON_STOCKMARKET,20",
        "V2Locations": "1#Iran#IR#IR##32#53#IR#5;4#Tehran, Tehran, Iran#IR#IR26##35.7#51.4#-1#9;1#Iranian#IR#IR##32#53#IR#12",
        "V2Organizations": "World Trade Organization,40;Opec,80",
        "V2Tone": "-2.5,1,3.5,4.5,20,0,300",
        "title": "Tariffs hit Iranian exports",
        "pub_time": pd.Timestamp("2026-09-01 00:05", tz="UTC"),
        "crawl_time": pd.Timestamp("2026-09-01 00:15", tz="UTC"),
        "batch_ts": "20260901001500",
    }
    return base | kw


def test_parsers():
    assert process.themes("A,1;B,2;A,3;") == {"A", "B"}
    assert process.themes(None) == set()
    assert process.countries(_row()["V2Locations"]) == ["Iran"]
    assert process.countries("2#Florida, United States#US#USFL##27.8#-81.7#FL#6") == ["United States"]
    assert process.organizations("World Trade Organization,40;Opec,80;Opec,90") == ["World Trade Organization", "Opec"]
    assert process.tone("-2.5,1,3") == -2.5
    assert process.tone(None) == 0.0


def test_build_docs_filters_and_dedupes():
    df = pd.DataFrame([
        _row(),
        _row(GKGRECORDID="20260901001500-2", V2Themes="ECON_STOCKMARKET,1"),                 # not trade
        _row(GKGRECORDID="20260901001500-3", title=None, DocumentIdentifier="https://b"),   # no title
        _row(GKGRECORDID="20260901003000-1", batch_ts="20260901003000"),                    # same URL, later batch
        _row(GKGRECORDID="20260901003000-2", batch_ts="20260901003000", pub_time=pd.NaT,
             DocumentIdentifier="https://example.com/c", V2Themes="SANCTIONS,5", title="Sanctions widen &#x2013; again"),
        _row(GKGRECORDID="20260901003000-3", batch_ts="20260901003000",                     # syndicated copy
             DocumentIdentifier="https://other.com/a", title="  tariffs hit  IRANIAN exports"),
    ])
    docs = process.build_docs(df)
    assert docs["doc_id"].tolist() == ["20260901001500-1", "20260901003000-2"]
    first, second = docs.iloc[0], docs.iloc[1]
    assert first["trade_themes"] == "WB_698_TRADE"
    assert first["text"].splitlines() == [
        "Tariffs hit Iranian exports",
        "Source: example.com, published 2026-09-01 00:05 UTC",
        "Countries: Iran",
        "Organizations: World Trade Organization, Opec",
        "Trade topics: WB_698_TRADE",
    ]
    assert second["title"] == "Sanctions widen – again"
    assert second["published"] == pd.Timestamp("2026-09-01 00:15", tz="UTC")  # falls back to crawl_time


def test_build_docs_empty_keeps_columns():
    docs = process.build_docs(pd.DataFrame([_row(V2Themes=None)]))
    assert docs.empty and "text" in docs.columns
    assert process.chunk_docs(docs).empty


def test_chunk_text_windows_overlap_and_cover_everything():
    words = [f"w{i}" for i in range(250)]
    chunks = process.chunk_text(" ".join(words), size=100, overlap=20)
    assert [len(c.split()) for c in chunks] == [100, 100, 90]
    assert chunks[1].split()[:20] == chunks[0].split()[-20:]
    assert chunks[-1].split()[-1] == "w249"
    assert process.chunk_text("short text", size=100, overlap=20) == ["short text"]
    assert process.chunk_text("   ") == []
    with pytest.raises(ValueError):
        process.chunk_text("a b", size=10, overlap=10)


def test_chunk_ids_are_stable():
    docs = process.build_docs(pd.DataFrame([_row()]))
    chunks = process.chunk_docs(docs)
    assert chunks["chunk_id"].tolist() == ["20260901001500-1-0"]
    assert chunks.iloc[0]["url"] == "https://example.com/a"

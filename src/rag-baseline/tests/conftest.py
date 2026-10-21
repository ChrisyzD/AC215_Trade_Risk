import numpy as np
import pandas as pd
import pytest

from trade_risk_baseline import config, retrieve

UTC = "UTC"


@pytest.fixture(autouse=True)
def isolated_dirs(tmp_path, monkeypatch):
    """No test may touch the real data directory."""
    monkeypatch.setattr(config, "BASELINE_DIR", tmp_path)
    monkeypatch.setattr(config, "CANDIDATES_PATH", tmp_path / "candidates.parquet")
    monkeypatch.setattr(config, "INDEX_PATH", tmp_path / "index.parquet")
    monkeypatch.setattr(config, "FULLTEXT_DIR", tmp_path / "fulltext")
    monkeypatch.setattr(config, "TRACE_DIR", tmp_path / "traces")
    monkeypatch.setattr(config, "ALERT_DIR", tmp_path / "alerts")
    monkeypatch.setattr(config, "REPORT_DIR", tmp_path / "reports")
    retrieve.default_index.cache_clear()
    return tmp_path


def ts(value: str) -> pd.Timestamp:
    return pd.Timestamp(value, tz=UTC)


def make_candidates(rows: list[dict]) -> pd.DataFrame:
    """Minimal candidate frame. Each row needs at least crawl_time; the rest defaults."""
    out = []
    for i, r in enumerate(rows):
        rid = r.get("GKGRECORDID", f"2026100400000{i}-{i}")
        out.append({
            "GKGRECORDID": rid,
            "SourceCommonName": r.get("source", f"outlet{i}.com"),
            "DocumentIdentifier": r.get("url", f"https://outlet{i}.com/a{i}"),
            "title": r.get("title", f"Measure {i}"),
            "card": r.get("card", f"TITLE: Measure {i}"),
            "crawl_time": ts(r["crawl_time"]),
            "pub_time": ts(r["pub_time"]) if r.get("pub_time") else pd.NaT,
        })
    return pd.DataFrame(out)


def make_index(candidates: pd.DataFrame, dim: int = 4) -> pd.DataFrame:
    """Deterministic unit vectors, one per candidate."""
    n = len(candidates)
    rng = np.random.default_rng(0)
    vectors = rng.normal(size=(n, dim)).astype("float32")
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    return pd.DataFrame({
        "GKGRECORDID": candidates["GKGRECORDID"].to_numpy(),
        "crawl_time": candidates["crawl_time"].to_numpy(),
        "vector": list(vectors),
    })


@pytest.fixture
def index_pair():
    """Six documents spread across 2026-10-04 .. 2026-10-18."""
    candidates = make_candidates([
        {"crawl_time": "2026-10-04 00:00:00"},
        {"crawl_time": "2026-10-08 12:00:00"},
        {"crawl_time": "2026-10-14 06:00:00"},
        {"crawl_time": "2026-10-17 23:45:00"},
        {"crawl_time": "2026-10-18 00:00:00"},   # exactly at the boundary
        {"crawl_time": "2026-10-19 09:00:00"},   # after
    ])
    return candidates, make_index(candidates)

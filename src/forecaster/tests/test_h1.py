import re
from types import SimpleNamespace

import pandas as pd
import pytest

from trade_risk_forecaster import h1


def test_episode_regexes_compile_and_match_url_words():
    norm = lambda s: re.sub(r"[-_/+.%=?&]+", " ", s.lower())  # noqa: E731  same rule as the SQL
    url = norm("https://ketr.org/post/president-trump-orders-50-billion-tariffs-china")
    ep = next(e for e in h1.EPISODES if e.key == "list1_proposed")
    assert all(re.search(rx, url) for rx in ep.all_of)
    assert not re.search(r"airbus|aircraft|\beu\b|europe", norm("https://www.reuters.com/x"))


def test_sql_has_partition_filter_and_all_terms():
    ep = h1.EPISODES[0]
    q = h1.sql(ep, pd.Timestamp("2018-01-01"), pd.Timestamp("2018-05-01"))
    assert "_PARTITIONTIME BETWEEN TIMESTAMP('2018-01-01') AND TIMESTAMP('2018-05-01')" in q
    assert "gkg_partitioned" in q and q.count("REGEXP_CONTAINS") == 2 * len(ep.all_of)


def test_markers_onset_and_leads():
    t0 = pd.Timestamp("2018-04-05 12:00", tz="UTC")
    times = [t0 - pd.Timedelta(days=100)] + [t0 - pd.Timedelta(days=14)] * 6
    hits = pd.DataFrame({"crawl_time": times, "url": [f"u{i}" for i in range(7)]})
    m = h1.markers(hits, t0)
    assert m["n"] == 7 and m["first_url"] == "u0"
    assert m["lead_first_days"] == 100.0 and m["onset"] == "2018-03-22" and m["lead_onset_days"] == 14
    assert h1.markers(hits.iloc[:0], t0)["onset"] is None


def test_t0_refuses_quarantined_periods(tmp_path):
    ids = [e.candidate_id for e in h1.EPISODES]
    ev = pd.DataFrame({"candidate_id": ids, "available_at": ["2019-01-01T00:00:00Z"] * len(ids)})
    ev.to_parquet(tmp_path / "stage_events.parquet")
    assert len(h1.t0(tmp_path)) == len(h1.EPISODES)
    ev.loc[0, "available_at"] = "2025-02-01T00:00:00Z"
    ev.to_parquet(tmp_path / "stage_events.parquet")
    with pytest.raises(ValueError):
        h1.t0(tmp_path)


def test_run_refuses_over_cap(tmp_path, monkeypatch):
    ids = [e.candidate_id for e in h1.EPISODES]
    pd.DataFrame({"candidate_id": ids, "available_at": ["2019-01-01T00:00:00Z"] * len(ids)}).to_parquet(
        tmp_path / "stage_events.parquet")

    class FakeClient:
        def query(self, q, job_config=None):
            assert job_config.dry_run, "must not run a real query over the cap"
            return SimpleNamespace(total_bytes_processed=2**40)  # 1 TiB each

    s = h1.run(tmp_path, tmp_path / "out", cap_usd=5.0, client=FakeClient())
    assert s["ran"] is False and s["estimate_usd"] > 5

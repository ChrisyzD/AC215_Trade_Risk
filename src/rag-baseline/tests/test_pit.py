"""Point-in-time correctness.

Tests 1-7 pin the helper. Test 8 pins the thing that actually prevents leakage: that
``retrieve.search`` applies the filter itself, rather than trusting its caller to.
"""

from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

from trade_risk_baseline import pit, retrieve
from conftest import make_candidates, make_index, ts

UTC = timezone.utc
AS_OF = "2026-10-18"


def frame(rows):
    return make_candidates(rows)


# --- 1. boundary -----------------------------------------------------------

def test_boundary_is_half_open():
    df = frame([
        {"crawl_time": "2026-10-17 23:59:59"},   # one second before t
        {"crawl_time": "2026-10-18 00:00:00"},   # exactly t
    ])
    mask = pit.available_mask(df, AS_OF, 14)
    assert mask.tolist() == [True, False], "a record published exactly at t was not yet readable"


# --- 2. the leak test ------------------------------------------------------

def test_record_published_before_t_but_crawled_after_is_excluded():
    """The core leak: pub_time predates t, but GDELT only made it visible afterwards."""
    df = frame([{"crawl_time": "2026-10-18 06:00:00", "pub_time": "2026-10-17 08:00:00"}])
    assert pit.available_mask(df, AS_OF, 14).tolist() == [False]
    assert pit.filter_available(df, AS_OF, 14).empty


# --- 3. future-dated metadata ---------------------------------------------

def test_future_dated_pub_time_stays_in_and_is_flagged():
    """3.07% of real rows claim a pub_time after their crawl_time. Visibility wins."""
    df = frame([{"crawl_time": "2026-10-15 10:00:00", "pub_time": "2026-10-15 15:00:00"}])
    assert pit.available_mask(df, AS_OF, 14).tolist() == [True]
    assert pit.future_dated(df).tolist() == [True]


def test_sane_pub_time_is_not_flagged():
    df = frame([{"crawl_time": "2026-10-15 10:00:00", "pub_time": "2026-10-15 08:00:00"}])
    assert pit.future_dated(df).tolist() == [False]


# --- 4. lower bound --------------------------------------------------------

def test_lower_bound_is_inclusive():
    df = frame([
        {"crawl_time": "2026-10-04 00:00:00"},   # exactly t - 14d
        {"crawl_time": "2026-10-03 23:59:59"},   # one second earlier
    ])
    assert pit.available_mask(df, AS_OF, 14).tolist() == [True, False]


def test_lookback_must_be_positive():
    for bad in (0, -1):
        with pytest.raises(ValueError):
            pit.window(AS_OF, bad)


# --- 5. timezones ----------------------------------------------------------

def test_bare_date_string_means_midnight_utc():
    assert pit.parse_as_of("2026-10-18") == datetime(2026, 10, 18, tzinfo=UTC)


def test_date_object_means_midnight_utc():
    assert pit.parse_as_of(date(2026, 10, 18)) == datetime(2026, 10, 18, tzinfo=UTC)


def test_naive_datetime_is_read_as_utc():
    assert pit.parse_as_of(datetime(2026, 10, 18, 6)) == datetime(2026, 10, 18, 6, tzinfo=UTC)


def test_aware_datetime_is_converted_not_ignored():
    boston = timezone(timedelta(hours=-4))
    # 2026-10-17 20:00 EDT is 2026-10-18 00:00 UTC
    assert pit.parse_as_of(datetime(2026, 10, 17, 20, tzinfo=boston)) == datetime(2026, 10, 18, tzinfo=UTC)


def test_window_is_utc_and_half_open():
    start, end = pit.window("2026-10-18", 14)
    assert (start, end) == (datetime(2026, 10, 4, tzinfo=UTC), datetime(2026, 10, 18, tzinfo=UTC))


def test_as_of_in_another_zone_filters_identically():
    df = frame([{"crawl_time": "2026-10-17 23:00:00"}, {"crawl_time": "2026-10-18 01:00:00"}])
    boston = timezone(timedelta(hours=-4))
    utc_mask = pit.available_mask(df, "2026-10-18T00:00:00", 14).tolist()
    tz_mask = pit.available_mask(df, datetime(2026, 10, 17, 20, tzinfo=boston), 14).tolist()
    assert utc_mask == tz_mask == [True, False]


def test_bad_as_of_type_is_rejected():
    with pytest.raises(TypeError):
        pit.parse_as_of(20261018)


# --- 6. empty input --------------------------------------------------------

def test_empty_frame_does_not_raise():
    df = frame([])
    assert pit.available_mask(df, AS_OF, 14).empty
    assert pit.filter_available(df, AS_OF, 14).empty
    assert pit.future_dated(df).empty


def test_no_rows_in_window_returns_empty_not_error():
    df = frame([{"crawl_time": "2025-01-01 00:00:00"}])
    assert pit.filter_available(df, AS_OF, 14).empty


# --- 7. invariant ----------------------------------------------------------

@pytest.mark.parametrize("as_of", ["2026-10-06", "2026-10-11", "2026-10-15", "2026-10-18"])
def test_nothing_at_or_after_as_of_ever_survives(as_of):
    df = frame([{"crawl_time": f"2026-10-{d:02d} 12:00:00"} for d in range(1, 21)])
    out = pit.filter_available(df, as_of, 14)
    cutoff = pit.parse_as_of(as_of)
    assert (pd.to_datetime(out["crawl_time"], utc=True) < cutoff).all()


def test_display_time_falls_back_to_crawl_time():
    df = frame([
        {"crawl_time": "2026-10-15 10:00:00"},                                   # no pub_time
        {"crawl_time": "2026-10-15 10:00:00", "pub_time": "2026-10-15 08:00:00"},  # usable
        {"crawl_time": "2026-10-15 10:00:00", "pub_time": "2026-10-15 15:00:00"},  # future-dated
    ])
    got = pit.display_time(df).tolist()
    assert got[0] == ts("2026-10-15 10:00:00")
    assert got[1] == ts("2026-10-15 08:00:00")
    assert got[2] == ts("2026-10-15 10:00:00"), "an impossible pub_time must not be displayed"


# --- 8. the one that matters: retrieval applies the filter itself ----------

def test_search_never_returns_a_document_published_at_or_after_as_of(index_pair, monkeypatch):
    import numpy as np

    candidates, index_df = index_pair
    monkeypatch.setattr("trade_risk_baseline.embed.encode_query",
                        lambda text: np.ones(4, dtype="float32") / 2.0)
    index = retrieve.Index(candidates, index_df)

    hits = retrieve.search("any trade measure", AS_OF, 14, index=index)
    assert not hits.empty
    cutoff = pit.parse_as_of(AS_OF)
    assert (pd.to_datetime(hits["crawl_time"], utc=True) < cutoff).all()
    # the 2026-10-18 00:00 and 2026-10-19 rows must be gone
    assert len(hits) == 4


def test_search_requires_an_as_of_argument():
    """No default: a caller cannot silently retrieve across all of time."""
    import inspect

    sig = inspect.signature(retrieve.search)
    assert sig.parameters["as_of"].default is inspect.Parameter.empty


def test_search_respects_a_shorter_lookback(index_pair, monkeypatch):
    import numpy as np

    candidates, index_df = index_pair
    monkeypatch.setattr("trade_risk_baseline.embed.encode_query",
                        lambda text: np.ones(4, dtype="float32") / 2.0)
    index = retrieve.Index(candidates, index_df)

    hits = retrieve.search("q", AS_OF, 2, index=index)   # only 2026-10-16 onwards
    assert set(hits["GKGRECORDID"]) == {candidates.iloc[3]["GKGRECORDID"]}


def test_search_on_an_empty_window_returns_empty(index_pair, monkeypatch):
    import numpy as np

    candidates, index_df = index_pair
    monkeypatch.setattr("trade_risk_baseline.embed.encode_query",
                        lambda text: np.ones(4, dtype="float32") / 2.0)
    index = retrieve.Index(candidates, index_df)
    assert retrieve.search("q", "2026-01-05", 1, index=index).empty

"""Point-in-time filtering: given an as-of instant t, which GKG records existed at t.

The availability timestamp is ``crawl_time`` -- the moment GDELT published the batch that
carried the record. Measured on real data, ``batch_ts == DATE`` on 100% of rows, so
crawl_time is the unambiguous "visible from" instant.

``pub_time`` must never decide the cut. Measured on a 7,555-row sample:

* 3.07% have ``pub_time`` **after** ``crawl_time`` (future-dated metadata, up to 5h ahead)
* 1.42% have ``pub_time`` more than 7 days before ``crawl_time`` (worst case: 34 years)
* 45.6% are null

Filtering on it would both leak records that were not yet visible and drop records that were.
It is display metadata only, with ``crawl_time`` as the fallback.
"""

from datetime import date, datetime, timedelta, timezone

import pandas as pd

AVAILABILITY_COLUMN = "crawl_time"
UTC = timezone.utc


def parse_as_of(value: str | date | datetime) -> datetime:
    """Normalise an as-of value to a timezone-aware UTC instant.

    A bare date (or date string) means 00:00:00 UTC on that day. A naive datetime is read
    as UTC. An aware datetime in any zone is converted.
    """
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value)
    elif isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime(value.year, value.month, value.day)
    else:
        raise TypeError(f"as_of must be str, date or datetime, got {type(value).__name__}")

    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def window(value: str | date | datetime, lookback_days: int) -> tuple[datetime, datetime]:
    """The half-open admissible interval ``[t - lookback_days, t)`` in UTC."""
    if lookback_days <= 0:
        raise ValueError(f"lookback_days must be positive, got {lookback_days}")
    as_of = parse_as_of(value)
    return as_of - timedelta(days=lookback_days), as_of


def _availability(df: pd.DataFrame) -> pd.Series:
    col = pd.to_datetime(df[AVAILABILITY_COLUMN], utc=True)
    return col


def available_mask(
    df: pd.DataFrame, as_of: str | date | datetime, lookback_days: int
) -> pd.Series:
    """Boolean mask of rows that were visible at ``as_of``.

    Lower bound inclusive, upper bound **strictly** exclusive: a record published exactly
    at t was not yet readable at t.
    """
    start, end = window(as_of, lookback_days)
    if df.empty:
        return pd.Series([], dtype=bool, index=df.index)
    available_at = _availability(df)
    return (available_at >= start) & (available_at < end)


def filter_available(
    df: pd.DataFrame, as_of: str | date | datetime, lookback_days: int
) -> pd.DataFrame:
    """Rows visible at ``as_of``, oldest first."""
    if df.empty:
        return df.copy()
    out = df.loc[available_mask(df, as_of, lookback_days)].copy()
    return out.sort_values(AVAILABILITY_COLUMN, kind="stable")


def future_dated(df: pd.DataFrame) -> pd.Series:
    """Rows whose ``pub_time`` claims to be later than ``crawl_time``.

    These stay in the corpus -- visibility is what matters, and crawl_time governs that --
    but the flag is carried so a reader can see the metadata is untrustworthy.
    """
    if df.empty or "pub_time" not in df.columns:
        return pd.Series(False, index=df.index, dtype=bool)
    pub = pd.to_datetime(df["pub_time"], utc=True)
    return (pub.notna() & (pub > _availability(df))).fillna(False)


def display_time(df: pd.DataFrame) -> pd.Series:
    """``pub_time`` where it is usable, else ``crawl_time``. Never used for filtering."""
    available_at = _availability(df)
    if "pub_time" not in df.columns:
        return available_at
    pub = pd.to_datetime(df["pub_time"], utc=True)
    usable = pub.notna() & (pub <= available_at)
    return pub.where(usable, available_at)

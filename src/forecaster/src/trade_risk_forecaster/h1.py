"""H1: is news the earliest signal of a Section 301 action? (PLAN section 5)

For each pre-registered development-period episode, count GDELT GKG records whose URL or page title
matches the episode's terms, in the window [T0 - 120 days, T0 + 7 days], where T0 is the moment the
episode's first Federal Register document went on public inspection (from the measure registry).

A mention counts from its GKG record alone: the URL words and the ``<PAGE_TITLE>`` in ``Extras``,
dated by GKG ``DATE`` (crawl time). Full text is never needed, so paywalled outlets stay in the test
(PLAN 5, H1 fallback). Results are reported for all mentions and for title matches only.

Per episode:
- ``first_mention``: the earliest matching record in the window;
- ``onset``: the first day from T0 - 60 days on whose matches reach max(5, 3 x the median daily count in
  [T0 - 120, T0 - 61]); a sustained-coverage marker, less sensitive to one stray early article;
- ``lead_days`` for both: T0 minus the marker. Positive means news came first.

The episodes and their terms are fixed in ``EPISODES`` before the first query is run (LOG.md). Only
``gdelt-bq.gdeltv2.gkg_partitioned`` is read, always with a partition filter; every query is
dry-run first and refused if the running total would pass the cap.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import timedelta
from pathlib import Path

import pandas as pd

TABLE = "gdelt-bq.gdeltv2.gkg_partitioned"
USD_PER_TIB = 6.25  # BigQuery on-demand, US multi-region
BEFORE, AFTER, BASELINE_END, ONSET_FROM = 120, 7, 61, 60
DEV_END = pd.Timestamp("2023-07-01", tz="UTC")


@dataclass(frozen=True)
class Episode:
    key: str
    candidate_id: str  # registry candidate whose first public-inspection time is T0
    what: str
    all_of: tuple[str, ...]  # every regex must match the normalised "url title" text


# Pre-registered 2026-11-02, before any H1 query ran. Terms name the measure (amount, partner, instrument),
# not its outcome. Text is lower-cased with URL punctuation turned into spaces.
EPISODES: tuple[Episode, ...] = (
    Episode("list1_proposed", "USTR-2018-0005", "China $50B (List 1) proposed",
            (r"china|chinese", r"tariff|duties", r"50 ?billion|50b\b|1 ?300 (products|items|goods)")),
    Episode("list2_proposed", "USTR-2018-0018", "China $16B (List 2) proposed with List 1 final",
            (r"china|chinese", r"tariff|duties", r"16 ?billion|34 ?billion")),
    Episode("list3_proposed", "USTR-2018-0026", "China $200B (List 3) proposed",
            (r"china|chinese", r"tariff|duties", r"200 ?billion")),
    Episode("eu_lca_proposed", "USTR-2019-0003", "EU large civil aircraft (Airbus) action proposed",
            (r"airbus|aircraft|\beu\b|europe", r"tariff|duties|retaliat", r"airbus|11 ?billion|aircraft subsid")),
    Episode("list3_to_25", "FR-2019-09681", "China List 3 raised from 10% to 25%",
            (r"china|chinese", r"tariff|duties", r"25 ?(%|percent|pct)|raise|hike|increase",
             r"200 ?billion")),
    Episode("list4_proposed", "USTR-2019-0004", "China $300B (List 4) proposed",
            (r"china|chinese", r"tariff|duties", r"300 ?billion|325 ?billion|remaining (chinese|china)")),
    Episode("dst_france", "USTR-2019-0009", "France digital services tax investigation",
            (r"france|french|macron", r"digital (services? )?tax|gafa|tech tax", r"301|investigat|probe|tariff")),
    Episode("list4_rate_up", "FR-2019-18838", "China List 1-3 to 30%, List 4 to 15%",
            (r"china|chinese", r"tariff|duties", r"30 ?(%|percent|pct)|15 ?(%|percent|pct)",
             r"raise|hike|increase|boost")),
    Episode("dst_multi", "USTR-2020-0022", "Digital services tax investigations, 10 jurisdictions",
            (r"digital (services? )?tax|tech tax", r"301|investigat|probe|tariff")),
    Episode("vietnam", "USTR-2020-0037", "Vietnam currency and timber investigations",
            (r"vietnam", r"currency|timber|wood|lumber", r"301|investigat|probe|tariff")),
)


def t0(registry_dir: Path) -> dict[str, pd.Timestamp]:
    events = pd.read_parquet(registry_dir / "stage_events.parquet")
    first = pd.to_datetime(events.groupby("candidate_id")["available_at"].min(), utc=True)
    out = {}
    for e in EPISODES:
        ts = first[e.candidate_id]
        if ts >= DEV_END:
            raise ValueError(f"{e.key}: T0 {ts} is outside the development period")
        out[e.key] = ts
    return out


def _norm_sql(col: str) -> str:
    return f"REGEXP_REPLACE(LOWER({col}), r'[-_/+.%=?&]+', ' ')"


def sql(e: Episode, start: pd.Timestamp, end: pd.Timestamp) -> str:
    """Match on URL plus page title; return one row per matching record (crawl time, outlet, URL, title)."""
    text = f"CONCAT({_norm_sql('DocumentIdentifier')}, ' ', IFNULL(LOWER(title), ''))"
    conds = "\n    AND ".join(f"REGEXP_CONTAINS({text}, r'{rx}')" for rx in e.all_of)
    title_conds = " AND ".join(f"REGEXP_CONTAINS(IFNULL(LOWER(title), ''), r'{rx}')" for rx in e.all_of)
    return f"""
WITH g AS (
  SELECT DATE, SourceCommonName, DocumentIdentifier,
         REGEXP_EXTRACT(Extras, r'<PAGE_TITLE>(.*?)</PAGE_TITLE>') AS title
  FROM `{TABLE}`
  WHERE _PARTITIONTIME BETWEEN TIMESTAMP('{start:%Y-%m-%d}') AND TIMESTAMP('{end:%Y-%m-%d}')
)
SELECT PARSE_TIMESTAMP('%Y%m%d%H%M%S', CAST(DATE AS STRING)) AS crawl_time, SourceCommonName AS outlet,
       DocumentIdentifier AS url, title, ({title_conds}) AS title_match
FROM g
WHERE {conds}
"""


def window(ts: pd.Timestamp) -> tuple[pd.Timestamp, pd.Timestamp]:
    return (ts - timedelta(days=BEFORE)).normalize(), (ts + timedelta(days=AFTER)).normalize()


def markers(hits: pd.DataFrame, ts: pd.Timestamp) -> dict:
    """First mention and coverage onset, with leads in days (positive: news before T0)."""
    out: dict = {"n": len(hits)}
    if hits.empty:
        return out | {"first_mention": None, "lead_first_days": None, "onset": None, "lead_onset_days": None}
    times = pd.to_datetime(hits["crawl_time"], utc=True)
    first = times.min()
    day = times.dt.normalize()
    daily = day.value_counts().sort_index()
    t0_day = ts.normalize()
    idx = pd.date_range(t0_day - timedelta(days=BEFORE), t0_day + timedelta(days=AFTER), freq="D", tz="UTC")
    daily = daily.reindex(idx, fill_value=0)
    base = daily[: t0_day - timedelta(days=BASELINE_END)]
    threshold = max(5.0, 3 * float(base.median()) if len(base) else 0.0)
    after = daily[t0_day - timedelta(days=ONSET_FROM):]
    over = after[after >= threshold]
    onset = over.index.min() if len(over) else None
    return out | {
        "first_mention": first.isoformat(), "first_url": hits.loc[times.idxmin(), "url"],
        "lead_first_days": round((ts - first).total_seconds() / 86400, 1),
        "baseline_median_per_day": float(base.median()) if len(base) else 0.0, "onset_threshold": threshold,
        "onset": onset.date().isoformat() if onset is not None else None,
        "lead_onset_days": (t0_day - onset).days if onset is not None else None,
    }


def run(registry_dir: Path, out_dir: Path, cap_usd: float = 5.0, dry_run: bool = False,
        client=None) -> dict:
    from google.cloud import bigquery

    client = client or bigquery.Client()
    out_dir.mkdir(parents=True, exist_ok=True)
    starts = t0(registry_dir)
    plans = []
    for e in EPISODES:
        start, end = window(starts[e.key])
        q = sql(e, start, end)
        job = client.query(q, job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False))
        plans.append((e, q, int(job.total_bytes_processed)))
    est = sum(b for *_, b in plans) / 2**40 * USD_PER_TIB
    summary: dict = {"estimate_usd": round(est, 3), "cap_usd": cap_usd,
                     "estimate_gib": {e.key: round(b / 2**30, 1) for e, _, b in plans}}
    if dry_run or est > cap_usd:
        summary["ran"] = False
        return summary
    billed = 0
    results = []
    for e, q, b in plans:
        cfg = bigquery.QueryJobConfig(maximum_bytes_billed=int(b * 1.2) + 2**30)
        job = client.query(q, job_config=cfg)
        rows = [dict(r) for r in job.result()]
        billed += int(job.total_bytes_billed or 0)
        hits = pd.DataFrame(rows, columns=["crawl_time", "outlet", "url", "title", "title_match"])
        hits.to_parquet(out_dir / f"h1_hits_{e.key}.parquet")
        ts = starts[e.key]
        results.append({"episode": e.key, "what": e.what, "candidate_id": e.candidate_id, "t0": ts.isoformat(),
                        "all": markers(hits, ts), "title_only": markers(hits[hits["title_match"] == True], ts)})  # noqa: E712
    summary |= {"ran": True, "billed_usd": round(billed / 2**40 * USD_PER_TIB, 3), "episodes": results,
                "episode_spec": [asdict(e) for e in EPISODES]}
    (out_dir / "h1_summary.json").write_text(json.dumps(summary, indent=1, default=str))
    return summary


def table(summary: dict) -> pd.DataFrame:
    rows = []
    for r in summary.get("episodes", []):
        a, t = r["all"], r["title_only"]
        rows.append({"episode": r["episode"], "t0": r["t0"][:10], "n": a["n"],
                     "lead_first_d": a["lead_first_days"], "lead_onset_d": a["lead_onset_days"],
                     "n_title": t["n"], "lead_first_title_d": t["lead_first_days"],
                     "lead_onset_title_d": t["lead_onset_days"]})
    return pd.DataFrame(rows)


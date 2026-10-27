"""The frozen weekly frame: every article of one week, deduplicated, with every GKG field.

Dedupe is the one the gold weeks were drawn with (dev/week2_sample.py): unescape titles, drop empty ones, key =
dedupe_key(title), sort the whole week by crawl_time (stable), keep the first article of each key. Rules see only that
first copy's fields; n_copies counts the copies. Non-English titles stay (english = looks_english(title)).

Two passes, so a week never has to fit in memory: pass 1 reads titles and times only and picks the kept rows, pass 2
copies those rows with all their columns. row_id numbers the kept rows in crawl order.
"""

from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from trade_risk_processor.layer1_eval import config
from trade_risk_processor.layer1_eval.rules import clean_title, dedupe_key, looks_english

BATCHES_PER_WEEK = 7 * 96
EXTRA = [("row_id", pa.int64()), ("english", pa.bool_()), ("dkey", pa.large_string()), ("n_copies", pa.int64())]


def week_files(clean_dir: Path, week: str) -> list[Path]:
    days = config.week_days(week)
    return sorted(f for f in clean_dir.glob("*.parquet") if days[0] <= f.stem[:8] <= days[-1])


def pick_rows(files: list[Path]) -> pd.DataFrame:
    """Pass 1: (file, row) of the first copy of every title, with row_id, dkey and n_copies."""
    parts = []
    for i, f in enumerate(files):
        df = pd.read_parquet(f, columns=["title", "crawl_time"])
        title = df["title"].map(clean_title)
        df = pd.DataFrame({"file": i, "row": range(len(df)), "crawl_time": df["crawl_time"], "title": title})
        parts.append(df[df["title"] != ""])
    P = pd.concat(parts, ignore_index=True)
    P["dkey"] = P["title"].map(dedupe_key)
    P = P.sort_values("crawl_time", kind="stable")
    P["n_copies"] = P.groupby("dkey")["dkey"].transform("size")
    K = P.drop_duplicates("dkey").reset_index(drop=True)
    K["row_id"] = range(len(K))
    K["english"] = K["title"].map(looks_english)
    return K


def build(week: str, clean_dir: Path, out: Path, allow_missing: bool = False) -> dict:
    files = week_files(clean_dir, week)
    if not files:
        raise SystemExit(f"no clean batches for the week of {week} in {clean_dir}")
    if len(files) < BATCHES_PER_WEEK and not allow_missing:
        raise SystemExit(f"{len(files)} of {BATCHES_PER_WEEK} batches for {week} in {clean_dir}; backfill the rest "
                         "or pass --allow-missing")
    K = pick_rows(files)
    schema = None
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    writer = None
    try:
        for i, f in enumerate(files):
            keep = K[K["file"] == i]
            if keep.empty:
                continue
            t = pq.read_table(f).replace_schema_metadata(None).take(pa.array(keep["row"].to_numpy()))
            t = t.set_column(t.schema.get_field_index("title"), "title",
                             pa.array(keep["title"].tolist(), pa.large_string()))
            for name, typ in EXTRA:
                t = t.append_column(pa.field(name, typ), pa.array(keep[name].tolist(), typ))
            if schema is None:
                schema = t.schema
                writer = pq.ParquetWriter(tmp, schema, compression="zstd")
            writer.write_table(t.cast(schema))
    finally:
        if writer is not None:
            writer.close()
    tmp.rename(out)
    return {"kind": "frame", "week": week, "rows": len(K), "batches": len(files),
            "first_batch": files[0].stem, "last_batch": files[-1].stem,
            "dedupe": "dev/week2_sample.py: dedupe_key(clean_title), earliest crawl_time, first copy's fields"}


def load(week: str, columns) -> pd.DataFrame:
    """The frame's columns for one week, indexed by row_id."""
    cols = list(dict.fromkeys(["row_id", *columns]))
    df = pq.read_table(config.frame_path(week), columns=cols).to_pandas()
    return df.set_index("row_id").sort_index()


def load_rows(week: str, columns, row_ids) -> pd.DataFrame:
    """Some columns for some rows only (pushed down to the parquet reader), indexed by row_id."""
    cols = list(dict.fromkeys(["row_id", *columns]))
    ids = [int(r) for r in row_ids]
    df = pq.read_table(config.frame_path(week), columns=cols, filters=[("row_id", "in", ids)]).to_pandas()
    return df.set_index("row_id").loc[ids]


def columns(week: str) -> list[str]:
    return pq.read_schema(config.frame_path(week)).names

"""Layer 1 with its I/O: one UTC day of collected batches -> that day's articles that pass layer 1.

processed/layer1/<YYYYMMDD>/ gets articles.parquet (every GKG field of each passing article, title cleaned, plus
dkey) and manifest.json (inputs with hashes, the method and its fingerprints, counts), the data version record.

A day's articles are the stories first seen that day in its calendar week (from Monday 00:00 UTC). The week so far is
deduplicated, the earliest copy of each story is kept with its own fields, and only the copies in the day's batches
are judged; a story seen earlier in the week was judged on the day it first appeared. So the seven days together hold
exactly what the rule passes on the whole deduplicated week, the frame layer 1 was evaluated on, and each day uses
only batches up to its own end (point-in-time).

Only complete days are processed (every batch from Monday to the day, unless allow_missing), and the week's earlier
days must have been processed on the same batches. When a batch was added or changed since (a backfill), the week is
processed again from Monday.
"""

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from trade_risk_processor import config, layer1

log = logging.getLogger(__name__)

DEDUPE = ("calendar week from Monday 00:00 UTC; key dedupe_key(clean_title(title)); the copy with the earliest "
          "crawl_time, with its own fields; only first copies in this day's batches are judged")


def day_batches(day: str) -> list[str]:
    """Every batch timestamp of one UTC day: 20261019000000, 20261019001500, ..."""
    start = pd.Timestamp(day)
    return [(start + pd.Timedelta(minutes=m)).strftime("%Y%m%d%H%M%S")
            for m in range(0, 24 * 60, config.BATCH_MINUTES)]


def week_so_far(day: str) -> list[str]:
    """The days from the Monday of the day's week to the day itself."""
    monday = pd.Timestamp(layer1.week_start(day))
    return [(monday + pd.Timedelta(days=i)).strftime("%Y%m%d") for i in range((pd.Timestamp(day) - monday).days + 1)]


def day_dir(day: str) -> Path:
    return config.OUT_DIR / day


def run(first_day: str, last_day: str, allow_missing: bool = False) -> list[dict]:
    """Every day from first_day to last_day, in order."""
    return [run_day(d, allow_missing) for d in pd.date_range(first_day, last_day, freq="D").strftime("%Y%m%d")]


def run_day(day: str, allow_missing: bool = False) -> dict:
    """Process one day. Re-running a day overwrites its folder."""
    days = week_so_far(day)
    monday = days[0]
    files = {ts: config.CLEAN_DIR / f"{ts}.parquet" for d in days for ts in day_batches(d)}
    missing = [ts for ts, p in files.items() if not p.exists()]
    if missing and not allow_missing:
        raise SystemExit(f"{len(missing)} of {len(files)} batches from {monday} to {day} are not collected "
                         f"({_some(missing)}); collect them first, or pass --allow-missing if GDELT never "
                         "published them")
    inputs = [(ts, p) for ts, p in files.items() if p.exists()]
    today = [i for i, (ts, _) in enumerate(inputs) if ts[:8] == day]
    if not today:
        raise SystemExit(f"no batch of {day} in {config.CLEAN_DIR}; run the collector first")
    hashes = {ts: _sha256(p) for ts, p in inputs}
    if day != monday:
        _check_earlier_days(day, monday, hashes)

    rows, counts = scan([p for _, p in inputs])
    first = layer1.first_copies(rows)
    first = first[first["file"].isin(today)]

    out = day_dir(day)
    out.mkdir(parents=True, exist_ok=True)
    (out / "manifest.json").unlink(missing_ok=True)  # a day without a manifest counts as not processed
    kept = judge({i: inputs[i][1] for i in today}, first, out / "articles.parquet")
    manifest = {
        "day": day,
        "week_start": monday,
        "created_at": _now(),
        "code_version": config.CODE_VERSION,
        "method": {"name": config.METHOD, "fingerprint": config.FINGERPRINT,
                   "disruption_fingerprint": config.DISRUPTION_FINGERPRINT},
        "dedupe": DEDUPE,
        "inputs": [{"batch": ts, "file": str(p.relative_to(config.DATA_DIR)), "sha256": hashes[ts], "rows": n}
                   for (ts, p), n in zip(inputs, counts)],
        "missing": missing,
        "stories": len(first),
        "outputs": {"articles.parquet": {"rows": kept, "sha256": _sha256(out / "articles.parquet")}},
    }
    _write_json(out / "manifest.json", manifest)
    log.info("%s: %d batches since %s, %d new stories, %d kept", day, len(inputs), monday, len(first), kept)
    later = [d for d in pd.date_range(day, periods=7 - len(days) + 1, freq="D").strftime("%Y%m%d")[1:]
             if (day_dir(d) / "manifest.json").exists()]
    if later:
        log.warning("%s were processed before this run of %s; if a batch up to %s changed, process the week again "
                    "from Monday", ", ".join(later), day, day)
    return manifest


def scan(files: list[Path]) -> tuple[pd.DataFrame, list[int]]:
    """Pass 1: file, row, crawl_time and dkey of every article with a title, and each file's row count. Titles are
    not kept, so a whole week fits in a small container."""
    parts, counts = [], []
    for i, p in enumerate(files):
        df = pd.read_parquet(p, columns=["title", "crawl_time"])
        counts.append(len(df))
        if (df["crawl_time"] != pd.Timestamp(p.stem, tz="UTC")).any():
            raise SystemExit(f"{p.name}: crawl_time differs from the batch time; the day split assumes they match")
        k = layer1.keys(df["title"])
        k["file"], k["row"], k["crawl_time"] = i, k.index, df["crawl_time"]
        parts.append(k[["file", "row", "crawl_time", "dkey"]])
        pa.default_memory_pool().release_unused()
    return pd.concat(parts, ignore_index=True), counts


def judge(files: dict[int, Path], first: pd.DataFrame, path: Path) -> int:
    """Pass 2: read the day's batches whole, judge their first copies, write the ones that pass. Returns how many."""
    tmp = path.with_suffix(".tmp")
    writer, kept = None, 0
    try:
        for i, p in files.items():
            t = pq.read_table(p).replace_schema_metadata(None)
            if writer is None:
                schema = t.schema.append(pa.field("dkey", pa.large_string()))
                writer = pq.ParquetWriter(tmp, schema, compression="zstd")
            sel = first[first["file"] == i]
            if sel.empty:
                continue
            t = t.take(pa.array(sel["row"].to_numpy()))
            f = t.select(list(layer1.COLUMNS)).to_pandas()
            f["title"] = layer1.keys(f["title"])["title"]  # first copies all have a title
            k = layer1.keep(f).to_numpy()
            t = t.filter(pa.array(k))
            t = t.set_column(t.schema.get_field_index("title"), "title",
                             pa.array(f["title"][k].tolist(), pa.large_string()))
            t = t.append_column(pa.field("dkey", pa.large_string()),
                                pa.array(sel["dkey"].to_numpy()[k].tolist(), pa.large_string()))
            writer.write_table(t.cast(schema))
            kept += t.num_rows
            # Arrow's allocator keeps freed buffers; returning them after each batch takes a day from ~900 to ~600 MB
            pa.default_memory_pool().release_unused()
    finally:
        if writer is not None:
            writer.close()
    tmp.replace(path)
    return kept


def _check_earlier_days(day: str, monday: str, hashes: dict[str, str]) -> None:
    """The day before must be processed, on exactly the batches up to it that are on disk now. Its manifest holds
    every batch from Monday on, and it was checked against its own day before, so one manifest covers the week."""
    prev = (pd.Timestamp(day) - pd.Timedelta(days=1)).strftime("%Y%m%d")
    rerun = f"processor layer1 {monday}000000 {day_batches(day)[-1]}"
    path = day_dir(prev) / "manifest.json"
    if not path.exists():
        raise SystemExit(f"{prev} is not processed; a week's days are processed in order: {rerun}")
    seen = {i["batch"]: i["sha256"] for i in json.loads(path.read_text())["inputs"]}
    now = {ts: h for ts, h in hashes.items() if ts[:8] <= prev}
    if seen != now:
        changed = sorted(ts for ts in seen.keys() | now.keys() if seen.get(ts) != now.get(ts))
        raise SystemExit(f"batches up to {prev} were added or changed since it was processed ({_some(changed)}); "
                         f"process the week again from Monday: {rerun}")


def _some(items: list[str], n: int = 5) -> str:
    return ", ".join(items[:n]) + (f" and {len(items) - n} more" if len(items) > n else "")


_HASHES: dict[tuple, str] = {}


def _sha256(p: Path) -> str:
    """Cached per file version within a run: a range of days hashes the week's early batches once."""
    st = p.stat()
    key = (str(p), st.st_size, st.st_mtime_ns)
    if key not in _HASHES:
        _HASHES[key] = hashlib.sha256(p.read_bytes()).hexdigest()
    return _HASHES[key]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write_json(p: Path, obj: dict) -> None:
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(p)

"""Layer 1 with its I/O: one UTC day of collected batches -> that day's articles that pass layer 1.

Each run of a day is immutable (runs.py): processed/layer1/<YYYYMMDD>/runs/<run_id>/ gets articles.parquet (every GKG
field of each passing article, title cleaned, plus dkey) and manifest.json (inputs with hashes, the method and its
fingerprints, counts), the data version record; <YYYYMMDD>/CURRENT.json selects the run downstream reads. Running a day
again on the same batches and rule keeps the selected run instead of writing an identical one.

A day's articles are the stories first seen that day in its calendar week (from Monday 00:00 UTC). The week so far is
deduplicated, the earliest copy of each story is kept with its own fields, and only the copies in the day's batches
are judged; a story seen earlier in the week was judged on the day it first appeared. So the seven days together hold
exactly what the rule passes on the whole deduplicated week, the frame layer 1 was evaluated on, and each day uses
only batches up to its own end (point-in-time).

Only complete days are processed (every batch from Monday to the day, unless allow_missing), and the week's earlier
days must have been processed on the same batches and the same rule. When a batch was added or changed since (a
backfill), or the rule changed, the week is processed again from Monday. week_problems() tells whether a day's
selected run still agrees with the selected runs of the days before it.

The day in progress can be processed up to one of its batches (`through`, used by live.py after each new batch): the
run holds the day so far and its manifest says partial, with the batch it goes up to. The definition above already
uses only batches up to the article's own, so a partial run's articles are exactly the first rows of the whole day's.
The next day still needs this one processed whole.
"""

import logging
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from trade_risk_processor import config, layer1, runs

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


def current(day: str) -> tuple[Path, dict] | None:
    """The selected run of the day (its folder and manifest), or None."""
    return runs.current(day_dir(day))


def method() -> dict:
    return {"name": config.METHOD, "fingerprint": config.FINGERPRINT,
            "disruption_fingerprint": config.DISRUPTION_FINGERPRINT}


def run_day(day: str, allow_missing: bool = False, through: str | None = None) -> dict:
    """Process one day into a new run and select it; or, when the selected run was made on the same batches and rule,
    keep it. A failed run leaves the selected one as it was. `through`: a batch of the day to stop at (a partial run
    of the day in progress); the day's last batch, or None, is the whole day."""
    days = week_so_far(day)
    monday = days[0]
    if through is not None and (through[:8] != day or through not in day_batches(day)):
        raise SystemExit(f"--through {through} is not a batch of {day}")
    partial = through is not None and through != day_batches(day)[-1]
    files = {ts: config.CLEAN_DIR / f"{ts}.parquet" for d in days for ts in day_batches(d)
             if not partial or ts <= through}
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
    if runs.legacy(day_dir(day)):
        log.warning("%s: output of the layout before runs (%s/manifest.json) is not used and is left on disk", day,
                    day_dir(day).relative_to(config.DATA_DIR))
    prev = _check_earlier_days(day, monday, hashes) if day != monday else None

    # What the output depends on: the batches since Monday and the rule. The same again means the same output
    input_fp = runs.fingerprint({"inputs": [[ts, hashes[ts]] for ts, _ in inputs], "missing": missing,
                                 "method": method(), "dedupe": DEDUPE})
    cur = current(day)
    if cur and cur[1].get("input_fingerprint") == input_fp and runs.valid(*cur):
        log.info("%s: same batches and rule as run %s; it stays selected", day, cur[1]["run_id"])
        return cur[1]

    rows, counts = scan([p for _, p in inputs])
    first = layer1.first_copies(rows)
    first = first[first["file"].isin(today)]

    run_id = runs.new_run_id()
    tmp = runs.begin(day_dir(day), run_id)
    try:
        kept = judge({i: inputs[i][1] for i in today}, first, tmp / "articles.parquet")
        manifest = {
            "day": day,
            "week_start": monday,
            "run_id": run_id,
            "created_at": _now(),
            "code_version": config.CODE_VERSION,
            "method": method(),
            "dedupe": DEDUPE,
            "input_fingerprint": input_fp,
            "inputs": [{"batch": ts, "file": str(p.relative_to(config.DATA_DIR)), "sha256": hashes[ts], "rows": n}
                       for (ts, p), n in zip(inputs, counts)],
            "missing": missing,
            **({"partial": True, "through": through} if partial else {}),
            "checked_against": prev,
            "stories": len(first),
            "outputs": {"articles.parquet": {"rows": kept, "sha256": _sha256(tmp / "articles.parquet")}},
        }
        runs.publish(day_dir(day), tmp, manifest)
    except BaseException:
        runs.discard(tmp)
        raise
    log.info("%s: run %s, %d batches since %s, %d new stories, %d kept", day, run_id, len(inputs), monday, len(first),
             kept)
    later = [d for d in pd.date_range(day, periods=7 - len(days) + 1, freq="D").strftime("%Y%m%d")[1:]
             if current(d) is not None and week_problems(d)]
    if later:
        log.warning("%s no longer agree with this run of %s; process the week again from Monday: processor layer1 "
                    "%s000000 %s", ", ".join(later), day, monday, day_batches(later[-1])[-1])
    return manifest


def week_problems(day: str) -> list[str]:
    """Why the day's selected run disagrees with the selected runs of its week's earlier days: one not processed, a
    different rule, or different batches up to that day. Empty when the week so far is consistent. Compares content
    (batch hashes, fingerprints), never timestamps."""
    cur = current(day)
    if cur is None:
        return [f"{day} is not processed"]
    m = cur[1]
    mine = {i["batch"]: i["sha256"] for i in m["inputs"]}
    out = []
    for e in week_so_far(day)[:-1]:
        ce = current(e)
        if ce is None:
            out.append(f"{e} is not processed")
            continue
        me = ce[1]
        if (me["method"], me["dedupe"]) != (m["method"], m["dedupe"]):
            out.append(f"{e} was processed with another rule ({me['method']['fingerprint']})")
        if {b: h for b, h in mine.items() if b[:8] <= e} != {i["batch"]: i["sha256"] for i in me["inputs"]}:
            out.append(f"{e}'s selected run was made on other batches than {day}'s")
    return out


def inputs_changed(day: str) -> bool:
    """Whether the day's selected run no longer matches the batches on disk: one was added (a batch that came late),
    removed or changed since the run was made. A day with no run counts as changed. Compares content (batch names and
    hashes), never timestamps, the same way run_day decides whether to keep a run."""
    cur = current(day)
    if cur is None:
        return True
    seen = {i["batch"]: i["sha256"] for i in cur[1]["inputs"]}
    now = {ts: _sha256(p) for d in week_so_far(day) for ts in day_batches(d)
           if (p := config.CLEAN_DIR / f"{ts}.parquet").exists()}
    return seen != now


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


def _check_earlier_days(day: str, monday: str, hashes: dict[str, str]) -> dict:
    """The day before must be processed, with the same rule, on exactly the batches up to it that are on disk now. Its
    manifest holds every batch from Monday on, and it was checked against its own day before, so one manifest covers
    the week. Returns the run checked against."""
    prev = (pd.Timestamp(day) - pd.Timedelta(days=1)).strftime("%Y%m%d")
    rerun = f"processor layer1 {monday}000000 {day_batches(day)[-1]}"
    cur = current(prev)
    if cur is None:
        hint = " (its output is in the layout before runs)" if runs.legacy(day_dir(prev)) else ""
        raise SystemExit(f"{prev} is not processed{hint}; a week's days are processed in order: {rerun}")
    m = cur[1]
    if (m["method"], m["dedupe"]) != (method(), DEDUPE):
        raise SystemExit(f"{prev} was processed with rule {m['method']['fingerprint']}, not {config.FINGERPRINT}; "
                         f"process the week again from Monday: {rerun}")
    if m.get("partial"):
        raise SystemExit(f"{prev} is processed only up to batch {m['through']}; process it whole first: {rerun}")
    seen = {i["batch"]: i["sha256"] for i in m["inputs"]}
    now = {ts: h for ts, h in hashes.items() if ts[:8] <= prev}
    if seen != now:
        changed = sorted(ts for ts in seen.keys() | now.keys() if seen.get(ts) != now.get(ts))
        raise SystemExit(f"batches up to {prev} were added or changed since it was processed ({_some(changed)}); "
                         f"process the week again from Monday: {rerun}")
    return {"day": prev, "run_id": m["run_id"], "manifest_sha256": runs.sha256(cur[0] / runs.MANIFEST)}


def _some(items: list[str], n: int = 5) -> str:
    return ", ".join(items[:n]) + (f" and {len(items) - n} more" if len(items) > n else "")


_sha256 = runs.sha256
_now = runs.now
_write_json = runs.write_json

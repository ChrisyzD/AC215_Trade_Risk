"""Read daily Extractor files, never research partitions, labels or processor code.

The wire contract is event-extractor's EVENT_MENTIONS. The shared algorithm interface is mention.validate;
article join keys and full cited passages are attached from the *pinned* extraction inputs, not their CURRENTs.
"""

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from trade_risk_event_clustering import io, mention

WIRE_COLUMNS = {"mention_id", "article_id", "event_type", "mention_index", "crawl_time", "description", "title",
                "source_name", "supporting_chunk_ids", "content_sha256", "model", "prompt_version", "extraction_run"}
FINAL = {"ok", "no_events"}
OUTCOMES = FINAL | {"invalid_output", "api_error", "budget_stopped"}


class InputError(ValueError):
    """A missing or invalid production input; no snapshot may be selected."""


def date(value: str):
    if not re.fullmatch(r"\d{8}", value):
        raise InputError(f"expected YYYYMMDD, got {value!r}")
    try:
        return datetime.strptime(value, "%Y%m%d").date()
    except ValueError as exc:
        raise InputError(f"invalid date {value!r}") from exc


def _run(folder: Path, rid: str, expected: str) -> tuple[Path, dict]:
    if not isinstance(rid, str) or Path(rid).name != rid or rid in (".", ".."):
        raise InputError("invalid run id")
    run = folder / "runs" / rid
    if io.sha256(run / "manifest.json") != expected:
        raise InputError(f"{run}: manifest hash mismatch")
    m = json.loads((run / "manifest.json").read_text())
    if m["run_id"] != rid:
        raise InputError(f"{run}: run id mismatch")
    for name, out in m["outputs"].items():
        if Path(name).name != name or name in (".", ".."):
            raise InputError(f"unsafe output path {name!r}")
        p = run / name
        if io.sha256(p) != out["sha256"]:
            raise InputError(f"{p}: output hash mismatch")
        if p.suffix == ".parquet" and pq.read_metadata(p).num_rows != out["rows"]:
            raise InputError(f"{p}: output row count mismatch")
    return run, m


def directory(recorded: str, data: Path) -> Path:
    """Resolve host, /data, or historical repo-relative paths after a read-only Docker data mount.

Prefer an existing recorded path. Otherwise rebase the events/ suffix under the specified data directory.
No CURRENT pointer is followed when resolving an upstream pin.
"""
    p = Path(recorded)
    if p.is_dir():
        return p
    if "events" in p.parts:
        return data.joinpath(*p.parts[p.parts.index("events"):])
    raise InputError(f"cannot resolve input directory {recorded!r}")


def _pin(link: dict, data: Path) -> tuple[Path, dict]:
    return _run(directory(link["dir"], data), link["run_id"], link["manifest_sha256"])


def _link(run: Path, m: dict) -> dict:
    return {"dir": str(run.parents[1]), "run_id": m["run_id"], "manifest_sha256": io.sha256(run / "manifest.json")}


def _required(frame: pd.DataFrame, columns: set[str], name: str) -> None:
    if missing := columns - set(frame):
        raise InputError(f"{name}: missing columns {sorted(missing)}")


def _plain(v):
    if hasattr(v, "tolist"):
        v = v.tolist()
    if v is None or (not isinstance(v, (list, dict)) and pd.isna(v)):
        return None
    return v


def _indexed(path: Path, key: str) -> pd.DataFrame:
    frame = pd.read_parquet(path).set_index(key)
    if not frame.index.is_unique:
        raise InputError(f"{path}: duplicate {key}")
    return frame


def load_day(data: Path, day: str, scope: str = "policy") -> tuple[list[dict], dict]:
    """Return mentions and input accounting (ok/empty/partial); malformed/missing inputs raise InputError.

    Partial input is reported here and rejected by the job unless explicitly accepted. Scope-level outcomes alone
    determine partial status: a failed Disruption extraction cannot silently mark Policy partial or vice versa.
    """
    date(day)
    if scope not in ("policy", "disruption"):
        raise InputError(f"unsupported scope {scope!r}")
    data = Path(data)
    home = data / "events" / "l3_event" / day / "event_mentions"
    if not (home / "CURRENT.json").is_file():
        raise InputError(f"{day}: missing daily event_mentions CURRENT.json")
    try:
        cur = json.loads((home / "CURRENT.json").read_text())
        run, um = _run(home, cur["run_id"], cur["manifest_sha256"])
        if um.get("policy_frozen"):
            raise InputError("research-restricted policy_frozen table is not a daily production input")
        U = pd.read_parquet(run / "event_mentions.parquet")
        _required(U, WIRE_COLUMNS, "event_mentions")
        if not U.mention_id.is_unique:
            raise InputError("duplicate mention ids in daily unified table")
        if not set(U.event_type) <= {"policy", "disruption"}:
            raise InputError("unknown event type")
        U = U[U.event_type.eq(scope)].copy()
        sources = [s for s in um["sources"] if s["event_type"] == scope]
        if not sources:
            raise InputError(f"{day}: no extraction source for {scope}")
        rows, pins, statuses, selected, source_ids = [], [], {}, set(), set()
        for src in sources:
            er, em = _pin(src, data)
            inferred_scope = em["settings"].get("scope", "policy")
            if inferred_scope != scope:
                raise InputError("source scope differs from unified source")
            dr, dm = _pin(em["dataset_run"], data)
            tr, tm = _pin(em["text_run"], data)
            if tm["dataset_run"]["run_id"] != dm["run_id"]:
                raise InputError("text and extraction refer to different datasets")
            # The full-text manifest also carries a dataset pin, which must name the same immutable manifest.
            if tm["dataset_run"].get("manifest_sha256") != em["dataset_run"]["manifest_sha256"]:
                raise InputError("text dataset manifest hash differs from extraction dataset")
            R = pd.read_parquet(er / "article_results.parquet")
            X = pd.read_parquet(er / "event_mentions.parquet")
            A = _indexed(dr / "articles.parquet", "article_id")
            T = _indexed(tr / "text_articles.parquet", "article_id")
            C = _indexed(tr / "chunks.parquet", "chunk_id")
            _required(R, {"article_id", "status", "n_mentions"}, "article_results")
            _required(X, {"event_mention_id", "article_id", "content_sha256", "description", "mention_index",
                          "supporting_chunk_ids", "model", "prompt_version"}, "extraction mentions")
            if not R.article_id.is_unique or not X.event_mention_id.is_unique:
                raise InputError("duplicate extraction article or mention ids")
            if not set(R.status) <= OUTCOMES or set(R.article_id) != set(em["selection"]["article_ids"]):
                raise InputError("article outcomes do not match extraction selection")
            if selected & set(R.article_id) or source_ids & set(X.event_mention_id):
                raise InputError("overlapping extraction sources")
            selected |= set(R.article_id)
            source_ids |= set(X.event_mention_id)
            counts = X.groupby("article_id").size()
            if not set(X.article_id) <= set(R.loc[R.status.eq("ok"), "article_id"]):
                raise InputError("mentions of a non-ok article")
            if any(counts.get(r.article_id, 0) != r.n_mentions for r in R.itertuples()):
                raise InputError("article n_mentions does not match extraction mentions")
            for status, n in R.status.value_counts().items():
                statuses[status] = statuses.get(status, 0) + int(n)
            u = U[U.extraction_run.eq(em["run_id"])]
            if set(u.mention_id) != set(X.event_mention_id):
                raise InputError("unified mentions do not match their extraction source")
            extracted = X.set_index("event_mention_id")
            for record in u.to_dict("records"):
                r = {k: _plain(v) for k, v in record.items()}
                mid, aid = r["mention_id"], r["article_id"]
                for key in ("mention_id", "article_id", "description", "crawl_time", "title", "model", "prompt_version"):
                    if not isinstance(r[key], str) or not r[key].strip():
                        raise InputError(f"{mid}: empty required fields: {key}")
                if not re.fullmatch(r"[0-9a-f]{16}", aid):
                    raise InputError(f"{mid}: invalid article id")
                prefix = "m" if scope == "policy" else "d"
                if not re.fullmatch(rf"{re.escape(aid)}:{prefix}\d{{2,}}", mid) or mid != f"{aid}:{prefix}{r['mention_index']:02d}":
                    raise InputError(f"invalid mention id/index {mid!r}")
                if r["content_sha256"] != extracted.at[mid, "content_sha256"]:
                    raise InputError(f"{mid}: content hash differs from extraction")
                if not isinstance(r["content_sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", r["content_sha256"]):
                    raise InputError(f"{mid}: invalid content hash")
                # A unified file with freshly recomputed file hashes must still agree with its pinned source fields.
                for field in set(r) & set(extracted.columns):
                    if r[field] != _plain(extracted.at[mid, field]):
                        raise InputError(f"{mid}: unified field {field} differs from extraction source")
                stamp = pd.Timestamp(r["crawl_time"])
                if stamp.tzinfo is None or stamp.tz_convert("UTC").strftime("%Y%m%d") != day:
                    raise InputError(f"{mid}: crawl timestamp is outside its UTC day")
                r["crawl_time"] = stamp.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")
                if aid not in A.index or aid not in T.index:
                    raise InputError(f"{mid}: missing article metadata or text")
                chunk_ids = r["supporting_chunk_ids"]
                if not chunk_ids or len(set(chunk_ids)) != len(chunk_ids):
                    raise InputError(f"{mid}: empty or duplicate evidence chunk ids")
                evidence = []
                for cid in sorted(chunk_ids, key=lambda c: C.at[c, "chunk_index"] if c in C.index else -1):
                    if cid not in C.index or C.at[cid, "article_id"] != aid:
                        raise InputError(f"{mid}: cited chunk is missing or belongs to another article")
                    start, end = int(C.at[cid, "char_start"]), int(C.at[cid, "char_end"])
                    text = T.at[aid, "text"]
                    if not isinstance(text, str) or not 0 <= start < end <= len(text):
                        raise InputError(f"{mid}: invalid chunk span")
                    evidence.append(" ".join(text[start:end].split()))
                r |= {"source": r["source_name"], "day": day, "evidence": evidence,
                      "gkg_record_id": _plain(A.at[aid, "gkg_record_id"]),
                      "page_date": _plain(T.at[aid, "page_date"]) if "page_date" in T else None}
                # Validate the generic interface without discarding publication/provenance fields.
                mention.normalize(r)
                rows.append(r)
            pins.append({"extraction": _link(er, em), "dataset": _link(dr, dm), "fulltext": _link(tr, tm)})
        if {r["mention_id"] for r in rows} != set(U.mention_id):
            raise InputError("unified table contains an unlisted extraction source")
        if len({r["prompt_version"] for r in rows}) > 1:
            raise InputError("multiple prompt versions in one scope")
        rows.sort(key=lambda r: (r["crawl_time"], r["article_id"], r["mention_index"], r["mention_id"]))
        partial = any(status not in FINAL and n for status, n in statuses.items())
        return rows, {"day": day, "status": "partial" if partial else "ok" if rows else "empty", "scope": scope,
                      "unified": _link(run, um), "sources": pins, "article_status": statuses,
                      "eligible_articles": len(selected), "mentions": len(rows),
                      "models": sorted({r["model"] for r in rows}),
                      "prompt_versions": sorted({r["prompt_version"] for r in rows})}
    except InputError:
        raise
    except (OSError, KeyError, ValueError, TypeError) as exc:
        raise InputError(f"{day}: invalid daily {scope} input: {exc}") from exc


def window(*, day=None, as_of=None, start=None, end=None, window_days=None) -> dict:
    """Inclusive UTC dates. A rolling seven-day snapshot re-clusters [D-6, D], not incremental state."""
    modes = int(day is not None) + int(as_of is not None) + int(start is not None or end is not None)
    if modes != 1:
        raise InputError("choose exactly one of --day, --as-of, or --start/--end")
    if window_days is not None and as_of is None:
        raise InputError("--window-days requires --as-of")
    if day:
        first = last = date(day)
    elif as_of:
        n = window_days if window_days is not None else 7
        if not isinstance(n, int) or n < 1:
            raise InputError("--window-days must be positive")
        last = date(as_of)
        try:
            first = last - timedelta(days=n - 1)
        except OverflowError as exc:
            raise InputError("window is outside the supported date range") from exc
    else:
        if start is None or end is None:
            raise InputError("--start and --end must be supplied together")
        first, last = date(start), date(end)
    if first > last:
        raise InputError("window start is after its end")
    days = [(first + timedelta(days=i)).strftime("%Y%m%d") for i in range((last - first).days + 1)]
    return {"start": days[0], "end": days[-1], "days": days, "window_days": len(days)}


def load_window(data: Path, days: list[str], scope="policy", *, allow_missing=False, accept_partial=False):
    """Load valid days; corrupt data always fails. Deduplicate identical mention ids without research filtering."""
    rows, inputs, seen, duplicates = [], [], {}, []
    for day in days:
        if not (Path(data) / "events/l3_event" / day / "event_mentions/CURRENT.json").is_file():
            if not allow_missing:
                raise InputError(f"{day}: missing daily event_mentions CURRENT.json")
            inputs.append({"day": day, "status": "missing", "scope": scope, "eligible_articles": 0, "mentions": 0})
            continue
        M, info = load_day(data, day, scope)
        if info["status"] == "partial" and not accept_partial:
            raise InputError(f"{day}: partial extraction; use --accept-partial to publish it explicitly")
        inputs.append(info)
        for m in M:
            mid = m["mention_id"]
            if mid in seen:
                before = seen[mid]
                if (m["content_sha256"] != before["content_sha256"]
                        or any(m[k] != before[k] for k in ("description", "title", "event_type", "evidence"))):
                    raise InputError(f"conflicting duplicate mention {mid}")
                duplicates.append({"mention_id": mid, "kept_day": before["day"], "duplicate_day": day})
            else:
                seen[mid] = m
                rows.append(m)
    if not any(i["status"] != "missing" for i in inputs):
        raise InputError("no daily runs available; missing input is not a valid empty result")
    if len({m["prompt_version"] for m in rows}) > 1:
        raise InputError("multiple prompt versions in one scope/window")
    rows.sort(key=lambda m: (m["crawl_time"], m["article_id"], m["mention_index"], m["mention_id"]))
    return rows, inputs, {"duplicate_mentions": len(duplicates), "duplicates": duplicates,
                          "models": sorted({m["model"] for m in rows}),
                          "prompt_versions": sorted({m["prompt_version"] for m in rows})}

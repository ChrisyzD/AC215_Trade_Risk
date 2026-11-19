"""Build the registry tables from raw/fr/ under the data dir. No network.

Steps: load -> documents -> candidates -> stages -> queue -> candidate table -> write outputs and manifest.
Outputs, in <data>/registry/:
documents.parquet, stage_events.parquet, candidates.parquet, adjudication_queue.csv, manifest.json
"""

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from . import adjudication, candidates, config, documents, parse, quarantine

log = logging.getLogger(__name__)


# ---------------------------------------------------------------- load

@dataclass
class RawInputs:
    docs: list[dict]
    term_hits: set[str]
    texts: dict[str, str]
    inputs: list[dict]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _input_record(path: Path, data_dir: Path, fetched_at: str | None, rows: int | None = None) -> dict:
    rec = {"path": str(path.relative_to(data_dir)), "sha256": _sha256(path), "fetched_at": fetched_at}
    if rows is not None:
        rec["rows"] = rows
    return rec


def _pages(folder: Path, data_dir: Path, inputs: list[dict]):
    """Yield (path, fetched_at, results) for each stored response page, recording it as an input."""
    for path in sorted(folder.glob("*.json")):
        page = json.loads(path.read_text())
        results = page["response"].get("results", [])
        inputs.append(_input_record(path, data_dir, page["fetched_at"], len(results)))
        yield path, page["fetched_at"], results


def _load_documents(raw: Path, data_dir: Path, inputs: list[dict]) -> dict[str, dict]:
    """Every document in the pages; when one appears in several fetches, the latest wins."""
    docs: dict[str, dict] = {}
    for path, fetched_at, results in _pages(raw / "documents", data_dir, inputs):
        quarantine.check_documents(results)
        for r in results:
            prev = docs.get(r["document_number"])
            if prev is None or fetched_at >= prev["_fetched_at"]:
                docs[r["document_number"]] = {**r, "_fetched_at": fetched_at, "_raw_file": path.name}
    return docs


def _load_term_hits(raw: Path, data_dir: Path, inputs: list[dict]) -> set[str]:
    return {r["document_number"] for _, _, results in _pages(raw / "term", data_dir, inputs) for r in results}


def _load_texts(raw: Path, data_dir: Path, docs: dict[str, dict], inputs: list[dict]) -> dict[str, str]:
    texts: dict[str, str] = {}
    for path in sorted((raw / "text").glob("*.txt")):
        num = path.stem
        if num in docs:
            quarantine.check_date(docs[num]["publication_date"], f"text {num}")
        meta_path = path.with_suffix(".meta.json")
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        inputs.append(_input_record(path, data_dir, meta.get("fetched_at")))
        texts[num] = parse.clean_text(path.read_text(errors="replace"))
    return texts


def load_raw(data_dir: Path) -> RawInputs:
    """Documents, the FR-search hit set, the bodies by document number, and the input list for the manifest."""
    raw = data_dir / "raw/fr"
    inputs: list[dict] = []
    docs = _load_documents(raw, data_dir, inputs)
    term_hits = _load_term_hits(raw, data_dir, inputs)
    texts = _load_texts(raw, data_dir, docs, inputs)
    unknown = term_hits - set(docs)
    if unknown:
        log.warning("%d FR-search hits are not in the document pages: %s", len(unknown), sorted(unknown)[:5])
    return RawInputs(list(docs.values()), term_hits, texts, inputs)


# ---------------------------------------------------------------- stages

def _event(row: dict, stage: str, date, rule: str, evidence: str) -> dict:
    return {"candidate_id": row["candidate_id"], "document_number": row["document_number"], "stage": stage,
            "date": date, "available_at": row["available_at"], "rule": rule, "evidence": evidence}


def stage_events_for(row: dict, sched: list[tuple]) -> list[dict]:
    """One event per fired stage rule, then one scheduled_effective event per scheduled date."""
    events = [_event(row, s, row["publication_date"], rule, row["title"])
              for s, rule in zip(row["stages"], row["stage_rules"])]
    return events + [_event(row, "scheduled_effective", d, rule, span) for d, span, rule in sched]


def stage_event_table(scoped: list[dict], schedules: dict[str, list[tuple]]) -> pd.DataFrame:
    events = [e for r in scoped for e in stage_events_for(r, schedules[r["document_number"]])]
    return pd.DataFrame(events).sort_values(["candidate_id", "date", "document_number", "stage"])


# ---------------------------------------------------------------- steps on the document rows

def attach_candidates(rows: list[dict]) -> list[dict]:
    """Assign candidates to the in-scope rows; out-of-scope rows get empty candidate columns. Returns the scoped."""
    scoped = [r for r in rows if r["in_scope"]]
    candidates.assign_candidates(scoped)
    for r in rows:
        for col in ("candidate_id", "docket_id", "docket_rule"):
            r.setdefault(col, None)
    return scoped


def attach_schedules(rows: list[dict], scoped: list[dict]) -> dict[str, list[tuple]]:
    """Scheduled dates of each in-scope row, also written onto every row's schedule columns."""
    schedules = {r["document_number"]: documents.scheduled_dates(r) for r in scoped}
    for r in rows:
        sched = schedules.get(r["document_number"], [])
        r["scheduled_effective_dates"] = [s[0] for s in sched]
        r["scheduled_effective_spans"] = [s[1] for s in sched]
    return schedules


# ---------------------------------------------------------------- outputs

def _value_counts(values) -> dict:
    return pd.Series(list(values)).value_counts().to_dict()


def _docket_counts(scoped: list[dict]) -> dict:
    return {"dockets": len({d for r in scoped for d in r["api_docket_ids"] + r["text_docket_ids"]}),
            "candidate_dockets": len({r["docket_id"] for r in scoped if r["docket_id"]})}


def _schedule_counts(scoped: list[dict]) -> dict:
    return {"final_or_modified_documents": sum(1 for r in scoped
                                               if documents.SCHEDULING_STAGES & set(r["stages"])),
            "final_or_modified_with_scheduled_date": sum(1 for r in scoped if r["scheduled_effective_dates"])}


def summary_counts(raw: RawInputs, rows: list[dict], scoped: list[dict], tables: dict[str, pd.DataFrame]) -> dict:
    cands = tables["candidates.parquet"]
    events = tables["stage_events.parquet"]
    queue = tables["adjudication_queue.csv"]
    return {
        "fr_documents": len(rows),
        "fr_search_hits": len(raw.term_hits),
        "in_scope_documents": len(scoped),
        "scope_rules": tables["documents.parquet"]["scope_rule"].value_counts().to_dict(),
        **_docket_counts(scoped),
        "candidates": len(cands),
        "candidates_by_kind": cands["kind"].value_counts().to_dict(),
        "candidates_by_status": cands["status"].value_counts().to_dict(),
        "stage_events": events["stage"].value_counts().to_dict(),
        "documents_by_primary_stage": _value_counts(r["primary_stage"] for r in scoped),
        **_schedule_counts(scoped),
        "documents_by_investigation": _value_counts(r["investigation"] for r in scoped),
        "adjudication_queue": len(queue),
        "adjudication_by_reason": queue["reason"].value_counts().to_dict(),
        "texts": len(raw.texts),
    }


def write_tables(out_dir: Path, tables: dict[str, pd.DataFrame]) -> dict:
    """Write each table (parquet, or CSV for the queue people edit); return rows and SHA-256 per file."""
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs = {}
    for name, df in tables.items():
        path = out_dir / name
        if name.endswith(".csv"):
            df.to_csv(path, index=False)
        else:
            df.to_parquet(path, index=False)
        outputs[name] = {"rows": len(df), "sha256": _sha256(path)}
    return outputs


def manifest(raw: RawInputs, rows: list[dict], outputs: dict, counts: dict) -> dict:
    return {
        "source": {"api": config.FR_API, "agency": config.FR_AGENCY, "term": config.FR_TERM},
        "quarantine_start": config.QUARANTINE_START.isoformat(),
        "publication_window": [str(min(r["publication_date"] for r in rows)),
                               str(max(r["publication_date"] for r in rows))],
        "inputs": raw.inputs,
        "outputs": outputs,
        "counts": counts,
        "code_version": config.code_version(),
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


# ---------------------------------------------------------------- build

def build(data_dir: Path, out_dir: Path | None = None) -> dict:
    out_dir = out_dir or data_dir / "registry"
    raw = load_raw(data_dir)
    if not raw.docs:
        raise RuntimeError(f"no documents under {data_dir / 'raw/fr/documents'}; run `registry fetch-fr` first")
    rows = documents.document_rows(raw.docs, raw.term_hits, raw.texts)
    scoped = attach_candidates(rows)
    schedules = attach_schedules(rows, scoped)
    stage_events = stage_event_table(scoped, schedules)
    queue = adjudication.queue_table(scoped, schedules)
    tables = {
        "documents.parquet": pd.DataFrame(rows),
        "stage_events.parquet": stage_events,
        "candidates.parquet": candidates.candidate_table(stage_events, scoped, set(queue["candidate_id"])),
        "adjudication_queue.csv": queue,
    }
    outputs = write_tables(out_dir, tables)
    m = manifest(raw, rows, outputs, summary_counts(raw, rows, scoped, tables))
    (out_dir / "manifest.json").write_text(json.dumps(m, indent=1, default=str))
    return m


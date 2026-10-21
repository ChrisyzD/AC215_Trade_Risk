"""One JSONL line per LLM call: the audit trail the whole baseline is judged on.

Everything needed to reconstruct or re-check a call lives on the line -- the full prompt,
the retrieved ids with their visibility timestamps, the raw output, and the *reported*
model version rather than the one we asked for.
"""

import json
from datetime import date, datetime
from pathlib import Path

from trade_risk_baseline import config


def _default(o: object) -> str:
    if isinstance(o, (datetime, date)):
        return o.isoformat()
    return str(o)


def path_for(as_of: str | date, directory: Path | None = None) -> Path:
    as_of = as_of.isoformat() if isinstance(as_of, date) else as_of
    return (directory or config.TRACE_DIR) / f"{as_of}.jsonl"


def append(record: dict, as_of: str | date, directory: Path | None = None) -> Path:
    p = path_for(as_of, directory)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, default=_default) + "\n")
    return p


def load(as_of: str | date, directory: Path | None = None) -> list[dict]:
    p = path_for(as_of, directory)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]

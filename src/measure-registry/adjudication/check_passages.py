"""Check that every prefilled source_passage is quoted verbatim from its cached document text.

For each row of queue_prefilled.csv:
  - split source_passage on " … " and assert each piece is a substring of the document text,
    after normalising whitespace only (runs of whitespace -> one space, both sides);
  - assert source_location ("char N") points at the first piece in the raw .txt;
  - assert the passage is <= 600 chars and resolution / resolved_by / resolved_at are blank;
  - assert no document is dated 2025-01-01 or later.
Also checks that blind_review_10.csv is exactly the select_blind.py sample and carries no
suggestion columns.

Run from the repo root:  python3 src/measure-registry/adjudication/check_passages.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
TEXT_DIR = HERE.parent / "data" / "raw" / "fr" / "text"
QUEUE = HERE.parent / "data" / "registry" / "adjudication_queue.csv"
SEP = " … "
QUARANTINE = "2025-01-01"
BLIND_COLS = ["candidate_id", "document_number", "publication_date", "reason", "detail", "title",
              "html_url", "resolution", "resolved_by", "resolved_at"]

sys.path.insert(0, str(HERE))
from select_blind import select  # noqa: E402


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s)


def main() -> int:
    df = pd.read_csv(HERE / "queue_prefilled.csv", dtype=str, keep_default_na=False)
    queue = pd.read_csv(QUEUE, dtype=str, keep_default_na=False)
    errors: list[str] = []
    n_pieces = 0
    for i, r in df.iterrows():
        tag = f"row {i} {r.document_number} {r.reason}"
        if r.publication_date >= QUARANTINE:
            errors.append(f"{tag}: publication date in quarantine")
        raw = (TEXT_DIR / f"{r.document_number}.txt").read_text()
        text = norm(raw)
        pieces = r.source_passage.split(SEP)
        if not r.source_passage.strip():
            errors.append(f"{tag}: empty passage")
        if len(r.source_passage) > 600:
            errors.append(f"{tag}: passage longer than 600 chars")
        for p in pieces:
            n_pieces += 1
            if norm(p) not in text:
                errors.append(f"{tag}: not a substring: {p[:80]!r}")
        m = re.fullmatch(r"char (\d+)", r.source_location)
        if not m:
            errors.append(f"{tag}: bad source_location {r.source_location!r}")
        elif not norm(raw[int(m.group(1)):]).startswith(norm(pieces[0]).strip()):
            errors.append(f"{tag}: source_location does not point at the first piece")
        for c in ("resolution", "resolved_by", "resolved_at"):
            if r[c].strip():
                errors.append(f"{tag}: {c} must be blank")
    original = queue.columns.tolist()
    if not df[original].equals(queue[original]):
        errors.append("original queue columns were altered")

    blind = pd.read_csv(HERE / "blind_review_10.csv", dtype=str, keep_default_na=False)
    if blind.columns.tolist() != BLIND_COLS:
        errors.append(f"blind_review_10.csv columns: {blind.columns.tolist()}")
    expected = select(queue)
    if sorted(zip(blind.document_number, blind.reason)) != sorted(zip(expected.document_number, expected.reason)):
        errors.append("blind_review_10.csv is not the select_blind.py sample")
    flagged = df[df.blind_second_review == "True"]
    if sorted(zip(flagged.document_number, flagged.reason)) != sorted(zip(expected.document_number, expected.reason)):
        errors.append("blind_second_review flags do not match the sample")

    for e in errors:
        print("FAIL", e)
    print(f"{len(df)} rows, {n_pieces} quoted pieces, {len(errors)} errors")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

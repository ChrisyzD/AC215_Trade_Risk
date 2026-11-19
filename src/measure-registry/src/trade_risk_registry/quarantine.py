"""The 2025 quarantine: a guard that raises, used at every point where a date or a document enters the registry.

2025 is the sealed evaluation period (PLAN.md section 7). The guard applies to *publication* dates: a 2024 notice
that schedules a duty for 2025 was knowable in 2024 and is allowed; a notice published in 2025 is not.
"""

from collections.abc import Iterable
from datetime import date

from . import config


class QuarantineError(RuntimeError):
    """Raised when anything would fetch, store or process a document from the sealed period."""


def check_date(d: date | str | None, what: str) -> None:
    """Raise if `d` falls on or after the quarantine start. None (an unknown date) also raises: unknown is unsafe."""
    if d is None or d == "":
        raise QuarantineError(f"{what}: no date, cannot prove it is before {config.QUARANTINE_START}")
    if isinstance(d, str):
        d = date.fromisoformat(d[:10])
    if d >= config.QUARANTINE_START:
        raise QuarantineError(f"{what}: {d} is in the sealed period (on or after {config.QUARANTINE_START})")


def check_window(start: date, end: date) -> None:
    """A fetch or build window must end before the quarantine and be ordered."""
    if start > end:
        raise ValueError(f"start {start} is after end {end}")
    check_date(end, "window end")


def check_documents(docs: Iterable[dict]) -> None:
    """Every document must carry a publication date before the quarantine."""
    for doc in docs:
        check_date(doc.get("publication_date"), f"document {doc.get('document_number')}")

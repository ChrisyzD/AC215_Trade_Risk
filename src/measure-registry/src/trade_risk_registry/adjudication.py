"""The adjudication queue: every reason the rules cannot settle a document. Pure: rows in, (reason, detail) out.

People resolve the queue; the rules are not the judge. README lists each reason.
"""

import pandas as pd

from . import stages

QUEUE_COLUMNS = ["candidate_id", "document_number", "publication_date", "reason", "detail", "title", "html_url",
                 "resolution", "resolved_by", "resolved_at"]

Reason = tuple[str, str]


def _docket_reasons(row: dict) -> list[Reason]:
    out = []
    if row["candidate_id"].startswith("FR-"):
        body = (", ".join(row["text_docket_ids"]) or "none") if row["has_text"] else "no body"
        out.append(("no_docket", "no docket in the API field; body dockets: " + body))
    if not row["api_docket_ids"] and len(row["text_docket_ids"]) > 1:
        out.append(("multiple_body_dockets", ", ".join(row["text_docket_ids"])))
    return out


def _stage_reasons(row: dict) -> list[Reason]:
    out = []
    if "unclassified" in row["stages"]:
        out.append(("unclassified_stage", "no stage rule fired on the title"))
    for c in stages.conflicts(row["stages"]):
        out.append(("conflicting_stages", f"{c} (rules: {', '.join(row['stage_rules'])})"))
    return out


def _schedule_reasons(row: dict, sched: list[tuple]) -> list[Reason]:
    """Only for final and modified notices: missing, several, undatable or disagreeing scheduled dates."""
    if not ({"final", "modified"} & set(row["stages"])):
        return []
    out = []
    if not sched:
        out.append(("final_without_date", f"dates: {(row['dates'] or '')[:200]}"))
    elif len(sched) > 1:
        out.append(("multiple_scheduled_dates", "; ".join(f"{d}: {s[:120]}" for d, s, _ in sched)))
    return out + _schedule_signal_reasons(row, sched)


def _schedule_signal_reasons(row: dict, sched: list[tuple]) -> list[Reason]:
    """Year-less schedules, tranche markers, and an API effective_on that the extracted dates do not contain."""
    out = []
    if row["dates_without_year"]:
        out.append(("date_without_year", "dates text schedules: " + ", ".join(row["dates_without_year"])))
    if row["tranche_markers"]:
        out.append(("tranche_split", "markers: " + ", ".join(row["tranche_markers"])))
    sched_dates = [s[0] for s in sched]
    if row["effective_on"] and sched and pd.Timestamp(row["effective_on"]).date() not in sched_dates:
        out.append(("effective_on_disagrees", f"effective_on {row['effective_on']} vs extracted "
                                              f"{', '.join(str(d) for d in sched_dates)}"))
    return out


def _other_reasons(row: dict) -> list[Reason]:
    out = []
    if "modified.title_suspension" in row["stage_rules"]:
        out.append(("suspension", "the notice suspends an action: neither in force nor terminated"))
    if row["suspended_language"]:
        out.append(("suspended", "date sentence mentions suspension"))
    if row["scope_rule"] == "in.fr_search_only":
        out.append(("scope_search_only", "in scope only because the FR full-text search matched 'Section 301'"))
    if row["investigation"] == "other" and set(row["stages"]) - {"procedural"}:
        out.append(("investigation_unknown", "no investigation rule matched title or abstract"))
    return out


def reasons(row: dict, sched: list[tuple]) -> list[Reason]:
    """Every (reason, detail) for one in-scope document, in a fixed order."""
    return _docket_reasons(row) + _stage_reasons(row) + _schedule_reasons(row, sched) + _other_reasons(row)


def queue_entry(row: dict, reason: str, detail: str) -> dict:
    return {"candidate_id": row["candidate_id"], "document_number": row["document_number"],
            "publication_date": row["publication_date"], "reason": reason, "detail": detail,
            "title": row["title"], "html_url": row["html_url"],
            "resolution": "", "resolved_by": "", "resolved_at": ""}


def queue_table(scoped: list[dict], schedules: dict[str, list[tuple]]) -> pd.DataFrame:
    entries = [queue_entry(r, reason, detail) for r in scoped
               for reason, detail in reasons(r, schedules[r["document_number"]])]
    return pd.DataFrame(entries, columns=QUEUE_COLUMNS).sort_values(["publication_date", "document_number"])

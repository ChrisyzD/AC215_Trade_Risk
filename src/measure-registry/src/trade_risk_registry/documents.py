"""One row per FR document, and the scheduled effective dates of final and modified notices. Pure: no I/O."""

import pandas as pd

from . import parse, stages

SCHEDULING_STAGES = {"final", "modified"}


def merged_effective_dates(doc: dict) -> list[dict]:
    """Effect-language dates from the dates field, then the abstract (which often states a later rate step).

    One entry per (date, about_exclusion): the dates field's sentence wins over the abstract's.
    """
    found, seen = [], set()
    for f in (parse.extract_effective_dates(doc.get("dates"), "dates")
              + parse.extract_effective_dates(doc.get("abstract"), "abstract")):
        key = (f["date"], f["about_exclusion"])
        if key not in seen:
            seen.add(key)
            found.append(f)
    return found


def _identity_fields(doc: dict) -> dict:
    return {
        "document_number": doc["document_number"],
        "citation": doc.get("citation"),
        "type": doc.get("type"),
        "action": doc.get("action"),
        "title": doc.get("title"),
        "abstract": doc.get("abstract"),
        "publication_date": pd.Timestamp(doc["publication_date"]).date(),
    }


def _availability_fields(doc: dict) -> dict:
    avail, avail_src = parse.available_at(doc)
    return {"public_inspection_at": parse.public_inspection_at(doc), "available_at": avail,
            "available_at_source": avail_src}


def _classification_fields(doc: dict, term_hit: bool, text: str | None) -> dict:
    in_scope, scope_rule = parse.scope(doc, term_hit)
    inv, inv_rule = parse.investigation(doc)
    return {
        "in_scope": in_scope,
        "scope_rule": scope_rule,
        "fr_search_hit": term_hit,
        "investigation": inv,
        "investigation_rule": inv_rule,
        "docket_ids_raw": list(doc.get("docket_ids") or []),
        "api_docket_ids": parse.normalise_dockets(doc.get("docket_ids")),
        "text_docket_ids": parse.normalise_dockets(text) if text else [],
        "effective_on": doc.get("effective_on"),
        "dates": doc.get("dates"),
        "comments_close_on": doc.get("comments_close_on"),
    }


def _stage_fields(doc: dict) -> dict:
    fired = stages.classify(doc.get("title") or "")
    stage_list = [s for s, _ in fired]
    return {"stages": stage_list, "stage_rules": [r for _, r in fired],
            "primary_stage": stages.primary_stage(stage_list)}


def _date_fields(doc: dict) -> dict:
    found = merged_effective_dates(doc)
    return {
        "extracted_dates": [f["date"] for f in found],
        "extracted_date_spans": [f["span"] for f in found],
        "extracted_date_sources": [f["source"] for f in found],
        "extracted_date_about_exclusion": [f["about_exclusion"] for f in found],
        "extracted_date_suspended": [f["suspended"] for f in found],
        "suspended_language": any(f["suspended"] for f in found),
        "dates_without_year": parse.dates_without_year(doc.get("dates")),
        "tranche_markers": parse.tranche_markers(doc.get("title"), doc.get("abstract"), doc.get("dates")),
    }


def _provenance_fields(doc: dict, text: str | None) -> dict:
    return {
        "correction_of": doc.get("correction_of"),
        "html_url": doc.get("html_url"),
        "raw_text_url": doc.get("raw_text_url"),
        "pdf_url": doc.get("pdf_url"),
        "has_text": text is not None,
        "fetched_at": doc["_fetched_at"],
        "raw_file": doc["_raw_file"],
    }


def document_row(doc: dict, term_hit: bool, text: str | None) -> dict:
    """Everything the rules say about one document. Candidate and schedule columns are filled in later steps."""
    return {**_identity_fields(doc), **_availability_fields(doc), **_classification_fields(doc, term_hit, text),
            **_stage_fields(doc), **_date_fields(doc), **_provenance_fields(doc, text)}


def document_rows(docs: list[dict], term_hits: set[str], texts: dict[str, str]) -> list[dict]:
    """All documents, ordered by publication date and number."""
    rows = [document_row(d, d["document_number"] in term_hits, texts.get(d["document_number"])) for d in docs]
    rows.sort(key=lambda r: (r["publication_date"], r["document_number"]))
    return rows


def scheduled_dates(row: dict) -> list[tuple]:
    """(date, span, rule) for a final or modified notice: extracted dates not about exclusions or suspensions,
    else the API's effective_on. Empty for other notices and for a suspension notice, whose dates are when duties
    stop, not when an action takes effect."""
    if not (SCHEDULING_STAGES & set(row["stages"])) or "modified.title_suspension" in row["stage_rules"]:
        return []
    out: list[tuple] = []
    for d, span, src, excl, susp in zip(row["extracted_dates"], row["extracted_date_spans"],
                                        row["extracted_date_sources"], row["extracted_date_about_exclusion"],
                                        row["extracted_date_suspended"]):
        if not excl and not susp and d not in [o[0] for o in out]:
            out.append((d, span, f"date.{src}.effect_sentence"))
    if not out and row["effective_on"]:
        out.append((pd.Timestamp(row["effective_on"]).date(), "effective_on field", "date.api_effective_on"))
    return out

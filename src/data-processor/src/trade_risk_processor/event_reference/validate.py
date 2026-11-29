"""Checks of the reference annotator's answers. Errors make an answer invalid (asked again once, then
invalid_output); warnings are kept with the rows.

R1 evidence rule (stricter than extract-v2): the evidence quote must occur, whitespace- and case-normalised, inside
the text of the cited chunks (consecutive cited chunks are joined, so a quote may cross a chunk boundary), and a date's
wording must occur in the article text.
"""

import json
import re
from datetime import date

from trade_risk_processor.event_protocol import contracts
from trade_risk_processor.event_reference.inputs import Article, segments

DATE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?$")
DATED = ("stated", "month_only", "relative_resolved")
QUOTE_MIN_CHARS, QUOTE_MAX_WORDS, DESC_MAX_WORDS = 8, 60, 45


def norm(s: str) -> str:
    return " ".join(s.lower().split())


def parse(text: str | None) -> tuple[dict | None, list[str]]:
    if not text:
        return None, ["empty_response"]
    try:
        x = json.loads(text)
    except json.JSONDecodeError as e:
        return None, [f"not JSON: {e.msg}"]
    return (x, []) if isinstance(x, dict) else (None, ["not a JSON object"])


def _spans(a: Article, labels: list[str]) -> list[str]:
    pos = {lab: i for i, (lab, _, _) in enumerate(segments(a))}
    idx = sorted({pos[c] for c in labels if c in pos})
    runs_, out = [], []
    for i in idx:
        if runs_ and i == runs_[-1][-1] + 1:
            runs_[-1].append(i)
        else:
            runs_.append([i])
    for r in runs_:
        out.append(a.text[a.chunks[r[0]][1]:a.chunks[r[-1]][2]])
    return out


def r1(x: dict, a: Article) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    events = x.get("events")
    if not isinstance(events, list):
        return ["events is not a list"], []
    labels = {lab for lab, _, _ in segments(a)}
    text_n = norm(a.text)
    for i, e in enumerate(events):
        p = f"event {i}"
        for f, allowed in (("modality", contracts.MODALITIES), ("development_type", contracts.DEVELOPMENT_TYPES),
                           ("actor_type", contracts.ACTOR_TYPES), ("date_status", contracts.DATE_STATUS)):
            if e.get(f) not in allowed:
                errors.append(f"{p}: {f} {e.get(f)!r} not in {list(allowed)}")
        desc = e.get("description") or ""
        if len(desc.split()) < 4:
            errors.append(f"{p}: description too short")
        elif len(desc.split()) > DESC_MAX_WORDS:
            warnings.append(f"{p}: description longer than 40 words")
        cited = e.get("supporting_chunks") or []
        unknown = [c for c in cited if c not in labels]
        if not cited:
            errors.append(f"{p}: no supporting_chunks")
        if unknown:
            errors.append(f"{p}: unknown chunk labels {unknown}")
        q = e.get("evidence_quote") or ""
        if len(q.strip()) < QUOTE_MIN_CHARS:
            errors.append(f"{p}: evidence_quote too short")
        elif not any(norm(q) in norm(s) for s in _spans(a, cited)):
            errors.append(f"{p}: evidence_quote is not copied verbatim from its supporting chunks")
        if len(q.split()) > QUOTE_MAX_WORDS:
            warnings.append(f"{p}: evidence_quote longer than 50 words")
        d, dt, ds = e.get("event_date"), e.get("event_date_text"), e.get("date_status")
        if d is not None:
            if not isinstance(d, str) or not DATE.match(d):
                errors.append(f"{p}: event_date {d!r} is not YYYY-MM-DD or YYYY-MM")
            else:
                try:
                    if len(d) == 10:
                        date.fromisoformat(d)
                except ValueError:
                    errors.append(f"{p}: event_date {d} is not a calendar day")
            if not dt:
                errors.append(f"{p}: event_date without event_date_text")
            if ds not in DATED:
                errors.append(f"{p}: event_date given but date_status is {ds}")
            if ds == "month_only" and isinstance(d, str) and len(d) != 7:
                errors.append(f"{p}: month_only needs YYYY-MM")
        elif ds in DATED:
            errors.append(f"{p}: date_status {ds} needs an event_date")
        if dt and norm(dt) not in text_n:
            errors.append(f"{p}: event_date_text is not in the article text")
        if not isinstance(e.get("model_uncertain"), bool):
            errors.append(f"{p}: model_uncertain is not a boolean")
        if e.get("model_uncertain") and not e.get("model_note"):
            warnings.append(f"{p}: model_uncertain without model_note")
        if d and e.get("modality") == "actual" and d > a.crawl_time[:len(d)]:
            warnings.append(f"{p}: actual event dated after the article was first seen")
    if events:
        if not any(e.get("is_primary") is True for e in events):
            errors.append("no primary event")
        descs = [norm(e.get("description") or "") for e in events]
        if len(set(descs)) != len(descs):
            errors.append("identical event descriptions")
        if x.get("no_event_reason"):
            warnings.append("no_event_reason given with events")
    elif not x.get("no_event_reason"):
        warnings.append("no events and no no_event_reason")
    return errors, warnings


def r2(x: dict, labels: list[str]) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    ds = x.get("decisions")
    if not isinstance(ds, list):
        return ["decisions is not a list"], []
    got = [d.get("candidate") for d in ds]
    missing, extra = sorted(set(labels) - set(got)), sorted(set(got) - set(labels))
    if missing:
        errors.append(f"no decision for {missing}")
    if extra:
        errors.append(f"decisions for labels not shown {extra}")
    if len(got) != len(set(got)):
        errors.append("several decisions for one candidate")
    for d in ds:
        if d.get("relation") not in contracts.RELATIONS:
            errors.append(f"{d.get('candidate')}: relation {d.get('relation')!r} not in {list(contracts.RELATIONS)}")
        if not (d.get("reason") or "").strip():
            warnings.append(f"{d.get('candidate')}: no reason")
    return errors, warnings

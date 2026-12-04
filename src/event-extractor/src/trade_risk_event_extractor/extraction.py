"""Policy event extraction from one article (extract-v2): the prompt, the response schema, validation and mention ids.
Pure: no I/O, no model SDK (pydantic comes with the main dependencies).

FROZEN. SYSTEM, TEMPLATE, PROMPT_VERSION and the response models are what the frozen policy mentions were extracted
with; prompt_sha() and schema_sha() must stay equal to tests/test_policy_freeze.py's pins (and event_identity's). The
disruption extractor (disruption.py) reuses the input, validation and id code below with its own prompt and schema.

The model sees one article: its title, source, the time GDELT first saw it, the page's own date, and the cleaned text
(Module 2B) cut into its chunks, labelled C0, C1, ... Overlapping chunk text is shown once, under the earlier label,
so the labels cover the text exactly once and in order. The model cites chunks by label only; labels are mapped back
to chunk ids here, and a label it was not shown fails validation (rag-baseline's citation rule). Weak labels and event
maps are never part of the input (render takes no such field).

Two layers, as rag-baseline's schema: LLMExtraction is what the model returns (Gemini's response_schema), EventMention
is what a run stores, with a deterministic id and chunk ids.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

PROMPT_VERSION = "extract-v2"
EVENT_TYPE = "policy"
ID_PREFIX = "m"                  # mention ids <article_id>:m<NN>

SYSTEM = """You extract trade-related events from a single news article for a news-event clustering system. Later
steps group mentions of the same event across many articles, so each mention must describe one concrete development
precisely enough to tell it apart from similar ones.

WHAT IS AN EVENT
A concrete development that has happened, has been officially announced, or is being planned, involving trade policy or
trade relations: tariffs and duties, export controls, import or export bans and quotas, sanctions that restrict trade,
trade remedies (anti-dumping, countervailing duties, safeguards), trade agreements and negotiation steps, trade-related
laws, bills, lawsuits and court rulings, and official statements that announce, defend or reject such measures. A
specific business or market development that the article reports as new and attributes to a trade measure (a published
price index, a company decision, a surge in orders) is also an event. An exact date is not required: a development the
article reports without a date, or with only a vague time ("recently", "this year"), is still an event, with its dates
left null.

NOT AN EVENT
- Developments the article only recalls in passing as background or history. A development the article covers as part
  of its news (described substantively, not in a clause) is an event even if it happened days earlier.
- Opinions, analysis, forecasts and general trends without a concrete action, and commentators' views.
- The publication of the article itself.
If the article reports no event, return an empty list and say why in no_event_reason. An empty list is a correct
answer, not a failure.

ONE EVENT PER DECISION
One mention is one decision or action by one actor (or one agreement between parties) at one time. Components decided
together (several rates in one notification, several product lists in one agreement) belong in one mention: list them
in its description. Make separate mentions for separate decisions, separate actors, or separate times (an agreement
and a later reaction to it, an announcement and a later court ruling).

FIELDS
- description: one self-contained sentence of at most 40 words: who did what, to or with whom, on what goods or scope,
  with the figures stated in the article. Name actors and countries; never write "the article", "the report", "he" or
  "they". Use only facts in the text.
- salience_score: 3 = the article is mainly about it; 2 = substantial coverage; 1 = a brief but new development.
- is_primary: true for the event(s) the article is mainly about. Primary events have the highest salience_score in
  the article; mark several primary only when they are equally central. Every non-empty list has a primary event.
- evidence_confidence: high = stated as fact by the article or attributed to an official or named source; medium =
  attributed to unnamed sources, reported secondhand, or only partly stated; low = implied or vague.
- modality: the status, as the article reports it, of the action or measure the mention describes:
    actual       it has taken place or is in effect: a measure imposed or applied, an agreement signed, a lawsuit
                 filed, a ruling issued, data published, a statement made
    announced    the responsible authority has officially announced or formally decided it, but it is not yet in
                 effect: the announcement has happened, the measure has not ("will impose from 1 November",
                 "agreed to cut tariffs", "approved, effective next month")
    planned      a party able to act has proposed, intends or is preparing it, without a formal decision: a bill
                 introduced, a draft under consultation, a stated plan, talks scheduled. Describe the proposal
                 ("introduced a bill that would ...") and mark it planned.
    speculative  nobody able to act has decided or proposed it: rumours, "could", "may", "is weighing",
                 "considering", forecasts, conditional threats
  An official statement that a decision has been taken is announced (actual once in effect), never planned or
  speculative; an official saying a measure is being considered is speculative, not announced.
- event_date: when the development itself happened or was announced, as YYYY-MM-DD, or YYYY-MM when only the month is
  stated. effective_date: when the measure takes or took effect, if the article says so. Give each date's wording
  exactly as written in the article in event_date_text / effective_date_text. Resolve weekdays and relative phrases
  ("on Tuesday", "last week") only against a date written in the article text; otherwise leave the date null. A
  null date is expected when the evidence does not support one; never guess a date from the metadata.
- supporting_chunks: the labels (C0, C1, ...) of the chunks that state the event, at least one, only labels shown.

Use only the article. Do not add facts from outside knowledge, and do not infer events the text does not report."""

TEMPLATE = """ARTICLE
title: {title}
source: {source}
first seen by GDELT: {first_seen}
page date (from the page's metadata; may be an update date): {page_date}

TEXT (cleaned body, without the title; split into labelled chunks)
{chunks}"""


# ---------------------------------------------------------------- input


@dataclass(frozen=True)
class Article:
    """What the model may see of one article. No weak label field on purpose."""
    article_id: str
    title: str
    source: str
    first_seen: str                     # crawl_time, ISO UTC
    page_date: str | None
    text: str
    chunks: tuple[tuple[str, int, int], ...]   # (chunk_id, char_start, char_end) in order


def segments(a: Article) -> list[tuple[str, str, str]]:
    """(label, chunk_id, text shown) per chunk: each chunk from where the previous one ended (overlap shown once)."""
    out, end = [], 0
    for i, (cid, s, e) in enumerate(a.chunks):
        out.append((f"C{i}", cid, a.text[max(s, end):e].strip()))
        end = max(end, e)
    return out


def render(a: Article) -> str:
    chunks = "\n\n".join(f"[{lab}] {t}" for lab, _, t in segments(a))
    return TEMPLATE.format(title=a.title, source=a.source, first_seen=a.first_seen,
                           page_date=a.page_date or "unknown", chunks=chunks)


def check_input(a: Article) -> list[str]:
    """Problems that make an article unfit to send: no text or chunks, chunks out of order or not covering the text."""
    errs = []
    if not a.text or not a.chunks:
        return ["no_text_or_chunks"]
    starts = [s for _, s, _ in a.chunks]
    if starts != sorted(starts) or a.chunks[0][1] != 0 or a.chunks[-1][2] != len(a.text):
        errs.append("chunks_do_not_span_text")
    shown = " ".join(t for _, _, t in segments(a)).split()
    if shown != a.text.split():
        errs.append("segments_do_not_rebuild_text")
    return errs


# ---------------------------------------------------------------- response schema (what the model returns)

DATE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?$")


def check_date(v: str | None) -> str | None:
    """A date field's value: null, YYYY-MM, or a real calendar day YYYY-MM-DD (the response models' validator)."""
    if v is None:
        return None
    if not DATE.match(v):
        raise ValueError("must be YYYY-MM-DD or YYYY-MM")
    if len(v) == 10:
        date.fromisoformat(v)       # a real calendar day
    return v


class LLMEventMention(BaseModel):
    description: str = Field(min_length=10, max_length=400,
                             description="One self-contained sentence, at most 40 words")
    salience_score: int = Field(ge=1, le=3, description="3 main subject, 2 substantial, 1 brief")
    is_primary: bool
    evidence_confidence: Literal["high", "medium", "low"]
    modality: Literal["actual", "announced", "planned", "speculative"]
    event_date: str | None = Field(default=None, description="YYYY-MM-DD or YYYY-MM; null if the text gives none")
    event_date_text: str | None = Field(default=None, description="event_date's wording, verbatim from the text")
    effective_date: str | None = Field(default=None, description="YYYY-MM-DD or YYYY-MM when it takes effect")
    effective_date_text: str | None = Field(default=None, description="effective_date's wording, verbatim")
    supporting_chunks: list[str] = Field(min_length=1, description="Chunk labels shown in the text, e.g. C0")

    @field_validator("event_date", "effective_date")
    @classmethod
    def _date(cls, v: str | None) -> str | None:
        return check_date(v)


class LLMExtraction(BaseModel):
    """The model's answer for one article. An empty events list is valid."""
    events: list[LLMEventMention] = Field(default_factory=list)
    no_event_reason: str | None = Field(default=None, description="Why there is no event; null when there are events")


def schema_sha() -> str:
    return hashlib.sha256(json.dumps(LLMExtraction.model_json_schema(), sort_keys=True).encode()).hexdigest()


def prompt_sha() -> str:
    return hashlib.sha256((PROMPT_VERSION + SYSTEM + TEMPLATE).encode()).hexdigest()


# ---------------------------------------------------------------- validation


def _norm(s: str) -> str:
    return " ".join(s.lower().split())


def parse(text: str | None, model: type[BaseModel] | None = None) -> tuple[BaseModel | None, list[str]]:
    """The model's raw JSON as LLMExtraction (or another response model), or None and the schema errors."""
    if not text:
        return None, ["empty_response"]
    try:
        return (model or LLMExtraction).model_validate_json(text), []
    except ValidationError as e:
        return None, [f"schema: {'.'.join(str(p) for p in err['loc']) or '<root>'}: {err['msg']}"
                      for err in e.errors()][:20]


def _spans(a: Article, cited: list[str]) -> list[str]:
    """Texts of the cited chunks, consecutive chunks merged into one span (a phrase may cross a chunk boundary)."""
    pos = {f"C{i}": i for i in range(len(a.chunks))}
    idx = sorted({pos[c] for c in cited if c in pos})
    runs_, out = [], []
    for i in idx:
        if runs_ and i == runs_[-1][-1] + 1:
            runs_[-1].append(i)
        else:
            runs_.append([i])
    for r in runs_:
        out.append(a.text[a.chunks[r[0]][1]:a.chunks[r[-1]][2]])
    return out


def validate(x: BaseModel, a: Article) -> tuple[list[str], list[str]]:
    """(errors, warnings) of a parsed answer against its article. Errors make the answer invalid (asked again, then
    invalid_output); warnings are recorded with the mentions."""
    errors, warnings = [], []
    labels = {lab: (cid, t) for lab, cid, t in segments(a)}
    for i, e in enumerate(x.events):
        unknown = [c for c in e.supporting_chunks if c not in labels]
        if unknown:
            errors.append(f"event {i}: unknown chunk labels {unknown}")
        if len(set(e.supporting_chunks)) != len(e.supporting_chunks):
            warnings.append(f"event {i}: repeated chunk labels")
        for field, quote in (("event_date", "event_date_text"), ("effective_date", "effective_date_text")):
            if getattr(e, field) and not getattr(e, quote):
                errors.append(f"event {i}: {field} without {quote}")
            q = getattr(e, quote)
            if q:
                if _norm(q) not in _norm(a.text):
                    warnings.append(f"event {i}: {quote} not found in the text")
                elif not any(_norm(q) in _norm(t) for t in _spans(a, e.supporting_chunks)):
                    warnings.append(f"event {i}: {quote} not in its supporting chunks")
        if len(e.description.split()) > 45:
            warnings.append(f"event {i}: description longer than 40 words")
        if e.event_date and e.modality == "actual" and e.event_date > a.first_seen[:len(e.event_date)]:
            warnings.append(f"event {i}: actual event dated after the article was first seen")
    if x.events:
        top = max(e.salience_score for e in x.events)
        if not any(e.is_primary for e in x.events):
            errors.append("no primary event")
        for i, e in enumerate(x.events):
            if e.is_primary and e.salience_score != top:
                errors.append(f"event {i}: primary but salience {e.salience_score} below the article's top {top}")
            if not e.is_primary and e.salience_score == top and any(o.is_primary for o in x.events):
                errors.append(f"event {i}: not primary with the top salience {top} (mark it primary or lower it)")
        if x.no_event_reason:
            warnings.append("no_event_reason given with events")
        descs = [_norm(e.description) for e in x.events]
        if len(set(descs)) != len(descs):
            errors.append("identical event descriptions")
    elif not x.no_event_reason:
        warnings.append("no events and no no_event_reason")
    return errors, warnings


def feedback(errors: list[str]) -> str:
    """Appended to the prompt when an answer is asked again."""
    return ("\n\nYOUR PREVIOUS ANSWER WAS INVALID\n" + "\n".join(f"- {e}" for e in errors) +
            "\nAnswer again for the same article, following every rule above.")


# ---------------------------------------------------------------- stored mentions


def mentions(x: BaseModel, a: Article, warnings: list[str], prefix: str = ID_PREFIX) -> list[dict]:
    """The answer's mentions as stored rows, in a canonical order (primary first, then salience, then first supporting
    chunk, then description) with ids <article_id>:<prefix><NN> (m for policy). The same answer always gives the same
    ids. content_sha256 hashes every answered field but the chunk labels, plus the chunk ids."""
    labels = {lab: cid for lab, cid, _ in segments(a)}
    index = {lab: i for i, (lab, _, _) in enumerate(segments(a))}
    order = sorted(range(len(x.events)), key=lambda i: (
        not x.events[i].is_primary, -x.events[i].salience_score,
        min(index[c] for c in x.events[i].supporting_chunks), _norm(x.events[i].description)))
    rows = []
    for rank, i in enumerate(order):
        e = x.events[i]
        body = e.model_dump(exclude={"supporting_chunks"})
        cids = [labels[c] for c in dict.fromkeys(sorted(e.supporting_chunks, key=index.get))]
        rows.append(body | {
            "event_mention_id": f"{a.article_id}:{prefix}{rank:02d}", "article_id": a.article_id, "mention_index": rank,
            "supporting_chunk_ids": cids,
            "content_sha256": hashlib.sha256(json.dumps(body | {"chunks": cids}, sort_keys=True).encode()).hexdigest(),
            "warnings": [w.split(": ", 1)[1] for w in warnings if w.startswith(f"event {i}: ")]})
    return rows


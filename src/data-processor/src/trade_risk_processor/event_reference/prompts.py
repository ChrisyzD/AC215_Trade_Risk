"""Prompts and JSON schemas of the reference annotator (provider-neutral: the same text and schemas for any model).
The guideline document is embedded verbatim (and its SHA-256
checked against config.GUIDELINE), so the model and human adjudicators read the same rules.

Nothing here is model output: the prompts hold fixed instructions, the guideline and, per request, the blind article
(R1) or reference mentions written by R1 plus the article's title, source and crawl time (R2).
"""

import hashlib
import json

from trade_risk_processor.event_protocol import contracts
from trade_risk_processor.event_reference import config as cfg

R1_VERSION = "ref-r1-v2"   # v2: guideline v1.1 (Task 2C scope), Gemini 4 Argon
R2_VERSION = "ref-r2-v2"

R1_INSTRUCTIONS = """You are an independent reference annotator for a research benchmark on trade-policy news events.
You annotate one article at a time. Your answers become reference data that other systems are scored against, so be
careful, literal and conservative. Follow the annotation guidelines below exactly, including their scope decisions
(section 7): out-of-scope developments get no mention; auxiliary ones are annotated with the type the table gives.

TASK
List every event mention in the article (rules M1-M7, L1-L5 of the guidelines). An article may have no mention: then
return an empty list and say why in no_event_reason. An empty list is a correct answer, not a failure.

FIELDS OF EACH MENTION
- description: one self-contained sentence of at most 40 words: who did what, to or with whom, on what goods or scope,
  with the figures stated in the article. Name actors and countries; never write "the article", "he" or "they".
- is_primary: true for the mention(s) the article is mainly about. Every non-empty list has at least one primary.
- modality: actual | announced | planned | speculative, as the article reports the development's status.
- development_type: policy_action | negotiation_or_agreement | official_statement | legal_action |
  market_or_business_reaction | enforcement | other.
- actor_type: government | non_government | mixed | unknown, for the acting party.
- event_date: YYYY-MM-DD, or YYYY-MM when only the month is stated, only if the text supports it; else null. Resolve
  relative phrases ("on Tuesday") only against a date written in the text, never against the metadata.
- event_date_text: the date's wording copied exactly from the text, or null.
- date_status: stated | month_only | relative_resolved | not_stated | conflicting.
- supporting_chunks: the labels (C0, C1, ...) of the chunks that state the mention; only labels shown.
- evidence_quote: one short span (at most 50 words) copied character for character from the supporting chunks, that
  states the mention. Do not paraphrase, shorten with "...", or join separate sentences.
- model_uncertain: true when you are unsure that this is a valid mention under the guidelines, or unsure of its
  boundary (one decision vs several); else false.
- model_note: one short sentence explaining model_uncertain, or any rule you relied on for a borderline case; else null.

Use only the article. Do not add facts from outside knowledge. Answer with the JSON object only.

ANNOTATION GUIDELINES
"""

R2_INSTRUCTIONS = """You are an independent reference annotator for a research benchmark on trade-policy news events.
You decide event identity between event mentions that were extracted from different (or the same) news articles.
Follow the annotation guidelines below exactly, in particular section 3 (relation labels, decided in order) and
section 4 (lifecycle rules).

TASK
You get one ANCHOR mention and a list of CANDIDATE mentions (C1, C2, ...). For every candidate, give the relation
between the anchor and the candidate: SAME_EVENT | RELATED_EVENT | SAME_TOPIC | UNRELATED | UNCERTAIN, and a reason of
at most 25 words naming the decisive actor, action, object, stage or time. Judge each candidate against the anchor on
its own; do not group candidates with each other. Shared countries, sectors, commodities or instruments never make
SAME_EVENT. Copies of the same story are not automatically the same event: compare the mentions themselves.
Use UNCERTAIN when the mentions do not give enough detail, rather than guessing.

Answer with the JSON object only: exactly one decision per candidate label, no other labels.

ANNOTATION GUIDELINES
"""


def guideline_text() -> str:
    p = cfg.guideline_path()
    if not p.exists():
        raise SystemExit(f"guideline {p} not found (in the dev image, mount docs/ at /repo/docs)")
    t = p.read_text(encoding="utf-8")
    if hashlib.sha256(t.encode()).hexdigest() != cfg.GUIDELINE["sha256"]:
        raise SystemExit(f"guideline {p} differs from the pinned {cfg.GUIDELINE['version']} (sha256)")
    return t


def r1_system() -> str:
    return R1_INSTRUCTIONS + guideline_text()


def r2_system() -> str:
    return R2_INSTRUCTIONS + guideline_text()


def _nullable(t: dict) -> dict:
    return {"anyOf": [t, {"type": "null"}]}


R1_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["events", "no_event_reason"],
    "properties": {
        "events": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["description", "is_primary", "modality", "development_type", "actor_type", "event_date",
                         "event_date_text", "date_status", "supporting_chunks", "evidence_quote", "model_uncertain",
                         "model_note"],
            "properties": {
                "description": {"type": "string"},
                "is_primary": {"type": "boolean"},
                "modality": {"type": "string", "enum": list(contracts.MODALITIES)},
                "development_type": {"type": "string", "enum": list(contracts.DEVELOPMENT_TYPES)},
                "actor_type": {"type": "string", "enum": list(contracts.ACTOR_TYPES)},
                "event_date": _nullable({"type": "string"}),
                "event_date_text": _nullable({"type": "string"}),
                "date_status": {"type": "string", "enum": list(contracts.DATE_STATUS)},
                "supporting_chunks": {"type": "array", "items": {"type": "string"}},
                "evidence_quote": {"type": "string"},
                "model_uncertain": {"type": "boolean"},
                "model_note": _nullable({"type": "string"}),
            }}},
        "no_event_reason": _nullable({"type": "string"}),
    },
}

R2_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["decisions"],
    "properties": {"decisions": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["candidate", "relation", "reason"],
        "properties": {"candidate": {"type": "string"},
                       "relation": {"type": "string", "enum": list(contracts.RELATIONS)},
                       "reason": {"type": "string"}}}}},
}


def render_mention(m: dict) -> str:
    """One reference mention for R2: R1's fields and its article's title, source and crawl time (no ids)."""
    date = m["event_date"] or "none"
    return (f"description: {m['description']}\n  modality: {m['modality']}; type: {m['development_type']}; actor: "
            f"{m['actor_type']}; event date: {date} ({m['date_status']}); primary in its article: "
            f"{'yes' if m['is_primary'] else 'no'}\n  evidence: \"{m['evidence_quote']}\"\n  article: "
            f"\"{m['title']}\" ({m['source_name']}, first seen {m['crawl_time']})")


def r2_render(anchor: dict, cands: list[tuple[str, dict]]) -> str:
    lines = ["ANCHOR", "  " + render_mention(anchor), "", "CANDIDATES"]
    for lab, c in cands:
        same = " [same article as the anchor]" if c["article_id"] == anchor["article_id"] else ""
        lines.append(f"{lab}{same}\n  " + render_mention(c))
    return "\n".join(lines)


def feedback(errors: list[str]) -> str:
    return ("\n\nYOUR PREVIOUS ANSWER WAS INVALID\n" + "\n".join(f"- {e}" for e in errors) +
            "\nAnswer again for the same input, following every rule above.")


def sha(obj) -> str:
    return hashlib.sha256((obj if isinstance(obj, str) else json.dumps(obj, sort_keys=True)).encode()).hexdigest()


def fingerprints() -> dict:
    return {"r1_prompt_sha256": sha(R1_VERSION + R1_INSTRUCTIONS),
            "r2_prompt_sha256": sha(R2_VERSION + R2_INSTRUCTIONS),
            "r1_schema_sha256": sha(R1_SCHEMA), "r2_schema_sha256": sha(R2_SCHEMA),
            "guideline_sha256": cfg.GUIDELINE["sha256"], "guideline_version": cfg.GUIDELINE["version"]}

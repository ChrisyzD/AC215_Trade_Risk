"""Prompts and schemas of reference v2. The guideline is embedded verbatim and checked against its pinned SHA-256.
Prompts hold fixed instructions, the guideline and frozen mentions (description, article fields, cited evidence):
no layer-2/3 field, split, score, candidate provenance or clustering output."""

import hashlib
import json
import re

from trade_risk_processor.event_identity import config as cfg
from trade_risk_processor.event_reference import config as refcfg
from trade_risk_processor.event_reference import r2

PAIR_VERSION, CATALOG_VERSION, ADJ_VERSION = "id-pair-v2", "id-catalog-v2", "id-adjudicate-v2"   # v2: guideline v1.2
RELATIONS = ("SAME_EVENT", "RELATED_EVENT", "SAME_TOPIC", "UNRELATED", "UNCERTAIN")
VALIDITY = ("VALID", "INVALID", "AMBIGUOUS")



def guideline_text(scope: str = "policy") -> str:
    """The pinned guideline of a scope: v1.2 for Policy x Policy requests (unchanged), v1.3 (v1.2 + section 9) for any
    request that involves a Disruption mention."""
    g = {"policy": cfg.GUIDELINE, "disruption": cfg.GUIDELINE_DISRUPTION}[scope]
    p = refcfg.REPO_ROOT / "docs" / "event-protocol" / g["file"]
    if not p.exists():
        raise SystemExit(f"guideline {p} not found (mount docs/ at /repo/docs)")
    t = p.read_text(encoding="utf-8")
    if hashlib.sha256(t.encode()).hexdigest() != g["sha256"]:
        raise SystemExit(f"guideline {p} differs from the pinned {g['version']}")
    return t


PAIR = """You are an independent reference annotator for a research benchmark on trade-policy news events. You decide
event identity between event mentions that an extraction system took from news articles. The mentions are FIXED: do not
rewrite, add or drop any. Follow the annotation guidelines below exactly, in particular section 3 (relation labels, decided
in order), section 4 (lifecycle rules) and section 8 (decision-level identity), which takes precedence.

TASK
You get one ANCHOR mention and candidate mentions (C1, C2, ...).
1. anchor_validity: VALID when the anchor's evidence supports a concrete development as described; INVALID when the evidence
   does not support the description, or it is no development at all (rules M1-M6, M8); AMBIGUOUS when you cannot tell. Give
   a reason of at most 25 words.
2. For every candidate: SAME_EVENT | RELATED_EVENT | SAME_TOPIC | UNRELATED | UNCERTAIN, and a reason of at most 25 words
   naming the decisive actor, action, object, stage or time. Judge each candidate against the anchor on its own.
- Similar wording is not evidence of identity, and different wording is not evidence against it. Shared countries, sectors,
  commodities or instruments never make SAME_EVENT. Considering, announcing, adopting and implementing are different events.
- Two mentions of one article may be the same development described twice (then SAME_EVENT) or two developments.
- Mentions may come from different dates. Continued reporting of one occurrence is the same event (L3).
- Use UNCERTAIN only when the text does not decide it.
Answer with the JSON object only: exactly one decision per candidate label, no other labels.

ANNOTATION GUIDELINES
"""

CATALOG = """You are an independent reference annotator for a research benchmark on trade-policy news events. You get a
numbered list of event mentions. Propose every group of two or more mentions that MAY report the same real-world event
under the guidelines below, so that each proposed pair can later be judged carefully with its evidence. Favour recall: when
in doubt, propose. Do not propose a group only because countries, goods or instrument are shared. A number may be in
several groups. Numbers without a partner are left out. Answer with the JSON object only.

ANNOTATION GUIDELINES
"""

ADJ = """You are the adjudicator of a reference annotation of event identity in trade-policy news. Independent annotators
disagreed about the UNITS below. A unit is one mention, or several that all annotators agree are one event. Mentions are
FIXED. Read every unit's evidence and partition the units into real-world events under the guidelines below: units in one
group are the same event (SAME_EVENT); units in different groups are not, however related. Group only what the evidence
supports. The annotators' conflicting opinions are listed without names; they are not votes.
- groups: every unit label in exactly one group.
- uncertain_units: labels whose placement the text does not decide (place them anyway, in the likelier group).
- rationale: at most 80 words.
Answer with the JSON object only.

ANNOTATION GUIDELINES
"""

# Disruption scope: same structure, answers and schema as the policy prompts; only the domain wording and the sections
# that apply differ. Used for a request whose anchor or any candidate is a Disruption mention.
PAIR_D = """You are an independent reference annotator for a research benchmark on trade-related news events: trade-policy
measures and supply or transport disruptions. You decide event identity between event mentions that an extraction system took
from news articles. The mentions are FIXED: do not rewrite, add or drop any. Follow the annotation guidelines below exactly, in
particular section 3 (relation labels, decided in order) and section 4 (lifecycle rules). For a disruption mention, section 9
(Disruption events) replaces sections 2 and 8; for a policy mention sections 2 and 8 apply.

TASK
You get one ANCHOR mention and candidate mentions (C1, C2, ...). Each mention states its type: a mention without a
`disruption:` line is a trade-policy mention.
1. anchor_validity: VALID when the anchor's evidence supports a concrete development as described; INVALID when the evidence
   does not support the description, or it is no development at all (rules M1-M6, M8 for policy mentions, X8 for disruption
   mentions); AMBIGUOUS when you cannot tell. Give a reason of at most 25 words.
2. For every candidate: SAME_EVENT | RELATED_EVENT | SAME_TOPIC | UNRELATED | UNCERTAIN, and a reason of at most 25 words
   naming the decisive actor, action, object, place, stage or time. Judge each candidate against the anchor on its own.
- Similar wording is not evidence of identity, and different wording is not evidence against it. Shared countries, sectors,
  commodities, places or types never make SAME_EVENT. A policy mention and a disruption mention are never SAME_EVENT (X7).
- Two mentions of one article may be the same development described twice (then SAME_EVENT) or two developments.
- Mentions may come from different dates. Continued reporting of one occurrence is the same event (L3).
- Use UNCERTAIN only when the text does not decide it.
Answer with the JSON object only: exactly one decision per candidate label, no other labels.

ANNOTATION GUIDELINES
"""

CATALOG_D = """You are an independent reference annotator for a research benchmark on supply and transport disruption news
events. You get a numbered list of event mentions. Propose every group of two or more mentions that MAY report the same
real-world incident under the guidelines below (section 9), so that each proposed pair can later be judged carefully with its
evidence. Favour recall: when in doubt, propose. Do not propose a group only because a place, country, commodity or type is
shared. A number may be in several groups. Numbers without a partner are left out. Answer with the JSON object only.

ANNOTATION GUIDELINES
"""

ADJ_D = """You are the adjudicator of a reference annotation of event identity in trade-related news (policy measures and
disruptions). Independent annotators disagreed about the UNITS below. A unit is one mention, or several that all annotators
agree are one event. Mentions are FIXED. Read every unit's evidence and partition the units into real-world events under the
guidelines below (section 9 for disruption mentions): units in one group are the same event (SAME_EVENT); units in different
groups are not, however related. Group only what the evidence supports. The annotators' conflicting opinions are listed
without names; they are not votes.
- groups: every unit label in exactly one group.
- uncertain_units: labels whose placement the text does not decide (place them anyway, in the likelier group).
- rationale: at most 80 words.
Answer with the JSON object only.

ANNOTATION GUIDELINES
"""

PAIR_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["anchor_validity", "anchor_reason", "decisions"],
    "properties": {
        "anchor_validity": {"type": "string", "enum": list(VALIDITY)}, "anchor_reason": {"type": "string"},
        "decisions": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["candidate", "relation", "reason"],
            "properties": {"candidate": {"type": "string"}, "relation": {"type": "string", "enum": list(RELATIONS)},
                           "reason": {"type": "string"}}}}}}
CATALOG_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["groups"],
    "properties": {"groups": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["mentions", "event"],
        "properties": {"mentions": {"type": "array", "items": {"type": "integer"}}, "event": {"type": "string"}}}}}}
ADJ_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["groups", "uncertain_units", "rationale"],
    "properties": {"groups": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
                   "uncertain_units": {"type": "array", "items": {"type": "string"}}, "rationale": {"type": "string"}}}


def system(kind: str, scope: str = "policy") -> str:
    if scope == "policy":
        return {"pair": PAIR, "catalog": CATALOG, "adjudicate": ADJ}[kind] + guideline_text()
    if scope == "disruption":
        return {"pair": PAIR_D, "catalog": CATALOG_D, "adjudicate": ADJ_D}[kind] + guideline_text("disruption")
    raise ValueError(f"unknown scope {scope!r}")


def scope_of(ms: list[dict]) -> str:
    """The prompt scope of a request: `disruption` as soon as one of its mentions is a Disruption mention, otherwise
    `policy` (a mention without an event_type is a frozen policy mention)."""
    return "disruption" if any(m.get("event_type") == "disruption" for m in ms) else "policy"


_SENT = re.compile(r"(?<=[.!?][\"'”’])\s+|(?<=[.!?])\s+(?=[A-Z\"'“‘])")


def passage(description: str, chunks: list[str], chars: int) -> str:
    """The run of whole sentences of at most `chars` that shares most content words with the description (first on ties); a
    chunk that fits is given whole. Deterministic, lexical."""
    want = set(r2._words(description))
    best, score = "", -1.0
    for c in chunks:
        if len(c) <= chars:
            cand = [c]
        else:
            ss, cand = [x for x in _SENT.split(c) if x], []
            for i in range(len(ss)):
                j, n = i, 0
                while j < len(ss) and n + len(ss[j]) + 1 <= chars:
                    n += len(ss[j]) + 1
                    j += 1
                cand.append(" ".join(ss[i:j]) if j > i else ss[i][:chars])
        for x in cand:
            s = len(want & set(r2._words(x)))
            if s > score:
                best, score = x, s
    return best


def mention(m: dict, ev: dict) -> str:
    dates = "; ".join(x for x in (f"event date {m['event_date']}" if m["event_date"] else "",
                                  f"effective date {m['effective_date']}" if m["effective_date"] else "") if x)
    lines = [f"description: {m['description']}",
             f"  modality: {m['modality']}; primary in its article: {'yes' if m['is_primary'] else 'no'}"
             + (f"; {dates}" if dates else ""),
             f"  article: \"{m['title']}\" ({m['source_name']}; first seen {m['crawl_time']}"
             + (f"; page date {m['page_date']}" if m["page_date"] else "") + ")"]
    if m.get("event_type") == "disruption":          # extra line only for Disruption mentions: policy renders are unchanged
        parts = [f"type {m['disruption_type']}" if m.get("disruption_type") else "",
                 f"status {m['disruption_status']}" if m.get("disruption_status") else "",
                 f"place {m['place']}" if m.get("place") else "",
                 "countries " + ",".join(m["countries"]) if m.get("countries") else "",
                 f"chokepoint {m['chokepoint']}" if m.get("chokepoint") not in (None, "", "none") else ""]
        lines.append("  disruption: " + "; ".join(x for x in parts if x))
    if ev["chunks"] == 1:
        lines.append(f"  evidence: \"{passage(m['description'], m['evidence'], ev['chars'])}\"")
    else:
        for e in m["evidence"][:ev["chunks"]]:
            lines.append(f"  evidence: \"{passage(m['description'], [e], ev['chars'])}\"")
    return "\n".join(lines)


def pair(anchor: dict, cands: list[dict]) -> str:
    out = ["ANCHOR", mention(anchor, cfg.ANCHOR_EVIDENCE), "", "CANDIDATES"]
    for i, c in enumerate(cands, 1):
        same = " [same article as the anchor]" if c["article_id"] == anchor["article_id"] else ""
        out.append(f"C{i}{same}\n{mention(c, cfg.CANDIDATE_EVIDENCE)}")
    return "\n".join(out) if cands else "\n".join(out + ["(none: give anchor_validity and an empty decisions list)"])


def catalog(ms: list[dict]) -> str:
    return "\n".join(f"{i}. [{m['crawl_time'][:10]}; {m['source_name']}] {m['description']} (title: {m['title'][:110]})"
                     for i, m in enumerate(ms, 1))


def adjudicate(units: list[tuple[str, list[dict]]], opinions: list[str]) -> str:
    out = ["UNITS"]
    for lab, ms in units:
        out.append(f"{lab} ({len(ms)} mention{'s' if len(ms) > 1 else ''})")
        for m in ms[:4]:
            out.append("- " + mention(m, cfg.ANCHOR_EVIDENCE))
        if len(ms) > 4:
            out.append(f"- and {len(ms) - 4} more: " + " | ".join(m["description"][:140] for m in ms[4:10]))
    return "\n".join(out + ["", "CONFLICTING OPINIONS"] + (opinions or ["(none recorded)"]))


# ------------------------------------------------ validation


def check_pair(x: dict, n: int) -> list[str]:
    e = []
    if x.get("anchor_validity") not in VALIDITY:
        e.append(f"anchor_validity must be one of {', '.join(VALIDITY)}")
    d = x.get("decisions")
    if not isinstance(d, list) or not all(isinstance(i, dict) for i in d):
        return e + ["decisions must be a list of objects"]
    want = [f"C{i}" for i in range(1, n + 1)]
    got = [i.get("candidate") for i in d]
    if miss := [c for c in want if c not in got]:
        e.append(f"missing decisions for {', '.join(miss)}")
    if bad := sorted({str(c) for c in got if c not in want}):
        e.append(f"unknown candidate labels {', '.join(bad)}")
    if dup := sorted({str(c) for c in got if got.count(c) > 1}):
        e.append(f"more than one decision for {', '.join(dup)}")
    if any(i.get("relation") not in RELATIONS for i in d):
        e.append(f"relation must be one of {', '.join(RELATIONS)}")
    return e


def check_catalog(x: dict, n: int) -> list[str]:
    g = x.get("groups")
    if not isinstance(g, list) or not all(isinstance(i, dict) and isinstance(i.get("mentions"), list) for i in g):
        return ["groups must be a list of objects with a mentions list"]
    bad = sorted({str(k) for i in g for k in i["mentions"] if not isinstance(k, int) or not 1 <= k <= n})
    return [f"unknown mention numbers {', '.join(bad[:10])}"] if bad else []


def check_adjudicate(x: dict, labels: list[str]) -> list[str]:
    g = x.get("groups")
    if not isinstance(g, list) or not all(isinstance(i, list) and i for i in g):
        return ["groups must be a list of non-empty lists"]
    flat = [u for i in g for u in i]
    e = []
    if miss := [u for u in labels if u not in flat]:
        e.append(f"units in no group: {', '.join(miss)}")
    if bad := sorted({str(u) for u in flat if u not in labels}):
        e.append(f"unknown units: {', '.join(bad)}")
    if dup := sorted({u for u in flat if flat.count(u) > 1}):
        e.append(f"units in several groups: {', '.join(dup)}")
    if not isinstance(x.get("uncertain_units"), list) or any(u not in labels for u in x["uncertain_units"]):
        e.append("uncertain_units must list known unit labels")
    return e


RENDER = {"version": "render-v2", "anchor": cfg.ANCHOR_EVIDENCE, "candidate": cfg.CANDIDATE_EVIDENCE}
RENDER_D = {"version": "render-v2-disruption", "anchor": cfg.ANCHOR_EVIDENCE, "candidate": cfg.CANDIDATE_EVIDENCE}
PAIR_D_VERSION, CATALOG_D_VERSION, ADJ_D_VERSION = "id-pair-d-v1", "id-catalog-d-v1", "id-adjudicate-d-v1"


def fingerprints(scope: str = "policy") -> dict:
    h = lambda o: hashlib.sha256((o if isinstance(o, str) else json.dumps(o, sort_keys=True)).encode()).hexdigest()  # noqa: E731
    if scope == "disruption":
        return {"render": RENDER_D, "pair": {"version": PAIR_D_VERSION, "prompt_sha256": h(system("pair", "disruption")),
                                             "schema_sha256": h(PAIR_SCHEMA)},
                "catalog": {"version": CATALOG_D_VERSION, "prompt_sha256": h(system("catalog", "disruption")),
                            "schema_sha256": h(CATALOG_SCHEMA)},
                "adjudicate": {"version": ADJ_D_VERSION, "prompt_sha256": h(system("adjudicate", "disruption")),
                               "schema_sha256": h(ADJ_SCHEMA)}}
    return {"render": RENDER, "pair": {"version": PAIR_VERSION, "prompt_sha256": h(system("pair")), "schema_sha256": h(PAIR_SCHEMA)},
            "catalog": {"version": CATALOG_VERSION, "prompt_sha256": h(system("catalog")),
                        "schema_sha256": h(CATALOG_SCHEMA)},
            "adjudicate": {"version": ADJ_VERSION, "prompt_sha256": h(system("adjudicate")),
                           "schema_sha256": h(ADJ_SCHEMA)}}

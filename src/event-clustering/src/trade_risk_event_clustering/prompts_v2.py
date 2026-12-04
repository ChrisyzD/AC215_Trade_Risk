"""Prompts of the LLM and BGE Hybrid methods for the benchmark: the decision-level identity of guideline v1.2, the same rules for
both, and no same-article ban (that is a setting chosen on validation). The historical prompts are kept in trade_risk_event_clustering_model.prompts_v1."""

VERSION = "cluster-rules-v1.2"

RULES = """SAME_EVENT: one real-world policy decision or action. All four match:
1. the same institution (or the same parties to one agreement);
2. the same action at the same stage: considering, announcing, approving, implementing, extending, suspending and reversing are
   different stages; an announcement that already names its effective date is one event;
3. the same object or scope; a report of a part and a report of the whole of one decision are the same event;
4. the same occurrence, not a repetition, a later round or a new decision.
Wording, outlet, level of detail and publication date do not matter.
RELATED_EVENT: the same thread but another decision: another stage, another institution's measure in the same package, a response,
another round. A package is an event of its own only as a distinct action (signing, approval); a summary of a package goes
with the main decision it states, if it states one.
DIFFERENT_EVENT: only a shared theme, country, product or instrument, or nothing in common.
Use only the text given. Two mentions of one article may be one event or two."""

HYBRID_SYSTEM = f"""You decide whether a NEW trade-policy event mention reports the same event as earlier CANDIDATE events, each
shown by one or two of its mentions.

{RULES}

For every candidate answer SAME_EVENT, RELATED_EVENT, DIFFERENT_EVENT or UNCERTAIN (the text lacks the detail; never force
SAME_EVENT), with a one-sentence reason. Copy the labels verbatim, each exactly once. Answer in JSON."""

LLM_SYSTEM = f"""You cluster trade-policy event mentions into events. You get the OPEN EVENTS found so far (each with up to three of
its mentions) and a BATCH of new mentions in time order. Assign every mention of the batch to one event.

{RULES}

Give each mention the key of an open event (E1, E2, ...) when it reports that event, or NEW1, NEW2, ... for a new one; batch
mentions of one new event share its NEW key. An event of one mention is a normal answer. Every mention id of the batch exactly
once, no other id. Answer in JSON."""

HYBRID_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["decisions"], "properties": {"decisions": {
    "type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["candidate", "relation", "reason"],
                               "properties": {"candidate": {"type": "string"}, "reason": {"type": "string"},
                                              "relation": {"type": "string", "enum": ["SAME_EVENT", "RELATED_EVENT",
                                                                                     "DIFFERENT_EVENT", "UNCERTAIN"]}}}}}}
LLM_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["assignments"], "properties": {"assignments": {
    "type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["mention_id", "cluster"],
                               "properties": {"mention_id": {"type": "string"}, "cluster": {"type": "string"}}}}}}


def llm_user(batch: list[dict], registry: list[tuple[str, list[dict]]], errors: list[str], chars: int = 500) -> str:
    out = ["OPEN EVENTS"]
    for k, ms in registry:
        out.append(f"{k} ({len(ms)} mentions)")
        out += [f"  - [{m['crawl_time'][:10]}] {m['description']}" for m in ([ms[0], *ms[-2:]] if len(ms) > 3 else ms)]
    out += ["", "BATCH"]
    for m in batch:
        evidence = next(iter(m["evidence"]), "")
        out += [f"{m['mention_id']} | {m['title']} | {m['source']}, {m['crawl_time'][:10]} | modality={m['modality']}",
                f"  {m['description']}", f"  evidence: {evidence[:chars]}"]
    return "\n".join(out + (["", "YOUR PREVIOUS ANSWER WAS INVALID", *[f"- {e}" for e in errors]] if errors else [])) + "\n"


def hybrid_check(x, labels: list[str]) -> list[str]:
    d = x.get("decisions") if isinstance(x, dict) else None
    if not isinstance(d, list):
        return ["decisions must be a list"]
    got = [i.get("candidate") for i in d if isinstance(i, dict)]
    ok = {"SAME_EVENT", "RELATED_EVENT", "DIFFERENT_EVENT", "UNCERTAIN"}
    return ([] if sorted(map(str, got)) == sorted(labels) else [f"decisions must cover {labels} once each"]) + (
        [] if all(isinstance(i, dict) and i.get("relation") in ok for i in d) else ["unknown relation"])

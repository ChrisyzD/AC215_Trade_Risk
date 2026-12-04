"""Prompts, schemas and renderers of the pair-based Hybrid and the batch Full LLM (rules: prompts_v2.RULES, guideline v1.2).

Optional mention fields (event_type, modality, dates, evidence) are shown only when present."""

from trade_risk_event_clustering.prompts_v2 import RULES

VERSION = "batch-cluster-v1"
RELATIONS = ("SAME_EVENT", "RELATED_EVENT", "DIFFERENT_EVENT", "UNCERTAIN")
LABEL_MAX = 40


def tail(errors: list[str]) -> list[str]:
    return ["", "YOUR PREVIOUS ANSWER WAS INVALID", *[f"- {e}" for e in errors]] if errors else []


def mention_block(m: dict, chars: int = 500) -> list[str]:
    where = ", ".join(x for x in (m.get("source"), (m.get("crawl_time") or "")[:10]) if x)
    out = [" | ".join(x for x in (m["mention_id"], m.get("title"), where) if x), f"  description: {m['description']}"]
    facts = " | ".join(f"{k}={m[k]}" for k in ("event_type", "modality", "event_date", "effective_date") if m.get(k))
    if facts:
        out.append(f"  {facts}")
    if chars > 0 and m.get("evidence"):
        out.append(f"  evidence: {m['evidence'][0][:chars]}")
    return out


# ---- pair-based Hybrid -------------------------------------------------------------------------------------------------

def pair_system(reason: bool) -> str:
    return f"""You decide, for each PAIR of trade-policy event mentions, whether they report the same event.

{RULES}

Each pair names two mentions of the MENTIONS list. For every pair answer SAME_EVENT, RELATED_EVENT, DIFFERENT_EVENT or UNCERTAIN \
(the text lacks the detail; never force SAME_EVENT).{" Give a reason of at most 20 words." if reason else ""} Copy each pair id \
verbatim, each exactly once. Answer in JSON."""


def pair_schema(reason: bool) -> dict:
    props = {"pair": {"type": "string"}, "relation": {"type": "string", "enum": list(RELATIONS)}}
    if reason:
        props["reason"] = {"type": "string"}
    return {"type": "object", "additionalProperties": False, "required": ["decisions"], "properties": {"decisions": {
        "type": "array", "items": {"type": "object", "additionalProperties": False, "required": list(props),
                                   "properties": props}}}}


def pair_user(items: list[dict], M: list[dict], errors: list[str], chars: int = 500) -> str:
    """items: {id, a, b} with a, b row positions in M. Each distinct mention is shown once, then the pairs."""
    seen = list(dict.fromkeys(i for p in items for i in (p["a"], p["b"])))
    out = ["MENTIONS"]
    for i in seen:
        out += mention_block(M[i], chars)
    out += ["", "PAIRS"] + [f"{p['id']}: {M[p['a']]['mention_id']} vs {M[p['b']]['mention_id']}" for p in items]
    return "\n".join(out + tail(errors)) + "\n"


def pair_check(row: dict) -> str | None:
    return None if row.get("relation") in RELATIONS else "unknown relation"


# ---- batch Full LLM ----------------------------------------------------------------------------------------------------

STAGE1_SYSTEM = f"""You cluster trade-policy event mentions into events. You get a BATCH of mentions in time order. Give every
mention a label: mentions that report the same event share a label (L1, L2, ...); a mention that is an event of its own gets its
own label. Labels only have meaning inside this batch.

{RULES}

Every mention id of the batch exactly once, no other id. Answer in JSON."""

STAGE1_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["assignments"], "properties": {"assignments": {
    "type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["mention_id", "cluster"],
                               "properties": {"mention_id": {"type": "string"}, "cluster": {"type": "string"}}}}}}


def stage1_user(items: list[dict], errors: list[str], chars: int = 500) -> str:
    out = ["BATCH"]
    for m in items:
        out += mention_block(m, chars)
    return "\n".join(out + tail(errors)) + "\n"


RECON_SYSTEM = f"""You merge local event clusters that were found independently in different batches of trade-policy event \
mentions. Each cluster is shown by a few of its mentions. Give every cluster an event label (E1, E2, ...): clusters that report \
the SAME real-world event share a label; every other cluster gets its own label. Merge only when the rules say SAME_EVENT; \
RELATED_EVENT and DIFFERENT_EVENT clusters keep different labels. When unsure, do not merge. Labels only have meaning inside \
this request.

{RULES}

Every cluster id exactly once, no other id. Answer in JSON."""

RECON_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["assignments"], "properties": {"assignments": {
    "type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["cluster", "event"],
                               "properties": {"cluster": {"type": "string"}, "event": {"type": "string"}}}}}}


def recon_user(items: list[dict], errors: list[str], chars: int = 300) -> str:
    """items: {id, size, articles, first, last, reps: [mention dicts]}."""
    out = ["LOCAL CLUSTERS"]
    for c in items:
        out.append(f"{c['id']} | {c['size']} mentions, {c['articles']} articles, {c['first'][:10]}..{c['last'][:10]}")
        out += [f"  - [{m['crawl_time'][:10]}] {m.get('source') or ''}: {m['description'][:chars]}" for m in c["reps"]]
    return "\n".join(out + tail(errors)) + "\n"


def label_check(key: str):
    def check(row: dict) -> str | None:
        v = row.get(key)
        return None if isinstance(v, str) and v.strip() and len(v) <= LABEL_MAX else f"{key} must be a short non-empty string"
    return check

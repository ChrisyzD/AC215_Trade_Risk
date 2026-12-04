"""The generic event-mention interface the clustering methods consume.

A mention stays a plain dict, so every existing method and the frozen validation runs work unchanged. Only the fields in
REQUIRED are read by the clustering code; OPTIONAL fields may be absent and never raise. Extraction internals (gkg ids,
S1 flags, ...) are not part of the interface: `normalize` keeps them under `extra` and no method reads them."""

REQUIRED = ("mention_id", "article_id", "mention_index", "crawl_time", "description")
OPTIONAL = ("title", "source", "event_type", "modality", "event_date", "effective_date", "page_date", "evidence")
INTERFACE = REQUIRED + OPTIONAL


class MentionError(ValueError):
    pass


def normalize(m: dict) -> dict:
    """A copy with all interface fields present (optional ones None, evidence []), everything else under `extra`."""
    missing = [k for k in REQUIRED if m.get(k) in (None, "")]
    if missing:
        raise MentionError(f"mention {m.get('mention_id')!r} lacks required fields {missing}")
    out = {k: m.get(k) for k in INTERFACE}
    out["evidence"] = [str(x) for x in (m.get("evidence") or [])]
    out["extra"] = {k: v for k, v in m.items() if k not in INTERFACE}
    return out


def validate(M: list[dict]) -> list[dict]:
    """Normalized mentions, in the given order; duplicate mention ids are an error."""
    out = [normalize(m) for m in M]
    ids = [m["mention_id"] for m in out]
    if len(set(ids)) != len(ids):
        raise MentionError("duplicate mention ids")
    return out

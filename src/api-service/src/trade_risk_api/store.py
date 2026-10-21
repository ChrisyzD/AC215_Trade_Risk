"""In-memory stores behind small interfaces, so Postgres can replace them later.

``Store`` holds events (read-only seed data). ``ProfileStore`` holds profiles in process memory:
lost on restart and not shared across workers, so the server runs one worker.
"""

import re
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from trade_risk_api import config, hs
from trade_risk_api.models import (
    Event,
    EventFilter,
    Profile,
    ProfileCreate,
    ProfileFields,
    ProfileUpdate,
)
from trade_risk_api.vocab import LABELS, SEVERITY_ORDER

_TOKEN = re.compile(r"[a-z0-9]+")
_QUERY_STOP = frozenset({
    "the", "a", "an", "of", "and", "or", "for", "on", "in", "to", "from", "with", "by", "at",
    "any", "all", "new", "about", "is", "are", "what", "which", "show", "me", "events",
})


def _stem(w: str) -> str:
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        return w[:-1]
    return w


def tokens(text: str) -> list[str]:
    return [_stem(w) for w in _TOKEN.findall(text.lower()) if w not in _QUERY_STOP and len(w) > 1]


def _haystack(e: Event) -> set[str]:
    v = e.latest
    countries = [e.implementer, *e.affected_markets]
    names = " ".join(LABELS["country"].get(c, c) for c in countries)
    text = " ".join([e.title, e.product_text, v.measure_summary, " ".join(countries), names,
                     LABELS["instrument_group"][e.instrument_group]])
    return set(tokens(text))


def matches(e: Event, f: EventFilter) -> bool:
    """Apply a filter to an event already cut to its as-of date."""
    v = e.latest
    if f.market and f.market != e.implementer and f.market not in e.affected_markets:
        return False
    if f.implementer and f.implementer != e.implementer:
        return False
    if f.instrument_group and f.instrument_group != e.instrument_group:
        return False
    if f.stage and f.stage != v.stage:
        return False
    if f.severity and f.severity != v.severity:
        return False
    if f.direction and f.direction != e.direction:
        return False
    if f.sector and f.sector not in e.sectors:
        return False
    if f.hs:
        code = f.hs.strip()
        if e.hs_codes:
            if not hs.overlap([code], e.hs_codes):
                return False
        elif e.product_scope != "all_products" and hs.sector_of(code) not in e.sectors:
            return False
    if f.q:
        hay = _haystack(e)
        for t in tokens(f.q):
            if not any(h.startswith(t) or t.startswith(h) for h in hay if len(h) > 2 or h == t):
                return False
    return True


SORTS = {
    "last_updated": lambda e: (e.last_updated, e.event_id),
    "probability": lambda e: (e.latest.prob_in_force_within_8w, e.last_updated),
    "severity": lambda e: (SEVERITY_ORDER[e.latest.severity], e.latest.prob_in_force_within_8w),
}


class Store:
    def __init__(self, events: list[Event], seed: str = "memory"):
        self._events: dict[str, Event] = {e.event_id: e for e in events}
        self.seed = seed
        self.loaded_at = datetime.now(UTC)

    @classmethod
    def from_jsonl(cls, path: Path) -> "Store":
        if not path.exists():
            raise FileNotFoundError(f"seed file not found: {path} (set API_SEED_PATH)")
        events = [Event.model_validate_json(line) for line in path.read_text().splitlines() if line.strip()]
        return cls(events, seed=path.name)

    def __len__(self) -> int:
        return len(self._events)

    def all(self) -> list[Event]:
        return list(self._events.values())

    def data_through(self) -> date:
        """The newest as-of date among real (non-synthetic) versions."""
        real = [v.as_of for e in self._events.values() for v in e.versions if not v.synthetic]
        return max(real or [v.as_of for e in self._events.values() for v in e.versions])

    def default_as_of(self) -> date:
        """API_AS_OF if set, else the Monday after the newest real data: the demo week."""
        if config.DEFAULT_AS_OF:
            return config.DEFAULT_AS_OF
        d = self.data_through()
        return d + timedelta(days=7 - d.weekday())

    def visible(self, as_of: date) -> list[Event]:
        out = []
        for e in self._events.values():
            cut = e.visible_at(as_of)
            if cut is not None:
                out.append(cut)
        return out

    def get(self, event_id: str, as_of: date) -> Event | None:
        e = self._events.get(event_id)
        return e.visible_at(as_of) if e else None

    def search(
        self,
        f: EventFilter,
        as_of: date,
        *,
        synthetic: bool | None = None,
        sort: str = "last_updated",
    ) -> list[Event]:
        items = [e for e in self.visible(as_of) if matches(e, f)]
        if synthetic is not None:
            items = [e for e in items if e.has_synthetic_part() == synthetic]
        return sorted(items, key=SORTS[sort], reverse=True)

    def counts(self) -> dict:
        evs = self.all()
        return {
            "events": len(evs),
            "baseline_events": sum(1 for e in evs if e.provenance.kind == "baseline"),
            "synthetic_events": sum(1 for e in evs if e.synthetic),
            "data_through": self.data_through().isoformat(),
            "default_as_of": self.default_as_of().isoformat(),
        }


def fill_codes(fields: ProfileFields) -> None:
    """Label HS codes and derive sectors from them. Mutates in place."""
    for c in fields.hs_codes:
        if not c.label:
            c.label = hs.label(c.code)
        if c.sector is None:
            c.sector = hs.sector_of(c.code)
    derived = [c.sector for c in fields.hs_codes if c.sector]
    fields.sectors = list(dict.fromkeys([*fields.sectors, *derived]))


class ProfileStore:
    def __init__(self):
        self._profiles: dict[str, Profile] = {}

    def create(self, body: ProfileCreate) -> Profile:
        now = datetime.now(UTC)
        p = Profile(profile_id="pf-" + uuid.uuid4().hex[:12], created_at=now, updated_at=now, **body.model_dump())
        fill_codes(p)
        self._profiles[p.profile_id] = p
        return p

    def get(self, profile_id: str) -> Profile | None:
        return self._profiles.get(profile_id)

    def update(self, profile_id: str, body: ProfileUpdate) -> Profile | None:
        p = self._profiles.get(profile_id)
        if p is None:
            return None
        changes = body.model_dump(exclude_unset=True)
        if "hs_codes" in changes and "sectors" not in changes:
            changes["sectors"] = []  # re-derive from the new codes
        merged = Profile.model_validate({**p.model_dump(), **changes, "updated_at": datetime.now(UTC)})
        fill_codes(merged)
        self._profiles[profile_id] = merged
        return merged

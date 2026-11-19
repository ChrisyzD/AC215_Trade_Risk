"""Which (user, event) pairs the teacher labels. Random pairs would be almost all "none", so each event is paired with:

- overlap: the users it most plausibly concerns (shared HS heading, sector and countries), the likely positives;
- near_miss: a user who shares the countries but not the goods, or the goods but not the countries: the hard negatives
  (and the indirect cases) the student most needs to learn;
- random: one user at random, so the student also sees the plain negatives it will meet most often.
"""

from __future__ import annotations

import random
from collections import Counter

from trade_risk_tuning.schema import Event, Pair, Profile

EU = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT",
      "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"}


def countries_of(p: Profile) -> set[str]:
    c = {p.home, *p.partners}
    return c | {"EU"} if c & EU else c


def hs_hit(p: Profile, e: Event) -> bool:
    return any(h[:4] == g.hs[:4] or (len(h) == 2 and g.hs.startswith(h)) for h in e.hs_codes for g in p.goods)


def overlap(p: Profile, e: Event) -> tuple[int, bool, bool]:
    """(score, shares countries, shares goods). Goods: an HS heading, or a sector ("all_goods" counts)."""
    shared = len(countries_of(p) & e.countries())
    goods = hs_hit(p, e) or bool(set(p.sectors) & set(e.sectors)) or "all_goods" in e.sectors
    return 2 * hs_hit(p, e) + goods + min(shared, 2), shared > 0, goods


def pick(events: list[Event], profiles: list[Profile], rng: random.Random, n_overlap: int = 2,
         max_per_profile: int = 40) -> list[Pair]:
    used: Counter = Counter()
    out: list[Pair] = []
    ids: set[str] = set()

    def add(p: Profile, e: Event, reason: str) -> None:
        pid = f"{p.id}:{e.id}"
        if used[p.id] < max_per_profile and pid not in ids:
            used[p.id] += 1
            ids.add(pid)
            out.append(Pair(id=pid, profile_id=p.id, event_id=e.id, reason=reason))

    for e in events:
        scored = [(overlap(p, e), rng.random(), p) for p in profiles]
        scored.sort(key=lambda x: (-x[0][0], x[1]))
        tops = [p for (s, _, _), _, p in scored if s >= 2][:n_overlap]
        for p in tops:
            add(p, e, "overlap")
        near = [p for (s, c, g), _, p in scored if (c and not g) or (g and not c)]
        near = [p for p in near if p not in tops]
        if near:
            add(rng.choice(near[:20]), e, "near_miss")
        rest = [p for p in profiles if p not in tops]
        if rest:
            add(rng.choice(rest), e, "random")
    return out

"""Relation rules between stories: what links two events into one storyline, and the text helpers they share.

Same-event membership comes from the event-clustering task (v2/storylines.py reads it); these rules decide only how
events relate. Moved unchanged from the milestone-4 rule grouping (baselines/rules_v2.py keeps that whole module):

- `compatible` and `similar`: the candidate gate. Two stories of the same kind about the same parties and alike in
  words. In the rule grouping this decided same-event membership; here it only admits candidates for a link.
- `linked`: the stricter test for two stages of one development (same instrument, titles or measure names alike).
- `thread_keys` and `thread`: the same chokepoint, or one pair of countries under one instrument with goods that
  agree, within THREAD_WINDOW of the thread's last report. These link events that share no words.
- `_keys`: the blocks a story is compared within (implementers for policy, places for disruption).

Layer 3 gives one measure per story, so every field read here describes the article's main development.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from trade_risk_api.v2.data import words

WINDOW = timedelta(days=14)
THREAD_WINDOW = timedelta(days=3)   # a thread goes quiet: a later report on the same key starts a new storyline
THREAD_LOOKBACK = 8                 # reports of a thread a new one is compared with
_NO_INSTRUMENT = (None, "", "unknown", "other")
# Layer 3 extracts fields only from the stories it calls relevant; a borderline report of the same crisis has none.
# For those, the chokepoint is read from its name in the title, else the summary (layer 3's vocabulary).
_CHOKEPOINT_NAMES = {
    "hormuz": ("strait of hormuz", "hormuz"),
    "red_sea_bab_el_mandeb": ("bab el-mandeb", "bab al-mandeb", "bab el mandeb", "bab al-mandab", "bab-el-mandeb", "red sea"),
    "suez": ("suez canal", "suez"),
    "panama": ("panama canal",),
    "malacca": ("strait of malacca", "malacca strait", "malacca"),
    "black_sea": ("black sea",),
}
TITLE_J = 0.3
SUMMARY_J = 0.35
_GENERIC = set(words("says said new report reports update news amid after over week day year us u s trade "
                     "tariff tariffs deal talks"))


def _tokens(text: str | None) -> frozenset[str]:
    return frozenset(w for w in words(text or "") if w not in _GENERIC and len(w) > 2)


def _j(a: frozenset, b: frozenset) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _t(s: dict) -> datetime:
    return datetime.fromisoformat(str(s["crawl_time"]).replace("Z", "+00:00"))


def _meets(a: set, b: set) -> bool:
    return not a or not b or bool(a & b) or "ALL" in a or "ALL" in b


def _same_parties(a: dict, b: dict) -> bool:
    ia, ib = set(a.get("implementers") or []), set(b.get("implementers") or [])
    aa, ab = set(a.get("affected") or []), set(b.get("affected") or [])
    return bool(ia) and ia == ib and aa == ab


def compatible(a: dict, b: dict) -> bool:
    if a["category"] != b["category"]:
        return False
    if a["category"] == "disruption":
        ca, cb = a.get("chokepoint"), b.get("chokepoint")
        if ca and cb:
            return ca == cb
        return bool(set(a.get("disruption_countries") or []) & set(b.get("disruption_countries") or []))
    ia, ib = a.get("instrument"), b.get("instrument")
    if ia and ib and ia != ib and "unknown" not in (ia, ib) and "other" not in (ia, ib) and not _same_parties(a, b):
        return False   # layer 3 calls one bilateral deal an import barrier in one report, an agreement in the next
    return (_meets(set(a.get("implementers") or []), set(b.get("implementers") or []))
            and _meets(set(a.get("affected") or []), set(b.get("affected") or [])))


def same_goods(a: dict, b: dict) -> bool:
    """The goods do not contradict: a shared HS chapter, product word or sector, or one side names no goods."""
    ha, hb = {c[:2] for c in a.get("hs_codes") or []}, {c[:2] for c in b.get("hs_codes") or []}
    pa, pb = _tokens(a.get("products")), _tokens(b.get("products"))
    sa = set(a.get("sectors") or []) - {"all_goods", "other"}
    sb = set(b.get("sectors") or []) - {"all_goods", "other"}
    if a["category"] == "disruption":
        return True
    if (ha and hb and ha & hb) or (pa and pb and pa & pb) or (sa and sb and sa & sb):
        return True
    return not (ha or pa or sa) or not (hb or pb or sb)


def _names(a: dict, b: dict) -> float:
    return _j(_tokens(a.get("measure_name")), _tokens(b.get("measure_name")))


def similar(a: dict, b: dict) -> bool:
    """Same dedupe key; or titles (at least 3 shared words) or layer-3 summaries (4) alike with goods that agree."""
    if a.get("dkey") and a.get("dkey") == b.get("dkey"):
        return True
    if not same_goods(a, b):
        return False
    ta, tb = _tokens(a["title"]), _tokens(b["title"])
    sa, sb = _tokens(a.get("summary")), _tokens(b.get("summary"))
    if (_j(ta, tb) >= TITLE_J and len(ta & tb) >= 3) or (_j(sa, sb) >= SUMMARY_J and len(sa & sb) >= 4):
        return True
    if _names(a, b) >= 0.5:
        return True
    # the same parties at the same stage within three days: fewer shared words are enough
    near = abs(_t(a) - _t(b)) <= timedelta(days=3) and _stage(a) is not None and _stage(a) == _stage(b)
    return near and _same_parties(a, b) and (len(ta & tb) >= 2 or len(sa & sb) >= 3)


def linked(a: dict, b: dict) -> bool:
    """Stricter, for two stages of one development: same instrument (when both are read), and titles or measure
    names clearly alike. A loose link here would merge unrelated measures between the same countries."""
    ia, ib = a.get("instrument"), b.get("instrument")
    if ia and ib and ia != ib and not _same_parties(a, b):
        return False
    ta, tb = _tokens(a["title"]), _tokens(b["title"])
    return (_j(ta, tb) >= 0.4 and len(ta & tb) >= 3) or _names(a, b) >= 0.5


def _pairs(s: dict) -> set[frozenset[str]]:
    """Who acts on whom, either way round: a tariff and the retaliation against it are one pair."""
    return {frozenset((i, a)) for i in s.get("implementers") or [] for a in s.get("affected") or []
            if i != a and "ALL" not in (i, a)}


def _named_goods(s: dict) -> bool:
    return bool(s.get("hs_codes") or _tokens(s.get("products")) or set(s.get("sectors") or []) - {"all_goods", "other"})


def _named_chokepoint(s: dict) -> str | None:
    """The one chokepoint a text names; none when it names two (a report on several straits would bridge them)."""
    for text in (s.get("title"), s.get("summary")):
        low = (text or "").lower()
        found = {cp for cp, names in _CHOKEPOINT_NAMES.items() if any(n in low for n in names)}
        if found:
            return next(iter(found)) if len(found) == 1 else None
    return None


def thread_keys(s: dict) -> set[tuple]:
    """What a story can share a storyline on: layer 3's fields, and for a disruption without them the chokepoint
    its text names."""
    if s["category"] == "disruption":
        cp = s.get("chokepoint")
        if cp in (None, "", "none", "other"):
            cp = _named_chokepoint(s)
        return {("cp", cp)} if cp else set()
    pairs = _pairs(s)
    if s.get("instrument") in _NO_INSTRUMENT or len(pairs) != 1:
        return set()   # a report on several pairs of countries (a round-up, a summit) would bridge their storylines
    return {("pp", p, s["instrument"]) for p in pairs}


def thread(a: dict, b: dict) -> bool:
    """Two stories on one key belong to one storyline: always for a chokepoint; for a policy pair when their goods
    agree (both name goods that overlap, or neither names any: a general tariff dispute)."""
    if a["category"] == "disruption":
        return True
    return same_goods(a, b) and _named_goods(a) == _named_goods(b)


def _stage(s: dict) -> str | None:
    st = s.get("stage")
    return None if st in (None, "unknown", "ongoing") else st


def _keys(s: dict) -> set[str]:
    """The blocks a story is compared within: who implements (policy), where it happens (disruption). A story with
    neither is compared only with others like it."""
    if s["category"] == "disruption":
        ks = {f"d:{c}" for c in s.get("disruption_countries") or []}
        if s.get("chokepoint"):
            ks.add(f"cp:{s['chokepoint']}")
        return ks or {"d:*"}
    return {f"p:{c}" for c in s.get("implementers") or []} or {"p:*"}

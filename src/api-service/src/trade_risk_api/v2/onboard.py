"""The live preview beside onboarding: what a draft profile would show, and at most two questions worth asking.

A question is asked only when its answer changes what the brief shows:
- goods: a product matched by its HS heading alone, where that heading holds cases on different products
  (HS 4823 has both paper plates and molded fiber trays), so picking one changes the cases that match;
- origins: no origin given, and the matching cases come from more than one country;
- order: no order date or lead time, and a matching case has a number (the number is worked out for that date).
Each option carries a patch the app applies to the profile itself; the API stores nothing.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date

from trade_risk_api.v2.data import Case, Store, monday_on_or_before, words
from trade_risk_api.v2.profile import CODE_NAMES
from trade_risk_api.v2.views import Profile, _match_goods, match, product_hits, summary

MAX_QUESTIONS = 2
TOP = 3


def _open(store: Store, week: date) -> list[Case]:
    return [c for c in store.visible(week) if not c.outcome_known(week)]


def _goods_question(p: dict, cases: list[Case]) -> dict | None:
    if p.get("match") == "name":
        return None
    hit = [c for c in cases if product_hits(p, c)]
    ws = set(words(p.get("label", "")))
    if not hit or (ws and all(ws <= c.product_words for c in hit)):
        return None  # the name already says which cases
    groups: dict[str, list[Case]] = defaultdict(list)
    for c in hit:
        groups[c.product.strip().lower()].append(c)
    if len(groups) < 2:
        return None
    opts = []
    for label, cs in sorted(groups.items(), key=lambda kv: -len(kv[1]))[:5]:
        codes = sorted({h for c in cs for h in c.hs})
        opts.append({"label": label, "detail": f"{len(cs)} open {'case' if len(cs) == 1 else 'cases'}",
                     "patch": {"op": "replace_product", "label": p["label"],
                               "product": {"label": label, "hs": codes, "match": "name"}}})
    opts.append({"label": f"All of these are {p['label']}", "detail": f"keep all {len(hit)}",
                 "patch": {"op": "skip"}})
    opts.append({"label": "None of these", "detail": "watch the name only",
                 "patch": {"op": "replace_product", "label": p["label"],
                           "product": {"label": p["label"], "hs": p.get("hs", []), "match": "name"}}})
    heading = ", ".join(p.get("hs", [])[:2])
    return {"id": f"goods:{p['label']}", "text": f"Which of these are your {p['label']}?",
            "why": f"HS {heading} covers {len(groups)} different products with open cases. Your answer decides which "
                   "of them reach your brief.", "options": opts}


def _origin_question(prof: Profile, cases: list[Case]) -> dict | None:
    if prof.origins:
        return None
    probe = Profile(**{**prof.__dict__, "origins": [], "follow": (), "mute": ()})
    hit = [c for c in cases if _match_goods(c, probe)]
    count = Counter(code for c in hit for code in c.country_codes)
    if len(count) < 2:
        return None
    names = {x["code"]: x["name"] for c in hit for x in c.countries}
    opts = [{"label": names.get(code, CODE_NAMES.get(code, code)), "detail": f"{n} open {'case' if n == 1 else 'cases'}",
             "patch": {"op": "add_origin", "origin": {"code": code, "name": names.get(code, CODE_NAMES.get(code, code))}}}
            for code, n in count.most_common(6)]
    opts.append({"label": "From anywhere", "detail": f"keep all {len(hit)}", "patch": {"op": "skip"}})
    return {"id": "origins", "text": "Where do these goods come from?",
            "why": f"The cases on your goods involve {len(count)} countries. A duty applies only to goods from the "
                   "countries named in the case.", "options": opts}


def _order_question(prof: Profile, numbered: int) -> dict | None:
    if prof.order_date or prof.lead_weeks or not numbered:
        return None
    opts = [{"label": label, "detail": "", "patch": {"op": "order", "order": {"lead_weeks": n}}}
            for label, n in (("In about 4 weeks", 4), ("In about 8 weeks", 8), ("In about 3 months", 13))]
    opts.append({"label": "Not sure yet", "detail": "use 8 weeks", "patch": {"op": "skip"}})
    return {"id": "order", "text": "When does your next order land?",
            "why": "Every chance we show is worked out for that date, so the number changes with it.",
            "options": opts}


def preview(store: Store, as_of: date, prof: Profile, skip: list[str]) -> dict:
    week = monday_on_or_before(as_of)
    cases = _open(store, week)
    hits = [(c, m) for c in cases if (m := match(c, prof))]
    rows = [summary(store, c, week, prof, m) for c, m in hits]
    rows.sort(key=lambda s: -(s["number"]["main"] if s["number"] else -1))
    numbered = sum(1 for s in rows if s["number"])
    per_product = [{"label": p["label"],
                    "count": sum(1 for c, m in hits if p["label"] in m["goods"])} for p in prof.products]

    questions: list[dict] = []
    if prof.home == "US" and prof.role == "importer":
        candidates = [_goods_question(p, cases) for p in prof.products]
        candidates += [_origin_question(prof, cases), _order_question(prof, numbered)]
        questions = [q for q in candidates if q and q["id"] not in skip][:MAX_QUESTIONS]
    return {"as_of": as_of.isoformat(), "week": week.isoformat(), "open": len(rows), "with_number": numbered,
            "followed_open": len(cases), "per_product": per_product,
            "measures": [{k: s[k] for k in ("id", "title", "status", "number", "touches", "steps", "next", "countries")}
                         for s in rows[:TOP]],
            "questions": questions}

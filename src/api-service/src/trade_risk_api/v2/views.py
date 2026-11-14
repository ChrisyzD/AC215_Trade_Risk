"""Point-in-time views for the app: measure summaries and pages, the Monday brief, alerts, explore, track record.

Every function takes ``as_of`` and reads only what ``data.Case`` says was known by the end of that day.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

from trade_risk_api.v2 import process as P
from trade_risk_api.v2.data import Case, Store, Week, in_origins, monday_on_or_before, words
from trade_risk_api.v2.process import fmt, fuzzy

H8 = timedelta(weeks=8)
BINS = [(0.0, 0.02, "2% or less"), (0.02, 0.10, "2–10%"), (0.10, 0.20, "10–20%"), (0.20, 0.40, "20–40%"),
        (0.40, 0.60, "40–60%"), (0.60, 1.01, "More than 60%")]
SETTLED_WINDOW = timedelta(weeks=4)
MIN_BIN = 30  # PLAN 7: a bin with fewer rows is reported, but read as inconclusive


# --- Profile ------------------------------------------------------------------------------------


@dataclass
class Profile:
    role: str
    home: str
    origins: list[str]
    products: list[dict]  # [{label, hs: [...]}]
    order_date: date | None
    lead_weeks: int | None
    follow: tuple[str, ...] = ()  # case ids the user follows whatever their goods
    mute: tuple[str, ...] = ()  # case ids the user said do not touch them

    @classmethod
    def of(cls, d: dict | None) -> Profile | None:
        if not d:
            return None
        o = d.get("order") or {}
        return cls(role=d.get("role", "importer"), home=(d.get("home") or "US").upper(),
                   origins=[c.upper() for c in d.get("origins", [])], products=d.get("products", []),
                   order_date=date.fromisoformat(o["date"]) if o.get("date") else None,
                   lead_weeks=o.get("lead_weeks"), follow=tuple(d.get("follow", ())), mute=tuple(d.get("mute", ())))

    def target(self, as_of: date) -> tuple[date, str, bool]:
        """(date the number is for, its label, whether it is the user's own order date)."""
        if self.order_date and self.order_date > as_of:
            return self.order_date, f"before your {fmt(self.order_date, as_of)} order", True
        if self.lead_weeks:
            d = as_of + timedelta(weeks=int(self.lead_weeks))
            return d, f"before an order placed now lands ({self.lead_weeks} weeks)", True
        return as_of + H8, "in the next 8 weeks", False


def match(case: Case, prof: Profile | None) -> dict | None:
    """Which of the user's goods and origins the case touches, or None. No profile: everything matches.

    A product with ``match: "name"`` (the user picked it from a list) matches on its words only, not its whole HS
    heading. Muted cases never match; followed ones always do."""
    if prof is None:
        return {"goods": [], "origins": case.country_codes, "text": ""}
    if case.id in prof.mute:
        return None
    m = _match_goods(case, prof)
    if m is None and case.id in prof.follow:
        return {"goods": [], "origins": case.country_codes, "text": "", "followed": True}
    return m


def _match_goods(case: Case, prof: Profile) -> dict | None:
    if prof.home != "US" or prof.role != "importer":
        return None
    origins = [c for c in case.country_codes if in_origins(c, prof.origins)] if prof.origins else case.country_codes
    if not origins:
        return None
    goods = [p for p in prof.products if product_hits(p, case)]
    if prof.products and not goods:
        return None
    noun = ", ".join(g["label"] for g in goods) if goods else case.product
    return {"goods": [g["label"] for g in goods], "origins": origins,
            "text": f"your {noun} from {case.country_names(origins)}"}


def product_hits(p: dict, case: Case) -> bool:
    ws = set(words(p.get("label", "")))
    by_name = bool(ws) and ws <= case.product_words
    if p.get("match") == "name":
        return by_name
    return by_name or any(a.startswith(b) or b.startswith(a) for a in p.get("hs", []) for b in case.hs)


# --- Numbers ---------------------------------------------------------------------------------------


def pct(p: float) -> int:
    return int(round(p * 100))


def chance_words(p: float) -> str:
    if p < 0.03:
        return "Very unlikely"
    if p >= 0.8:
        return "Very likely"
    if p > 0.5:
        return "More likely than not"
    return f"About a 1 in {max(2, round(1 / p))} chance"


def status_of(case: Case, as_of: date) -> str:
    out = case.outcome_known(as_of)
    if out:
        return out[0]
    if not case.records_known(as_of):
        return "news_only"
    return "active"


def numbers(case: Case, as_of: date, prof: Profile | None) -> dict | None:
    """The main number and its context, or None when there is no forecast for this week."""
    w = case.week_at(as_of)
    if w is None:
        return None
    target, label, own = (prof.target(as_of) if prof else (as_of + H8, "in the next 8 weeks", False))
    prev = case.week_on(w.t - timedelta(days=7))
    p_main, p_second = w.p_by(target), w.p_by(target, "second")
    out = {"week": w.t.isoformat(), "target": target.isoformat(), "label": label, "own_date": own,
           "main": round(p_main, 4), "second": round(p_second, 4),
           "p8_main": round(w.p8(), 4), "p8_second": round(w.p8("second"), 4),
           "p8_main_prev": round(prev.p8(), 4) if prev else None,
           "p8_second_prev": round(prev.p8("second"), 4) if prev else None,
           "main_prev": round(prev.p_by(target), 4) if prev else None,
           "words": chance_words(p_main)}
    out["change"] = change_word(out["main"], out["main_prev"], out["p8_main"], out["p8_main_prev"])
    return out


def change_word(now: float, prev: float | None, p8: float, p8_prev: float | None) -> str:
    if prev is None:
        return "first"
    d = pct(now) - pct(prev)
    if d == 0 and p8_prev is not None:
        d = pct(p8) - pct(p8_prev)
    return "up" if d > 0 else ("down" if d < 0 else "none")


# --- What to do --------------------------------------------------------------------------------------


def action(case: Case, as_of: date, st: list[P.Step], m: dict | None, prof: Profile | None,
           num: dict | None) -> dict:
    """One suggested action and by when, from a rule table on the step reached and the user's date."""
    status = status_of(case, as_of)
    origin = case.country_names(m["origins"]) if m and m["origins"] else case.country_names()
    order = prof.target(as_of) if prof else None
    order_txt = fmt(order[0], as_of) if order and order[2] else None
    nxt = next((x for x in st if x.state == "next"), None)
    if status == "news_only":
        return {"text": "Nothing to change yet.", "detail": "One report is not a reason to move orders. "
                "We will alert you if an official investigation opens.", "by": None}
    if status == "in_force":
        when = case.outcome_known(as_of)[1]
        if order_txt:
            return {"text": f"Your {order_txt} order will carry the duty.",
                    "detail": "Confirm the rate and the cash deposit with your broker before you place it. We do not "
                              "have the duty rate in our data; the order sets it.", "by": f"Before {order_txt}"}
        return {"text": f"Duties apply to entries from {fmt(when, as_of)}.",
                "detail": "Confirm the rate and the cash deposit with your broker. We do not have the duty rate in "
                          "our data; the order sets it.", "by": None}
    if status == "ended":
        return {"text": "No duty from this case.",
                "detail": "Cash deposits paid during the investigation are normally refunded. Ask your broker.",
                "by": None}
    done = {x.key for x in st if x.state == "done"}
    due = f"Decide by {fuzzy(nxt.due, as_of)}" if nxt and nxt.due and nxt.due >= as_of else None
    if "doc_prelim" in done:
        prelim = [r.date for r in case.records_known(as_of) if r.kind == "doc_prelim_aff"]
        span = P.date_span(prelim, as_of)
        tail = f" Settle the {order_txt} order before the ITC vote." if order_txt and nxt and nxt.key in (
            "itc_final", "doc_final") else ""
        return {"text": f"Ask your broker if cash deposits already apply to your {origin} supplier.",
                "detail": f"They may, since Commerce's first findings ({span}).{tail}", "by": due}
    if num and num["main"] < 0.05:
        return {"text": "Nothing to do this week.",
                "detail": f"Watch for {nxt.label.lower()}{', ' + nxt.when[6:] if nxt and nxt.when.startswith('Next, ') else ''}."
                if nxt else "", "by": None}
    return {"text": f"Ask your {origin} supplier whether they are named in the case, and what other origins they have.",
            "detail": "Commerce's first finding is when cash deposits can start.", "by": due}


# --- Summaries -----------------------------------------------------------------------------------------


def summary(store: Store, case: Case, as_of: date, prof: Profile | None, m: dict | None = None) -> dict:
    m = m if m is not None else match(case, prof)
    st = P.steps(case, as_of)
    num = numbers(case, as_of, prof)
    status = status_of(case, as_of)
    nxt = next((x for x in st if x.state == "next"), None)
    out = case.outcome_known(as_of)
    return {
        "id": case.id, "title": case.title if status != "news_only" else "Possible " + case.title[0].lower() + case.title[1:],
        "product": case.product, "kind": case.kind_label, "implementer": "US", "countries": case.countries,
        "hs": case.hs, "status": status, "coverage": "covered",
        "touches": m["text"] if m and prof else "",
        "touches_origins": m["origins"] if m else [],
        "followed": bool(m and m.get("followed")),
        "number": num if status == "active" else None,
        "steps": {"done": P.done_count(st), "total": len(st),
                  "next": next((i for i, x in enumerate(st) if x.state == "next"), None),
                  "states": [x.state for x in st]},
        "next": {"label": nxt.label, "when": nxt.when, "due": nxt.due.isoformat() if nxt.due else None} if nxt else None,
        "line": P.summary_line(case, as_of, st),
        "action": action(case, as_of, st, m, prof, num),
        "settled": {"outcome": out[0], "date": out[1].isoformat()} if out else None,
    }


# --- Measure page --------------------------------------------------------------------------------------------


def curve(case: Case, w: Week, as_of: date, target: date, weeks_after: int = 3) -> list[dict]:
    """P(by date) for each Monday from the forecast week to a little past the target, plus the target itself."""
    end = max(target + timedelta(weeks=weeks_after), w.t + timedelta(weeks=12))
    end = min(end, w.t + timedelta(weeks=len(w.main) - 1))
    pts, d = [], w.t
    while d <= end:
        pts.append({"date": d.isoformat(), "main": round(w.p_by(d), 4), "second": round(w.p_by(d, "second"), 4)})
        d += timedelta(days=7)
    if all(p["date"] != target.isoformat() for p in pts) and target <= end:
        pts.append({"date": target.isoformat(), "main": round(w.p_by(target), 4),
                    "second": round(w.p_by(target, "second"), 4)})
        pts.sort(key=lambda p: p["date"])
    return pts


def history(case: Case, as_of: date) -> list[dict]:
    """The weeks the 8-week number changed (whole points), newest first, with what moved it."""
    ws = case.weeks_until(as_of)
    out: list[dict] = []
    prev: Week | None = None
    for w in ws:
        shown = pct(w.p8())
        if prev is not None and shown == out[-1]["p8"]:
            out[-1]["until"] = w.t.isoformat()
            prev = w
            continue
        if prev is None:
            reason = "First reading."
        else:
            reason = _reason(case, prev, w)
        out.append({"week": w.t.isoformat(), "until": w.t.isoformat(), "p8": shown,
                    "p8_second": pct(w.p8("second")), "reason": reason})
        prev = w
    for h in out:
        if h["p8"] == 0 and h["until"] != h["week"]:
            h["reason"] = "Too early in the process for an order within 8 weeks." if h["reason"] == "First reading." else h["reason"]
    return list(reversed(out))


def _reason(case: Case, prev: Week, w: Week) -> str:
    lo, hi = prev.t, w.t
    steps_between = [r for r in case.records if lo < r.known_at.date() <= hi and r.agency in ("ITC", "Commerce")
                     and (P.is_step(r) or r.kind in ("final_phase", "doc_prelim_postponed", "doc_final_postponed"))]
    if steps_between:
        r = steps_between[-1]
        return f"{P.past_tense(P.headline(r, case)[0])} on {fmt(r.date, w.t)}."
    if w.stage != prev.stage:
        return f"The case moved to {P.STAGE_LABEL.get(w.stage, w.stage)}."
    if pct(w.p8()) > pct(prev.p8()):
        return "Another week at this step: the 8-week window now reaches further into the weeks when past cases took effect."
    return "The weeks at this step when past cases usually took effect are passing."


def why(store: Store, case: Case, w: Week, as_of: date) -> dict:
    fold = store.fold(w)
    pattern = fold["pattern"].get(w.stage, [])
    base = fold["base_rates"].get(w.stage)
    stage_start = w.t - timedelta(weeks=w.weeks_in_stage)
    band = next((b for b in pattern if b["from_week"] <= w.weeks_in_stage and (b["to_week"] is None or w.weeks_in_stage < b["to_week"])), None)
    rising = next((b for b in pattern if b["weekly"] >= 0.01 and b["from_week"] >= w.weeks_in_stage), None)
    past = [{"date": x.t.isoformat(), "main": round(x.p8(), 4), "second": round(x.p8("second"), 4)}
            for x in case.weeks_until(as_of) if x.t >= stage_start - timedelta(weeks=2)]
    return {
        "stage": w.stage, "stage_label": P.STAGE_LABEL.get(w.stage, w.stage), "weeks_in_stage": w.weeks_in_stage,
        "stage_start": stage_start.isoformat(),
        "pattern": [{**b, "from_date": (stage_start + timedelta(weeks=b["from_week"])).isoformat(),
                     "to_date": (stage_start + timedelta(weeks=b["to_week"])).isoformat() if b["to_week"] else None}
                    for b in pattern],
        "current_band": band,
        "quiet_until": (stage_start + timedelta(weeks=rising["from_week"])).isoformat() if rising and band and band["weekly"] < 0.01 else None,
        "comparable": base, "train_cases": fold["train_cases"], "fit_before": fold["fit_rows_before"],
        "past_outlook": past,
    }


def evidence(case: Case, as_of: date) -> dict:
    official = []
    for r in reversed(case.records_known(as_of)):
        plain, precise = P.headline(r, case)
        official.append({"date": r.date.isoformat(), "known_at": r.known_at.isoformat(), "agency": r.agency,
                         "headline": plain, "precise": precise, "title": r.title, "url": r.url,
                         "document_number": r.document_number, "step": P.is_step(r),
                         "source": "Federal Register"})
    news = [{"first_seen": n.first_seen.isoformat(), "source": n.source, "title": n.title, "url": n.url,
             "linked_by": n.linked_by} for n in case.news_known(as_of)]
    first_official = min((r.known_at for r in case.records_known(as_of)), default=None)
    lead = None
    if news and first_official and news[0]["first_seen"] < first_official.isoformat():
        from trade_risk_api.v2.data import parse_ts
        lead = (first_official.date() - parse_ts(news[0]["first_seen"]).date()).days
    last_news = max((n.first_seen.date() for n in case.news_known(as_of)), default=None)
    return {"official": official, "news": list(reversed(news)), "news_lead_days": lead,
            "last_news": last_news.isoformat() if last_news else None}


def settled_view(case: Case, as_of: date, prof: Profile | None) -> dict | None:
    out = case.outcome_known(as_of)
    if not out:
        return None
    outcome, when, _ = out
    said_on = monday_on_or_before(when - timedelta(weeks=6))
    ws = [w for w in case.weeks if w.t <= said_on] or case.weeks[:1]
    if not ws:
        return {"outcome": outcome, "date": when.isoformat(), "said_on": None, "rows": [], "curve": []}
    w = ws[-1]
    before = monday_on_or_before(when - timedelta(days=1))
    after = before + timedelta(days=7)
    rows = [{"label": f"In force by {fmt(before, as_of)}", "date": before.isoformat(),
             "main": round(w.p_by(before), 4), "second": round(w.p_by(before, "second"), 4)},
            {"label": f"In force by {fmt(after, as_of)}", "date": after.isoformat(),
             "main": round(w.p_by(after), 4), "second": round(w.p_by(after, "second"), 4)}]
    target = when + timedelta(weeks=4)
    if prof and prof.order_date and prof.order_date > w.t:
        target = prof.order_date
        rows.append({"label": f"In force by your order, {fmt(prof.order_date, as_of)}", "date": prof.order_date.isoformat(),
                     "main": round(w.p_by(prof.order_date), 4), "second": round(w.p_by(prof.order_date, "second"), 4)})
    p_main_at = w.p_by(after)
    verdict = ("It came sooner than our main estimate expected." if outcome == "in_force" and p_main_at < 0.3 else
               "It came about when our main estimate expected." if outcome == "in_force" else
               "It ended without duties.")
    closer = None
    if outcome == "in_force":
        closer = "second" if w.p_by(after, "second") > w.p_by(after) else "main"
    return {"outcome": outcome, "date": when.isoformat(), "said_on": w.t.isoformat(), "rows": rows,
            "curve": curve(case, w, as_of, target, 1), "verdict": verdict, "closer": closer}


def measure(store: Store, case: Case, as_of: date, prof: Profile | None) -> dict:
    m = match(case, prof)
    s = summary(store, case, as_of, prof, m if m else {"goods": [], "origins": case.country_codes, "text": ""})
    st = P.steps(case, as_of)
    w = case.week_at(as_of)
    target, label, own = prof.target(as_of) if prof else (as_of + H8, "in the next 8 weeks", False)
    tr = track_record(store, as_of)
    num = s["number"]
    band = None
    if num:
        band = bin_of(tr["main"], num["p8_main"])
    s.update({
        "touches_you": bool(prof and m),
        "touches_detail": {"goods": (m or {}).get("goods", []), "origins": [c for c in case.countries if c["code"] in (m or {}).get("origins", [])]}
        if prof else None,
        "steps_detail": [x.as_dict() for x in st],
        "curve": curve(case, w, as_of, target) if w and s["status"] == "active" else [],
        "target": {"date": target.isoformat(), "label": label, "own": own},
        "why": why(store, case, w, as_of) if w and s["status"] == "active" else None,
        "evidence": evidence(case, as_of),
        "history": history(case, as_of),
        "calibration": {"bins": tr["main"]["bins"], "band": band, "second_band": bin_of(tr["main"], num["p8_second"]) if num else None,
                        "rows": tr["main"]["rows"]},
        "settled_view": settled_view(case, as_of, prof),
        "models": {k: {"label": v["label"]} for k, v in store.meta["models"].items()},
        "provenance": {"official_records": len(case.records_known(as_of)), "news": len(case.news_known(as_of)),
                       "train_cases": store.fold(w)["train_cases"] if w else None,
                       "folds": store.meta["years"], "export_created_at": store.meta["created_at"],
                       "code_version": store.meta["code_version"], "investigations": case.numbers,
                       "news_linking": "hand-linked for this measure" if case.news else "not linked yet"},
    })
    return s


# --- Brief --------------------------------------------------------------------------------------------


def _changes(case: Case, week: date, prof: Profile | None) -> list[str]:
    prev = week - timedelta(days=7)
    reasons = []
    fs = case.first_seen()
    if fs and prev < fs.date() <= week:
        reasons.append("new")
    if any(prev < r.known_at.date() <= week and P.is_step(r) for r in case.records):
        reasons.append("step")
    if any(prev < r.known_at.date() <= week and r.kind in ("doc_prelim_postponed", "doc_final_postponed")
           for r in case.records):
        reasons.append("postponed")
    w, pw = case.week_on(week), case.week_on(prev)
    if w and pw and prof:
        target = prof.target(week)[0]
        a, b = w.p_by(target), pw.p_by(target)
        if a >= 0.5 > b:
            reasons.append("crossed")
        elif abs(pct(a) - pct(b)) >= 5:
            reasons.append("moved")
    elif w and pw and abs(pct(w.p8()) - pct(pw.p8())) >= 5:
        reasons.append("moved")
    st_now = P.steps(case, week)
    nxt = next((x for x in st_now if x.state == "next"), None)
    if nxt and nxt.due and week < nxt.due <= week + timedelta(days=14):
        st_prev = P.steps(case, prev)
        pn = next((x for x in st_prev if x.state == "next"), None)
        if not (pn and pn.key == nxt.key and pn.due and prev < pn.due <= prev + timedelta(days=14)):
            reasons.append("deadline")
    return reasons


REASON_TEXT = {"crossed": "Crossed 50% before your order", "deadline": "The next step is due within two weeks",
               "postponed": "A deadline moved", "moved": "The number moved this week", "new": "New this week"}


def brief(store: Store, as_of: date, prof: Profile | None) -> dict:
    week = monday_on_or_before(as_of)
    changed, watching, settled = [], [], []
    for case in store.visible(week):
        m = match(case, prof)
        if m is None:
            continue
        out = case.outcome_known(week)
        if out:
            if week - SETTLED_WINDOW < out[2].date() <= week:
                settled.append(_settled_item(store, case, week, prof, m, out))
            continue
        s = summary(store, case, week, prof, m)
        rs = _changes(case, week, prof)
        num = s["number"]
        p = num["main"] if num else 0.0
        if rs:
            if "step" in rs:
                s["reason"] = "Step taken, and it could land before your next order" if p >= 0.1 else "Step taken"
            elif case.records_known(week) == [] and "new" in rs:
                s["reason"] = "New this week, news only"
            else:
                s["reason"] = REASON_TEXT[rs[0]]
            s["reasons"] = rs
            s["rank"] = p + 0.3 * ("step" in rs) + 0.2 * ("deadline" in rs) + 0.1 * ("crossed" in rs)
            changed.append(s)
        else:
            watching.append(s)
    changed.sort(key=lambda s: -s["rank"])
    watching.sort(key=lambda s: -(s["number"]["main"] if s["number"] else 0))
    tr = track_record(store, week)
    lead = changed[0] if changed else (watching[0] if watching else None)
    note = None
    if lead and lead["number"]:
        b = bin_of(tr["main"], lead["number"]["p8_main"])
        if b and b["n"]:
            note = {"band": b["label"], "happened": b["observed"], "n": b["n"]}
    quiet = None
    if not changed and watching and watching[0]["next"]:
        quiet = watching[0]["next"]
    return {"as_of": as_of.isoformat(), "week": week.isoformat(), "changed": changed, "watching": watching,
            "settled": settled, "track_note": note, "quiet_next": quiet,
            "target": dict(zip(("date", "label", "own"), (lambda t: (t[0].isoformat(), t[1], t[2]))(
                prof.target(week)))) if prof else None}


def _settled_item(store: Store, case: Case, week: date, prof: Profile | None, m: dict, out) -> dict:
    s = summary(store, case, week, prof, m)
    said_on = monday_on_or_before(out[1] - H8)
    ws = [w for w in case.weeks if w.t <= said_on] or case.weeks[:1]
    s["we_said"] = {"week": ws[-1].t.isoformat(), "p": round(ws[-1].p_by(out[1]), 4), "by": out[1].isoformat()} if ws else None
    return s


# --- Alerts -----------------------------------------------------------------------------------------------


def alerts(store: Store, as_of: date, prof: Profile | None, weeks: int = 12) -> list[dict]:
    week = monday_on_or_before(as_of)
    out = []
    for case in store.visible(week):
        m = match(case, prof)
        if m is None:
            continue
        for k in range(weeks):
            mon = week - timedelta(weeks=k)
            prev = mon - timedelta(days=7)
            hits = []
            for r in case.records:
                if prev < r.known_at.date() <= mon and P.is_step(r):
                    hits.append(("step", P.headline(r, case)[0], r.date))
            o = case.outcome_known(mon)
            if o and prev < o[2].date() <= mon:
                hits.append(("in_force" if o[0] == "in_force" else "ended",
                             "The duties took effect" if o[0] == "in_force" else "The case ended without duties", o[1]))
            if not o:
                rs = _changes(case, mon, prof)
                if "crossed" in rs:
                    hits.append(("crossed", "The chance passed 50% before your order", mon))
                if "deadline" in rs:
                    nxt = next((x for x in P.steps(case, mon) if x.state == "next"), None)
                    if nxt:
                        hits.append(("deadline", f"{nxt.label} is due {fmt(nxt.due, mon)}", nxt.due))
            if not hits:
                continue
            s = summary(store, case, mon, prof, m)
            for kind, what, when in hits:
                out.append({"id": f"{case.id}:{mon.isoformat()}:{kind}", "week": mon.isoformat(), "kind": kind,
                            "what": what, "when": when.isoformat(), "measure": s["id"], "title": s["title"],
                            "touches": s["touches"], "number": s["number"], "action": s["action"], "line": s["line"]})
    out.sort(key=lambda a: (a["week"], a["kind"] != "in_force"), reverse=True)
    return out


# --- Explore ------------------------------------------------------------------------------------------------


def explore(store: Store, as_of: date, prof: Profile | None, q: str = "", country: str | None = None,
            hs: str | None = None, status: str | None = None, limit: int = 50, offset: int = 0) -> dict:
    qs = set(words(q)) if q else set()
    items = []
    for case in store.visible(as_of):
        if country and not any(in_origins(c, [country.upper()]) for c in case.country_codes):
            continue
        if hs and not any(h.startswith(hs) or hs.startswith(h) for h in case.hs):
            continue
        st = status_of(case, as_of)
        if status and st != status:
            continue
        if qs:
            hay = case.product_words | set(words(" ".join(c["name"] for c in case.countries))) | set(case.hs) | {
                n.lower() for n in case.numbers}
            if not qs <= hay:
                continue
        items.append((case, st))
    order = {"active": 0, "news_only": 1, "in_force": 2, "ended": 3}

    def last_known(c: Case) -> str:
        rs = c.records_known(as_of)
        return rs[-1].known_at.isoformat() if rs else ""

    items.sort(key=lambda x: (order[x[1]], "".join(chr(255 - ord(ch)) for ch in last_known(x[0]))))
    page = items[offset: offset + limit]
    return {"as_of": as_of.isoformat(), "total": len(items), "limit": limit, "offset": offset,
            "items": [summary(store, c, as_of, prof) for c, _ in page]}


# --- Track record ---------------------------------------------------------------------------------------------


def _y(case: Case, t: date) -> int:
    if not case.effective:
        return 0
    eff = date.fromisoformat(case.effective["date"])
    return int(t < eff <= t + H8)


def _rows(store: Store, as_of: date) -> list[tuple[str, str, date, float, float, float, int]]:
    """(case, instrument, t, main, second, baseline, outcome) for every forecast whose 8 weeks had passed."""
    key = ("rows", as_of)
    if key in store.cache:
        return store.cache[key]
    rows = []
    for c in store.cases.values():
        for w in c.weeks:
            if w.t + H8 <= as_of:
                rows.append((c.id, c.instrument, w.t, w.p8(), w.p8("second"), w.base8, _y(c, w.t)))
    if len(store.cache) > 256:
        store.cache.clear()
    store.cache[key] = rows
    return rows


def _calib(rows: list[tuple], idx: int) -> dict:
    bins = []
    for lo, hi, label in BINS:
        sel = [r for r in rows if lo <= r[idx] < hi or (hi > 1 and r[idx] >= lo)]
        n = len(sel)
        said = sum(r[idx] for r in sel) / n if n else None
        obs = sum(r[6] for r in sel) / n if n else None
        note = None
        if n and n < MIN_BIN:
            note = "Few cases: read as inconclusive."
        elif n and obs - said > 0.05:
            note = "Where we are weak: we called these too low."
        elif n and said - obs > 0.05:
            note = "Where we are weak: we called these too high."
        bins.append({"label": label, "lo": lo, "hi": min(hi, 1.0), "n": n, "said": round(said, 4) if n else None,
                     "observed": round(obs, 4) if n else None, "note": note})
    n = len(rows)
    eps = 1e-3
    ll = -sum(r[6] * math.log(min(max(r[idx], eps), 1 - eps)) + (1 - r[6]) * math.log(1 - min(max(r[idx], eps), 1 - eps))
              for r in rows) / n if n else None
    br = sum((r[idx] - r[6]) ** 2 for r in rows) / n if n else None
    hit = [r for r in rows if r[6] == 1]
    return {"bins": bins, "rows": n, "events": len(hit), "log_loss": round(ll, 4) if n else None,
            "brier": round(br, 5) if n else None}


def bin_of(cal: dict, p: float) -> dict | None:
    for b in cal["bins"]:
        if b["lo"] <= p < b["hi"] or (b["hi"] >= 1.0 and p >= b["lo"]):
            return b
    return None


def track_record(store: Store, as_of: date) -> dict:
    rows = _rows(store, as_of)
    by_type = {}
    for inst, label in (("ad+cvd", "Anti-dumping and countervailing duties"), ("ad", "Anti-dumping duties only"),
                        ("cvd", "Countervailing duties only")):
        sel = [r for r in rows if r[1] == inst]
        if sel:
            c = _calib(sel, 3)
            by_type[inst] = {"label": label, "rows": c["rows"], "events": c["events"], "log_loss": c["log_loss"],
                             "brier": c["brier"], "cases": len({r[0] for r in sel})}
    settled = []
    for c in store.cases.values():
        o = c.outcome_known(as_of)
        if not o:
            continue
        said_on = monday_on_or_before(o[1] - H8)
        ws = [w for w in c.weeks if w.t <= said_on]
        w = ws[-1] if ws else None
        settled.append({"id": c.id, "title": c.title, "outcome": o[0], "date": o[1].isoformat(),
                        "said_on": w.t.isoformat() if w else None,
                        "said_main": round(w.p_by(o[1]), 4) if w else None,
                        "said_second": round(w.p_by(o[1], "second"), 4) if w else None})
    settled.sort(key=lambda s: s["date"], reverse=True)
    return {"as_of": as_of.isoformat(), "scored_from": store.data_starts.isoformat(),
            "main": _calib(rows, 3), "second": _calib(rows, 4), "baseline": _calib(rows, 5),
            "by_type": by_type, "settled": settled, "cases": len({r[0] for r in rows}),
            "horizon_weeks": 8, "models": store.meta["models"]}

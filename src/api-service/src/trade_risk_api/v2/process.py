"""The US AD/CVD process as seven steps, the plain words for each official record, and the statutory timing.

Timing rules are the usual statutory periods (19 U.S.C. 1671b-1673d), used only to say *when the next step is
due*; the probabilities come from the models, which learned the timing from past cases.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from trade_risk_api.v2.data import Case, Record

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
               "November", "December"]
ORDINAL = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh"]
STEP_KINDS = {("ITC", "institution"), ("ITC", "determination"), ("ITC", "termination"),
              ("Commerce", "doc_initiated"), ("Commerce", "doc_prelim_aff"), ("Commerce", "doc_prelim_neg"),
              ("Commerce", "doc_final_aff"), ("Commerce", "doc_final_neg")}
STAGE_LABEL = {"itc_instituted": "the preliminary phase", "itc_prelim_aff": "the phase after the first injury finding",
               "itc_final_phase": "the final phase"}


def fmt(d: date, ref: date | None = None, weekday: bool = False) -> str:
    """'4 Sep 2023', or '4 Sep' when ``ref`` is in the same year."""
    s = f"{d.day} {MONTHS[d.month - 1]}"
    if ref is None or ref.year != d.year:
        s += f" {d.year}"
    return (["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][d.weekday()] + " " + s) if weekday else s


def fuzzy(d: date, ref: date | None = None) -> str:
    """'mid-October', 'early November 2024'."""
    part = "early" if d.day <= 10 else ("mid-" if d.day <= 20 else "late")
    m = MONTHS_LONG[d.month - 1]
    s = f"mid-{m}" if part == "mid-" else f"{part} {m}"
    return s if ref is not None and ref.year == d.year else f"{s} {d.year}"


def date_span(dates: list[date], ref: date) -> str:
    """'6 and 25 Jan', '5 Jun to 3 Aug', '17 Feb'."""
    ds = sorted(set(dates))
    if not ds:
        return ""
    if len(ds) == 1:
        return fmt(ds[0], ref)
    a, b = ds[0], ds[-1]
    if len(ds) == 2 and a.month == b.month and a.year == b.year:
        return f"{a.day} and {fmt(b, ref)}"
    if len(ds) == 2:
        return f"{fmt(a, ref)} and {fmt(b, ref)}"
    return f"{fmt(a, ref)} to {fmt(b, ref)}"


def _finding(r: Record, case: Case) -> str:
    t = r.title.lower()
    if "countervailing" in t or "subsid" in t:
        return "subsidies"
    if "fair value" in t or "fair-value" in t or "antidumping" in t:
        return "dumping"
    return case.finding_word


def _where(r: Record, case: Case) -> str:
    """' for Vietnam' when a Commerce notice covers one country of a multi-country case."""
    if len(case.countries) < 2:
        return ""
    head = r.title.split(":")[0]
    hit = [c["name"] for c in case.countries if c["name"].split()[-1].lower() in head.lower()]
    return f" for {hit[0]}" if len(hit) == 1 else ""


def headline(r: Record, case: Case) -> tuple[str, str]:
    """(plain words, the precise term) for one official record."""
    f, w = _finding(r, case), _where(r, case)
    if r.agency == "ITC":
        prelim = r.phase == "preliminary"
        if r.kind == "institution":
            return "The ITC opens its investigation", "institution"
        if r.kind == "final_phase":
            return "The ITC's final phase begins", "final phase scheduled"
        if r.kind == "procedural":
            return "The ITC changes its schedule", "procedural notice"
        if r.kind == "termination":
            return "The investigation is ended", "termination"
        if r.kind == "determination":
            aff = r.outcome == "affirmative"
            if prelim:
                return (("The ITC's first finding: injury likely", "preliminary determination, affirmative") if aff
                        else ("The ITC's first finding: no injury", "preliminary determination, negative"))
            return (("The ITC votes yes: injury found", "final determination, affirmative") if aff
                    else ("The ITC votes no", "final determination, negative"))
    k = r.kind
    if k == "doc_initiated":
        return f"Commerce opens its {'subsidy' if f == 'subsidies' else 'dumping'} investigation{w}", "initiation"
    if k == "doc_prelim_postponed":
        return f"Commerce postpones its first finding{w}", "postponement of preliminary determination"
    if k == "doc_final_postponed":
        return f"Commerce postpones its final finding{w}", "postponement of final determination"
    if k == "doc_prelim_aff":
        return (f"Commerce's first finding{w}: {f} found",
                "preliminary determination, affirmative. Cash deposits may apply from here.")
    if k == "doc_prelim_neg":
        return f"Commerce's first finding{w}: no {f}", "preliminary determination, negative"
    if k == "doc_final_aff":
        return f"Commerce confirms {f}{w}", "final determination, affirmative"
    if k == "doc_final_neg":
        return f"Commerce finds no {f}{w}", "final determination, negative"
    return r.title, k


def is_step(r: Record) -> bool:
    return (r.agency, r.kind) in STEP_KINDS


@dataclass
class Step:
    key: str
    label: str
    state: str  # done | no | next | todo | reported
    when: str
    detail: str = ""
    precise: str = ""
    due: date | None = None

    def as_dict(self) -> dict:
        return {"key": self.key, "label": self.label, "state": self.state, "when": self.when, "detail": self.detail,
                "precise": self.precise, "due": self.due.isoformat() if self.due else None}


def _dates(rs: list[Record]) -> list[date]:
    return [r.date for r in rs]


def steps(case: Case, as_of: date) -> list[Step]:
    """The seven steps as known at the end of ``as_of``, with the next one and when it is due."""
    rs = case.records_known(as_of)
    news = case.news_known(as_of)
    f = case.finding_word
    itc = [r for r in rs if r.agency == "ITC"]
    doc = [r for r in rs if r.agency == "Commerce"]
    inst = [r for r in itc if r.kind == "institution"]
    init = [r for r in doc if r.kind == "doc_initiated"]
    pre_itc = [r for r in itc if r.kind == "determination" and r.phase == "preliminary"]
    fin_itc = [r for r in itc if r.kind == "determination" and r.phase == "final"]
    pre_doc = [r for r in doc if r.kind in ("doc_prelim_aff", "doc_prelim_neg")]
    fin_doc = [r for r in doc if r.kind in ("doc_final_aff", "doc_final_neg")]
    post_pre = [r for r in doc if r.kind == "doc_prelim_postponed"]
    post_fin = [r for r in doc if r.kind == "doc_final_postponed"]
    out_known = case.outcome_known(as_of)

    s: list[Step] = []
    if rs:
        when = f"Filed {fmt(case.petition_date, as_of)}" if case.petition_date else "Filed"
        if news and news[0].first_seen.date() < min(r.known_at for r in rs).date():
            when = f"Reported {fmt(news[0].first_seen.date(), as_of)}"
        s.append(Step("petition", "Petition filed", "done", when, precise="petition to the ITC and Commerce"))
    elif news:
        s.append(Step("petition", "Petition filed", "reported",
                      f"Reported {fmt(news[0].first_seen.date(), as_of)}, not yet official"))
    else:
        s.append(Step("petition", "Petition filed", "todo", ""))
    s.append(Step("open", "Investigations open", "done" if inst or init else "todo",
                  date_span(_dates(inst + init), as_of) if inst or init else "The first official notice",
                  precise="ITC institution and Commerce initiation"))
    aff = [r for r in pre_itc if r.outcome == "affirmative"]
    s.append(Step("itc_prelim", "First injury finding" + (": yes" if aff else ": no" if pre_itc else ""),
                  "done" if aff else ("no" if pre_itc else "todo"),
                  date_span(_dates(pre_itc), as_of) if pre_itc else "ITC preliminary",
                  detail="ITC preliminary determination" if pre_itc else "", precise="ITC preliminary determination"))
    pa = [r for r in pre_doc if r.kind == "doc_prelim_aff"]
    det = ""
    if pre_doc:
        det = "Commerce preliminary"
        if post_pre:
            det += ", postponed " + ({1: "once", 2: "twice"}.get(len(post_pre), f"{len(post_pre)} times"))
        if pa:
            det += ". Cash deposits may apply from here."
    s.append(Step("doc_prelim", f"First {f} finding" + (": yes" if pa else ": no" if pre_doc else ""),
                  "done" if pa else ("no" if pre_doc else "todo"),
                  date_span(_dates(pre_doc), as_of) if pre_doc else "Commerce preliminary", detail=det,
                  precise="Commerce preliminary determination"))
    fa = [r for r in fin_doc if r.kind == "doc_final_aff"]
    s.append(Step("doc_final", f"{f.capitalize()} confirmed" if fa else ("No " + f + " found" if fin_doc else f"{f.capitalize()} confirmed"),
                  "done" if fa else ("no" if fin_doc else "todo"),
                  fmt(min(_dates(fa)), as_of) if fa else (date_span(_dates(fin_doc), as_of) if fin_doc else "Commerce final"),
                  detail="Commerce final determination" if fin_doc else "", precise="Commerce final determination"))
    va = [r for r in fin_itc if r.outcome == "affirmative"]
    s.append(Step("itc_final", "Final injury vote" + (": yes" if va else ": no" if fin_itc else ""),
                  "done" if va else ("no" if fin_itc else "todo"),
                  fmt(min(_dates(va)), as_of) if va else (date_span(_dates(fin_itc), as_of) if fin_itc else "ITC final"),
                  detail="ITC final determination" if fin_itc else "", precise="ITC final determination"))
    if out_known and out_known[0] == "in_force":
        s.append(Step("in_force", "Duties in force", "done", fmt(out_known[1], as_of),
                      detail="The order follows the yes vote", precise="antidumping/countervailing duty order"))
    else:
        s.append(Step("in_force", "Duties take effect", "todo", "After a yes vote",
                      detail="the order is published", precise="antidumping/countervailing duty order"))

    ended = out_known is not None and out_known[0] == "ended"
    if ended or not rs:  # ended: nothing comes next; news only: nothing is "next" with a date yet
        return s
    nxt = next((i for i, st in enumerate(s) if st.state == "todo"), None)
    if nxt is not None:
        st = s[nxt]
        st.state = "next"
        st.due, rule = due_date(st.key, case, init, pa, fa, post_pre, post_fin)
        if st.due:
            st.when = ("Next, " + ("due " + fmt(st.due, as_of) if st.key == "itc_prelim" else "around " + fuzzy(st.due, as_of))
                       if st.due >= as_of else "Next, any week now: the usual date has passed")
        else:
            st.when = "Next"
        st.detail = rule
    return s


def due_date(key: str, case: Case, init: list[Record], pa: list[Record], fa: list[Record],
             post_pre: list[Record], post_fin: list[Record]) -> tuple[date | None, str]:
    cvd_only = case.instrument == "cvd"
    if key == "itc_prelim":
        if case.prelim_due:
            return case.prelim_due, "ITC preliminary determination, due by statute 45 days after the petition"
        if case.petition_date:
            return case.petition_date + timedelta(days=45), "ITC preliminary determination, 45 days after the petition"
        return None, "ITC preliminary determination"
    if key == "doc_prelim":
        if not init:
            return None, "Commerce preliminary determination"
        base = min(r.date for r in init)
        days = (130 if cvd_only else 190) if post_pre else (65 if cvd_only else 140)
        why = "postponed, so" if post_pre else "usually"
        return base + timedelta(days=days), f"Commerce preliminary determination, {why} about {days} days after initiation"
    if key == "doc_final":
        if not pa:
            return None, "Commerce final determination"
        base = min(r.date for r in pa)
        days = 135 if post_fin else 75
        why = "postponed, so" if post_fin else "usually"
        return base + timedelta(days=days), f"Commerce final determination, {why} about {days} days after the preliminary"
    if key == "itc_final":
        if not fa:
            return None, "ITC final determination, about 45 days after Commerce's final"
        return min(r.date for r in fa) + timedelta(days=45), "ITC final determination, usually about 45 days after Commerce's"
    if key == "in_force":
        return None, "The order is published after a yes vote"
    return None, ""


def summary_line(case: Case, as_of: date, st: list[Step]) -> str:
    """'Commerce confirmed dumping on 29 Aug. The ITC votes next, around mid-October.'"""
    rs = [r for r in case.records_known(as_of) if is_step(r)]
    out = case.outcome_known(as_of)
    if out and out[0] == "in_force":
        return f"The duty order took effect on {fmt(out[1], as_of)}."
    if out:
        return f"The case ended on {fmt(out[1], as_of)} without duties."
    if not case.records_known(as_of):
        n = len(case.news_known(as_of))
        return f"{'One news report says' if n == 1 else f'{n} news reports say'} a US industry has asked for duties. Nothing official yet."
    last = rs[-1] if rs else case.records_known(as_of)[-1]
    words = past_tense(headline(last, case)[0])
    first = f"{words} on {fmt(last.date, as_of)}."
    nxt = next((x for x in st if x.state == "next"), None)
    if not nxt:
        return first
    who = {"itc_prelim": "The ITC's first finding", "doc_prelim": "Commerce's first finding",
           "doc_final": "Commerce's final finding", "itc_final": "The ITC votes", "in_force": "The order"}[nxt.key]
    if nxt.key == "itc_final":
        tail = f" next, around {fuzzy(nxt.due, as_of)}." if nxt.due and nxt.due >= as_of else " next, any week now."
        return f"{first} {who}{tail}"
    if nxt.due and nxt.due >= as_of:
        return f"{first} {who} is next, {'due ' + fmt(nxt.due, as_of) if nxt.key == 'itc_prelim' else 'around ' + fuzzy(nxt.due, as_of)}."
    return f"{first} {who} is next."


_PAST = [
    (r"^The ITC opens its investigation", "The ITC opened its investigation"),
    (r"^The ITC's first finding: injury likely", "The ITC found injury likely"),
    (r"^The ITC's first finding: no injury", "The ITC found no injury"),
    (r"^The ITC votes yes: injury found", "The ITC voted yes"),
    (r"^The ITC votes no", "The ITC voted no"),
    (r"^The investigation is ended", "The investigation ended"),
    (r"^Commerce opens", "Commerce opened"),
    (r"^Commerce's first finding( for [\w ]+)?: (\w+) found", r"Commerce found \2\1"),
    (r"^Commerce's first finding( for [\w ]+)?: no (\w+)", r"Commerce found no \2\1"),
    (r"^Commerce confirms", "Commerce confirmed"),
    (r"^Commerce finds no", "Commerce found no"),
]


def past_tense(s: str) -> str:
    for rx, rep in _PAST:
        if re.search(rx, s):
            return re.sub(rx, rep, s)
    return s


def done_count(st: list[Step]) -> int:
    return sum(x.state == "done" for x in st)

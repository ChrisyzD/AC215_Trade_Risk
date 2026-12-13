"""Which documents are about a US trade measure, under which instrument, at which stage, and whether a document
starts a measure or joins one. Rules on titles and text; each answer names the rule that gave it.

Instruments: s232, s301, s122, s338, s201, ieepa (presidential actions under those laws, the investigations before
them and USTR's announcements of Section 301 steps), adcvd (antidumping and countervailing duty investigations),
export_control (BIS rules). Document stages:

| stage | meaning |
|---|---|
| proposal | an investigation, petition, preliminary finding or proposed rule |
| passed | the decision: a signed proclamation or order, a USTR action, Commerce's final determination, a final rule |
| in_force | a document that says duties are being collected: an AD/CVD order, a CBP (CSMS) implementation message |
| ended | a termination, a withdrawal, a negative final determination, an order ending the duties |
| procedural | hearings, postponements, extensions, corrections, notices of continued emergencies |

Roles: `root` (may start a measure), `member` (joins the measures it cites), `join_only` (joins, never starts one).
"""

from __future__ import annotations

import re

from .. import parse, stages
from . import text as tx

LADDER = {"proposal": 1, "passed": 2, "in_force": 3}

_GENERIC = frozenset(
    "derivative derivatives product products part parts component components thereof their its and or of the certain "
    "article articles import imports into united states from for with in to on a an other".split())
_WORD = re.compile(r"[a-z0-9]+")


def stem(w: str) -> str:
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith("es") and len(w) > 4 and w[-3] in "sxz":
        return w[:-2]
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        return w[:-1]
    return w


def product_words(phrase: str | None) -> frozenset[str]:
    return frozenset(stem(w) for w in _WORD.findall((phrase or "").lower().replace("-", " ")) if w not in _GENERIC)


_PRODUCT = [
    re.compile(r"Imports?\s+of\s+(.+?)(?:\s+(?:Into|to|in)\s+the\s+United\s+States|\s*[;:(]|$)", re.I),
    re.compile(r"Actions?\s+on\s+(.+?)(?:\s*[;:(]|$)", re.I),
    re.compile(r"Tariff\s+Regimes?\s+for\s+(?:Imports\s+of\s+)?(.+?)(?:\s+(?:Into|to)\s+the\s+United\s+States|\s*[;:(]|$)",
               re.I),
    # 'Section 232 National Security Investigation of Anthracite Coal': a notice that leaves out 'Imports of'
    re.compile(r"Section\s+232\s+(?:National\s+Security\s+)?Investigation\s+of\s+(.+?)(?:\s*[;:(]|$)", re.I),
    # USTR on a safeguard: '... Following a Determination of Import Injury With Regard to Quartz Surface Products (QSP)'
    re.compile(r"Import\s+Injury\s+With\s+Regard\s+to\s+(.+?)(?:\s*[;:(]|$)", re.I),
]


def product_phrase(title: str) -> str:
    """'Adjusting Imports of Polysilicon and Its Derivatives Into the United States' -> 'Polysilicon and Its
    Derivatives'. Empty when the title names no imports."""
    for rx in _PRODUCT:
        m = rx.search(title or "")
        if m:
            return m.group(1).strip(" ,.")
    return ""


# ---------------------------------------------------------------- presidential documents

_CEREMONIAL = re.compile(r",\s*(?:19|20)\d\d\s*$|\bDay\b|\bWeek\b|\bMonth\b|Anniversary|Honoring|In Memory|Death of",
                         re.I)
# A new action's title starts with what it does to imports; anything else that is signed joins what it cites
# ("Progress on the Situation at Our Northern Border" pauses the duties of an earlier order). Words inside a title
# do not count: "in Response to Continued Discrimination" is a new action.
_ROOT_TITLE = re.compile(r"^(?:Imposing|Regulating|Addressing|Adjusting\s+Imports|Excluding|Prohibiting|Restricting|"
                         r"Establishing|Declaring|To\s+Facilitate|Ensuring|Protecting|Safeguarding|Actions?\s+by\s+the\s+"
                         r"United\s+States)", re.I)
_ENDED_TITLE = re.compile(r"^(?:Ending|Terminating|Termination\s+of|Revoking|Revocation\s+of|Rescinding)\b", re.I)
_PROPOSAL_TITLE = re.compile(r"Threat\s+to\s+(?:the\s+)?National\s+Security\s+From\s+Imports|Through\s+Section\s+232",
                             re.I)
_ACTION_301 = re.compile(r"^Actions?\s+by\s+the\s+United\s+States\s+in\s+the\s+Investigations?\s+Under\s+Section\s+301",
                         re.I)
_PROCEDURAL_TITLE = re.compile(r"^Continuation\s+of\s+the\s+National\s+Emergency|^Delegation|^Notice\b", re.I)
WANTED_SUBTYPES = {"Proclamation", "Executive Order", "Memorandum"}
_RATE_LANGUAGE = re.compile(r"\bad\s+valorem\b|\brate\s+of\s+duty\b|\bimport\s+surcharge\b", re.I)


def presidential_wanted(subtype: str | None, title: str | None) -> bool:
    """Worth fetching the body: proclamations, orders and memoranda that are not ceremonial."""
    return (subtype or "") in WANTED_SUBTYPES and not _CEREMONIAL.search(title or "")


def presidential(subtype: str | None, title: str, body: str) -> dict:
    """A proclamation, executive order or memorandum (from the FR or the White House)."""
    out = {"instrument": None, "instruments": [], "stage": None, "role": None, "rule": "out.presidential"}
    if not presidential_wanted(subtype, title):
        out["rule"] = "out.presidential_type"
        return out
    auth, auth_rule = tx.authorities(body)
    if not auth and _RATE_LANGUAGE.search(body):
        auth, auth_rule = ["other"], "other_statute"   # a tariff under another law (the Graham Act, an agreement)
    if not auth or not tx.DUTY_LANGUAGE.search(body):
        out["rule"] = "out.no_trade_authority" if not auth else "out.no_duty_language"
        return out
    if _ACTION_301.search(title):
        auth = ["s301"] + [a for a in auth if a != "s301"]
    out.update(instrument=auth[0], instruments=auth, rule=f"in.{auth_rule}")
    if _ENDED_TITLE.search(title):
        out.update(stage="ended", role="member", stage_rule="stage.title_ending")
    elif _PROPOSAL_TITLE.search(title):
        out.update(stage="proposal", role="root", stage_rule="stage.title_232_directive")
    elif subtype == "Memorandum" and not _ACTION_301.search(title):
        out.update(stage="procedural", role="member", stage_rule="stage.memorandum")
    elif _PROCEDURAL_TITLE.search(title):
        out.update(stage="procedural", role="member", stage_rule="stage.title_procedural")
    else:
        member = not _ROOT_TITLE.search(title)
        out.update(stage="passed", role="member" if member else "root",
                   stage_rule="stage.signed_" + ("modification" if member else "action"))
    return out


# ---------------------------------------------------------------- Federal Register, by agency

_LADDER_301 = {"initiated": "proposal", "proposed": "proposal", "determination": "proposal", "petition": "proposal",
               "review": "proposal", "final": "passed", "modified": "passed", "terminated": "ended",
               "withdrawn": "ended"}


_NOTICE_OF_ACTIONS = re.compile(r"^Notice\s+of\s+Actions\b", re.I)


# USTR runs the last step of a safeguard case: comments and a hearing on what the President should do after the
# ITC has found injury ('... About the Administration's Action Following a Determination of Import Injury ...')
_USTR_201 = re.compile(r"Determination\s+of\s+Import\s+Injury|\bSafeguard\s+(?:Action|Measure|Investigation)|"
                       r"\bSection\s+20[1-4]\b", re.I)
_USTR_201_PROCEDURAL = re.compile(r"Extended\s+Deadline|Extension\s+of|Postpone|Reschedul|Correction|Cancellation", re.I)
# a notice of action names its investigation by subject, sometimes without the words "Section 301" anywhere in its
# title or summary ("Notice of Action: Nicaragua's Acts, Policies, and Practices Related to Labor Rights ...")
_USTR_301_SUBJECT = re.compile(r"^(?:Notice\s+of\s+|Initiation\s+of\s+|Proposed\s+|Determination)[^:]*:\s.*"
                               r"\bActs,\s+Policies,\s+and\s+Practices\b", re.I)
_NOTICE_OF_IMPLEMENTATION = re.compile(r"^Notice\s+of\s+Implementation\s+of\s+Actions?\b", re.I)


def ustr(doc: dict, body: str) -> dict:
    """USTR: Section 301 notices, read by the 2018-2024 registry's scope and stage rules; and its notices in a
    Section 201 safeguard case."""
    title = doc.get("title") or ""
    if _USTR_201.search(title) and not re.search(r"\bSection\s+301\b", title):
        procedural = bool(_USTR_201_PROCEDURAL.search(title))
        return {"instrument": "s201", "stage": "procedural" if procedural else "proposal", "role": "member",
                "rule": "in.ustr_201", "stage_rule": "ustr_201." + ("procedural" if procedural else "remedy_comments")}
    inside, rule = parse.scope(doc, term_hit=bool(re.search(r"\bSection\s+301\b", body[:20000])))
    if not inside and rule == "out.no_301_signal" and _USTR_301_SUBJECT.search(title):
        inside, rule = True, "in.title_301_subject"
    if not inside:
        return {"instrument": None, "stage": None, "role": None, "rule": rule}
    if _NOTICE_OF_ACTIONS.search(title):    # the 2018-2024 rule reads only the singular "Notice of Action"
        return {"instrument": "s301", "stage": "passed", "role": "root", "rule": rule,
                "stage_rule": "final.title_notice_of_actions"}
    if _NOTICE_OF_IMPLEMENTATION.search(title):
        return {"instrument": "s301", "stage": "passed", "role": "root", "rule": rule,
                "stage_rule": "final.title_implementation_of_action"}
    fired = stages.classify(title)
    primary = stages.primary_stage([s for s, _ in fired])
    stage = _LADDER_301.get(primary, "procedural")
    return {"instrument": "s301", "stage": stage, "role": "root" if stage in ("proposal", "passed") else "member",
            "rule": rule, "stage_rule": dict(fired).get(primary, "unclassified.no_rule")}


# a BIS rule "Under Proclamation 11052" carries out a Section 232 proclamation (BIS administers them)
_BIS_232 = re.compile(r"\bSection\s+232\b|\b232\s+National\s+Security|\bUnder\s+Proclamation\s+\d{4,5}", re.I)
_BIS_INVESTIGATION = re.compile(r"Section\s+232\s+(?:National\s+Security\s+)?Investigations?", re.I)
_BIS_OUT = re.compile(r"Information\s+Collection|Collection\s+of\s+Information|Technical\s+Advisory\s+Committee|"
                      r"Order\s+Denying|Denial\s+of\s+Export\s+Privileges|Meeting|Settlement\s+Agreement|"
                      r"Renewal\s+of|Paperwork", re.I)


def bis(doc: dict) -> dict:
    title, kind = doc.get("title") or "", doc.get("type") or ""
    text = " ".join(filter(None, [title, doc.get("action"), doc.get("abstract")]))
    if _BIS_232.search(text) and not _BIS_OUT.search(title):
        if _BIS_INVESTIGATION.search(title) and kind != "Rule":
            return {"instrument": "s232", "stage": "proposal", "role": "root", "rule": "in.bis_232",
                    "stage_rule": "stage.bis_232_investigation"}
        stage = "passed" if kind == "Rule" else "proposal" if kind == "Proposed Rule" else "procedural"
        return {"instrument": "s232", "stage": stage, "role": "member", "rule": "in.bis_232",
                "stage_rule": f"stage.bis_232_{kind.lower().replace(' ', '_') or 'notice'}"}
    if kind in ("Rule", "Proposed Rule") and not _BIS_OUT.search(title):
        return {"instrument": "export_control", "stage": "passed" if kind == "Rule" else "proposal", "role": "root",
                "rule": "in.bis_rule", "stage_rule": f"stage.{kind.lower().replace(' ', '_')}"}
    return {"instrument": None, "stage": None, "role": None, "rule": "out.bis"}


# Commerce (ITA) AD/CVD investigation notices, by the words after the last colon of the title
_ITA_OUT = re.compile(r"Administrative\s+Review|Sunset|Five-Year|Continuation\s+of|Revocation|Circumvention|"
                      r"Scope\s+Ruling|Changed\s+Circumstances|New\s+Shipper|Court\s+Decision|Anticircumvention|"
                      r"Final\s+Results|Preliminary\s+Results|Opportunity\s+To\s+Request|Initiation\s+of\s+Five|"
                      r"Countervailing\s+Duty\s+Proceedings|Antidumping\s+Duty\s+Proceedings|Expedited\s+Review", re.I)
_ITA_ANY_STEP = re.compile(r"Initiation|Preliminary|Final|Order|Termination|Rescission|Suspension|Postponement|"
                           r"Alignment|Correction", re.I)
_ITA_PROCEDURAL = re.compile(r"^\s*(?:Notice\s+of\s+)?(?:Postponement|Alignment|Extension|Correction)|\bCorrection\b",
                             re.I)
_ITA_RULES = [
    # \b: "Determination of" contains "termination of"
    ("ended", "ita.termination", re.compile(r"\bTermination\s+of|\bRescission\s+of\s+Initiation|\bFinal\s+Negative", re.I)),
    ("in_force", "ita.order", re.compile(r"(?:Antidumping|Countervailing)\s+Duty\s+Orders?\b|\bDuty\s+Orders?\b", re.I)),
    ("passed", "ita.suspension_agreement", re.compile(r"Suspension\s+of\s+(?:the\s+)?(?:Antidumping|Countervailing)", re.I)),
    ("passed", "ita.final_affirmative", re.compile(r"Final\s+(?:Affirmative\s+)?Determinations?\s+of\s+Sales\s+at\s+Less|"
                                                   r"Final\s+Affirmative\s+Countervailing|Final\s+Determinations?\s+in\s+the\s+"
                                                   r"(?:Less|Countervailing)", re.I)),
    ("proposal", "ita.preliminary", re.compile(r"Preliminary\s+(?:Affirmative\s+|Negative\s+)?(?:Determinations?|"
                                               r"Countervailing)", re.I)),
    ("proposal", "ita.initiation", re.compile(r"Initiation\s+of\s+(?:Less-Than-Fair-Value|Less\s+Than\s+Fair\s+Value|"
                                              r"Countervailing\s+Duty)\s+Investigations?", re.I)),
]


# 'Final Negative Determination of Critical Circumstances', 'Preliminary Affirmative Critical Circumstances
# Determination, in Part', 'Preliminary Affirmative Determination, in Part, of Critical Circumstances'
_ITA_CRITICAL = re.compile(r"(?:\b(?:Final|Preliminary)\s+)?(?:(?:Affirmative|Negative)\s+)?"
                           r"(?:Determinations?(?:,\s+in\s+Part,)?\s+of\s+Critical\s+Circumstances|"
                           r"Critical\s+Circumstances\s+Determinations?)(?:,?\s+in\s+Part\b)?", re.I)


def ita_title(doc: dict) -> bool:
    """An investigation-phase notice by its title: '<product> From <country>: <step>', not a review or the like."""
    title = doc.get("title") or ""
    return " From " in title.replace(" from ", " From ") and ":" in title and not _ITA_OUT.search(title)


def ita(doc: dict, body: str = "") -> dict:
    """Commerce's AD/CVD investigation notices. The case numbers come from the docket field, else from the head of
    the body ('[C-570-244]'), which some notices need."""
    cases = tx.case_numbers(doc.get("docket_ids")) or tx.case_numbers(body[:3000])
    title = doc.get("title") or ""
    if not cases or not ita_title(doc):
        return {"instrument": None, "stage": None, "role": None, "rule": "out.ita"}
    action = title.rsplit(":", 1)[-1]
    if _ITA_PROCEDURAL.search(action):
        return {"instrument": "adcvd", "stage": "procedural", "role": "member", "rule": "in.ita_investigation",
                "stage_rule": "ita.procedural"}
    # the finding on critical circumstances is beside the point: 'Final Affirmative Determination of Sales at Less
    # Than Fair Value and Final Negative Determination of Critical Circumstances' is an affirmative final
    main = _ITA_CRITICAL.sub(" ", action)
    for stage, rule, rx in _ITA_RULES:
        if rx.search(main):
            return {"instrument": "adcvd", "stage": stage, "role": "root" if stage != "procedural" else "member",
                    "rule": "in.ita_investigation", "stage_rule": rule}
    if main != action:          # a notice on critical circumstances alone is a step of the case, not a determination
        return {"instrument": "adcvd", "stage": "procedural", "role": "member", "rule": "in.ita_investigation",
                "stage_rule": "ita.critical_circumstances"}
    return {"instrument": None, "stage": None, "role": None, "rule": "out.ita_action"}


_ITC_ADCVD = re.compile(r"\sFrom\s", re.I)
_ITC_OUT = re.compile(r"Section\s+337|Five-Year|Review|Sunset|Certain\s+.*?;\s*Notice\s+of\s+(?:Receipt|Request)", re.I)
_ITC_201 = re.compile(r"Safeguard|Section\s+20[123]\b|Positive\s+Adjustment|Global\s+Safeguard", re.I)
# a safeguard notice is titled by its product alone ('Quartz Surface Products; Institution of Investigation ...',
# or just 'Quartz Surface Products'): its docket carries the investigation number, 'Investigation No. TA-201-79'
_ITC_201_DOCKET = re.compile(r"\bTA-20[1-4]-\d+", re.I)
_ITC_RULES = re.compile(r"^Practice\s+and\s+Procedure|Rules\s+of\s+General\s+Application", re.I)
# after a safeguard is in place: monitoring, its mid-term evaluation, an extension. They join, never start a measure
_ITC_201_AFTER = re.compile(r"Monitoring|Evaluation\s+of|Extension\s+of\s+Action|\((?:Monitoring|Evaluation|Extension)", re.I)
# the Commission's own finding; one commissioner's "negative determination" in a footnote is not it
_ITC_201_NEGATIVE = re.compile(r"(?:is|are)\s+not\s+being\s+imported\s+into\s+the\s+United\s+States\s+in\s+such\s+increased",
                               re.I)


def itc_201(doc: dict) -> bool:
    """A Section 201 safeguard notice, by its title or its docket."""
    title = doc.get("title") or ""
    if _ITC_RULES.search(title):
        return False
    return bool(_ITC_201.search(title)) or bool(_ITC_201_DOCKET.search(" ".join(map(str, doc.get("docket_ids") or []))))


def itc_wanted(doc: dict) -> bool:
    title = doc.get("title") or ""
    return itc_201(doc) or (bool(_ITC_ADCVD.search(title)) and not _ITC_OUT.search(title))


# the investigation numbers a notice is headed by. Two printed variants of 2025 and 2026 beside the usual
# '[Investigation Nos. ... (Final)]': no opening bracket, and '[Inv. No. ... (Final)]'
ITC_HEADER = re.compile(r"\[?\s*(?:Investigation|Inv\.)\s+Nos?\.\s*([^\]\[]{1,200}?)\s*\((Preliminary|Final)\)\]", re.I)
# the body of a determination opens with its heading: titles often leave the word out ('Glass Wine Bottles From China
# and Mexico'), and the text is one line here, so the heading is found by the words that follow it
_ITC_DETERMINES = re.compile(r"\bDeterminations?\s+On\s+the\s+basis\s+of\s+the\s+record\b", re.I)
_ITC_CLOSURE = re.compile(r"\bClosure\s+of\s+(?:the\s+)?Investigations?\b", re.I)


def itc(doc: dict, body: str) -> dict:
    """ITC: AD/CVD notices ('<product> From <country>; Determinations') and Section 201 safeguard notices."""
    from ..adcvd import determination_outcome, notice_kind   # pure helpers of the 2018-2024 track

    title = doc.get("title") or ""
    if itc_201(doc):
        text = " ".join(filter(None, [title, doc.get("action"), " ".join(map(str, doc.get("docket_ids") or []))]))
        if re.search(r"\bTermination|\bWithdraw", title, re.I):       # \b: "Determination" contains "termination"
            stage, role, rule = "ended", "member", "itc_201.termination"
        elif _ITC_201_AFTER.search(text):
            stage, role, rule = "procedural", "member", "itc_201.after_the_action"
        elif re.search(r"Institution", text, re.I):
            stage, role, rule = "proposal", "root", "itc_201.institution"
        elif _ITC_201_NEGATIVE.search(" ".join(filter(None, [doc.get("abstract"), body[:6000]]))):
            stage, role, rule = "ended", "member", "itc_201.negative_determination"
        else:        # the determination, the report to the President and its published summary
            stage, role, rule = "proposal", "member", "itc_201.report"
        return {"instrument": "s201", "stage": stage, "role": role, "rule": "in.itc_201", "stage_rule": rule}
    if not itc_wanted(doc):
        return {"instrument": None, "stage": None, "role": None, "rule": "out.itc"}
    m = ITC_HEADER.search(body)
    if not m:
        return {"instrument": None, "stage": None, "role": None, "rule": "out.itc_no_header"}
    phase, kind = m.group(2).lower(), notice_kind(title, body)
    if kind == "procedural" and _ITC_DETERMINES.search(body[:3000]):
        kind = "determination"
    elif kind == "procedural" and _ITC_CLOSURE.search(title):     # 'Closure of Investigation': it ends for that country
        kind = "termination"
    if kind == "determination":
        outcome = determination_outcome(body)
        stage = ("ended" if outcome == "negative" else "passed" if phase == "final" else "proposal")
        rule = f"itc.{phase}_determination_{outcome}"
    else:
        stage = {"institution": "proposal", "termination": "ended"}.get(kind, "procedural")
        rule = f"itc.{kind}"
    return {"instrument": "adcvd", "stage": stage, "role": "join_only", "rule": "in.itc_adcvd", "stage_rule": rule,
            "phase": phase}


_CBP_TRADE = re.compile(r"Section\s+(?:232|301|122|338|201)|IEEPA|Reciprocal|De\s+Minimis|Additional\s+Duties|"
                        r"Antidumping|Countervailing|Tariff", re.I)


def cbp(doc: dict, body: str) -> dict:
    title = doc.get("title") or ""
    if not _CBP_TRADE.search(" ".join(filter(None, [title, doc.get("abstract")]))):
        return {"instrument": None, "stage": None, "role": None, "rule": "out.cbp"}
    auth, _ = tx.authorities(body or title)
    kind = doc.get("type") or ""
    stage = "passed" if kind == "Rule" else "proposal" if kind == "Proposed Rule" else "procedural"
    return {"instrument": auth[0] if auth else None, "instruments": auth, "stage": stage, "role": "join_only",
            "rule": "in.cbp_trade", "stage_rule": f"stage.cbp_{kind.lower().replace(' ', '_') or 'notice'}"}


def wants_text(doc: dict, source: str) -> bool:
    """Is a Federal Register document worth its body? Decided on metadata alone, before the body exists."""
    title = doc.get("title") or ""
    if source == "president":
        return presidential_wanted(doc.get("subtype"), title)
    if source == "ustr":
        return (parse.scope(doc, term_hit=False)[0] or bool(re.search(r"301", title)) or bool(_USTR_201.search(title))
                or bool(_USTR_301_SUBJECT.search(title)))
    if source == "bis":
        return bis(doc)["instrument"] is not None
    if source == "ita":
        return ita_title(doc) and bool(re.search(_ITA_ANY_STEP, (doc.get("title") or "").rsplit(":", 1)[-1]))
    if source == "itc":
        return itc_wanted(doc)
    if source == "cbp":
        return bool(_CBP_TRADE.search(" ".join(filter(None, [title, doc.get("abstract")]))))
    return False


def fr(doc: dict, source: str, body: str) -> dict:
    if source == "president":
        return presidential(doc.get("subtype"), doc.get("title") or "", body)
    if source == "ustr":
        return ustr(doc, body)
    if source == "bis":
        return bis(doc)
    if source == "ita":
        return ita(doc, body)
    if source == "itc":
        return itc(doc, body)
    if source == "cbp":
        return cbp(doc, body)
    return {"instrument": None, "stage": None, "role": None, "rule": "out.source"}


# ---------------------------------------------------------------- USTR press releases

# A release is read only when its headline announces a step in a Section 301 investigation or action. Reactions
# ("American Farmers Applaud ..."), statements, readouts and hearing reminders are not steps.
_RELEASE_301 = re.compile(r"\bSection\s+301\b", re.I)
_RELEASE_OUT = re.compile(r"Special\s+301|\bApplauds?\b|\bPraises?\b|\bStatements?\b|\bOp-Ed\b|\bLetter\b|\bReadout\b|"
                          r"\bHearings?\b|\bRemarks\b", re.I)
# the kinds of step a headline names, in the stage vocabulary of the Section 301 notices (stages.py)
_RELEASE_KINDS = [
    ("initiated", re.compile(r"\bInitiat(?:es|ed|ion)\b|\bAnnounces\s+Section\s+301\s+Investigations?\b|\bLaunches\b", re.I)),
    ("final", re.compile(r"\bSection\s+301\s+Actions?\s+on\b|\bTakes\s+Action\b", re.I)),
    ("modified", re.compile(r"\bModifies\b|\bSuspension\s+of\s+Action\b|\bSuspends\b", re.I)),
    ("determination", re.compile(r"\bDeterminations?\b|\bFindings\b", re.I)),
    # a request for comments is a proposal only when it is about an action ("... Comment Docket on Suspension of
    # Action"); comments on which exclusions to extend are not a step
    ("proposed", re.compile(r"\bPropos(?:es|ed)\b|\bComment\s+(?:Docket|Process)\b.*\b(?:Actions?|Modifications?)\b|"
                            r"\bPublic\s+Comment\b.*\bProposed\b", re.I)),
    ("extended", re.compile(r"\bExtends?\b.{0,40}\bExclusions?\b", re.I)),
]


def release_kinds(title: str) -> list[str]:
    return [k for k, rx in _RELEASE_KINDS if rx.search(title or "")]


def notice_kinds(title: str) -> list[str]:
    """The kinds of step a USTR Federal Register notice's title names, to match a release with (documents.tie_releases)."""
    kinds = [s for s, _ in stages.classify(title or "")]
    if _NOTICE_OF_ACTIONS.search(title or "") or _NOTICE_OF_IMPLEMENTATION.search(title or ""):
        kinds.append("final")
    return kinds


def ustr_release_wanted(title: str | None) -> bool:
    """Worth fetching the release's page: its headline announces a Section 301 step."""
    t = (title or "").replace("\u2019", "'")
    return bool(_RELEASE_301.search(t)) and not _RELEASE_OUT.search(t) and bool(release_kinds(t))


def ustr_release(title: str) -> dict:
    """A USTR press release. In scope when its headline announces a step in a Section 301 investigation. Only the
    announcement of a new investigation may start a measure (`root`); any other step joins the measure of the notice
    it announces, or the investigation it names, and otherwise stays unattached (`join_only`). Until the notice is
    out, its stage is the lowest its headline supports: a release that both modifies and proposes is a proposal."""
    if not ustr_release_wanted(title):
        return {"instrument": None, "stage": None, "role": None, "rule": "out.ustr_release", "kinds": []}
    kinds = release_kinds(title.replace("\u2019", "'"))
    if "initiated" in kinds:
        stage, role = "proposal", "root"
    elif "extended" in kinds:
        stage, role = "procedural", "join_only"
    elif "determination" in kinds or "proposed" in kinds:
        stage, role = "proposal", "join_only"
    else:
        stage, role = "passed", "join_only"
    return {"instrument": "s301", "stage": stage, "role": role, "rule": "in.ustr_release",
            "stage_rule": "release." + "+".join(kinds), "kinds": kinds}


# Words that say which step a Section 301 document is, not what it is about
_SUBJECT_GENERIC = frozenset(
    "section 301 investigation investigations initiation initiates initiate initiated announces announce ustr notice "
    "action actions determination determinations request requests comments comment public hearing hearings proposed "
    "proposes proposal certain regarding relating related concerning pursuant united states trade representative "
    "makes seeks opens invites takes process docket further aspects modification modifications modifies modify "
    "extends extend extension extensions exclusion exclusions product products acts policies practices act policy "
    "practice of the and in on to for a an into its with from s whether particular warrant implementation "
    "findings finding suspension suspending".split())


def subject_words(title: str | None) -> frozenset[str]:
    """What a Section 301 title is about: its words without the ones that name the step ('Notice of Determination',
    'USTR Announces Initiation of'), plurals folded. Country names stay: they are part of the subject."""
    t = (title or "").lower().replace("\u2019", "'").replace("'s", " ")
    return frozenset(stem(w) for w in _WORD.findall(t) if w not in _SUBJECT_GENERIC and not w.isdigit() and len(w) > 1)


# ---------------------------------------------------------------- CBP messages

_CSMS_TRADE = re.compile(r"Section\s+(?:232|301|122|338|201)|IEEPA|Reciprocal|Additional\s+Dut|Proclamation|"
                         r"Executive\s+Order|Antidumping|Countervailing|AD/CVD|De\s+Minimis|Surcharge|Tariff|"
                         r"9903\.\d\d", re.I)
_CSMS_TITLE_INSTRUMENT = [("s232", re.compile(r"Section\s+232", re.I)), ("s301", re.compile(r"Section\s+301", re.I)),
                          ("s338", re.compile(r"Section\s+338", re.I)), ("s122", re.compile(r"Section\s+122", re.I)),
                          ("s201", re.compile(r"Section\s+201|Safeguard", re.I)),
                          ("ieepa", re.compile(r"IEEPA|Reciprocal", re.I)),
                          ("adcvd", re.compile(r"Antidumping|Countervailing|AD/CVD", re.I))]


def csms(title: str, body: str) -> dict:
    """A CSMS message about duties is an implementation document (stage in_force): it never starts a measure."""
    if not _CSMS_TRADE.search(title) and not re.search(r"9903\.\d\d\.\d\d", body):
        return {"instrument": None, "stage": None, "role": None, "rule": "out.csms"}
    inst = next((k for k, rx in _CSMS_TITLE_INSTRUMENT if rx.search(title)), None)
    rule = "in.csms_title"
    if inst is None:
        auth, _ = tx.authorities(body)
        inst, rule = (auth[0], "in.csms_text") if auth else (None, "in.csms_unknown_instrument")
    return {"instrument": inst, "stage": "in_force", "role": "join_only", "rule": rule, "stage_rule": "stage.csms"}

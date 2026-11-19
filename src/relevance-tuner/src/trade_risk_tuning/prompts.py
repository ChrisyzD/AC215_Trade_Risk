"""The teacher's instruction (the whole guideline) and the student's (a few lines): the point of tuning is that the
student answers like the teacher without reading the guideline on every call."""

from __future__ import annotations

from pathlib import Path

from trade_risk_tuning.events import render
from trade_risk_tuning.schema import Event, Profile

GUIDELINE_VERSION = "v2"
GUIDELINE = (Path(__file__).resolve().parents[2] / "GUIDELINE.md").read_text()

TEACHER_SYSTEM = f"""You decide whether one news event matters to one user of a trade-risk alert service, following \
this guideline exactly. Answer in JSON with relevance, urgency, touches and why.

{GUIDELINE}"""

STUDENT_SYSTEM = """Decide whether this trade event matters to this user. Answer in JSON:
relevance (direct, indirect or none), urgency (high, medium or low), touches (what of theirs it touches; empty if \
none) and why (one or two sentences to the user, at most 45 words; empty if none)."""

ROLE_WORDS = {"importer": "imports into", "exporter": "exports from", "both": "imports into and exports from"}


def render_profile(p: Profile) -> str:
    goods = "; ".join(f"{g.label} (HS {g.hs})" for g in p.goods) or "not stated"
    return (f"In their words: {p.text}\n"
            f"Read as: {p.role}; {ROLE_WORDS[p.role]} {p.home}; goods: {goods}; partner countries: "
            f"{', '.join(p.partners) or 'not stated'}")


def user_message(p: Profile, e: Event) -> str:
    return f"USER\n{render_profile(p)}\n\nEVENT\n{render(e)}"

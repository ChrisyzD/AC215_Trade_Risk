"""Stage rules: transparent keyword rules on the document title. Every rule that matches fires, and each fired rule
becomes a stage event that names it. No LLM, and the rules are not the judge: documents they cannot settle go to
the adjudication queue.

Stage vocabulary (PLAN.md section 3, plus four labels the documents needed; see README):

- ladder: initiated, proposed, determination, final, modified, terminated, withdrawn
- side stages, which never undo effectiveness: exclusion, extended
- other: petition, review, procedural, unclassified
- scheduled_effective: a date extracted from the text of a final or modified notice. Not verified.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    rule_id: str
    stage: str
    include: re.Pattern
    exclude: re.Pattern | None = None

    def fires(self, title: str) -> bool:
        return bool(self.include.search(title)) and not (self.exclude and self.exclude.search(title))


def _rx(p: str) -> re.Pattern:
    return re.compile(p, re.I)


_EXCL = r"Exclu|COVID"
RULES: list[Rule] = [
    Rule("terminated.title_termination", "terminated", _rx(r"\bTerminat")),
    Rule("withdrawn.title_withdrawal", "withdrawn", _rx(r"\bWithdraw"), _rx(_EXCL)),
    Rule("extended.title_exclusion_extension", "extended",
         _rx(r"Extension.{0,60}Exclusion|Exclusions?.{0,30}Extension|Extend.{0,40}Exclusion")),
    Rule("exclusion.title_exclusion", "exclusion", _rx(r"Exclu"),
         _rx(r"Extension.{0,60}Exclusion|Exclusions?.{0,30}Extension|Extend.{0,40}Exclusion")),
    Rule("exclusion.title_covid", "exclusion", _rx(r"COVID")),
    Rule("procedural.title_hearing", "procedural", _rx(r"^(?:Notice of )?(?:a )?Public Hearing|^Notice of Hearing")),
    Rule("procedural.title_comment_period", "procedural",
         _rx(r"Extension of (?:the )?(?:Public )?Comment Period|Extension of Time|Reschedul|Postpone.{0,30}Hearing"),
         _rx(_EXCL)),
    Rule("procedural.title_correction", "procedural", _rx(r"\bCorrection\b|\bCorrecting\b")),
    Rule("petition.title_petition", "petition", _rx(r"\bPetition")),
    Rule("initiated.title_initiation", "initiated", _rx(r"\bInitiation\b")),
    Rule("review.title_review_opening", "review", _rx(r"Four-Year Review|Review of Action"),
         _rx(r"Proposed|Modification|" + _EXCL)),
    Rule("proposed.title_proposed", "proposed", _rx(r"Proposed (?:Action|Determination|Modifications?)"),
         _rx(_EXCL)),
    Rule("proposed.title_request_comments_on_action", "proposed",
         _rx(r"Request for (?:Public )?Comments?.{0,80}\b(?:Action|Modifications?)\b"),
         _rx(r"Proposed|Four-Year Review|" + _EXCL)),
    Rule("determination.title_determination", "determination", _rx(r"(?<!Proposed )\bDeterminations?\b"),
         _rx(r"(?<!Proposed )Determination (?:and|of) Action|" + _EXCL)),
    Rule("final.title_notice_of_action", "final",
         _rx(r"Notice of Action\b|(?<!Proposed )Determination (?:and|of) Action|"
             r"^Action (?:Pursuant|in|Taken)"), _rx(_EXCL)),
    Rule("modified.title_modification", "modified", _rx(r"\bModifications?\b|\bModify"),
         _rx(r"Proposed|Request for|" + _EXCL)),
    # A suspension stops duties for a period; it is neither a termination nor a new action. Always queued.
    Rule("modified.title_suspension", "modified", _rx(r"^Suspension of Action"), _rx(_EXCL)),
    Rule("modified.title_revision_or_adjustment", "modified",
         _rx(r"Revision of (?:Section )?301 Action|Periodic Revision|Technical Adjustments?|Conforming Amendment|"
             r"Continuation|Increase|Technical Amendments|Conforming and Technical"),
         _rx(r"Proposed|Request for|" + _EXCL)),
]

LADDER = ["initiated", "proposed", "determination", "final", "modified", "terminated", "withdrawn"]
SIDE = ["exclusion", "extended"]
# Highest first: the primary stage of a document that fired several rules
PRECEDENCE = ["terminated", "withdrawn", "final", "modified", "determination", "proposed", "initiated", "petition",
              "review", "extended", "exclusion", "procedural", "unclassified"]
# Pairs of stages in one document that need a person: one notice acting on one tranche and proposing another
CONFLICTS = [{"final", "proposed"}, {"modified", "proposed"}, {"terminated", "final"}, {"terminated", "proposed"},
             {"terminated", "modified"}]


def classify(title: str) -> list[tuple[str, str]]:
    """All (stage, rule_id) pairs that fire on a title; [('unclassified', 'unclassified.no_rule')] if none."""
    fired = [(r.stage, r.rule_id) for r in RULES if r.fires(title or "")]
    return fired or [("unclassified", "unclassified.no_rule")]


def primary_stage(stages: list[str]) -> str:
    return min(stages, key=PRECEDENCE.index)


def conflicts(stages: list[str]) -> list[str]:
    s = set(stages)
    return ["+".join(sorted(c)) for c in CONFLICTS if c <= s]

"""v3_background_themes: v3_background with the article's GDELT GKG themes in the state as a structured field, and the
category question pointing at it. Everything else is v3_background's, so the paired difference between the two sets
is what the themes add.

`themes` is the list of GKG theme codes tagged on the full text (up to 20, without the actor, language, species and
party families, see jev_lab.inputs.themes). The headline is all Jev otherwise sees of the body.
"""

from typesafe_sdk import Choice

from trade_risk_processor.jev_lab.questions import v3_background as bg

NAME = "v3_background_themes"
AUTHOR = "Haolin"
DESCRIPTION = "v3_background + the GDELT themes as a structured state field that the category question refers to."
INPUTS = (*bg.INPUTS, "themes")

QUESTIONS = {
    "category": Choice(
        instructions={
            "question": bg.QUESTION,
            "context": "`title` and `url_words` are the article's headline and URL words. `themes` are the GDELT GKG "
                       "topic codes tagged on the article's full text, such as codes for trade, maritime transport, "
                       "armed conflict, natural disasters, markets or domestic politics. Read `themes` as evidence of "
                       "what the full text covers when the headline alone does not settle it.",
        },
        criteria=bg.CRITERIA,
    ),
    **{k: q for k, q in bg.QUESTIONS.items() if k != "category"},
}

score = bg.score
tags = bg.tags

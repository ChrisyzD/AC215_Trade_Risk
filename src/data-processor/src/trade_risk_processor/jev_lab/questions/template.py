"""Template: copy this file to questions/<your_name>_<idea>.py and edit it.

A question set is a plain module with five things:

  NAME         unique id, same as the file name
  AUTHOR       who wrote it
  DESCRIPTION  one line: what you are trying
  INPUTS       which article fields Jev sees (any of: title, source, url_words, locations, organizations, date,
               themes = the GDELT GKG theme codes as a list; refer to a field in a question as `themes`)
  QUESTIONS    the Jev questions (Choice / Noul / Score from typesafe_sdk), sent in ONE call per article; every
               question is evaluated independently of the others, so adding one never changes the rest
  score(a)     -> float in [0, 1]: how likely the article is relevant (policy or disruption). The lab picks the
               threshold on the tune week, so only the ORDER of scores matters, not their scale.
  tags(a)      optional -> dict of labels to check. Keys the lab scores automatically:
               "category" (policy / disruption / none, vs gold) and "sector" (vs gold products).

`a` is a dict of answers keyed by question name:
  Choice -> {"choice": str, "confidence": float, "probabilities": {option: p}}
  Noul   -> {"noul": p_true}
  Score  -> {"score": float, "confidence": float, "probabilities": {level: p}}

Criteria can be structured (docs.typesafe.ai/concepts/how-to-build-with-system-one): give every Choice option a dict
with the same fields, e.g. {"what": ..., "not_for": ..., "examples": [...]}, and a Noul `criteria=NoulCriteria(true=
{...}, false={...})`. Examples are kinds of story, never a named event or place. See v3_background.py and v3_gate.py.

Ideas to try: fewer questions, a single Noul, stricter "none" criteria, splitting disruption into sub-types,
dropping url_words or locations from INPUTS, scoring with a mean of probabilities instead of max (v2_mean).

Run:  uv run jev-lab run template      (from src/data-processor, with TYPESAFE_API_KEY set)
"""

from typesafe_sdk import Choice, Noul

NAME = "template"
AUTHOR = "your name"
DESCRIPTION = "Minimal example: one relevance Choice and one Noul."
INPUTS = ("title", "source", "url_words")

QUESTIONS = {
    "kind": Choice(
        instructions="Could this story change the cost, timing, legality or availability of goods traded across "
                     "borders? Which kind of story is it?",
        criteria={
            "policy": "A government trade measure by any country: tariffs, bans, quotas, export controls, "
                      "anti-dumping, trade deals or talks, trade-related sanctions.",
            "disruption": "An event that hits the flow of traded goods: port, canal or shipping-lane problems, "
                          "attacks on ships or energy plants, strikes, disasters, shortages, output halts.",
            "none": "Anything else: general markets and macro news, domestic news, sports, people-only sanctions.",
        },
    ),
    "affects_goods": Noul(instructions="This story could change the cost or availability of goods traded across borders."),
}


def score(a: dict) -> float:
    return max(1 - a["kind"]["probabilities"].get("none", 0.0), a["affects_goods"]["noul"])


def tags(a: dict) -> dict:
    return {"category": a["kind"]["choice"]}

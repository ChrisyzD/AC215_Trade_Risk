"""The blind reading of the stored links on the live feed (scripts/links_live_reading.py): the groups it draws, the
answers it refuses, the counts of its rule, and the first round's figures as tests/eval/links/README.md gives them."""

import importlib.util
import json
from pathlib import Path

API = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("links_live_reading", API / "scripts" / "links_live_reading.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

ROUND = API / "tests" / "eval" / "links" / "live" / "20261213"


def line(report: str, candidates: list[str], measures: list[str]) -> dict:
    return {"report": report, "outcome": "ok" if candidates else "none", "candidates": candidates,
            "measures": measures}


LINES = ([line(f"20261210000000-{i}", ["m1", "m2"], ["m1"]) for i in range(3)]
         + [line(f"20261211000000-{i}", ["m1"], []) for i in range(6)]
         + [line(f"20261212000000-{i}", [], []) for i in range(5)])
SHEET = [{"report": "20261210000000-0", "measure": "m1"}, {"report": "20261210000000-2", "measure": "m1"}]


def test_three_groups_that_do_not_overlap_and_the_same_draw_for_the_same_seed():
    key = S.draw(LINES, SHEET, 4, 3, seed=7)
    assert key["A"] == ["20261210000000-0", "20261210000000-2"]
    assert len(key["B"]) == 4 and all(k.startswith("20261211") for k in key["B"])       # asked, linked to nothing
    assert len(key["C"]) == 3 and all(k.startswith("20261212") for k in key["C"])       # never asked
    assert sorted(key["order"]) == sorted(key["A"] + key["B"] + key["C"])
    assert key["pool"] == {"linked": 3, "asked_none": 6, "no_candidate": 5, "reports": 14}
    assert key == S.draw(LINES, SHEET, 4, 3, seed=7)
    assert key["order"] != sorted(key["order"])           # shuffled: a labeller cannot tell the groups apart


def test_the_latest_answer_of_a_report_counts():
    later = LINES + [line("20261211000000-0", ["m1", "m2"], ["m2"])]       # asked again, linked this time
    key = S.draw(later, SHEET, 10, 0, seed=7)
    assert "20261211000000-0" not in key["B"] and key["pool"]["linked"] == 4


def package(tmp_path, answers: dict[str, dict]) -> tuple[Path, dict]:
    key = {"A": ["r1", "r2"], "B": ["r3", "r4", "r5"], "C": ["r6"],
           "pairs": [["r1", "m1"], ["r2", "m1"], ["r2", "m2"]],
           "candidates": {"r1": ["m1"], "r2": ["m1", "m2"], "r3": ["m1"], "r4": ["m1"], "r5": ["m1"], "r6": []},
           "answers": {"r1": ["m1"], "r2": ["m1", "m2"], "r3": [], "r4": [], "r5": [], "r6": []},
           "measure_ids": ["m1", "m2", "m3"]}
    ids = [f"live-r{i}" for i in range(1, 7)]
    (tmp_path / "out").mkdir()
    (tmp_path / "batches.json").write_text(json.dumps({"batches": [{"batch": "b01", "storylines": ids}]}))
    (tmp_path / "out" / "b01.jsonl").write_text("\n".join(json.dumps(answers[i]) for i in ids if i in answers))
    return tmp_path, key


def answer(rid: str, measures: list[str], none=None, unsure=()) -> dict:
    return {"storyline": f"live-{rid}", "reports": {rid: measures}, "none": none, "unsure": list(unsure), "note": ""}


GOOD = {"live-r1": answer("r1", ["m1"]),
        "live-r2": answer("r2", ["m2", "m3"], unsure=["m2"]),             # m1 not listed; m3 the linker lacks
        "live-r3": answer("r3", [], "no_specific_measure"),
        "live-r4": answer("r4", ["m1"]),                                  # a candidate the model was shown: missed
        "live-r5": answer("r5", ["m3"]),                                  # a measure it was not shown: the shortlist
        "live-r6": answer("r6", [], "not_in_record")}


def test_the_counts_of_the_rule(tmp_path):
    work, key = package(tmp_path, GOOD)
    labels, problems = S.answers(work, key)
    assert problems == []
    got = S.tally(key, labels)
    assert got["A"] == {"pairs": 3, "right": 2, "wrong": 1, "right_unsure": 1, "wrong_unsure": 0,
                        "labeller_lists_more": 1, "meets_the_bar": False}
    assert got["B"] == {"reports": 3, "right": 1, "missed": 1, "outside": 1,
                        "none_reasons": {"no_specific_measure": 1}}
    assert got["C"] == {"reports": 1, "right": 1, "has_a_measure": 0, "none_reasons": {"not_in_record": 1}}


def test_nothing_is_scored_on_a_missing_or_malformed_answer(tmp_path):
    bad = {**GOOD, "live-r3": answer("r3", []),                           # empty with no reason
           "live-r4": answer("r4", ["m9"]),                               # an id the record does not hold
           "live-r5": answer("r5", ["m1"], "not_in_record")}              # a measure and a reason for none
    del bad["live-r6"]
    work, key = package(tmp_path, bad)
    _, problems = S.answers(work, key)
    assert len(problems) == 4
    assert any("no answer" in p for p in problems) and any("unknown measure ids ['m9']" in p for p in problems)


def test_the_days_are_said_as_the_labellers_read_them():
    assert S.days_said(["20261207194500-430", "20261213060000-135"]) == "7 to 13 December 2026"
    assert S.days_said(["20261128000000-1", "20261203000000-2"]) == "2026-11-28 to 2026-12-03"


def test_the_first_round_scores_as_the_readme_says():
    key = json.loads((ROUND / "key.json").read_text(encoding="utf-8"))
    labels, problems = S.answers(ROUND, key)
    assert problems == [] and len(labels) == 98
    got = S.tally(key, labels)
    assert (got["A"]["pairs"], got["A"]["right"], got["A"]["right_unsure"], got["A"]["wrong_unsure"]) == (40, 37, 9, 2)
    assert got["A"]["meets_the_bar"] and got["A"]["labeller_lists_more"] == 7
    assert (got["B"]["right"], got["B"]["missed"], got["B"]["outside"]) == (37, 0, 3)
    assert (got["C"]["right"], got["C"]["has_a_measure"]) == (20, 0)
    assert key["pool"] == {"linked": 70, "asked_none": 385, "no_candidate": 210, "reports": 665}

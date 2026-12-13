"""The blind reading of the news under a measure by what a row is (scripts/events_reading.py): when a slot is right,
what its rule counts, what a way is said to list, and the round's figures as tests/eval/links/README.md gives them."""

import importlib.util
import json
from pathlib import Path

import pytest

API = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("events_reading", API / "scripts" / "events_reading.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

ROUND = API / "tests" / "eval" / "links" / "events" / "20261213"


def label(measures: list[str], unsure=()) -> dict:
    return {"measures": measures, "none": None if measures else "no_specific_measure", "unsure": list(unsure),
            "note": ""}


KEY = {
    "aliases": {"s301-old": "s301-new"},
    "product": {"ad-1": "balloons", "cvd-1": "balloons", "ad-2": "glass"},
    "reports": {f"r{i}": {"about_us": i != 6} for i in range(1, 9)},
    "own_links": {"r1": ["m1"], "r2": [], "r3": ["m2"], "r4": ["s301-new"], "r5": ["ad-1"], "r6": [], "r7": [],
                  "r8": []},
    "drawn": {"before": [["m1", "r1"], ["m1", "r2"], ["m2", "r3"], ["m2", "r6"]],
              "now": [["m1", "r1"], ["m1", "r3"], ["m2", "r3"], ["m2", "r6"]],
              "tried": [["m1", "r1"], ["s301-new", "r4"], ["ad-1", "r5"], ["m2", "r3"]],
              "mates": [["m1", "r7"], ["m1", "r8"]]},
}
LABELS = {"r1": label(["m1"]), "r2": label(["m1"], unsure=["m1"]), "r3": label(["m9"]), "r4": label(["s301-old"]),
          "r5": label(["cvd-1"]), "r6": label([]), "r7": label(["m1"]), "r8": label([])}


def test_a_slot_is_right_by_the_measure_its_alias_or_a_case_on_the_same_product():
    assert S.right(KEY, LABELS, "m1", "r1")
    assert S.right(KEY, LABELS, "s301-new", "r4")              # the labeller wrote the id the record keeps as an alias
    assert S.right(KEY, LABELS, "ad-1", "r5")                  # the countervailing case on the same product
    assert not S.right(KEY, LABELS, "ad-2", "r5")              # a case on another product
    assert not S.right(KEY, LABELS, "m2", "r3") and not S.right(KEY, LABELS, "m2", "r6")


def test_the_rule_keeps_the_tried_way_only_above_both_others():
    out = S.tally(KEY, LABELS)
    assert [out[w]["share_right"] for w in S.WAYS] == [0.5, 0.25, 0.75]
    assert out["before"]["right_unsure"] == 1 and out["before"]["wrong_with_no_measure_at_all"] == 1
    assert out["now"]["wrong_not_a_us_policy_report"] == 1 and out["tried"]["measures"] == 4
    assert (out["before"]["links_itself"], out["before"]["links_itself_right"]) == (2, 1)      # r2, r6: for the group
    assert (out["tried"]["links_itself"], out["tried"]["links_itself_right"]) == (4, 3)
    assert out["rule"] == {"tried_above_before": True, "tried_above_now": True, "kept": True,
                           "mates_meet_the_bar": False}                # one of two event-mates right: under 0.80

    worse = dict(LABELS, r4=label([]), r5=label([]))               # the tried way now at 0.25: equal is not above
    out = S.tally(KEY, worse)
    assert out["tried"]["share_right"] == 0.25
    assert out["rule"]["tried_above_now"] is False and out["rule"]["kept"] is False


def test_a_recount_reads_only_the_labels_it_has():
    """A later state of the links: slots of reports no labeller read are counted apart, and the census's own slots
    are followed."""
    listed = [["m1", "r1"], ["s301-new", "r4"], ["m2", "r3"], ["m7", "r99"]]         # r99: never labelled
    by = {("m1", "r1"): "model", ("s301-new", "r4"): "model", ("m2", "r3"): "rules", ("m7", "r99"): "model"}
    out = S.relisted(KEY, LABELS, listed, by)
    assert (out["slots"], out["labelled"], out["right"], out["wrong"], out["not_labelled"]) == (4, 3, 2, 1, 1)
    assert out["share_right_of_labelled"] == 0.667 and out["by"] == {"model": 3, "rules": 1}
    assert out["census"] == {"slots": 4, "right": 3, "right_still_listed": 2, "right_gone": 1,       # ad-1, r5 gone
                             "wrong_still_listed": 1, "wrong_gone": 0}


def test_a_census_has_no_mates_and_its_rule_reads_the_three_ways():
    out = S.tally(KEY | {"drawn": KEY["drawn"] | {"mates": []}}, LABELS)
    assert out["mates"]["slots"] == 0 and out["mates"]["share_right"] is None
    assert out["rule"]["kept"] is True and out["rule"]["mates_meet_the_bar"] is False


def test_what_a_way_lists_is_said_by_its_groups():
    under = {"m1": [{"group": "g-big", "size": 900, "linked": 2, "listed": ["a", "b", "c"]},
                    {"group": "g1", "size": 4, "linked": 4, "listed": ["d"]}],
             "m2": [{"group": "g-big", "size": 900, "linked": 1, "listed": ["a", "b", "c"]}],
             "m3": [{"group": "g2", "size": 6, "linked": 3, "listed": ["e", "f"]}]}
    assert S.describe(under) == {"measures_with_news": 3, "rows_listed": 4, "slots": 9, "largest_group": 900,
                                 "measures_listing_the_largest_group": 2, "first_row_median_reports": 900,
                                 "first_row_median_reports_that_link": 2}


def test_rows_by_storyline_are_the_most_reported_first_and_list_the_newest_reports():
    """The page before the change: a storyline is listed under every measure one of its reports links to, and its
    newest reports are listed whether or not they link."""
    reps = [{"id": f"r{i}", "crawl_time": f"2026-12-0{i} 00:00:00+00:00"} for i in range(1, 7)]

    class Ev:
        def __init__(self, members): self.members = members

    class Lines:
        events = [Ev(reps[:4]), Ev(reps[4:])]
        lines = [[0], [1]]

        def summary(self, li): return {"id": f"sl-{li}"}

    class Link:
        def __init__(self, m, ids): self.measure_id, self.reports = m, ids

    class Official:
        @staticmethod
        def about_us(r): return True

        @staticmethod
        def link(rs, data, as_of):
            return [Link("m1", ["r1"])] if len(rs) == 4 else [Link("m1", ["r5", "r6"]), Link("m2", ["r6"])]

    under = S.storyline_rows(Lines(), {}, None, Official, lines=5, latest=3)
    assert [(x["group"], x["size"], x["linked"]) for x in under["m1"]] == [("sl-0", 4, 1), ("sl-1", 2, 2)]
    assert under["m1"][0]["listed"] == ["r4", "r3", "r2"]              # none of them is the report that links
    assert under["m2"] == [{"group": "sl-1", "size": 2, "linked": 1, "listed": ["r6", "r5"]}]


@pytest.mark.skipif(not (ROUND / "draw" / "score.json").exists(), reason="the round's files are not in this checkout")
def test_the_rounds_figures_are_those_of_its_keys_and_labels():
    """The round of 2026-12-13, counted again from its filed keys and labels: the README's tables."""
    key = json.loads((ROUND / "draw" / "key.json").read_text(encoding="utf-8"))
    filed = json.loads((ROUND / "draw" / "score.json").read_text(encoding="utf-8"))
    assert S.tally(key, filed["labels"]) == filed["score"]
    assert {w: len(p) for w, p in key["drawn"].items()} == {"before": 60, "now": 60, "tried": 60, "mates": 60}
    assert len(key["order"]) == 146 == len(filed["labels"])
    assert [filed["score"][w]["right"] for w in (*S.WAYS, "mates")] == [9, 5, 19, 0]

    census = json.loads((ROUND / "census" / "key.json").read_text(encoding="utf-8"))
    counted = json.loads((ROUND / "census" / "score.json").read_text(encoding="utf-8"))
    assert census["links"] == "stored, else rules" and census["drawn"]["mates"] == []
    assert S.tally(census, counted["labels"]) == counted["score"]
    assert {w: len(census["drawn"][w]) for w in S.WAYS} == {"before": 185, "now": 272, "tried": 177}
    assert len(census["order"]) == 120 and len(counted["labels"]) == 266          # every report read once
    assert set(filed["labels"]) <= set(counted["labels"])
    assert all(counted["labels"][k] == v for k, v in filed["labels"].items())     # the draw's labels as they were

    # the census's feed listed again once the linking job had answered every report (recount, after the score)
    again = json.loads((ROUND / "recount" / "links-20261213T2012Z.json").read_text(encoding="utf-8"))
    slots = [(s["measure"], s["report"]) for s in again["slots"]]
    recounted = S.relisted(census, counted["labels"], slots, {(s["measure"], s["report"]): s["by"] for s in again["slots"]})
    assert recounted == {k: v for k, v in again["recount"].items() if k in recounted}
    assert (recounted["slots"], recounted["by"], recounted["labelled"], recounted["right"]) == (98, {"model": 98}, 85, 80)
    assert recounted["census"]["right_gone"] == 11 and recounted["census"]["wrong_gone"] == 88

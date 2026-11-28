"""The storyline grouping scored against hand-made labels (scripts/storylines_eval.py, tests/eval/storylines/): the
metrics on small cases, and the score on the labelled set held as a floor, so a change to the rules that merges
different events or splits more than today fails here."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "storylines_eval.py"
spec = importlib.util.spec_from_file_location("storylines_eval", SCRIPT)
E = importlib.util.module_from_spec(spec)
spec.loader.exec_module(E)


def test_pairwise_and_bcubed_on_small_cases():
    gold = {"a": 1, "b": 1, "c": 1, "d": 2}
    same = E.pairwise(gold, gold)
    assert (same["precision"], same["recall"], same["f1"]) == (1.0, 1.0, 1.0) and E.bcubed(gold, gold)["f1"] == 1.0
    split = {"a": "x", "b": "y", "c": "z", "d": "w"}            # everything alone: nothing wrong, nothing found
    p = E.pairwise(split, gold)
    assert p["precision"] == 1.0 and p["recall"] == 0.0 and p["gold_pairs"] == 3
    b = E.bcubed(split, gold)
    assert b["precision"] == 1.0 and b["recall"] == pytest.approx((1 / 3 * 3 + 1) / 4)
    lump = dict.fromkeys(gold, "one")                           # everything together: all found, half of it wrong
    p = E.pairwise(lump, gold)
    assert p["recall"] == 1.0 and p["precision"] == pytest.approx(3 / 6)
    assert E.errors(lump, gold, {k: k for k in gold})["wrongly_merged"] == [("a", "d"), ("b", "d"), ("c", "d")]
    assert E.errors(split, gold, {k: k for k in gold})["wrongly_split"] == [("a", "b"), ("a", "c"), ("b", "c")]


def test_the_labels_cover_every_story_once():
    rows, gold = E.read(E.EVAL / "stories_20260901_0000_0145.jsonl"), E.read(E.EVAL / "gold_20260901_0000_0145.jsonl")
    assert [r["id"] for r in rows] == [g["id"] for g in gold] and len({g["id"] for g in gold}) == 81
    assert all(g["event"].startswith(g["storyline"] + "/") for g in gold)       # an event sits inside its storyline


def test_the_grouping_on_the_labelled_set():
    """Where the rules stand on 81 labelled stories (two hours of 1 September 2026): they almost never put different
    things together, and they split a lot. Precision is held high; recall is held at today's level, so it can only
    go up."""
    r = E.score(E.read(E.EVAL / "stories_20260901_0000_0145.jsonl"), E.read(E.EVAL / "gold_20260901_0000_0145.jsonl"))
    ev, sl = r["event"]["all"], r["storyline"]["all"]
    assert ev["pairwise"]["precision"] >= 0.95 and sl["pairwise"]["precision"] >= 0.95
    assert ev["pairwise"]["recall"] >= 0.25 and sl["pairwise"]["recall"] >= 0.14
    assert ev["bcubed"]["f1"] >= 0.79 and sl["bcubed"]["f1"] >= 0.67

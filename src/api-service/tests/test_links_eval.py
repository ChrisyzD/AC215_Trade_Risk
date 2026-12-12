"""The storyline linker scored against blind labels (scripts/links_eval.py, tests/eval/links/): the labellers' answers
are checked before they are written, batches keep the sets apart, and the score on the development sets (tune and dev
of the first round, dev2 of the second) is held as a floor, so a change to the rules that links worse fails here. The
test sets are not read here: each was scored once, by hand, when the linker was fixed."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "links_eval.py"
spec = importlib.util.spec_from_file_location("links_eval", SCRIPT)
E = importlib.util.module_from_spec(spec)
spec.loader.exec_module(E)

STORY = {"storyline": "sl-1", "set": "tune", "reports": [{"id": "r1"}, {"id": "r2"}]}


def test_an_answer_is_checked_before_it_is_frozen():
    ids = {"s338-a", "s338-b"}
    good = {"storyline": "sl-1", "reports": {"r1": ["s338-a"], "r2": []}, "none": None}
    assert E.check(good, STORY, ids) == []
    assert E.check({**good, "reports": {"r1": ["s338-a"]}}, STORY, ids)[0].startswith("report ids differ")
    assert E.check({**good, "reports": {"r1": ["s232-x"], "r2": []}}, STORY, ids) == ["unknown measure ids ['s232-x']"]
    empty = {"storyline": "sl-1", "reports": {"r1": [], "r2": []}}
    assert E.check({**empty, "none": None}, STORY, ids) == ["no measure and no reason: none=None"]
    assert E.check({**empty, "none": "not_in_record"}, STORY, ids) == []
    assert E.check({**good, "none": "not_in_record"}, STORY, ids) == ["measures listed and a none reason given"]


def test_batches_keep_the_sets_apart_and_hold_about_a_batch_of_reports():
    rows = [{"storyline": f"sl-{i}", "set": "tune" if i < 3 else "test", "reports": [{"id": "x"}] * n}
            for i, n in enumerate((60, 50, 200, 30, 40))]
    bs = E.batches(rows)
    assert [[s["storyline"] for s in b] for b in bs] == [["sl-0"], ["sl-1"], ["sl-2"], ["sl-3", "sl-4"]]
    assert all(len({s["set"] for s in b}) == 1 for b in bs)


def test_a_storyline_falls_in_the_stratum_of_its_weakest_link():
    from types import SimpleNamespace as H
    named, by_word, weak = H(x={"basis_named": 1.0}), H(x={"country": 1.0, "words_own": 1.2}), H(x={"country": 1.0, "rate": 0.5})
    assert E.stratum([]) == "unlinked" and E.stratum([named, H(x={"law": 1.0})]) == "named"
    assert E.stratum([named, by_word]) == "supported" and E.stratum([named, by_word, weak]) == "weak"
    assert sum(E.DRAW["test2"].values()) == 60 and set(E.RECORDS) == set(E.DRAW)


@pytest.mark.skipif(not (E.EVAL / "labels.jsonl").exists(), reason="no frozen labels")
def test_the_development_score_is_held_as_a_floor():
    r = E.score("tune,dev", None, False)["later"]      # 0.88 and 0.71 on 2026-12-02 and on 2026-12-05
    assert r["precision"] >= 0.82 and r["recall"] >= 0.66, r
    r = E.score("dev2", None, False)["later"]          # 0.94 and 0.86 on 2026-12-05 (0.88 and 0.86 before step 6)
    assert r["precision"] >= 0.88 and r["recall"] >= 0.80, r

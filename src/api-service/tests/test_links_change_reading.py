"""The blind reading of the links a change of the record moves (scripts/links_change_reading.py): its strata, its
draw, the counts of its rule, and the first round's figures as tests/eval/links/README.md gives them."""

import importlib.util
import json
from pathlib import Path

API = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("links_change_reading", API / "scripts" / "links_change_reading.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

FL, XC = S.FORCED_LABOR, S.EXCESS_CAPACITY
ROUND = API / "tests" / "eval" / "links" / "change" / "20261213-countries"


def test_a_report_falls_in_the_first_stratum_that_fits():
    assert S.stratum({("+", FL)}) == "forced_labor_come"
    assert S.stratum({("+", FL), ("+", XC)}) == "excess_capacity"
    assert S.stratum({("-", FL), ("+", XC)}) == "forced_labor_gone"
    assert S.stratum({("-", "export_control-rin-0694-aj98"), ("+", FL)}) == "export_control"
    assert S.stratum({("-", "s301-fr-2025-23912")}) == "other"
    assert S.stratum({("+", FL), ("-", "s301-fr-2025-23912")}) == "other"


def test_the_draw_takes_the_fixed_sizes_all_of_a_small_stratum_and_repeats_for_a_seed():
    gone = ([{"report": f"g{i:02d}", "measure": FL} for i in range(25)]
            + [{"report": f"o{i}", "measure": "s301-other"} for i in range(3)])
    come = [{"report": f"c{i:03d}", "measure": FL} for i in range(100)]
    ch = S.changes(gone, come)
    key = S.draw(ch, seed=7)
    assert key["strata"]["forced_labor_come"] == {"reports": 100, "drawn": 60}
    assert key["strata"]["forced_labor_gone"] == {"reports": 25, "drawn": 20}
    assert key["strata"]["other"] == {"reports": 3, "drawn": 3}                 # a census
    assert key["strata"]["export_control"] == {"reports": 0, "drawn": 0}
    assert sorted(key["order"]) == sorted(key["stratum"]) and len(key["order"]) == 83
    assert key == S.draw(ch, seed=7)
    assert key["order"] != sorted(key["order"])           # shuffled: a labeller cannot tell the strata apart


def label(measures: list[str], unsure=()) -> dict:
    return {"measures": measures, "none": None if measures else "no_specific_measure", "unsure": list(unsure),
            "note": ""}


KEY = {
    "strata": {"a": {"reports": 10, "drawn": 2}, "b": {"reports": 3, "drawn": 3}},        # a report of a weighs 5
    "stratum": {"r1": "a", "r2": "a", "r3": "b", "r4": "b", "r5": "b"},
    "links": {"r1": {"before": ["m1"], "after": ["m1", "m2"]}, "r2": {"before": ["m3"], "after": []},
              "r3": {"before": [], "after": ["m4"]}, "r4": {"before": ["m5"], "after": []},
              "r5": {"before": [], "after": ["m6"]}},
    "first_public": {**{f"m{i}": "2026-06-01T12:00:00+00:00" for i in range(1, 6)}, "m6": "2026-07-01T12:00:00+00:00"},
    "reports": {f"r{i}": {"title": "", "crawl_time": "2026-06-10 08:00:00+00:00"} for i in range(1, 6)},
}


def test_the_rule_counts_each_changed_link_by_the_label_and_weighs_a_report_by_its_stratum():
    labels = {"r1": label(["m1", "m2"], unsure=["m2"]),      # a link that came and is listed: better
              "r2": label(["m3"]),                             # a link that went and is listed: worse
              "r3": label([]),                                 # one that came and is not: worse
              "r4": label([]),                                 # one that went and is not: better
              "r5": label(["m6"])}                             # listed, but not public by the report's day: not wanted
    out = S.tally(KEY, labels)
    w, u = out["weighted"], out["unweighted"]
    assert (u["better"], u["worse"]) == (2, 3) and (w["better"], w["worse"]) == (6.0, 7.0)
    assert w["come"] == {"right_added": 5.0, "wrong_added": 2.0, "unsure": 5.0}
    assert w["gone"] == {"wrong_removed": 1.0, "right_removed": 5.0, "unsure": 0.0}
    assert (w["before"]["right"], w["before"]["wrong"], w["before"]["precision"]) == (10.0, 1.0, 0.909)
    assert (w["after"]["right"], w["after"]["wrong"], w["after"]["precision"]) == (10.0, 2.0, 0.833)
    assert u["listed_not_yet_public"] == 1 and w["after"]["missed"] == 5.0          # m3, which went
    assert out["strata"]["b"]["better"] == 1 and out["strata"]["b"]["worse"] == 2
    assert list(out["rule"].values()) == [False, False] and out["served"] is False

    labels["r2"] = label([])                                   # the link that went was wrong after all
    out = S.tally(KEY, labels)
    assert (out["weighted"]["better"], out["weighted"]["worse"]) == (11.0, 2.0)
    assert out["weighted"]["before"]["precision"] == 0.455 and out["weighted"]["after"]["precision"] == 0.833
    assert out["served"] is True


def test_the_time_a_measure_is_first_public_is_its_earliest_document():
    data = {"measures": [{"measure_id": "m1", "timeline": [
        {"source": "derived", "at": "2026-01-01T00:00:00+00:00"},
        {"source": "fr", "at": "2026-03-02T12:00:00+00:00"}, {"source": "ustr", "at": "2026-02-01T09:00:00+00:00"}]},
        {"measure_id": "m2", "timeline": []}]}
    assert S.first_public(data) == {"m1": "2026-02-01T09:00:00+00:00"}
    assert S.end_of_day("2026-06-10 08:00:00+00:00").isoformat() == "2026-06-10T23:59:59+00:00"


def test_the_first_round_as_the_readme_gives_it():
    key = json.loads((ROUND / "key.json").read_text(encoding="utf-8"))
    labels, problems = S.LIVE.answers(ROUND, key, prefix=S.PREFIX)
    assert problems == [] and len(labels) == 158
    out = S.tally(key, labels)
    assert out == json.loads((ROUND / "score.json").read_text(encoding="utf-8"))["score"]
    assert {s: (v["reports"], v["drawn"]) for s, v in key["strata"].items()} == {
        "export_control": (116, 30), "forced_labor_gone": (55, 20), "excess_capacity": (154, 30),
        "forced_labor_come": (791, 60), "other": (18, 18)}

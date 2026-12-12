"""The scoring of the reading experiment (scripts/reading_score.py) and the seal on the test documents
(scripts/reading_pilot.py). No archive and no model."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import reading_pilot as rp  # noqa: E402
import reading_score as rs  # noqa: E402
from test_reading_labels import TEXT, label  # noqa: E402


def test_a_reading_is_scored_in_a_labels_terms():
    lab = label()
    L = rs.of_label(lab, TEXT)
    kept = {"all_partners": {"value": False}, "countries": [{"country": "cn", "role": "subject"}],
            "goods": [{**lab["goods_lists"][0]}, {**lab["goods_lists"][1], "role": "exempt"}],
            "rates": [{"rate_percent": 25, "status": "sets"}, {"rate_percent": 10, "status": "mentions"}],
            "dates": [{"kind": "effective", "date": "2026-08-22"}, {"kind": "other", "date": "2026-09-08"}]}
    t = rs.tally(L, rs.of_reading(kept, TEXT))
    assert t["all_partners"] == (1, 0, 0) and t["subject"] == (1, 0, 0)
    assert t["covered"] == (0, 0, 2) and t["exempt"] == (4, 2, 0)        # six-digit codes; the zero-rate list as exempt
    assert t["rates"] == (1, 0, 1)                                       # the zero rate missed; a mentioned rate is not given
    assert t["dates"] == (1, 1, 1) and t["days"] == (2, 0, 0)            # the right day under another kind
    assert t["rates_status"] == (1, 0, 1)


def test_the_adoption_rule_needs_precision_and_ten_points_over_the_rules():
    reading = rs.table([{"rates": (19, 1, 1), "dates": (18, 2, 2), "subject": (10, 0, 5), "removed": (17, 3, 0),
                         "all_partners": (118, 2, 2)}])
    rules = rs.table([{"rates": (10, 0, 10), "dates": (5, 0, 15), "subject": (9, 0, 6), "removed": (1, 0, 19),
                       "all_partners": (106, 14, 14)}])
    assert reading["rates"]["precision"] == 0.95 and reading["rates"]["recall"] == 0.95
    rule = rs.adoption(reading, rules)
    assert rule["rates"]["meets"] is True                                # 0.95 is enough
    assert rule["dates"]["meets"] is True                                # precision 0.90: the bar for dates
    assert rule["removed"]["meets"] is False                             # precision 0.85
    assert rule["subject"]["meets"] is False                             # recall 0.667 against the rules' 0.6
    assert rule["all_partners"]["meets"] is True                         # exactly 10 points above the rules
    assert rule["covered"]["meets"] is False                             # nothing read
    worse = rs.adoption(rs.table([{"dates": (17, 3, 3)}]), rules)
    assert worse["dates"]["meets"] is False and worse["dates"]["precision_needed"] == 0.9


def test_a_test_document_or_its_twin_is_not_read_without_open_test(monkeypatch):
    monkeypatch.setattr(rp, "sample", lambda: [("fr:1", "dev", []), ("fr:2", "test", ["wh:2"])])
    assert rp.unsealed(["fr:1", "fr:9"], False) == ["fr:1", "fr:9"]
    for ids in (["fr:1", "fr:2"], ["wh:2"]):
        with pytest.raises(SystemExit):
            rp.unsealed(ids, False)
    assert rp.unsealed(["fr:2"], True) == ["fr:2"]

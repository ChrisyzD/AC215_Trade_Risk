from datetime import date

from trade_risk_forecaster import cutoff_probe as cp
from trade_risk_forecaster.cutoff_probe import Order


def _orders(block_month: int, n: int, year: int = 2025, start: int = 14000):
    return [Order(start + i, f"Title {year}-{block_month}-{i}", date(year, block_month, 1 + i)) for i in range(n)]


def test_trade_titles_are_dropped():
    assert cp.is_trade("Regulating Imports with a Reciprocal Tariff")
    assert cp.is_trade("Adjusting Imports of Steel Into the United States")
    assert cp.is_trade("Addressing Threats to the US by the Government of X (sanctions)")
    assert not cp.is_trade("Establishing the President's Council on Sports, Fitness, and Nutrition")


def test_blocks_pair_months():
    assert Order(1, "t", date(2025, 2, 9)).block == "2025-01"
    assert Order(1, "t", date(2025, 3, 1)).block == "2025-03"
    assert Order(1, "t", date(2025, 12, 31)).block == "2025-11"


def test_questions_use_same_block_distractors_and_skip_thin_blocks():
    orders = _orders(1, 6) + _orders(3, 3, start=15000)  # block 2025-03 has only 3 titles
    qs = cp.build_questions(orders, per_block=4, seed=1)
    assert {q.block for q in qs} == {"2025-01"} and len(qs) == 4
    for q in qs:
        options = [line[3:] for line in q.prompt.splitlines() if line[:3] in {"A. ", "B. ", "C. ", "D. "}]
        assert len(options) == 4 and all(o.startswith("Title 2025-1-") for o in options)
        assert options["ABCD".index(q.answer)] == f"Title 2025-1-{q.number - 14000}"


def test_questions_are_deterministic():
    orders = _orders(1, 8)
    assert cp.build_questions(orders, 5, seed=7) == cp.build_questions(orders, 5, seed=7)


def test_wilson_and_cutoff_rule():
    assert cp.wilson_lower(16, 16) > 0.75 and cp.wilson_lower(4, 16) < cp.CHANCE
    results = {"2024-11": (15, 16), "2025-01": (12, 16), "2025-03": (5, 16), "2025-05": (4, 16)}
    assert cp.measured_cutoff(results) == "2025-02"
    results["2025-09"] = (13, 16)  # a later block that clears wins: the model knows that period
    assert cp.measured_cutoff(results) == "2025-10"
    assert cp.measured_cutoff({"2025-01": (4, 16)}) is None


def test_window_start():
    assert cp.window_start("2025-01") == date(2025, 3, 1)
    assert cp.window_start("2025-12") == date(2026, 2, 1)
    assert cp.window_start("2025-11") == date(2026, 1, 1)


def test_parse_letter():
    assert cp.parse_letter('{"answer": "c"}') == "C"
    assert cp.parse_letter("The answer is B.") == "B"
    assert cp.parse_letter('{"answer": "E"}') is None

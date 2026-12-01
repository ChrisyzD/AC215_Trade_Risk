"""A thread's title: one report names its own place, not the strait as if the strait were hit."""
from trade_risk_api.v2.stories import topic

SHIP = {"category": "disruption", "chokepoint": "suez", "disruption_type": "shipping_attack",
        "place": "off Egypt's coast near Alexandria"}


def test_one_report_is_titled_by_its_place_with_the_route_it_is_near():
    assert topic([SHIP], single=True) == "Off Egypt's coast near Alexandria (near the Suez Canal route): attacks on shipping"


def test_a_thread_of_several_reports_is_titled_by_the_strait():
    assert topic([SHIP, SHIP]) == "Suez Canal: attacks on shipping"


def test_one_report_that_names_the_strait_keeps_the_strait():
    assert topic([{**SHIP, "place": "Suez Canal, northern entrance"}], single=True) == "Suez Canal: attacks on shipping"

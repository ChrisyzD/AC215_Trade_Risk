import itertools

import pytest
from factories import event, profile, version

from trade_risk_api import actions, matching
from trade_risk_api.models import HSCodeLabel
from trade_risk_api.vocab import ActionCode, ImpactChannel, InstrumentGroup, Direction, Stage, values


def ev(**over):
    return event("ev-x", [version(1, "2026-10-14", "passed", 0.8)], **over)


def test_importer_direct_match_on_hs():
    m = matching.match(profile(), ev())
    assert (m.relevance, m.side, m.product_match) == ("direct", "import", "hs")
    assert "United States is your home market" in m.reasons


def test_importer_indirect_on_supplier_export_rules():
    m = matching.match(profile(), ev(implementer="CN", affected_markets=["US"], instrument_group="export_barrier"))
    assert (m.relevance, m.side) == ("indirect", "import")


def test_no_match_outside_home_or_partners():
    assert matching.match(profile(), ev(implementer="GB")) is None
    assert matching.match(profile(), ev(affected_markets=["MX"])) is None


def test_other_partner_touches_other_market():
    p = profile(counterpart_countries=["VN"])
    assert matching.match(p, ev(affected_markets=["CN", "other"])) is not None
    assert matching.match(p, ev(affected_markets=["CN"])) is None


def test_exporter_direct_and_eu_member_partner():
    p = profile(role="exporter", home_market="US", counterpart_countries=["FR"])
    m = matching.match(p, ev(implementer="EU", affected_markets=["US"]))
    assert (m.relevance, m.side) == ("direct", "export")


def test_both_prefers_direct():
    p = profile(role="both", counterpart_countries=["CN"])
    m = matching.match(p, ev(implementer="US", affected_markets=["CN"], instrument_group="subsidy"))
    assert m.relevance == "direct"


def test_product_rules():
    p = profile()
    assert matching.match(p, ev(hs_codes=["8703"], sectors=["vehicles_parts"])) is None
    assert matching.match(p, ev(hs_codes=[], product_scope="all_products", sectors=["all_goods"])).product_match == "all_products"
    assert matching.match(p, ev(hs_codes=[], sectors=["metals"])).product_match == "sector"
    assert matching.match(p, ev(hs_codes=[], sectors=["agri_food"])) is None
    assert matching.match(p, ev(hs_codes=[], sectors=[])).product_match == "undetermined"
    no_codes = profile(hs_codes=[], sectors=[])
    assert matching.match(no_codes, ev()).product_match == "undetermined"


def test_rank_orders_by_score_then_recency():
    p = profile()
    strong = event("ev-a", [version(1, "2026-10-14", "in_force", 0.9, severity="high")])
    weak = event("ev-b", [version(1, "2026-10-15", "rumor", 0.1, severity="low")])
    tie = event("ev-c", [version(1, "2026-10-16", "in_force", 0.9, severity="high")])
    assert [e.event_id for e, _ in matching.rank(p, [weak, strong, tie])] == ["ev-c", "ev-a", "ev-b"]


def test_impact_rules_cover_every_instrument_and_use_the_vocab():
    allowed = set(values(ImpactChannel)) | {None}
    for side in ("import", "export"):
        assert set(actions.IMPACT_RULES[side]) == set(values(InstrumentGroup))
        assert set(actions.IMPACT_RULES[side].values()) <= allowed


@pytest.mark.parametrize("ig,direction,stage,side", list(itertools.product(
    values(InstrumentGroup), values(Direction), values(Stage), ("import", "export"))))
def test_action_library_covers_every_combination(ig, direction, stage, side):
    a = actions.suggested_action(ig, direction, stage, side, implementer="US", product_text="steel",
                                 expected_effective_date=None)
    assert a.code in values(ActionCode) and a.text and "{" not in a.text


def test_action_text_for_all_goods_and_odd_product_text():
    a = actions.suggested_action("import_barrier", "restrictive", "in_force", "import", implementer="US",
                                 product_text="Most imports from Thailand", product_scope="all_products")
    assert "your affected goods" in a.text and "Most imports" not in a.text
    b = actions.suggested_action("sps_tbt", "restrictive", "in_force", "import", implementer="EU",
                                 product_text="certain plantation commodities")
    assert "shipments of plantation commodities" in b.text


def test_action_examples():
    assert actions.action_code("import_barrier", "restrictive", "passed", "import") == "pull_forward_shipments"
    assert actions.action_code("trade_defence", "restrictive", "proposal", "import") == "file_comment_or_exemption"
    assert actions.action_code("export_barrier", "restrictive", "in_force", "import") == "qualify_second_source"
    assert actions.action_code("import_barrier", "liberalising", "passed", "import") == "review_pricing_and_quotes"
    assert actions.action_code("import_barrier", "restrictive", "rumor", "import") == "monitor"

"""Recall by lanes and direction (docs/matching/SPEC.md): the cases a trader would call, one per rule."""

from trade_risk_api.v2.matching import Good, Lane, Profile, chokepoints, recall

PLY = Good("plywood", ("4412",), "input")
FURN = Good("furniture", ("9403",))
DIESEL = Good("diesel", ("2710",))


def policy(**kw) -> dict:
    return {"category": "policy", "implementers": [], "affected": [], "instrument": "import_barrier",
            "direction": "restrictive", "hs_codes": [], "sectors": [], "products": "", **kw}


# a US furniture maker: buys plywood from China, sells furniture at home and to Canada
MAKER = Profile(home="US", lanes=[Lane(PLY, "CN", "US", "buy"), Lane(FURN, None, "US", "compete"),
                                  Lane(FURN, "US", "CA", "sell")])


def test_a_duty_on_what_you_buy_raises_your_cost():
    h = recall(MAKER, policy(implementers=["US"], affected=["CN"], hs_codes=["441231"]))
    assert (h.relevance, h.channel, h.sign, h.goods) == ("direct", "landed_cost", "cost_up", "hs4")


def test_countries_alone_are_not_enough():
    assert recall(MAKER, policy(implementers=["US"], affected=["CN"], hs_codes=["8542"], sectors=["electronics_semis"])) is None


def test_the_supplier_country_restricting_exports_cuts_supply():
    h = recall(MAKER, policy(implementers=["CN"], affected=["ALL"], instrument="export_barrier", products="plywood"))
    assert (h.relevance, h.channel) == ("direct", "supply")


def test_a_duty_on_rival_imports_protects_a_home_producer():
    h = recall(MAKER, policy(implementers=["US"], affected=["VN"], hs_codes=["9403"]))
    assert (h.channel, h.sign) == ("protection", "rivals_hit")


def test_the_market_you_sell_to_closing_is_market_access():
    h = recall(MAKER, policy(implementers=["CA"], affected=["US"], hs_codes=["9403"]))
    assert (h.relevance, h.channel, h.sign) == ("direct", "market_access", "harder_to_sell")


def test_a_duty_on_other_origins_is_indirect():
    h = recall(MAKER, policy(implementers=["US"], affected=["VN"], hs_codes=["4412"]))
    assert (h.relevance, h.channel) == ("indirect", "substitution")


def test_an_eu_measure_reaches_a_member_state():
    p = Profile(home="DE", lanes=[Lane(PLY, "CN", "DE", "buy")])
    assert recall(p, policy(implementers=["EU"], affected=["CN"], hs_codes=["4412"])).relevance == "direct"


def test_another_country_banning_exports_of_your_goods_is_indirect():
    p = Profile(home="CA", lanes=[Lane(DIESEL, "CA", "US", "sell")])
    h = recall(p, policy(implementers=["US"], affected=["ALL"], instrument="export_barrier", hs_codes=["2710"]))
    assert (h.relevance, h.channel) == ("indirect", "market_supply")


def test_a_chokepoint_counts_only_on_the_route_it_sits_on():
    assert "red_sea_bab_el_mandeb" in chokepoints("CN", "DE") and "hormuz" in chokepoints("AE", "MX")
    assert "hormuz" not in chokepoints("JP", "IT") and not chokepoints("US", "CA")
    s = {"category": "disruption", "chokepoint": "red_sea_bab_el_mandeb", "sectors": ["all_goods"]}
    assert recall(Profile("DE", [Lane(PLY, "CN", "DE", "buy")]), s).channel == "route"
    assert recall(Profile("US", [Lane(PLY, "CA", "US", "buy")]), s) is None


def test_a_trader_checks_timing_terms_and_other_origins_when_cost_goes_up():
    from trade_risk_api.v2 import playbook

    h = recall(MAKER, policy(implementers=["US"], affected=["CN"], hs_codes=["4412"]))
    q2 = {"question": "q2", "window_days": 56, "p": 0.8, "word": "Likely", "text": "Duties collected by 24 Jan 2027"}
    lines = playbook.actions(h, [q2], "proposal")
    text = " ".join(lines)
    assert 2 <= len(lines) <= 4 and "effective date" in text and "FOB" in text and "other than {CN}" in text
    assert "Map your open orders" in text      # duties likely within the window: act as if they will
    assert "unit cost" in text   # plywood is an input to their furniture
    slow = " ".join(playbook.actions(h, [{**q2, "p": 0.05, "word": "Very unlikely"}], "proposal"))
    assert "No need to move orders yet (very unlikely, 5%: duties collected by 24 Jan 2027)" in slow
    # a Q2 shown with no rate (too few past measures stood at its step: forecast.shown) times nothing; the next
    # window's rate does, and with none the advice is the stage's
    thin = {**q2, "p": None, "word": None, "enough": False}
    later = {**q2, "window_days": 84, "p": 0.05, "word": "Very unlikely", "text": "Duties collected by 21 Feb 2027"}
    assert "(very unlikely, 5%: duties collected by 21 Feb 2027)" in " ".join(playbook.actions(h, [thin, later], "proposal"))
    assert " ".join(playbook.actions(h, [thin, {**thin, "window_days": 84}], "proposal")) == " ".join(
        playbook.actions(h, None, "proposal"))


def test_a_reported_only_measure_gets_its_stage_and_no_timing():
    """PLAN_V2, step 1: only Q2 times the advice. A storyline with no official measure has Q1 at most, and Q1 is no
    longer read: the advice is the one for its stage, with no percentage and no date."""
    from trade_risk_api.v2 import playbook

    h = recall(MAKER, policy(implementers=["US"], affected=["CN"], hs_codes=["4412"]))
    q1 = {"question": "q1", "window_days": 30, "p": 0.05, "word": "Very unlikely",
          "text": "An official document within 30 days"}
    q3 = {"question": "q3_rate", "window_days": None, "p": 0.7, "word": "Likely", "text": "A rate lower than the announced 50%"}
    calm = " ".join(playbook.actions(h, [q1, {**q1, "window_days": 60, "p": 0.09}, q3], "proposal"))
    assert "No need to move orders yet (early stage)" in calm
    assert "%" not in calm and "official document within" not in calm and "Map your open orders" not in calm
    assert calm == " ".join(playbook.actions(h, None, "proposal"))            # the same as with no forecast at all


def test_an_unknown_stage_claims_no_stage():
    from trade_risk_api.v2 import playbook

    h = recall(MAKER, policy(implementers=["US"], affected=["CN"], hs_codes=["4412"]))
    text = " ".join(playbook.actions(h, None, None))
    assert "Early stage" not in text and "early stage" not in text and "No need to move orders yet" not in text
    cut = recall(MAKER, policy(implementers=["US"], affected=["CN"], hs_codes=["4412"], direction="liberalising"))
    assert "Early stage" not in " ".join(playbook.actions(cut, None, None))


def test_talks_that_may_go_either_way_do_not_promise_a_cut():
    from trade_risk_api.v2 import playbook

    h = recall(MAKER, policy(implementers=["US"], affected=["CN"], hs_codes=["4412"], direction=None))
    text = " ".join(playbook.actions(h, None, "proposal"))
    assert "Lower duty" not in text and "either way" in text

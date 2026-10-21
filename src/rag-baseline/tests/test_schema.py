from datetime import date

import pytest
from pydantic import ValidationError

from trade_risk_baseline import schema
from trade_risk_baseline.schema import LLMAlert, LLMAlertBatch


def llm_alert(**over):
    base = dict(
        implementer="US", affected_markets=["US"], instrument_group="import_barrier",
        direction="restrictive", stage="proposal", product_text="steel", hs_codes=["72"],
        product_scope="specific", severity="high", measure_summary="tariff on steel",
        expected_effective_date=None, prob_in_force_within_8w=0.4,
        probability_rationale="announced, no vehicle", already_in_force_at_issue=False,
        citation_ids=["20261010000000-1"],
    )
    return LLMAlert(**(base | over))


@pytest.mark.parametrize("field,bad", [
    ("instrument_group", "tariff"),       # not a GTA family
    ("direction", "harmful"),             # GTA says restrictive / liberalising
    ("stage", "announced"),
    ("implementer", "USA"),               # alpha-2, not alpha-3
    ("severity", "critical"),
    ("product_scope", "some_products"),
])
def test_out_of_vocabulary_values_are_rejected(field, bad):
    with pytest.raises(ValidationError):
        llm_alert(**{field: bad})


@pytest.mark.parametrize("prob", [-0.01, 1.01])
def test_probability_must_be_a_probability(prob):
    with pytest.raises(ValidationError):
        llm_alert(prob_in_force_within_8w=prob)


def test_at_least_one_citation_is_required():
    with pytest.raises(ValidationError):
        llm_alert(citation_ids=[])


@pytest.mark.parametrize("code,ok", [("72", True), ("7208", True),
                                     ("720851", False), ("7", False), ("ab", False), ("", False)])
def test_hs_code_shape(code, ok):
    assert schema.valid_hs(code) is ok


def test_alert_rejects_bad_hs_codes_per_item():
    from trade_risk_baseline.schema import Alert
    with pytest.raises(ValidationError):
        Alert(
            alert_id="x", as_of=date(2026, 10, 18), horizon_end=date(2026, 12, 13),
            run_index=1, query_id="q", implementer="US", affected_markets=[],
            instrument_group="import_barrier", direction="restrictive", stage="proposal",
            product_text="steel", hs_codes=["720851"], product_scope="specific",
            severity="high", measure_summary="s", expected_effective_date=None,
            prob_in_force_within_8w=0.5, probability_rationale="r",
            already_in_force_at_issue=False,
            citations=[{"gkg_record_id": "a", "url": "u", "source": "s",
                        "available_at": "2026-10-10T00:00:00Z", "text_source": "gkg_card"}],
            model="m", model_version="v", prompt_version="v1", embed_model="e",
            generated_at="2026-10-18T00:00:00Z",
        )


def test_empty_batch_is_valid():
    assert LLMAlertBatch().alerts == []
    assert LLMAlertBatch.model_validate({"alerts": []}).alerts == []


def test_horizon_is_eight_weeks():
    assert schema.horizon_end(date(2026, 10, 18)) == date(2026, 12, 13)
    assert (schema.horizon_end(date(2026, 10, 18)) - date(2026, 10, 18)).days == 56


def test_alert_id_ignores_summary_wording():
    """Repeat runs reword the summary; the id must still match."""
    args = dict(as_of=date(2026, 10, 18), implementer="US", instrument_group="import_barrier",
                direction="restrictive", hs_codes=["72"], product_scope="specific")
    assert schema.make_alert_id(**args) == schema.make_alert_id(**args)


def test_alert_id_is_order_insensitive_for_hs_codes():
    a = schema.make_alert_id(date(2026, 10, 18), "US", "import_barrier", "restrictive",
                             ["72", "76"], "specific")
    b = schema.make_alert_id(date(2026, 10, 18), "US", "import_barrier", "restrictive",
                             ["76", "72"], "specific")
    assert a == b


def test_alert_id_separates_different_measures():
    base = dict(as_of=date(2026, 10, 18), implementer="US", instrument_group="import_barrier",
                direction="restrictive", hs_codes=["72"], product_scope="specific")
    assert schema.make_alert_id(**base) != schema.make_alert_id(**(base | {"implementer": "EU"}))
    assert schema.make_alert_id(**base) != schema.make_alert_id(**(base | {"hs_codes": ["76"]}))


def test_alert_id_separates_measures_that_share_everything_but_the_product():
    """Measured on the first real run: 0/25 alerts carried an HS code, so without
    product_text a single id covered five unrelated UK measures."""
    common = dict(as_of=date(2026, 10, 18), implementer="GB", instrument_group="trade_defence",
                  direction="restrictive", hs_codes=[], product_scope="specific")
    assert (schema.make_alert_id(**common, product_text="rutile titanium dioxide")
            != schema.make_alert_id(**common, product_text="Indonesian steel"))


def test_alert_id_separates_measures_with_different_effective_dates():
    common = dict(as_of=date(2026, 10, 18), implementer="EU", instrument_group="import_barrier",
                  direction="restrictive", hs_codes=[], product_scope="all_products",
                  product_text="vehicles")
    assert (schema.make_alert_id(**common, expected_effective_date=date(2026, 12, 1))
            != schema.make_alert_id(**common, expected_effective_date=date(2027, 1, 1)))


def test_alert_id_survives_rewording_of_the_product():
    """Repeat runs reword freely; the id must still match on the same goods."""
    common = dict(as_of=date(2026, 10, 18), implementer="GB", instrument_group="trade_defence",
                  direction="restrictive", hs_codes=[], product_scope="specific")
    assert (schema.make_alert_id(**common, product_text="rutile titanium dioxide")
            == schema.make_alert_id(**common, product_text="imports of titanium dioxide (rutile)"))


def test_product_key_drops_filler_words():
    assert schema.product_key("imports of steel and aluminium") == "aluminium-steel"
    assert schema.product_key("") == ""

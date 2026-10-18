"""FIPS 10-4 (GKG) and ISO 3166-1 (alerts) collide on real codes. Pin every collision."""

import pytest

from trade_risk_baseline import vocab


@pytest.mark.parametrize("fips,iso", [
    ("UK", "GB"),   # GKG's United Kingdom
    ("GB", "GA"),   # GKG's GB is Gabon, not Britain
    ("AS", "AU"),   # Australia
    ("AU", "AT"),   # Austria, NOT Australia
    ("JA", "JP"),
    ("CH", "CN"),   # China
    ("SZ", "CH"),   # Switzerland
    ("RS", "RU"),
    ("KS", "KR"),
    ("TU", "TR"),
    ("SN", "SG"),   # Singapore
    ("SG", "SN"),   # Senegal -- exact inverse of the line above
    ("GM", "DE"),
    ("SP", "ES"),
    ("EI", "IE"),
    ("PO", "PT"),
    ("LO", "SK"),
    ("DA", "DK"),
])
def test_fips_to_iso2(fips, iso):
    assert vocab.FIPS_TO_ISO2[fips] == iso


@pytest.mark.parametrize("iso,fips", [
    ("GB", "UK"),
    ("AU", "AS"),
    ("AT", "AU"),
    ("CH", "SZ"),   # ISO Switzerland -> FIPS SZ, not CH
    ("CN", "CH"),
    ("SG", "SN"),
    ("SN", "SG"),
])
def test_iso2_to_fips(iso, fips):
    assert vocab.ISO2_TO_FIPS[iso] == fips


def test_maps_are_injective_and_mutually_inverse():
    assert len(set(vocab.FIPS_TO_ISO2.values())) == len(vocab.FIPS_TO_ISO2)
    assert len(vocab.ISO2_TO_FIPS) == len(vocab.FIPS_TO_ISO2)
    for fips, iso in vocab.FIPS_TO_ISO2.items():
        assert vocab.ISO2_TO_FIPS[iso] == fips


def test_eu_has_27_distinct_members():
    assert len(vocab.EU_MEMBER_FIPS) == 27
    isos = {vocab.FIPS_TO_ISO2[f] for f in vocab.EU_MEMBER_FIPS}
    assert len(isos) == 27, "every EU member must map to a distinct ISO code"


def test_gb_is_not_a_target_market():
    """Regression guard: CLAUDE.md once said 'GB = UK', which would pull in Gabon."""
    assert "GB" not in vocab.MARKET_FIPS
    assert "UK" in vocab.MARKET_FIPS


def test_market_fips_covers_every_target_market():
    for fips in ("US", "UK", "JA", "AS"):
        assert fips in vocab.MARKET_FIPS
    assert vocab.EU_MEMBER_FIPS <= vocab.MARKET_FIPS


def test_unmapped_code_is_other():
    assert vocab.fips_to_iso2("ZZ") == "other"


def test_iso3_covers_every_iso2_in_the_maps():
    for iso2 in vocab.ISO2_TO_FIPS:
        assert iso2 in vocab.ISO2_TO_ISO3, f"{iso2} has no ISO-3 for GTA settlement"


def test_vocabulary_shapes():
    assert vocab.values(vocab.Direction) == ("restrictive", "liberalising")
    assert vocab.values(vocab.Stage) == ("rumor", "proposal", "passed", "in_force")
    assert "sps_tbt" in vocab.values(vocab.InstrumentGroup)
    assert "EU" in vocab.values(vocab.Implementer)

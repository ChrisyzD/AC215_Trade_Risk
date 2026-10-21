"""Controlled vocabulary, and the country-code maps that keep GKG and GTA apart.

Single source of truth: the Literal aliases here are what ``schema.py`` validates against
*and* what Gemini receives as its ``response_schema``, so the two can never drift.

Two coding systems meet in this project and they collide on real codes:

* GDELT GKG locations are **FIPS 10-4** -- UK is the United Kingdom, GB is Gabon,
  AS is Australia, AU is Austria, CH is China.
* Alert fields are **ISO 3166-1 alpha-2** -- GB is the United Kingdom, AU is Australia,
  AT is Austria, CN is China, CH is Switzerland.

Every one of those pairs is a silent-wrong-answer bug if confused, so the maps below are
explicit and ``tests/test_vocab.py`` locks them down in both directions.
"""

from typing import Literal, get_args

# --- Alert vocabulary ------------------------------------------------------

Implementer = Literal[
    "US", "EU", "GB", "JP", "AU", "CN", "CA", "IN", "MX", "BR", "RU", "KR", "TR",
    "other", "unknown",
]

# GTA's seven instrument families (globaltradealert.org/coverage), plus sps_tbt for
# measures GTA does not record at all. Placeholder granularity: when GTA's full
# intervention-type list is adopted the mapping is one-to-many, not a schema change.
InstrumentGroup = Literal[
    "import_barrier",            # tariffs, TRQs, import quotas/bans/licensing, minimum import prices
    "export_barrier",            # export taxes, bans, quotas, licensing, export controls
    "trade_defence",             # anti-dumping, countervailing, safeguards
    "subsidy",
    "localisation_requirement",  # local content, procurement localisation
    "fdi_restriction",
    "export_promotion",
    "sps_tbt",                   # NOT in GTA's scope -- settles against WTO ePing instead
    "other",
    "unknown",
]

# GTA's "direction of change": green -> liberalising, amber + red -> restrictive.
Direction = Literal["restrictive", "liberalising"]

Stage = Literal["rumor", "proposal", "passed", "in_force"]

Severity = Literal["low", "medium", "high"]

ProductScope = Literal["specific", "all_products"]

TextSource = Literal["full_text", "gkg_card"]


def values(alias) -> tuple[str, ...]:
    """The allowed values of one of the Literal aliases above."""
    return get_args(alias)


# --- FIPS 10-4 (GKG) -> ISO 3166-1 alpha-2 (alerts) ------------------------
# Only the jurisdictions this project touches. Entries marked (!) differ from ISO.
FIPS_TO_ISO2: dict[str, str] = {
    "US": "US",
    "UK": "GB",  # (!) United Kingdom
    "GB": "GA",  # (!) Gabon
    "JA": "JP",  # (!) Japan
    "AS": "AU",  # (!) Australia
    "AU": "AT",  # (!) Austria
    "CH": "CN",  # (!) China
    "SZ": "CH",  # (!) Switzerland
    "CA": "CA",
    "IN": "IN",
    "MX": "MX",
    "BR": "BR",
    "RS": "RU",  # (!) Russia
    "KS": "KR",  # (!) South Korea
    "TU": "TR",  # (!) Turkey
    "TW": "TW",
    "ID": "ID",
    "MY": "MY",
    "TH": "TH",
    "VM": "VN",  # (!) Vietnam
    "SN": "SG",  # (!) Singapore
    "SG": "SN",  # (!) Senegal -- the exact inverse of the line above
    "NZ": "NZ",
    "NO": "NO",
    # EU-27
    "BE": "BE",
    "BU": "BG",  # (!) Bulgaria
    "HR": "HR",
    "CY": "CY",
    "EZ": "CZ",  # (!) Czechia
    "DA": "DK",  # (!) Denmark
    "EN": "EE",  # (!) Estonia
    "FI": "FI",
    "FR": "FR",
    "GM": "DE",  # (!) Germany
    "GR": "GR",
    "HU": "HU",
    "EI": "IE",  # (!) Ireland
    "IT": "IT",
    "LG": "LV",  # (!) Latvia
    "LH": "LT",  # (!) Lithuania
    "LU": "LU",
    "MT": "MT",
    "NL": "NL",
    "PL": "PL",
    "PO": "PT",  # (!) Portugal
    "RO": "RO",
    "LO": "SK",  # (!) Slovakia
    "SI": "SI",
    "SP": "ES",  # (!) Spain
    "SW": "SE",  # (!) Sweden
}

ISO2_TO_FIPS: dict[str, str] = {iso: fips for fips, iso in FIPS_TO_ISO2.items()}

# GTA keys its implementing jurisdiction on ISO-3, so settlement needs this.
# Not part of the alert schema -- one field, one fact.
ISO2_TO_ISO3: dict[str, str] = {
    "US": "USA", "GB": "GBR", "JP": "JPN", "AU": "AUS", "AT": "AUT", "CN": "CHN",
    "CH": "CHE", "CA": "CAN", "IN": "IND", "MX": "MEX", "BR": "BRA", "RU": "RUS",
    "KR": "KOR", "TR": "TUR", "TW": "TWN", "ID": "IDN", "MY": "MYS", "TH": "THA",
    "VN": "VNM", "SG": "SGP", "SN": "SEN", "NZ": "NZL", "NO": "NOR", "GA": "GAB",
    "BE": "BEL", "BG": "BGR", "HR": "HRV", "CY": "CYP", "CZ": "CZE", "DK": "DNK",
    "EE": "EST", "FI": "FIN", "FR": "FRA", "DE": "DEU", "GR": "GRC", "HU": "HUN",
    "IE": "IRL", "IT": "ITA", "LV": "LVA", "LT": "LTU", "LU": "LUX", "MT": "MLT",
    "NL": "NLD", "PL": "POL", "PT": "PRT", "RO": "ROU", "SK": "SVK", "SI": "SVN",
    "ES": "ESP", "SE": "SWE",
}

# The 27 EU member states, in FIPS, for filtering GKG locations. "EU" is not a FIPS
# country code, so an EU-level measure has to be matched through its member states.
EU_MEMBER_FIPS: frozenset[str] = frozenset({
    "AU", "BE", "BU", "HR", "CY", "EZ", "DA", "EN", "FI", "FR", "GM", "GR", "HU",
    "EI", "IT", "LG", "LH", "LU", "MT", "NL", "PL", "PO", "RO", "LO", "SI", "SP", "SW",
})

# Target markets US / EU / GB / JP / AU (ISO) expressed as GKG location codes.
# Note GB is absent and UK present -- that is the point.
MARKET_FIPS: frozenset[str] = frozenset({"US", "UK", "JA", "AS"}) | EU_MEMBER_FIPS


def fips_to_iso2(fips: str) -> str:
    """GKG location code -> alert country code. Unmapped codes come back as 'other'."""
    return FIPS_TO_ISO2.get(fips, "other")

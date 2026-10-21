"""Controlled vocabulary.

The first block is copied from ``rag-baseline/src/trade_risk_baseline/vocab.py`` (services are
separate uv packages and do not import each other). Keep the two in sync; ``tests/test_vocab.py``
pins the copied values. The second block is new for the app: profiles, impact channels,
alert triggers and the action library.
"""

from typing import Literal, get_args

# --- Copied from rag-baseline: alert fields -------------------------------------
Implementer = Literal[
    "US", "EU", "GB", "JP", "AU", "CN", "CA", "IN", "MX", "BR", "RU", "KR", "TR",
    "other", "unknown",
]
InstrumentGroup = Literal[
    "import_barrier", "export_barrier", "trade_defence", "subsidy",
    "localisation_requirement", "fdi_restriction", "export_promotion", "sps_tbt",
    "other", "unknown",
]
Direction = Literal["restrictive", "liberalising"]
Stage = Literal["rumor", "proposal", "passed", "in_force"]
Severity = Literal["low", "medium", "high"]
ProductScope = Literal["specific", "all_products"]
TextSource = Literal["full_text", "gkg_card"]

# --- New for the app ------------------------------------------------------------
Market = Literal["US", "EU", "GB", "JP", "AU"]
Role = Literal["importer", "exporter", "both"]

# How a measure hits the business. Change this one line to change the set; the rule
# table in actions.py is checked against it by a test.
ImpactChannel = Literal["landed_cost", "supply_access", "compliance", "market_access", "lead_time"]

# Product sectors, as in the Jev story tags (src/data-collector/dev/jev_v2_scope.py). Used
# to match an event that carries no HS codes, which today is every baseline alert.
Sector = Literal[
    "agri_food", "energy_fuel", "metals", "critical_minerals", "chemicals_plastics",
    "electronics_semis", "machinery", "vehicles_parts", "textiles_apparel",
    "toys_consumer_goods", "pharma_medical", "wood_furniture", "all_goods", "other",
]

Trigger = Literal[
    "new_late_stage",       # first seen already passed or in force
    "stage_advanced",
    "stage_reverted",
    "effective_date_near",  # takes effect within ALERT_EFFECTIVE_WITHIN_DAYS, newly so
    "probability_crossed",  # crossed ALERT_PROB_THRESHOLD upwards
]

ActionCode = Literal[
    "monitor", "check_landed_cost", "pull_forward_shipments", "qualify_second_source",
    "review_contracts", "file_comment_or_exemption", "check_compliance_docs",
    "review_pricing_and_quotes", "notify_customers",
]

ChangeKind = Literal[
    "new", "stage_advanced", "stage_reverted", "probability_changed",
    "effective_date_changed", "severity_changed", "unchanged",
]

SettlementOutcome = Literal["in_force", "not_in_force", "withdrawn", "unresolved"]
SettlementSource = Literal["gta", "eping", "official", "synthetic"]
ParseMethod = Literal["gemini", "rules", "rules_fallback"]


def values(alias) -> tuple[str, ...]:
    """The allowed values of one of the Literal aliases above."""
    return get_args(alias)


STAGE_ORDER: dict[str, int] = {s: i for i, s in enumerate(values(Stage))}
SEVERITY_ORDER: dict[str, int] = {s: i for i, s in enumerate(values(Severity))}

# --- Labels for people ---------------------------------------------------------------
LABELS: dict[str, dict[str, str]] = {
    "stage": {"rumor": "Rumor", "proposal": "Proposal", "passed": "Passed", "in_force": "In force"},
    "instrument_group": {
        "import_barrier": "Import barrier",
        "export_barrier": "Export barrier",
        "trade_defence": "Trade defence",
        "subsidy": "Subsidy",
        "localisation_requirement": "Localisation requirement",
        "fdi_restriction": "FDI restriction",
        "export_promotion": "Export promotion",
        "sps_tbt": "Product standard (SPS/TBT)",
        "other": "Other measure",
        "unknown": "Unknown",
    },
    "impact_channel": {
        "landed_cost": "Landed cost",
        "supply_access": "Supply access",
        "compliance": "Compliance",
        "market_access": "Market access",
        "lead_time": "Lead time",
    },
    "trigger": {
        "new_late_stage": "New, already passed or in force",
        "stage_advanced": "Stage advanced",
        "stage_reverted": "Stage reverted",
        "effective_date_near": "Takes effect soon",
        "probability_crossed": "Probability crossed 50%",
    },
    "sector": {
        "agri_food": "Agriculture and food",
        "energy_fuel": "Energy and fuel",
        "metals": "Metals",
        "critical_minerals": "Critical minerals",
        "chemicals_plastics": "Chemicals and plastics",
        "electronics_semis": "Electronics and semiconductors",
        "machinery": "Machinery",
        "vehicles_parts": "Vehicles and parts",
        "textiles_apparel": "Textiles, apparel and footwear",
        "toys_consumer_goods": "Toys and consumer goods",
        "pharma_medical": "Pharma and medical",
        "wood_furniture": "Wood and furniture",
        "all_goods": "All goods",
        "other": "Other",
    },
    "role": {"importer": "Importer", "exporter": "Exporter", "both": "Importer and exporter"},
    "country": {
        "US": "United States", "EU": "European Union", "GB": "United Kingdom", "JP": "Japan",
        "AU": "Australia", "CN": "China", "CA": "Canada", "IN": "India", "MX": "Mexico",
        "BR": "Brazil", "RU": "Russia", "KR": "South Korea", "TR": "Turkey",
        "other": "Other countries", "unknown": "Unknown",
    },
}

# EU member states (ISO-2). Profiles and filters collapse them to "EU", the implementer code.
EU_MEMBERS: frozenset[str] = frozenset({
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE",
    "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
})

# Country names and aliases -> code, for the rule-based parser and text search. Codes outside
# the Implementer list (e.g. VN) are kept on profiles but compare as "other" against events.
COUNTRY_NAMES: dict[str, str] = {
    "united states": "US", "usa": "US", "u.s.": "US", "america": "US", "american": "US",
    "european union": "EU", "europe": "EU", "eu": "EU", "european": "EU",
    "united kingdom": "GB", "uk": "GB", "britain": "GB", "british": "GB", "england": "GB",
    "japan": "JP", "japanese": "JP",
    "australia": "AU", "australian": "AU",
    "china": "CN", "chinese": "CN", "prc": "CN",
    "canada": "CA", "canadian": "CA",
    "india": "IN", "indian": "IN",
    "mexico": "MX", "mexican": "MX",
    "brazil": "BR", "brazilian": "BR",
    "russia": "RU", "russian": "RU",
    "south korea": "KR", "korea": "KR", "korean": "KR",
    "turkey": "TR", "turkiye": "TR", "turkish": "TR",
    "vietnam": "VN", "viet nam": "VN", "vietnamese": "VN",
    "indonesia": "ID", "indonesian": "ID",
    "thailand": "TH", "thai": "TH",
    "malaysia": "MY", "taiwan": "TW", "singapore": "SG", "new zealand": "NZ",
    "switzerland": "CH", "swiss": "CH", "norway": "NO",
    "germany": "EU", "german": "EU", "france": "EU", "french": "EU", "italy": "EU",
    "italian": "EU", "spain": "EU", "spanish": "EU", "netherlands": "EU", "dutch": "EU",
    "belgium": "EU", "poland": "EU", "polish": "EU", "sweden": "EU", "austria": "EU",
    "ireland": "EU", "portugal": "EU", "czechia": "EU", "denmark": "EU", "finland": "EU",
    "greece": "EU",
}

IMPLEMENTER_CODES: frozenset[str] = frozenset(values(Implementer))


def normalise_country(code: str) -> str:
    """ISO-2 or 'EU' in, the code events use out: EU members become 'EU'."""
    if code.strip().lower() in ("other", "unknown"):
        return code.strip().lower()
    c = code.strip().upper()
    if c in EU_MEMBERS:
        return "EU"
    return c


def as_implementer(code: str) -> str:
    """A profile country as it compares against event fields: unknown codes become 'other'."""
    c = normalise_country(code)
    return c if c in IMPLEMENTER_CODES else "other"

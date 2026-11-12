"""Layer 3's controlled vocabulary: the values Gemini may answer with, and the country codes normalise() accepts.

One place for every value, so the prompt modules (their response schemas) and layer3.py (validation, the output
table) cannot drift apart. The label fields keep layer1_eval/label.py's encoding (label, category, borderline_type),
so layer 3 compares directly with the relevance labels and with Jev's category. tests/test_layer3.py ties SECTORS and
the stages to layer 2's question set.
"""

LABELS = ("relevant", "borderline", "none")
CATEGORIES = ("policy", "disruption", "none")       # for a borderline article: the category it would have if counted
BORDERLINE_TYPES = (
    "price_no_event",                       # commodity, fuel or freight price news with no named supply event
    "summit_visit_investment_no_measure",   # summits, visits, talks, investment news with no named measure
    "commentary_no_measure",                # opinion, analysis, forecasts, statistics, intentions; no named measure
    "other",                                # genuinely ambiguous under the guideline
)

# Layer 2's 14 sectors (jev_lab/questions/v2_scope.py, question "sector")
SECTORS = ("agri_food", "energy_fuel", "metals", "critical_minerals", "chemicals_plastics", "electronics_semis",
           "machinery", "vehicles_parts", "textiles_apparel", "toys_consumer_goods", "pharma_medical",
           "wood_furniture", "all_goods", "other")

# Policy: GTA's instrument families plus sps_tbt (rag-baseline vocab.InstrumentGroup), and Jev's trade_agreement and
# sanctions, which GTA records under the families their measures belong to
INSTRUMENTS = ("import_barrier", "export_barrier", "trade_defence", "subsidy", "localisation_requirement",
               "fdi_restriction", "export_promotion", "sps_tbt", "trade_agreement", "sanctions", "other", "unknown")
DIRECTIONS = ("restrictive", "liberalising", "mixed", "unclear")
STAGES = ("rumor", "proposal", "passed", "in_force", "suspended_or_lifted", "unknown")   # Jev's stages + unknown
EVIDENCE = ("signal", "decision", "effect_report", "commentary")                        # Jev's evidence tag

# Disruption: only what the monitoring list needs
DISRUPTION_TYPES = ("shipping_attack", "route_or_port_closure", "congestion_delay", "strike", "natural_disaster",
                    "accident_fire_outage", "shortage", "output_or_export_halt", "other")
CHOKEPOINTS = ("hormuz", "red_sea_bab_el_mandeb", "suez", "panama", "malacca", "black_sea", "none", "other")
DISRUPTION_STATUSES = ("threatened", "ongoing", "resolved", "unknown")

# ISO 3166-1 alpha-2 (the 249 assigned codes) plus XK (Kosovo, user-assigned but in common use). Alert fields use ISO
# codes; GKG's FIPS codes never reach the model (the card gives place names)
ISO2 = frozenset("""
AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ
CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR
GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP
KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT
MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW
SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG
UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW XK
""".split())
EU = "EU"                                   # the European Union as one implementer or market
ALL = "ALL"                                 # affected: every trading partner
ISO_FIXES = {"UK": "GB", "EL": "GR"}        # common non-ISO spellings of ISO codes

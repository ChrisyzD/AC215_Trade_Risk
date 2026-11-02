"""The existing layer-1 rules and title handling, copied verbatim so they run on a frame with every GKG field.

Sources (tests/test_layer1_eval.py checks the copies are identical, so edit them there, not here):
  STRONG, WEAK, STRICT_KW, MARKET_RE, LOOSE_KW, has_theme    src/data-collector/dev/try_jev_vs_rules.py
  EXTRA_KW                                                 src/data-collector/dev/gold_tune.py
  CQIAO_THEMES, v2themes, the ours_rule / haolin / cqiao formulas   src/data-collector/dev/week2_sample.py
  SUFFIX, PREFIX, NON_ALNUM, clean_title, dedupe_key, looks_english  src/data-collector/dev/try_jev_all.py
  DISRUPTION_KW, disruption_kw                             jev_lab/inputs.py (= dev/jev_v2_scope.py)
"""

import html
import re

import pandas as pd

from trade_risk_processor.jev_lab.inputs import disruption_kw

STRONG = frozenset({
    "WB_776_TRADE_POLICY", "WB_775_TRADE_POLICY_AND_INTEGRATION",
    "WB_2575_TRADE_POLICY_AND_INVESTMENT_AGREEMENTS",
    "WB_2581_PREFERENTIAL_TRADE_AND_INVESTMENT_AGREEMENTS", "WB_778_NON_TARIFF_MEASURES",
    "WB_774_CUSTOMS_AND_BORDER_MANAGEMENT", "WB_957_GOVERNMENT_PROCUREMENT",
    "WB_2577_FREE_TRADE_AREAS", "EPU_CATS_TRADE_POLICY", "EPU_POLICY_WORLD_TRADE_ORGANIZATION",
    "ECON_DEVELOPMENTORGS_WORLD_TRADE_ORGANIZATION", "ECON_TRADE_DISPUTE", "ECON_FREETRADE",
})
WEAK = frozenset({
    "SANCTIONS", "ECON_SUBSIDIES", "WB_1948_SUBSIDIES", "WB_698_TRADE",
    "WB_772_TRADE_FACILITATION_AND_LOGISTICS", "WB_2601_TRADE_LINKAGES_SPILLOVERS_AND_CONNECTIVITY",
    "WB_780_TRADE_IN_SERVICES", "WB_2608_TRADE_IN_GOODS", "TAX_ECON_FREETRADEAGREEMENTS",
})
STRICT_KW = re.compile(
    r"(?i)\b(?:"
    r"tariffs?|anti-?dumping|anti-?subsidy|countervailing|safeguard measures?|"
    r"export controls?|export restrictions?|export bans?|export licen[cs]es?|"
    r"import bans?|import restrictions?|import licen[cs]es?|import dut(?:y|ies)|"
    r"import quotas?|tariff[- ]rate quotas?|customs dut(?:y|ies)|"
    r"trade remed(?:y|ies)|trade barriers?|trade sanctions?|trade deals?|"
    r"free trade agreements?|non[- ]tariff|rules of origin|de minimis|"
    r"section 232|section 301|section 201|entity list|carbon border|cbam|"
    r"wto|ustr|dumping duty|duties on"
    r")\b"
)
EU_FIPS = {"AU", "BE", "BU", "HR", "CY", "EZ", "DA", "EN", "FI", "FR", "GM", "GR", "HU", "EI",
           "IT", "LG", "LH", "LU", "MT", "NL", "PL", "PO", "RO", "LO", "SI", "SP", "SW"}
MARKET_RE = re.compile("#(?:" + "|".join(sorted({"US", "UK", "JA", "AS"} | EU_FIPS)) + ")#")
LOOSE_KW = re.compile(
    r"(?i)\b(?:tariffs?|exports?|imports?|exporters?|importers?|customs|dut(?:y|ies)|"
    r"quotas?|dumping|sanctions?|embargo|wto|ustr|"
    r"trade (?:deal|war|talks|pact|agreement|deficit|surplus|barriers?|polic(?:y|ies)|dispute))\b"
)
EXTRA_KW = re.compile(
    r"(?i)\b(?:(?:oil|diesel|gas|lng|energy|fuel|grain|steel|chip|mineral)s? deals?|"
    r"waivers?|embargo(?:es)?|section (?:122|201|232|301)|de minimis|"
    r"export controls?|rare earths?|trade (?:truce|negotiat\w+|envoy|representative))\b"
)
CQIAO_THEMES = frozenset({"WB_698_TRADE", "ECON_TRADE_DISPUTE", "EPU_CATS_TRADE_POLICY",
                          "WB_775_TRADE_POLICY_AND_INTEGRATION", "WB_772_TRADE_FACILITATION_AND_LOGISTICS",
                          "WB_2601_TRADE_LINKAGES_SPILLOVERS_AND_CONNECTIVITY", "WB_2290_OIL_AND_GAS_EXPORT",
                          "WB_167_PORTS", "SANCTIONS"})

# Trailing " - Site Name" / " | News Radio 830 KHVH" and leading "Exclusive-" / "UPDATE:" style tags
SUFFIX = re.compile(r"\s+[-|–—]\s+[^-|–—]{2,60}$")
PREFIX = re.compile(r"^(?:exclusive|update|updated|breaking|analysis|opinion|watch|video)\s*[-:]\s*", re.I)
NON_ALNUM = re.compile(r"[^a-z0-9]+")


def clean_title(t) -> str:
    return html.unescape(t).strip() if isinstance(t, str) else ""


def dedupe_key(t: str) -> str:
    t = PREFIX.sub("", SUFFIX.sub("", t))
    return NON_ALNUM.sub(" ", t.lower()).strip()


def looks_english(t: str) -> bool:
    letters = [c for c in t if c.isalpha()]
    return len(letters) >= 10 and sum(c.isascii() for c in letters) / len(letters) > 0.9


def has_theme(themes: pd.Series, wanted: frozenset) -> pd.Series:
    return themes.fillna("").str.split(";").map(lambda ts: any(t in wanted for t in ts))


def v2themes(s: pd.Series) -> pd.Series:
    return s.fillna("").map(lambda v: {t.split(",")[0] for t in v.split(";") if t})


COMPONENT_COLUMNS = ("title", "english", "DocumentIdentifier", "Themes", "V2Themes", "Locations")


def components(f: pd.DataFrame) -> pd.DataFrame:
    """The baseline rules on a frame (formulas from week2_sample.py), one boolean column each.

    coarse (what Jev was asked on) = ours_rule | cqiao | disruption_kw; haolin is the old strict rule, for reference.
    """
    t = f["title"].astype(object)
    contains = lambda rx: t.map(lambda s: bool(rx.search(s)))   # noqa: E731
    out = pd.DataFrame(index=f.index)
    out["ours_rule"] = f["english"].astype(bool) & (has_theme(f["Themes"], STRONG | WEAK) | contains(LOOSE_KW)
                                                    | contains(EXTRA_KW))
    out["cqiao"] = v2themes(f["V2Themes"]).map(lambda s: bool(s & CQIAO_THEMES)).astype(bool)
    out["disruption_kw"] = [disruption_kw(a, u) for a, u in zip(t, f["DocumentIdentifier"])]
    out["haolin"] = (has_theme(f["Themes"], STRONG) | contains(STRICT_KW)) \
        & f["Locations"].fillna("").astype(object).map(lambda s: bool(MARKET_RE.search(s)))
    return out.astype(bool)


def coarse(f: pd.DataFrame) -> pd.Series:
    c = components(f)
    return c["ours_rule"] | c["cqiao"] | c["disruption_kw"]

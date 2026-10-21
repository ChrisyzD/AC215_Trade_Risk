"""Rule-based impact channels and suggested actions (CLAUDE.md step 5: no free LLM text).

``side`` is which side of the user's trade the measure hits:
* ``import``: the user buys the goods the measure covers (an importer facing its home market's
  import rules, or its supplier country's export rules).
* ``export``: the user sells the goods (an exporter facing a destination's import rules, or its
  home market's export rules).
"""

import re
from datetime import date

from trade_risk_api.models import SuggestedAction
from trade_risk_api.vocab import LABELS

Side = str  # "import" | "export"

IMPORT_SIDE = frozenset({"import_barrier", "trade_defence", "sps_tbt", "localisation_requirement"})
EXPORT_SIDE = frozenset({"export_barrier", "export_promotion"})
EITHER_SIDE = frozenset({"subsidy", "fdi_restriction", "other", "unknown"})

# instrument_group -> channel, per side. None: not enough to say.
IMPACT_RULES: dict[str, dict[str, str | None]] = {
    "import": {
        "import_barrier": "landed_cost",
        "trade_defence": "landed_cost",
        "sps_tbt": "compliance",
        "localisation_requirement": "compliance",
        "export_barrier": "supply_access",
        "export_promotion": "landed_cost",
        "subsidy": "landed_cost",
        "fdi_restriction": None,
        "other": None,
        "unknown": None,
    },
    "export": {
        "import_barrier": "market_access",
        "trade_defence": "market_access",
        "sps_tbt": "compliance",
        "localisation_requirement": "market_access",
        "export_barrier": "lead_time",  # export licences add time before goods can ship
        "export_promotion": "market_access",
        "subsidy": "market_access",
        "fdi_restriction": "market_access",
        "other": None,
        "unknown": None,
    },
}


def impact_channel_for(instrument_group: str, side: Side = "import") -> str | None:
    return IMPACT_RULES[side][instrument_group]


def default_impact_channel(instrument_group: str) -> str | None:
    """The explorer has no user, so it shows the importer view, then the exporter view."""
    return impact_channel_for(instrument_group, "import") or impact_channel_for(instrument_group, "export")


def action_code(instrument_group: str, direction: str, stage: str, side: Side) -> str:
    """First matching rule wins. Covers every combination; tests check that."""
    ig = instrument_group
    if direction == "liberalising":
        if ig in IMPORT_SIDE:
            return "review_pricing_and_quotes" if side == "import" else "notify_customers"
        return "monitor"
    # restrictive
    if stage == "rumor":
        return "monitor"
    if stage == "proposal":
        if ig in IMPORT_SIDE:
            return "file_comment_or_exemption"
        if ig == "export_barrier" and side == "import":
            return "qualify_second_source"
        return "monitor"
    if stage == "passed":
        if side == "import":
            if ig == "import_barrier":
                return "pull_forward_shipments"
            if ig == "trade_defence":
                return "review_contracts"
            if ig in ("sps_tbt", "localisation_requirement"):
                return "check_compliance_docs"
            if ig == "export_barrier":
                return "qualify_second_source"
            return "monitor"
        if ig in ("import_barrier", "trade_defence"):
            return "notify_customers"
        if ig in ("sps_tbt", "localisation_requirement", "export_barrier"):
            return "check_compliance_docs"
        return "monitor"
    # in_force
    if side == "import":
        if ig in ("import_barrier", "trade_defence"):
            return "check_landed_cost"
        if ig in ("sps_tbt", "localisation_requirement"):
            return "check_compliance_docs"
        if ig == "export_barrier":
            return "qualify_second_source"
        return "monitor"
    if ig in ("import_barrier", "trade_defence"):
        return "review_pricing_and_quotes"
    if ig in ("sps_tbt", "localisation_requirement", "export_barrier"):
        return "check_compliance_docs"
    return "monitor"


TEMPLATES: dict[str, tuple[str, str]] = {
    "monitor": (
        "Monitor",
        "No action yet. We will alert you if this measure on {product} moves to the next stage.",
    ),
    "check_landed_cost": (
        "Check landed cost",
        "Recompute landed cost for {product} under the {implementer} measure, and check which open orders it hits.",
    ),
    "pull_forward_shipments": (
        "Pull forward shipments",
        "If you can, land {product} before {when}. Weigh the duty saved against the cost of extra inventory.",
    ),
    "qualify_second_source": (
        "Qualify a second source",
        "Supply of {product} from {implementer} may tighten. Line up an alternative supplier elsewhere.",
    ),
    "review_contracts": (
        "Review contracts",
        "Check who pays any new duty on {product} under your Incoterms and price clauses. Trade defence duties can reach goods already ordered.",
    ),
    "file_comment_or_exemption": (
        "Comment or request an exclusion",
        "This is still a proposal. Ask your customs broker or trade association whether {implementer} runs a comment period or exclusion process for {product}.",
    ),
    "check_compliance_docs": (
        "Check compliance documents",
        "Confirm that shipments of {product} meet the new {implementer} requirement and that suppliers can provide the paperwork.",
    ),
    "review_pricing_and_quotes": (
        "Review prices and quotes",
        "Costs for {product} are changing. Revisit supplier quotes and your own price list.",
    ),
    "notify_customers": (
        "Tell affected customers",
        "Buyers of {product} in {implementer} will see the change. Tell them early and agree who absorbs the cost.",
    ),
}


def _short(text: str, limit: int = 60) -> str:
    text = re.sub(r"^(certain|some)\s+", "", text.strip().rstrip("."), flags=re.I)
    first, _, rest = text.partition(" ")
    if first in ("Imports", "Most", "Goods", "All"):
        text = first.lower() + (" " + rest if rest else "")
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "…"


def suggested_action(
    instrument_group: str,
    direction: str,
    stage: str,
    side: Side,
    *,
    implementer: str,
    product_text: str,
    expected_effective_date: date | None = None,
    product_scope: str = "specific",
) -> SuggestedAction:
    code = action_code(instrument_group, direction, stage, side)
    title, template = TEMPLATES[code]
    when = expected_effective_date.strftime("%-d %B %Y") if expected_effective_date else "the measure takes effect"
    text = template.format(
        product="your affected goods" if product_scope == "all_products" else (_short(product_text) or "these goods"),
        implementer=LABELS["country"].get(implementer, implementer),
        when=when,
    )
    return SuggestedAction(code=code, title=title, text=text)

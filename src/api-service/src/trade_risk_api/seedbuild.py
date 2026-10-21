"""Build the committed demo seed (seed/events.jsonl) from one local baseline run.

What is real and what is not (also in seed/README.md):

* Real, from the baseline run: every measure field (implementer, affected markets, instrument,
  direction, product text, scope), the latest version (stage, severity, probability, rationale,
  summary, effective date) and all evidence (GKG record ids, URLs, sources, crawl times, titles).
* Derived by rule here: event grouping, titles, HS codes and sectors from product-text keywords,
  impact channels.
* Synthetic, flagged ``synthetic: true``: every earlier version, and the whole of the settled
  ``[DEMO]`` events that feed the report card. GTA links are always ``unlinked``.

Pure functions plus ``build()``; ``scripts/build_seed.py`` is the command-line wrapper.
"""

import hashlib
import html
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from trade_risk_api import actions, hs
from trade_risk_api.config import HORIZON_DAYS
from trade_risk_api.models import (
    Event,
    EventVersion,
    EvidenceItem,
    Provenance,
    Settlement,
    start_of_day,
)
from trade_risk_api.vocab import LABELS, SEVERITY_ORDER, STAGE_ORDER

BUILDER_VERSION = "seedbuild-1"
DEFAULT_BUILT_AT = datetime(2026, 10, 19, tzinfo=UTC)
SYNTHETIC_RATIONALE = "Synthetic earlier version for the demo; not a model judgment."

# --- Grouping: product_key's tokeniser from rag-baseline schema.py, plus a crude singulariser ---
_WORD = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset({
    "the", "a", "an", "of", "and", "or", "for", "on", "in", "to", "from", "with",
    "imports", "import", "exports", "export", "goods", "products", "product",
    # added here: filler words that made near-identical texts look different
    "certain", "including", "such", "other", "some",
})


def _singular(w: str) -> str:
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        return w[:-1]
    return w


def stems(product_text: str) -> frozenset[str]:
    words = (w for w in _WORD.findall(product_text.lower()) if w not in _STOPWORDS)
    return frozenset(_singular(w) for w in words)


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def same_measure(a: dict, b: dict, threshold: float = 0.5) -> bool:
    if (a["implementer"], a["instrument_group"], a["direction"]) != (
        b["implementer"], b["instrument_group"], b["direction"]
    ):
        return False
    ma, mb = set(a["affected_markets"]), set(b["affected_markets"])
    if ma and mb and not (ma & mb):
        return False
    return jaccard(stems(a["product_text"]), stems(b["product_text"])) >= threshold


def group_alerts(alerts: list[dict]) -> list[list[dict]]:
    """Union-find over pairs that describe the same measure. Groups keep input order."""
    parent = list(range(len(alerts)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(alerts)):
        for j in range(i + 1, len(alerts)):
            if same_measure(alerts[i], alerts[j]):
                parent[find(j)] = find(i)
    groups: dict[int, list[dict]] = {}
    for i, a in enumerate(alerts):
        groups.setdefault(find(i), []).append(a)
    return list(groups.values())


# --- Event fields -----------------------------------------------------------------------


def make_event_id(*parts: str) -> str:
    return "ev-" + hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:12]


def _short(text: str, limit: int = 70) -> str:
    text = text.strip().rstrip(".")
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"


TITLE_NOUN = {
    "import_barrier": "import barrier", "export_barrier": "export restriction",
    "trade_defence": "trade defence duties", "subsidy": "subsidy",
    "localisation_requirement": "local content rule", "fdi_restriction": "investment restriction",
    "export_promotion": "export promotion", "sps_tbt": "product rules", "other": "measure",
    "unknown": "measure",
}


def make_title(
    implementer: str,
    instrument_group: str,
    product_text: str,
    affected: list[str],
    direction: str = "restrictive",
    product_scope: str = "specific",
) -> str:
    """Deterministic title, e.g. "Australia: trade defence duties on aluminium windows from China"."""
    country = LABELS["country"].get(implementer, implementer)
    noun = TITLE_NOUN[instrument_group]
    if direction == "liberalising":
        noun = "eased " + noun
    if product_scope == "all_products":
        product = "all goods"
    else:
        product = re.sub(r"^(certain|some)\s+", "", product_text.strip(), flags=re.I)
        first, _, rest = product.partition(" ")
        if first in ("Imports", "Most", "All", "Goods", "Certain"):
            product = first.lower() + (" " + rest if rest else "")
        product = _short(product, 60)
    title = f"{country}: {noun} on {product}"
    named = [m for m in affected if m not in ("other", "unknown")]
    if named and len(named) <= 2 and len(affected) == len(named):
        joiner = " to " if instrument_group in ("export_barrier", "export_promotion") else " from "
        title += joiner + " and ".join(LABELS["country"].get(m, m) for m in named)
    return title


def derive_hs(product_text: str, model_codes: list[str], product_scope: str) -> tuple[list[str], str]:
    if model_codes:
        return sorted(set(model_codes)), "model"
    if product_scope == "all_products":
        return [], "none"
    codes = hs.codes_for_text(product_text)
    return codes, ("keywords" if codes else "none")


def evidence_from_citations(citations: list[dict], titles: dict[str, str]) -> list[EvidenceItem]:
    seen: dict[str, EvidenceItem] = {}
    for c in citations:
        if c["gkg_record_id"] in seen:
            continue
        seen[c["gkg_record_id"]] = EvidenceItem(
            gkg_record_id=c["gkg_record_id"],
            url=c["url"],
            source=c["source"],
            title=titles.get(c["gkg_record_id"]),
            available_at=c["available_at"],
            text_source=c["text_source"],
        )
    return sorted(seen.values(), key=lambda e: (e.available_at, e.gkg_record_id))


def visible_ids(evidence: list[EvidenceItem], as_of: date) -> list[str]:
    """Point in time, as in the baseline retriever: only sources crawled before the as-of date."""
    cut = start_of_day(as_of)
    return [e.gkg_record_id for e in evidence if e.available_at < cut]


# --- Versions ----------------------------------------------------------------------------


@dataclass
class _Step:
    as_of: date
    stage: str
    prob: float


def _synthetic_version(no: int, step: _Step, real: EventVersion, evidence: list[EvidenceItem]) -> EventVersion:
    late = step.stage in ("passed", "in_force")
    eff = real.expected_effective_date if late else None
    return EventVersion(
        version_no=no,
        as_of=step.as_of,
        horizon_end=step.as_of + timedelta(days=HORIZON_DAYS),
        stage=step.stage,
        severity=real.severity,
        prob_in_force_within_8w=round(step.prob, 2),
        probability_rationale=SYNTHETIC_RATIONALE,
        expected_effective_date=eff,
        already_in_force_at_issue=step.stage == "in_force",
        measure_summary=f"Synthetic earlier version for the demo. Stage then: {LABELS['stage'][step.stage].lower()}.",
        evidence_ids=visible_ids(evidence, step.as_of),
        synthetic=True,
    )


def history_steps(real: EventVersion, odd: bool) -> list[_Step]:
    """Earlier states for one real event (see module docstring). ``odd`` alternates the recipe
    so the demo week has new, changed and unchanged events."""
    r, p, s, eff = real.as_of, real.prob_in_force_within_8w, real.stage, real.expected_effective_date
    d = lambda n: r - timedelta(days=n)  # noqa: E731
    if s == "in_force":
        if eff and r - timedelta(days=60) <= eff < r:
            first = min(eff - timedelta(days=21), d(4))
            return [_Step(first, "passed", 0.80), _Step(eff, "in_force", 0.95)]
        return [] if odd else [_Step(d(28), "in_force", p)]
    if s == "passed":
        if odd:
            return [_Step(d(21), "proposal", max(0.05, p - 0.30)), _Step(d(4), "passed", p)]
        return [_Step(d(24), "proposal", max(0.05, p - 0.30)), _Step(d(12), "passed", p)]
    if s == "proposal":
        if odd:
            return [_Step(d(20), "rumor", p / 2)]
        return [_Step(d(30), "rumor", p / 2), _Step(d(10), "proposal", p)]
    return []  # rumor: first seen this week


# --- Real events -----------------------------------------------------------------------------


def event_from_group(group: list[dict], titles: dict[str, str], baseline_run: str, built_at: datetime) -> Event:
    rep = max(group, key=lambda a: (STAGE_ORDER[a["stage"]], len(a["citations"]), a["prob_in_force_within_8w"]))
    severity = max((a["severity"] for a in group), key=SEVERITY_ORDER.__getitem__)
    affected = list(dict.fromkeys(m for a in group for m in a["affected_markets"]))
    model_codes = sorted({c for a in group for c in a["hs_codes"]})
    codes, hs_source = derive_hs(rep["product_text"], model_codes, rep["product_scope"])
    sectors = ["all_goods"] if rep["product_scope"] == "all_products" else hs.sectors_for_codes(codes)
    evidence = evidence_from_citations([c for a in group for c in a["citations"]], titles)
    alert_ids = list(dict.fromkeys(a["alert_id"] for a in group))
    as_of = date.fromisoformat(rep["as_of"])

    event_id = make_event_id(
        rep["implementer"], rep["instrument_group"], rep["direction"], "-".join(sorted(stems(rep["product_text"])))
    )
    real = EventVersion(
        version_no=1,
        as_of=as_of,
        horizon_end=date.fromisoformat(rep["horizon_end"]),
        stage=rep["stage"],
        severity=severity,
        prob_in_force_within_8w=rep["prob_in_force_within_8w"],
        probability_rationale=rep["probability_rationale"],
        expected_effective_date=rep["expected_effective_date"],
        already_in_force_at_issue=rep["already_in_force_at_issue"],
        measure_summary=rep["measure_summary"],
        evidence_ids=visible_ids(evidence, as_of),
        source_alert_ids=alert_ids,
    )
    odd = int(event_id[-1], 16) % 2 == 1
    steps = history_steps(real, odd)
    versions = [_synthetic_version(i + 1, st, real, evidence) for i, st in enumerate(steps)]
    versions.append(real.model_copy(update={"version_no": len(versions) + 1}))

    return Event(
        event_id=event_id,
        title=make_title(rep["implementer"], rep["instrument_group"], rep["product_text"], affected,
                         rep["direction"], rep["product_scope"]),
        implementer=rep["implementer"],
        affected_markets=affected,
        instrument_group=rep["instrument_group"],
        direction=rep["direction"],
        product_text=rep["product_text"],
        hs_codes=codes,
        product_scope=rep["product_scope"],
        sectors=sectors,
        impact_channel=actions.default_impact_channel(rep["instrument_group"]),
        versions=versions,
        evidence=evidence,
        provenance=Provenance(
            kind="baseline",
            baseline_run=baseline_run,
            source_alert_ids=alert_ids,
            hs_source=hs_source,
            built_at=built_at,
            builder_version=BUILDER_VERSION,
        ),
    )


# --- Synthetic settled events (report card) --------------------------------------------------

# (key, implementer, affected, instrument, direction, product, severity,
#  [(as_of, stage, prob)], outcome, actual_effective_date)
SETTLED: list[tuple] = [
    ("us-solar", "US", ["CN", "other"], "import_barrier", "restrictive", "solar cells and modules", "high",
     [("2026-03-02", "rumor", 0.15), ("2026-03-30", "proposal", 0.55), ("2026-04-20", "passed", 0.90)],
     "in_force", "2026-05-15"),
    ("eu-wire-rod", "EU", ["CN"], "trade_defence", "restrictive", "steel wire rod", "medium",
     [("2026-02-09", "proposal", 0.35), ("2026-03-16", "proposal", 0.60), ("2026-04-06", "passed", 0.90)],
     "in_force", "2026-04-13"),
    ("gb-tiles", "GB", ["other"], "trade_defence", "restrictive", "ceramic tiles", "low",
     [("2026-04-06", "rumor", 0.10), ("2026-05-04", "proposal", 0.30)],
     "withdrawn", None),
    ("jp-chip-tools", "JP", ["CN"], "export_barrier", "restrictive", "semiconductor manufacturing equipment", "high",
     [("2026-03-09", "rumor", 0.25), ("2026-04-13", "proposal", 0.70)],
     "in_force", "2026-05-25"),
    ("au-produce", "AU", ["other"], "sps_tbt", "restrictive", "fresh fruit and vegetables", "low",
     [("2026-05-11", "proposal", 0.20)],
     "not_in_force", None),
    ("eu-biodiesel", "EU", ["CN", "other"], "trade_defence", "restrictive", "biodiesel", "medium",
     [("2026-05-18", "rumor", 0.05), ("2026-06-15", "proposal", 0.80)],
     "in_force", "2026-07-20"),
    ("us-copper", "US", ["other"], "import_barrier", "restrictive", "copper semi-finished products", "high",
     [("2026-06-08", "in_force", 0.97)],
     "in_force", "2026-06-01"),
    ("us-furniture", "US", ["CN", "other"], "import_barrier", "restrictive", "upholstered furniture and kitchen cabinets", "medium",
     [("2026-06-22", "rumor", 0.40), ("2026-07-13", "proposal", 0.50)],
     "not_in_force", None),
    ("eu-plywood", "EU", ["CN"], "trade_defence", "restrictive", "hardwood plywood", "low",
     [("2026-06-01", "proposal", 0.85)],
     "not_in_force", None),
]


def synthetic_settled_events(built_at: datetime) -> list[Event]:
    out: list[Event] = []
    for key, impl, affected, ig, direction, product, severity, steps, outcome, actual in SETTLED:
        event_id = make_event_id("demo", key)
        actual_d = date.fromisoformat(actual) if actual else None
        evidence: list[EvidenceItem] = []
        versions: list[EventVersion] = []
        for i, (as_of_s, stage, prob) in enumerate(steps, start=1):
            as_of = date.fromisoformat(as_of_s)
            ev = EvidenceItem(
                gkg_record_id=f"demo-{key}-{i}",
                url=f"https://example.invalid/demo/{key}/{i}",
                source="example.invalid",
                title=f"Demo source {i}: {product}",
                available_at=datetime.combine(as_of - timedelta(days=1), time(12), tzinfo=UTC),
                text_source="gkg_card",
                synthetic=True,
            )
            evidence.append(ev)
            in_force = stage == "in_force"
            versions.append(EventVersion(
                version_no=i,
                as_of=as_of,
                horizon_end=as_of + timedelta(days=HORIZON_DAYS),
                stage=stage,
                severity=severity,
                prob_in_force_within_8w=prob,
                probability_rationale="Synthetic demo warning for the report card.",
                expected_effective_date=actual_d if stage in ("passed", "in_force") else None,
                already_in_force_at_issue=in_force,
                measure_summary=f"[DEMO] {LABELS['stage'][stage]}: {product}.",
                evidence_ids=[e.gkg_record_id for e in evidence],
                synthetic=True,
            ))
        codes = hs.codes_for_text(product)
        out.append(Event(
            event_id=event_id,
            title="[DEMO] " + make_title(impl, ig, product, affected, direction),
            implementer=impl,
            affected_markets=affected,
            instrument_group=ig,
            direction=direction,
            product_text=product,
            hs_codes=codes,
            product_scope="specific",
            sectors=hs.sectors_for_codes(codes),
            impact_channel=actions.default_impact_channel(ig),
            versions=versions,
            evidence=evidence,
            settlement=Settlement(
                settled_at=versions[-1].horizon_end,
                outcome=outcome,
                actual_effective_date=actual_d,
                source="synthetic",
                note="Synthetic outcome for the demo report card. Real settlement uses GTA and ePing.",
            ),
            synthetic=True,
            provenance=Provenance(
                kind="synthetic", hs_source="keywords" if codes else "none",
                built_at=built_at, builder_version=BUILDER_VERSION,
            ),
        ))
    return out


# --- Build ------------------------------------------------------------------------------


def load_titles(candidates_path: Path | None, ids: set[str]) -> dict[str, str]:
    """Article titles from the baseline's candidates.parquet (dev-only dependency: pyarrow)."""
    if not candidates_path or not candidates_path.exists():
        return {}
    import pyarrow.parquet as pq

    table = pq.read_table(candidates_path, columns=["GKGRECORDID", "title"])
    out: dict[str, str] = {}
    for rid, title in zip(table.column("GKGRECORDID").to_pylist(), table.column("title").to_pylist()):
        if rid in ids and title:
            out[rid] = html.unescape(title).strip()
    return out


def build(
    alerts_path: Path,
    candidates_path: Path | None = None,
    built_at: datetime = DEFAULT_BUILT_AT,
) -> list[Event]:
    alerts = json.loads(alerts_path.read_text())
    if not alerts:
        raise ValueError(f"{alerts_path} holds no alerts")
    ids = {c["gkg_record_id"] for a in alerts for c in a["citations"]}
    titles = load_titles(candidates_path, ids)
    baseline_run = "/".join(alerts_path.parts[-3:])  # alerts/<as_of>/run<n>.json
    real = [event_from_group(g, titles, baseline_run, built_at) for g in group_alerts(alerts)]
    dupes = [k for k, n in Counter(e.event_id for e in real).items() if n > 1]
    if dupes:
        raise ValueError(f"event id collision: {dupes}")
    events = real + synthetic_settled_events(built_at)
    return sorted(events, key=lambda e: e.event_id)


def write_jsonl(events: list[Event], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for e in events:
            f.write(e.model_dump_json(exclude={"first_seen", "last_updated"}) + "\n")

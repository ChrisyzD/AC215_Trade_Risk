"""HTTP routes. ``create_app`` is the factory; uvicorn runs it with ``--factory`` (see cli.py)."""

from datetime import date
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware

from trade_risk_api import __version__, config, nl
from trade_risk_api.alerts import build_alerts
from trade_risk_api.brief import build_brief, meta_for
from trade_risk_api.hs import CHAPTERS
from trade_risk_api.models import (
    AlertList,
    Brief,
    Event,
    EventDetail,
    EventFilter,
    EventList,
    EventSummary,
    ParseRequest,
    Profile,
    ProfileCreate,
    ProfileDraft,
    ProfileUpdate,
    ReportCard,
    SearchRequest,
    SearchResult,
    TimelineItem,
    start_of_day,
)
from trade_risk_api.reportcard import build_report_card
from trade_risk_api.store import ProfileStore, Store
from trade_risk_api.vocab import (
    LABELS,
    ActionCode,
    Direction,
    ImpactChannel,
    Implementer,
    InstrumentGroup,
    ProductScope,
    Role,
    Sector,
    Severity,
    Stage,
    Trigger,
    values,
)
from trade_risk_api.actions import TEMPLATES
from trade_risk_api.v2 import router as v2_router
from trade_risk_api.v2 import routes as v2_routes

HS_QUERY = r"^\d{2}(\d{2})?$"


def detail_of(e: Event, as_of: date) -> EventDetail:
    timeline: list[TimelineItem] = [
        TimelineItem(at=x.available_at, kind="evidence", ref_id=x.gkg_record_id,
                     label=x.title or x.source, synthetic=x.synthetic)
        for x in e.evidence
    ]
    for v in e.versions:
        timeline.append(TimelineItem(
            at=start_of_day(v.as_of), kind="version", ref_id=f"v{v.version_no}",
            label=f"Version {v.version_no}: {LABELS['stage'][v.stage].lower()}, "
                  f"{round(v.prob_in_force_within_8w * 100)}% within 8 weeks",
            synthetic=v.synthetic,
        ))
    if e.settlement:
        s = e.settlement
        timeline.append(TimelineItem(
            at=start_of_day(s.settled_at), kind="settlement", ref_id="settlement",
            label=f"Settled: {s.outcome.replace('_', ' ')}", synthetic=s.source == "synthetic",
        ))
    timeline.sort(key=lambda t: (t.at, t.kind != "version"))
    return EventDetail(
        **EventSummary.of(e).model_dump(),
        versions=e.versions, evidence=e.evidence, gta=e.gta, settlement=e.settlement,
        provenance=e.provenance, timeline=timeline, as_of=as_of,
    )


def create_app(store: Store | None = None, profiles: ProfileStore | None = None) -> FastAPI:
    store = store or Store.from_jsonl(config.SEED_PATH)
    profiles = profiles or ProfileStore()

    app = FastAPI(
        title="Trade Risk Weekly API",
        version=__version__,
        description="Profiles, weekly briefs, alerts, the event explorer and the report card. "
                    "Every read takes an `as_of` date and sees only data available on that date.",
    )
    app.add_middleware(
        CORSMiddleware, allow_origins=config.ALLOWED_ORIGINS, allow_methods=["*"], allow_headers=["*"],
    )
    app.state.store = store
    app.state.profiles = profiles
    app.include_router(v2_router)  # the measure-centred app (v2/); loads seed/measures.json.gz on first use

    def as_of_or_default(as_of: date | None) -> date:
        return as_of or store.default_as_of()

    def profile_or_404(profile_id: str) -> Profile:
        p = profiles.get(profile_id)
        if p is None:
            raise HTTPException(404, f"No profile {profile_id}. Profiles live in memory and reset when the API restarts.")
        return p

    @app.get("/", include_in_schema=False)
    def root() -> dict:
        return {"name": "Trade Risk Weekly API", "version": __version__, "docs": "/docs"}

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        return {
            "status": "ok",
            "version": __version__,
            "seed": {"file": store.seed, **store.counts(), "loaded_at": store.loaded_at.isoformat()},
            "llm": "gemini" if config.gemini_backend() else "rules",
            "llm_backend": config.gemini_backend(),
            "llm_model": config.GEMINI_MODEL,
            "llm_model_versions": dict(nl.MODEL_VERSIONS),
            "database": "unused",
        }

    @app.get("/ready", tags=["meta"])
    def ready(response: Response) -> dict:
        """For the readiness probe: 200 once the live feed is read and grouped, 503 until then. The first call starts
        that (v2/live.py, Feed.warm). /health stays the liveness probe: it answers while the feed is being grouped."""
        if v2_routes.feed.warm():
            return {"status": "ready"}
        response.status_code = 503
        return {"status": "warming"}

    @app.get("/meta/vocab", tags=["meta"])
    def vocab() -> dict:
        return {
            "markets": list(config.MARKETS),
            "implementers": list(values(Implementer)),
            "instrument_groups": list(values(InstrumentGroup)),
            "directions": list(values(Direction)),
            "stages": list(values(Stage)),
            "severities": list(values(Severity)),
            "product_scopes": list(values(ProductScope)),
            "impact_channels": list(values(ImpactChannel)),
            "roles": list(values(Role)),
            "sectors": list(values(Sector)),
            "triggers": list(values(Trigger)),
            "action_codes": [{"code": c, "title": TEMPLATES[c][0]} for c in values(ActionCode)],
            "hs_chapters": CHAPTERS,
            "labels": LABELS,
            "default_as_of": store.default_as_of().isoformat(),
            "horizon_days": config.HORIZON_DAYS,
        }

    # --- Profiles -----------------------------------------------------------------------

    @app.post("/profiles/parse", response_model=ProfileDraft, tags=["profiles"])
    def parse_profile(body: ParseRequest) -> ProfileDraft:
        return nl.parse_profile(body.text)

    @app.post("/profiles", response_model=Profile, status_code=201, tags=["profiles"])
    def create_profile(body: ProfileCreate) -> Profile:
        return profiles.create(body)

    @app.get("/profiles/{profile_id}", response_model=Profile, tags=["profiles"])
    def get_profile(profile_id: str) -> Profile:
        return profile_or_404(profile_id)

    @app.patch("/profiles/{profile_id}", response_model=Profile, tags=["profiles"])
    def update_profile(profile_id: str, body: ProfileUpdate) -> Profile:
        profile_or_404(profile_id)
        return profiles.update(profile_id, body)

    @app.get("/profiles/{profile_id}/brief", response_model=Brief, tags=["profiles"])
    def brief(profile_id: str, as_of: date | None = None) -> Brief:
        return build_brief(store, profile_or_404(profile_id), as_of_or_default(as_of))

    @app.get("/profiles/{profile_id}/alerts", response_model=AlertList, tags=["profiles"])
    def alerts(profile_id: str, as_of: date | None = None, since: date | None = None) -> AlertList:
        return build_alerts(store, profile_or_404(profile_id), as_of_or_default(as_of), since)

    # --- Explorer -------------------------------------------------------------------------

    @app.get("/events", response_model=EventList, tags=["events"])
    def list_events(
        market: Implementer | None = None,
        implementer: Implementer | None = None,
        instrument_group: InstrumentGroup | None = None,
        stage: Stage | None = None,
        severity: Severity | None = None,
        direction: Direction | None = None,
        hs: str | None = Query(None, pattern=HS_QUERY, description="HS-2 or HS-4 prefix"),
        sector: Sector | None = None,
        q: str | None = Query(None, max_length=200),
        as_of: date | None = None,
        synthetic: bool | None = Query(None, description="true: only demo data; false: hide it"),
        sort: Literal["last_updated", "probability", "severity"] = "last_updated",
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
    ) -> EventList:
        t = as_of_or_default(as_of)
        f = EventFilter(market=market, implementer=implementer, instrument_group=instrument_group,
                        stage=stage, severity=severity, direction=direction, hs=hs, sector=sector, q=q)
        found = store.search(f, t, synthetic=synthetic, sort=sort)
        page = found[offset: offset + limit]
        return EventList(
            items=[EventSummary.of(e) for e in page], total=len(found), limit=limit, offset=offset,
            as_of=t, meta=meta_for(store, any(e.has_synthetic_part() for e in page)),
        )

    @app.post("/events/search", response_model=SearchResult, tags=["events"])
    def search_events(body: SearchRequest) -> SearchResult:
        t = as_of_or_default(body.as_of)
        f, method = nl.parse_query(body.query)
        found = store.search(f, t)
        page = found[: body.limit]
        return SearchResult(
            query=body.query, interpreted=f, method=method,
            items=[EventSummary.of(e) for e in page], total=len(found), limit=body.limit, offset=0,
            as_of=t, meta=meta_for(store, any(e.has_synthetic_part() for e in page)),
        )

    @app.get("/events/{event_id}", response_model=EventDetail, tags=["events"])
    def get_event(event_id: str, as_of: date | None = None) -> EventDetail:
        t = as_of_or_default(as_of)
        e = store.get(event_id, t)
        if e is None:
            raise HTTPException(404, f"No event {event_id} visible on {t.isoformat()}.")
        return detail_of(e, t)

    # --- Report card ------------------------------------------------------------------------

    @app.get("/report-card", response_model=ReportCard, tags=["report card"])
    def report_card(
        as_of: date | None = None,
        market: Implementer | None = None,
        instrument_group: InstrumentGroup | None = None,
    ) -> ReportCard:
        return build_report_card(store, as_of_or_default(as_of), market, instrument_group)

    return app

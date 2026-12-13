"""HTTP routes for /v2. The store loads on first use, so the v1 app starts even where no export exists."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from datetime import date as Date
from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from trade_risk_api import config, nl
from trade_risk_api.v2 import (
    backtest, landed, live, matching, official, onboard, record_alerts, stories, summaries, track, user_measures,
    views,
)
from trade_risk_api.v2.data import EU, Store
from trade_risk_api.v2.profile import CODE_NAMES, parse, products_in, read
from trade_risk_api.v2.views import Profile

router = APIRouter(prefix="/v2", tags=["v2"])
Status = Literal["active", "news_only", "in_force", "ended"]


@lru_cache(maxsize=1)
def store() -> Store:
    return Store.load()


feed = live.Feed()
record = official.RECORD


def story_store() -> stories.Stories:
    """The stories being served: the live feed when the processor writes one, the committed export otherwise."""
    return feed.get()


def as_of_or_default(as_of: date | None) -> date:
    s = store()
    t = as_of or s.data_ends
    if t > s.data_ends:
        raise HTTPException(422, f"Data ends on {s.data_ends.isoformat()}. 2025 is sealed for the evaluation, "
                                 "so no later date can be shown.")
    return t


class OrderIn(BaseModel):
    date: Date | None = None
    lead_weeks: int | None = Field(default=None, ge=1, le=52)


class ProductIn(BaseModel):
    label: str = Field(max_length=120)
    hs: list[str] = Field(default_factory=list, max_length=12)
    match: Literal["any", "name"] = "any"  # "name": picked from a list, so match its words, not its whole heading


class ProfileIn(BaseModel):
    role: Literal["importer", "exporter"] = "importer"
    home: str = Field(default="US", max_length=3)
    origins: list[str] = Field(default_factory=list, max_length=30)
    products: list[ProductIn] = Field(default_factory=list, max_length=30)
    order: OrderIn | None = None
    follow: list[str] = Field(default_factory=list, max_length=200)
    mute: list[str] = Field(default_factory=list, max_length=200)

    def to(self) -> Profile:
        o = self.order or OrderIn()
        return Profile(role=self.role, home=self.home.upper(), origins=[c.upper() for c in self.origins],
                       products=[p.model_dump() for p in self.products], order_date=o.date, lead_weeks=o.lead_weeks,
                       follow=tuple(self.follow), mute=tuple(self.mute))


class ParseIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    order_text: str = Field(default="", max_length=200)
    as_of: date | None = None


class PreviewIn(BaseModel):
    profile: ProfileIn
    as_of: date | None = None
    skip: list[str] = Field(default_factory=list, max_length=40)  # questions already answered or dismissed


class WithProfile(BaseModel):
    profile: ProfileIn | None = None
    as_of: date | None = None


class SearchIn(WithProfile):
    query: str = Field(min_length=1, max_length=300)
    limit: int = Field(default=50, ge=1, le=200)


class StoriesIn(BaseModel):
    profile: ProfileIn
    matching: dict | None = Field(default=None, description="The matching profile from /v2/profile/read; when given, "
                                  "it decides the lanes instead of `profile`")
    text: str = Field(default="", max_length=2000, description="The user's own words, as they signed up")
    limit: int = Field(default=10, ge=1, le=50)
    show_none: bool = False


class LiveIn(BaseModel):
    profile: ProfileIn | None = None
    matching: dict | None = None
    text: str = Field(default="", max_length=2000)
    batches: int = Field(default=8, ge=1, le=96)


class MeasuresIn(BaseModel):
    profile: ProfileIn | None = None
    matching: dict | None = Field(default=None, description="The matching profile from /v2/profile/read; when given, "
                                  "it decides the lanes instead of `profile`")
    text: str = Field(default="", max_length=2000)
    limit: int = Field(default=30, ge=1, le=100, description="Measures listed per group, and unconfirmed storylines")


class RecordAlertsIn(BaseModel):
    profile: ProfileIn | None = None
    matching: dict | None = Field(default=None, description="The matching profile from /v2/profile/read; when given, "
                                  "it decides the lanes instead of `profile`")
    text: str = Field(default="", max_length=2000)
    weeks: int = Field(default=12, ge=1, le=52, description="How many weeks back from the page's time")
    limit: int = Field(default=100, ge=1, le=300)


class ExplainIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class FeedbackIn(BaseModel):
    story_id: str = Field(max_length=80)
    verdict: Literal["useful", "not_relevant", "already_knew"]
    profile: ProfileIn
    matching: dict | None = None
    text: str = Field(default="", max_length=2000)
    shown: dict = Field(default_factory=dict, description="What the model answered: relevance, urgency, why")


def _user(p: ProfileIn, text: str) -> matching.Profile:
    """The measure app's profile as lanes. It has no direction per good: origins are where an importer buys and
    where an exporter sells. `/v2/explain` reads the full matching profile from the words instead."""
    return matching.Profile.from_parts(p.role, p.home.upper(), [c.upper() for c in p.origins],
                                       [(x.label, [h for h in x.hs if h[:4].isdigit()]) for x in p.products], text)


def _case(measure_id: str, as_of: date):
    c = store().cases.get(measure_id)
    end_visible = c and c.first_seen() and c.first_seen().date() <= as_of
    if not end_visible:
        raise HTTPException(404, f"No measure {measure_id} known on {as_of.isoformat()}.")
    return c


@router.get("/meta")
def meta() -> dict:
    s = store()
    return {"default_as_of": s.data_ends.isoformat(), "data_starts": s.data_starts.isoformat(),
            "data_ends": s.data_ends.isoformat(), "sealed_from": s.meta["sealed_from"], "cases": len(s.cases),
            "track": s.meta["track"], "models": s.meta["models"], "export_created_at": s.meta["created_at"],
            "code_version": s.meta["code_version"],
            # one business on two kinds of news: trade policy (its Mexican and Canadian parts) and a physical
            # disruption (the Gulf route its oil comes by). No date: the example runs on the latest news.
            "example": {"as_of": None,
                        "text": "We supply auto repair shops across the US. We import auto parts from Mexico and Canada, and motor oil refined from Saudi crude oil.",
                        "order_text": "in a month"}}


@router.post("/profile/parse")
def parse_profile(body: ParseIn) -> dict:
    return parse(body.text, body.order_text, as_of_or_default(body.as_of), store())


class ReadIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    order_text: str = Field(default="", max_length=200)


@router.post("/profile/read")
def read_profile(body: ReadIn) -> dict:
    """The matching profile from the user's words (docs/matching/SPEC.md): home, what they buy (from where, as an
    input or for resale), what they sell (to where), and the decision horizon; each item with the words it came from."""
    return read(body.text, body.order_text, date.today(), store())


@router.post("/profile/preview")
def preview_profile(body: PreviewIn) -> dict:
    """What this draft profile would show today, and at most two questions whose answers would change it."""
    return onboard.preview(store(), as_of_or_default(body.as_of), body.profile.to(), body.skip)


@router.post("/brief")
def brief(body: WithProfile) -> dict:
    return views.brief(store(), as_of_or_default(body.as_of), body.profile.to() if body.profile else None)


@router.post("/alerts")
def alerts(body: WithProfile, weeks: int = Query(12, ge=1, le=52)) -> dict:
    t = as_of_or_default(body.as_of)
    return {"as_of": t.isoformat(), "weeks": weeks,
            "items": views.alerts(store(), t, body.profile.to() if body.profile else None, weeks)}


@router.get("/measures")
def list_measures(as_of: date | None = None, q: str | None = Query(None, max_length=200),
                  country: str | None = Query(None, pattern=r"^[A-Za-z]{2}$"),
                  hs: str | None = Query(None, pattern=r"^\d{2}(\d{2})?$"), status: Status | None = None,
                  limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)) -> dict:
    return views.explore(store(), as_of_or_default(as_of), None, q or "", country, hs, status, limit, offset)


@router.post("/measures/search")
def search(body: SearchIn) -> dict:
    """Natural-language search, read by rules: countries, products and a status word. Shown back as `interpreted`."""
    s, t = store(), as_of_or_default(body.as_of)
    q = body.query
    origins = []
    for _, _, code in nl._country_mentions(q):
        if code not in origins and code != "US":
            origins.append(code)
    products = products_in(q, s)
    status = None
    low = q.lower()
    for rx, st in ((r"\bin force\b|\bin effect\b|\btook effect\b", "in_force"), (r"\bended\b|\bterminated\b|\bwithdrawn\b", "ended"),
                   (r"\bopen\b|\bactive\b|\bpending\b|\bongoing\b", "active"), (r"\bnews\b|\brumou?r", "news_only")):
        if re.search(rx, low):
            status = st
            break
    pseudo = Profile(role="importer", home="US", origins=origins, products=products, order_date=None, lead_weeks=None)
    prof = body.profile.to() if body.profile else None
    items = []
    for c in s.visible(t):
        if status and views.status_of(c, t) != status:
            continue
        if (origins or products) and views.match(c, pseudo) is None:
            continue
        if not origins and not products and not status:
            if not set(re.findall(r"[a-z0-9]+", low)) & (c.product_words | {w.lower() for w in c.numbers}):
                continue
        items.append(c)
    page = items[: body.limit]
    return {"query": q, "as_of": t.isoformat(), "total": len(items),
            "interpreted": {"origins": [{"code": c, "name": CODE_NAMES.get(c, c)} for c in origins],
                            "products": products, "status": status, "method": "rules"},
            "items": [views.summary(s, c, t, prof) for c in page]}


@router.get("/measures/{measure_id}")
def get_measure(measure_id: str, as_of: date | None = None) -> dict:
    t = as_of_or_default(as_of)
    return views.measure(store(), _case(measure_id, t), t, None)


@router.post("/measures/{measure_id}")
def post_measure(measure_id: str, body: WithProfile) -> dict:
    t = as_of_or_default(body.as_of)
    return views.measure(store(), _case(measure_id, t), t, body.profile.to() if body.profile else None)


@router.get("/track-record")
def track_record(as_of: date | None = None) -> dict:
    """The duty cases' backtest (2020-2024), as of a date. The news line's track record is /track-record/news."""
    return views.track_record(store(), as_of_or_default(as_of))


@router.get("/track-record/news")
def track_record_news(question: Literal["q1", "q2", "q3_date", "q3_rate"] | None = None,
                      outcome: Literal["settled", "happened", "did_not_happen", "void", "pending"] | None = None,
                      limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0)) -> dict:
    """The news line's track record (step 4 of docs/official-verification/PLAN.md): every forecast issued on the news
    since the log began, frozen when issued and settled by the official record when due (forecast-live). For each
    question, how many were issued, settled and not yet due, and by probability range how many came true, beside its
    baselines; then the forecasts, each with its outcome and the official documents to check it by. Live, not as of a
    date. `source` is "none" where no forecast folder is served (API_FORECAST_DIR)."""
    return track.news(track.LOG.get(), record.get(), datetime.now(UTC), question, outcome, limit, offset)


@router.get("/track-record/backtest")
def track_record_backtest(came: bool | None = None, group: str | None = Query(None, max_length=40),
                          limit: int = Query(12, ge=1, le=100), offset: int = Query(0, ge=0)) -> dict:
    """The rates on the measures page, replayed (docs/evaluation/README.md; scripts/backtest.py): every Monday since
    January 2025, each measure then proposed or decided, the rate the page would have shown from the counts known that
    day, and whether the measure was in force within 8 and 12 weeks. By probability range how many came true, beside
    three simple answers; then the measures, each with what the page said the first Monday the answer was yes. A
    replay of the record as built, not forecasts frozen when issued: those are /track-record/news. `came` and `group`
    filter the measures. `source` is "none" where no file is served (API_BACKTEST)."""
    return backtest.public(backtest.FILE.get(), came, group, limit, offset)


@router.get("/countries")
def countries() -> dict:
    """Every origin country in the cases we follow, for the profile editor."""
    seen = {}
    for c in store().cases.values():
        for x in c.countries:
            seen.setdefault(x["code"], x["name"])
    return {"items": [{"code": k, "name": v} for k, v in sorted(seen.items(), key=lambda kv: kv[1])],
            "eu_members": sorted(EU)}


@router.post("/stories")
def stories_for_user(body: StoriesIn) -> dict:
    """Recent GDELT stories that matter to this user, judged by the fine-tuned relevance model: direct or indirect,
    urgency, what of theirs it touches and why. Without the model configured, the overlap shortlist alone."""
    p = matching.Profile.from_read(body.matching) if body.matching else _user(body.profile, body.text)
    return stories.for_user(story_store(), p, body.limit, config.RELEVANCE_SHORTLIST, body.show_none)


@router.get("/events/{event_id}/summary")
def event_summary(event_id: str) -> dict:
    """What one event is and what the events linked to it most closely add, each sentence citing its events and
    reports: written once by the model and cached (the same for every reader), or a timeline of those events when the
    model is off or fails. Never the whole storyline."""
    if not re.fullmatch(r"ev[a-z0-9-]{1,40}", event_id):
        raise HTTPException(422, "not an event id")
    L = story_store().lines
    ei = L.find_event(event_id)
    if ei is None:
        raise HTTPException(404, "no such event in the stories served now")
    return summaries.for_event(L, ei)


@router.get("/live")
def live_status(batches: int = Query(8, ge=1, le=96)) -> dict:
    """Where the live feed stands: the newest 15-minute batch, how long it took to reach the app, and what the last
    batches changed (the storylines their reports started or joined)."""
    return live.status(story_store(), None, batches)


@router.post("/live")
def live_for_user(body: LiveIn) -> dict:
    """The same, with each storyline marked when it lands on one of this user's lanes (rules; no model call)."""
    p = (matching.Profile.from_read(body.matching) if body.matching
         else _user(body.profile, body.text) if body.profile else None)
    return live.status(story_store(), p, body.batches)


@router.get("/official")
def official_list(instrument: str | None = Query(None, pattern=r"^[a-z0-9_]{2,20}$"),
                  country: str | None = Query(None, pattern=r"^[A-Za-z]{2}$"),
                  stage: Literal["proposal", "passed", "in_force"] | None = None,
                  status: Literal["active", "ended"] | None = None, q: str | None = Query(None, max_length=200),
                  limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)) -> dict:
    """US trade measures from 2025 on, from the official record (Federal Register, White House, CBP, USITC): each with
    its stage, dates and a timeline of the documents, most recently active first. No model call: rules on the documents
    (src/measure-registry, official-build). Each measure as the record holds it (its `next_date`, `passed_date` and
    `due_date` as of the build), with `landed`: what the news had announced beside what was decided, once that line
    is written (landed.py), and `read`: the rates, countries and dates a model read from its documents, shown beside
    the rules' and read by nothing else (official.read_shown; the record's whole block stays in measures.json).
    `source` is "none" when no record has been built here."""
    data = record.get()
    out = official.listing(data, instrument, country, stage, status, q or "", limit, offset)
    out["items"] = [_as_held(m, data) for m in out["items"]] if data else []
    return out


def _as_held(m: dict, data: dict) -> dict:
    """A measure as the record holds it, with `landed` and the model's values as the pages show them."""
    return {**m, "landed": landed.of_measure(m, data.get("as_of")), "read": official.read_of(m, data.get("as_of"))}


@router.post("/official")
def official_for_user(body: MeasuresIn) -> dict:
    """The official measures that concern this user's goods (step 2 of docs/official-verification/PLAN_V2.md), listed
    whether or not any news is about them, in two groups: `in_process` (proposed or decided, not in force; the nearest
    next official date first) and `in_force` (the most recently changed first). Each measure says how it meets the
    user's lanes (`match`: an HS heading on its list, the words of its goods, or `unstated` when the record reads no
    goods for it and it is matched on the country and the legal basis) and carries the storylines linked to it with
    their newest reports. `unconfirmed` is the user's news about a US measure with no official document, ordered by
    the news model (a stated rate or a formal proposal first); the score is not returned. Rules only, no model call."""
    p = (matching.Profile.from_read(body.matching) if body.matching
         else _user(body.profile, body.text) if body.profile else None)
    if p is None:
        raise HTTPException(422, "Send a profile or a matching profile: the measures are matched to its goods.")
    return user_measures.for_user(story_store(), record.get(), p, body.limit, config.RELEVANCE_SHORTLIST)


@router.post("/official/alerts")
def official_alerts(body: RecordAlertsIn) -> dict:
    """The alerts the official record raised for this user's goods over the last `weeks` (step 5 of
    docs/official-verification/PLAN_V2.md), the newest first: for a measure that met one of their lanes at that
    moment, its first document, a new step (decided, in force, ended; for an antidumping or countervailing case also
    Commerce's preliminary determination and the ITC's final vote), a start date set or changed, a CBP message, or a
    document that first covers their goods. Each alert lists its documents and the news reports linked to the measure
    that came after it. Antidumping and countervailing cases on one product raise one alert (`cases`). `quiet` counts
    the documents on these measures that raised none. Rules only, no model call."""
    p = (matching.Profile.from_read(body.matching) if body.matching
         else _user(body.profile, body.text) if body.profile else None)
    if p is None:
        raise HTTPException(422, "Send a profile or a matching profile: the alerts are for its goods.")
    return record_alerts.for_user(story_store(), record.get(), p, body.weeks, body.limit)


@router.get("/official/{measure_id}")
def official_measure(measure_id: str) -> dict:
    """One measure as the record holds it, with `landed` and `read` as in the list."""
    data = record.get()
    m = official.one(data, measure_id)
    if m is None:
        raise HTTPException(404, f"No official measure {measure_id}.")
    return _as_held(m, data)


@router.post("/stories/feedback", status_code=204)
def story_feedback(body: FeedbackIn) -> None:
    """A user's reaction to a story. Kept with the exact input the model saw, as a label for the next round."""
    s = next((r for r in story_store().rows if r["id"] == body.story_id), None)
    if s is None:
        raise HTTPException(404, f"No story {body.story_id}.")
    u = stories.card_user(matching.Profile.from_read(body.matching) if body.matching else _user(body.profile, body.text))
    stories.record_feedback(config.FEEDBACK_PATH, {
        "story_id": body.story_id, "verdict": body.verdict, "shown": body.shown, "model": stories.endpoint(),
        "input": stories.user_message(u, s["card"])})


@router.post("/explain")
def explain(body: ExplainIn) -> dict:
    """How one query becomes alerts, step by step: the matching profile read from the words (each item with the words
    it came from), its lanes, the stories that touch them and how, the user as the relevance model reads them, every
    model call with its exact input and answer, and the stories finally shown."""
    r = read(body.text, "", date.today(), store())
    p = matching.Profile.from_read(r)
    tr = stories.trace(story_store(), p, config.RELEVANCE_SHORTLIST)
    shown = stories.for_user(story_store(), p, 10, config.RELEVANCE_SHORTLIST)   # answers come from the cache now
    return {"query": body.text, "parsed": r, "user_card": tr["user_card"], "trace": tr, "result": shown}


# The verify agent: check one report against the record (docs/official-verification/PLAN_VERIFY.md). Its routes live in
# their own module; they read the same feed and the same record as the routes above.
from trade_risk_api.v2 import verify_routes  # noqa: E402

router.include_router(verify_routes.make(story_store, record))

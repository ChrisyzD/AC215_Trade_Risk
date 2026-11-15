"""HTTP routes for /v2. The store loads on first use, so the v1 app starts even where no export exists."""

from __future__ import annotations

import re
from datetime import date
from datetime import date as Date
from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from trade_risk_api import config, nl
from trade_risk_api.v2 import onboard, stories, views
from trade_risk_api.v2.data import EU, Store
from trade_risk_api.v2.profile import CODE_NAMES, parse, products_in
from trade_risk_api.v2.views import Profile

router = APIRouter(prefix="/v2", tags=["v2"])
Status = Literal["active", "news_only", "in_force", "ended"]


@lru_cache(maxsize=1)
def store() -> Store:
    return Store.load()


@lru_cache(maxsize=1)
def story_store() -> stories.Stories:
    return stories.Stories.load()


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
    text: str = Field(default="", max_length=2000, description="The user's own words, as they signed up")
    limit: int = Field(default=10, ge=1, le=50)
    show_none: bool = False


class ExplainIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class FeedbackIn(BaseModel):
    story_id: str = Field(max_length=80)
    verdict: Literal["useful", "not_relevant", "already_knew"]
    profile: ProfileIn
    text: str = Field(default="", max_length=2000)
    shown: dict = Field(default_factory=dict, description="What the model answered: relevance, urgency, why")


def _user(p: ProfileIn, text: str) -> stories.User:
    goods = [(x.label, x.hs[0][:4] if x.hs and x.hs[0][:4].isdigit() else "") for x in p.products]
    return stories.User(role=p.role, home=p.home.upper(), origins=[c.upper() for c in p.origins], goods=goods,
                        text=text)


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
            "example": {"as_of": "2023-09-04", "measure": "adcvd-701-TA-684",
                        "text": "We import gas-powered pressure washers from Vietnam into the US.",
                        "order_text": "15 Nov 2023"}}


@router.post("/profile/parse")
def parse_profile(body: ParseIn) -> dict:
    return parse(body.text, body.order_text, as_of_or_default(body.as_of), store())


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
    return views.track_record(store(), as_of_or_default(as_of))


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
    return stories.for_user(story_store(), _user(body.profile, body.text), body.limit, config.RELEVANCE_SHORTLIST,
                            body.show_none)


@router.post("/stories/feedback", status_code=204)
def story_feedback(body: FeedbackIn) -> None:
    """A user's reaction to a story. Kept with the exact input the model saw, as a label for the next round."""
    s = next((r for r in story_store().rows if r["id"] == body.story_id), None)
    if s is None:
        raise HTTPException(404, f"No story {body.story_id}.")
    u = _user(body.profile, body.text)
    stories.record_feedback(config.FEEDBACK_PATH, {
        "story_id": body.story_id, "verdict": body.verdict, "shown": body.shown, "model": stories.endpoint(),
        "input": stories.user_message(u, s["card"])})


@router.post("/explain")
def explain(body: ExplainIn) -> dict:
    """How one query becomes alerts, step by step: the profile read from the words (each item with the words it came
    from), the user as the relevance model reads them, the shortlist and why, every model call with its exact input and
    answer, and the stories finally shown."""
    t = store().data_ends
    prof = parse(body.text, "", t, store())
    role = "exporter" if prof["role"] == "exporter" else "importer"
    origins = [o["code"] for o in prof["origins"]]
    home, partners, note = prof["home"], origins, None
    if role == "exporter" and origins:
        # the parser reads goods flowing into `home` from `origins`; for an exporter the relevance model wants their
        # own market as home and the markets they sell to as partners
        home, partners = origins[0], [c for c in [prof["home"], *origins[1:]] if c and c != origins[0]]
        note = f"Exporter: home market {home}, selling to {', '.join(partners) or 'unstated markets'}"
    p = ProfileIn(role=role, home=home, origins=partners,
                  products=[ProductIn(label=x["label"][:120], hs=x["hs"][:12]) for x in prof["products"]])
    u = _user(p, body.text)
    tr = stories.trace(story_store(), u, config.RELEVANCE_SHORTLIST)
    shown = stories.for_user(story_store(), u, 10, config.RELEVANCE_SHORTLIST)   # answers come from the cache now
    return {"query": body.text, "parsed": prof, "profile": p.model_dump(), "user_card": u.render(), "translation_note": note,
            "goods_as_read": [{"label": g, "hs4": h} for g, h in u.goods], "trace": tr, "result": shown}

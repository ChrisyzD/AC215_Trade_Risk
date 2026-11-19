"""/v2 on the committed export (seed/measures.json.gz): point-in-time rules, the worked example, the states."""

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from trade_risk_api.api import create_app
from trade_risk_api.v2 import process, routes, views
from trade_risk_api.v2.data import Store, Week, monday_on_or_before
from trade_risk_api.v2.profile import parse_order

PW = "adcvd-701-TA-684"  # gas powered pressure washers from China and Vietnam (design brief, Appendix A)
PROFILE = {"origins": ["VN"], "products": [{"label": "pressure washers", "hs": ["8424"]}],
           "order": {"date": "2023-11-15"}}


@pytest.fixture(scope="module")
def store() -> Store:
    return routes.store()


@pytest.fixture(scope="module")
def api() -> TestClient:
    return TestClient(create_app())


def measure(api, as_of, profile=PROFILE, mid=PW):
    r = api.post(f"/v2/measures/{mid}", json={"profile": profile, "as_of": as_of})
    assert r.status_code == 200, r.text
    return r.json()


# --- the export and the point-in-time rule -----------------------------------------------------


def test_export_stops_before_the_sealed_period(store):
    assert store.data_ends < date(2025, 1, 1)
    assert store.meta["sealed_from"] == "2025-01-01"
    for c in store.cases.values():
        assert all(r.date < date(2025, 1, 1) for r in c.records)
        assert all(w.t < date(2025, 1, 1) for w in c.weeks)


def test_every_forecast_is_out_of_fold(store):
    for c in store.cases.values():
        for w in c.weeks:
            assert w.fold == w.t.year  # fitted only on rows that closed before 1 January of the forecast's year
            assert store.folds[str(w.fold)]["fit_rows_before"] == f"{w.fold}-01-01"


@pytest.mark.parametrize("as_of", ["2020-03-02", "2021-06-14", "2022-11-07", "2023-09-04", "2024-12-30"])
def test_measure_pages_show_nothing_known_after_as_of(api, store, as_of):
    end = datetime.combine(date.fromisoformat(as_of), datetime.max.time(), tzinfo=timezone.utc)
    for c in store.visible(date.fromisoformat(as_of))[:25]:
        m = measure(api, as_of, None, c.id)
        assert all(datetime.fromisoformat(r["known_at"]) <= end for r in m["evidence"]["official"])
        assert all(h["week"] <= as_of for h in m["history"])
        if m["number"]:
            assert m["number"]["week"] <= as_of
        if m["settled"]:
            assert m["settled"]["date"] <= as_of


def test_a_measure_not_yet_known_is_404(api):
    assert api.get(f"/v2/measures/{PW}?as_of=2022-12-01").status_code == 404
    assert api.get("/v2/measures/nope?as_of=2023-09-04").status_code == 404


def test_dates_in_the_sealed_period_are_refused(api):
    r = api.post("/v2/brief", json={"profile": PROFILE, "as_of": "2025-02-03"})
    assert r.status_code == 422 and "sealed" in r.text


# --- the worked example: Monday 4 Sep 2023, an importer from Vietnam, order on 15 Nov ------------------


def test_worked_example_active(api):
    m = measure(api, "2023-09-04")
    assert m["status"] == "active" and m["touches_you"]
    assert m["touches"] == "your pressure washers from Vietnam"
    n = m["number"]
    assert n["label"] == "before your 15 Nov order"
    assert 0.2 < n["main"] < 0.35 and n["second"] > n["main"]  # the second opinion reads Commerce's deadlines
    assert n["p8_main"] > n["p8_main_prev"]
    states = [s["state"] for s in m["steps_detail"]]
    assert states == ["done"] * 5 + ["next", "todo"]
    assert m["steps_detail"][5]["when"] == "Next, around mid-October"
    assert m["line"] == "Commerce confirmed dumping for Vietnam on 29 Aug. The ITC votes next, around mid-October."
    assert m["action"]["text"].startswith("Ask your broker if cash deposits already apply to your Vietnam supplier")
    assert m["action"]["by"] == "Decide by mid-October"
    w = m["why"]
    assert w["stage"] == "itc_final_phase" and w["weeks_in_stage"] == 10
    assert w["current_band"]["weekly"] == 0 and w["quiet_until"] == "2023-09-25"
    assert w["comparable"]["in_force"] <= w["comparable"]["ended"] <= w["comparable"]["reached"]
    assert len(m["evidence"]["news"]) == 6 and m["evidence"]["news_lead_days"] == 4
    curve = [p["main"] for p in m["curve"]]
    assert curve == sorted(curve)  # cumulative: never falls
    assert any(p["date"] == "2023-11-15" for p in m["curve"])


def test_worked_example_brief(api):
    b = api.post("/v2/brief", json={"profile": PROFILE, "as_of": "2023-09-06"}).json()
    assert b["week"] == "2023-09-04"
    assert [x["id"] for x in b["changed"]] == [PW]
    assert b["changed"][0]["reason"].startswith("Step taken")
    assert b["track_note"]["n"] > 0


def test_news_only_before_anything_official(api):
    m = measure(api, "2023-01-02")
    assert m["status"] == "news_only" and m["number"] is None
    assert m["title"].startswith("Possible duties")
    assert m["steps_detail"][0]["state"] == "reported"
    assert m["evidence"]["official"] == [] and len(m["evidence"]["news"]) == 1
    assert m["action"]["text"] == "Nothing to change yet."


def test_quiet_week(api):
    b = api.post("/v2/brief", json={"profile": PROFILE, "as_of": "2023-04-17"}).json()
    assert b["changed"] == [] and [x["id"] for x in b["watching"]] == [PW]
    assert b["quiet_next"]["label"] == "First dumping finding"


def test_settled_in_force(api):
    m = measure(api, "2023-10-23")
    assert m["status"] == "in_force" and m["settled"]["date"] == "2023-10-18"
    assert all(s["state"] == "done" for s in m["steps_detail"])
    sv = m["settled_view"]
    assert sv["said_on"] == "2023-09-04" and sv["closer"] == "second"
    assert m["action"]["text"] == "Your 15 Nov order will carry the duty."
    b = api.post("/v2/brief", json={"profile": PROFILE, "as_of": "2023-10-23"}).json()
    assert [x["id"] for x in b["settled"]] == [PW]


def test_alerts_follow_the_steps(api):
    a = api.post("/v2/alerts", json={"profile": PROFILE, "as_of": "2023-10-23"}).json()["items"]
    kinds = [(x["week"], x["kind"]) for x in a if x["measure"] == PW]
    assert ("2023-10-23", "in_force") in kinds and ("2023-09-04", "step") in kinds
    assert all(x["week"] <= "2023-10-23" for x in a)


def test_profile_outside_the_us_matches_nothing(api):
    b = api.post("/v2/brief", json={"profile": {**PROFILE, "home": "GB"}, "as_of": "2023-09-04"}).json()
    assert b["changed"] == b["watching"] == []


# --- explore, search, track record -----------------------------------------------------------------------


def test_explore_filters(api):
    r = api.get("/v2/measures", params={"as_of": "2023-09-04", "country": "VN", "hs": "8424"}).json()
    assert PW in [x["id"] for x in r["items"]]
    assert all("VN" in [c["code"] for c in x["countries"]] for x in r["items"])
    assert api.get("/v2/measures", params={"status": "bogus"}).status_code == 422


def test_search_shows_what_it_understood(api):
    r = api.post("/v2/measures/search", json={"query": "pressure washers from Vietnam", "as_of": "2023-09-04"}).json()
    assert r["interpreted"]["origins"][0]["code"] == "VN"
    assert r["interpreted"]["products"][0]["label"] == "pressure washers"
    assert [x["id"] for x in r["items"]] == [PW]


def test_track_record_counts_only_matured_forecasts(api, store):
    early = api.get("/v2/track-record?as_of=2021-01-04").json()
    late = api.get("/v2/track-record?as_of=2024-12-30").json()
    assert 0 < early["main"]["rows"] < late["main"]["rows"]
    assert sum(b["n"] for b in late["main"]["bins"]) == late["main"]["rows"]
    rows = views._rows(store, date(2021, 1, 4))
    assert all(t + timedelta(weeks=8) <= date(2021, 1, 4) for _, _, t, *_ in rows)
    assert late["main"]["log_loss"] < late["baseline"]["log_loss"]  # the champion beat the baseline (LOG.md)


# --- units ------------------------------------------------------------------------------------------------------


def test_week_p_by_interpolates_part_weeks():
    w = Week(t=date(2023, 9, 4), stage="s", weeks_in_stage=0, fold=2023, main=[0, 0.1, 0.3], second=[0, 0, 0], base8=0)
    assert w.p_by(date(2023, 9, 4)) == 0
    assert w.p_by(date(2023, 9, 11)) == pytest.approx(0.1)
    assert w.p_by(date(2023, 9, 14)) == pytest.approx(0.1 + 3 / 7 * 0.2)
    assert w.p_by(date(2024, 9, 4)) == 0.3  # past the stored horizon: the last value


@pytest.mark.parametrize("text,expected", [
    ("15 Nov", {"date": "2023-11-15"}), ("Nov 15, 2024", {"date": "2024-11-15"}), ("2023-12-01", {"date": "2023-12-01"}),
    ("about 10 weeks", {"lead_weeks": 10}), ("3 months", {"lead_weeks": 13}), ("1 Mar", {"date": "2024-03-01"}),
    ("whenever", {}), ("31 Feb", {}),
])
def test_parse_order(text, expected):
    assert parse_order(text, date(2023, 9, 4)) == expected


def test_profile_parse_finds_case_products(api):
    r = api.post("/v2/profile/parse", json={"text": "We import gas-powered pressure washers from Vietnam into the US.",
                                             "order_text": "15 Nov", "as_of": "2023-09-04"}).json()
    assert r["home"] == "US" and [o["code"] for o in r["origins"]] == ["VN"]
    assert r["products"][0] == {"label": "pressure washers", "hs": ["8424"], "source": "cases", "match": "name",
                                "from": "pressure washers"}
    assert r["origins"][0]["from"] == "Vietnam"
    assert r["order"] == {"date": "2023-11-15"} and r["order_from"] == "15 Nov"
    assert r["method"] == "rules"


def test_profile_parse_skips_generic_words_and_duplicate_headings(api):
    r = api.post("/v2/profile/parse", json={"text": "We import paper products and aluminum extrusions",
                                             "as_of": "2024-12-30"}).json()
    labels = [p["label"] for p in r["products"]]
    assert "products" not in labels and "aluminium" not in labels and "aluminum extrusions" in labels


def preview(api, profile, skip=(), as_of="2024-12-30"):
    r = api.post("/v2/profile/preview", json={"profile": profile, "as_of": as_of, "skip": list(skip)})
    assert r.status_code == 200, r.text
    return r.json()


TRAYS = {"products": [{"label": "disposable food trays", "hs": ["4823"]}], "origins": ["VN"], "order": {"lead_weeks": 10}}


def test_preview_question_changes_the_matches(api):
    p = preview(api, TRAYS)
    assert p["open"] == 2
    q = p["questions"][0]
    assert q["id"] == "goods:disposable food trays"
    pick = next(o for o in q["options"] if o["label"] == "paper plates")["patch"]
    assert pick["op"] == "replace_product" and pick["product"]["match"] == "name"
    after = preview(api, {**TRAYS, "products": [pick["product"]]}, skip=[q["id"]])
    assert after["open"] == 1 and after["questions"] == []
    assert preview(api, TRAYS, skip=[q["id"]])["questions"] == []  # answered: not asked again


def test_preview_asks_where_from_and_when_only_if_it_matters(api):
    p = preview(api, {"products": [{"label": "melamine", "hs": ["2933"], "match": "name"}]})
    assert [q["id"] for q in p["questions"]] == ["origins", "order"]
    assert p["questions"][0]["options"][0]["patch"]["op"] == "add_origin"
    one = preview(api, {"products": [{"label": "melamine", "hs": ["2933"], "match": "name"}], "origins": ["IN"],
                        "order": {"lead_weeks": 8}})
    assert one["open"] == 1 and one["questions"] == []


def test_follow_and_mute(api):
    nothing = {**PROFILE, "products": [{"label": "bicycles", "hs": ["8712"]}]}
    assert api.post("/v2/brief", json={"profile": nothing, "as_of": "2023-09-04"}).json()["changed"] == []
    b = api.post("/v2/brief", json={"profile": {**nothing, "follow": [PW]}, "as_of": "2023-09-04"}).json()
    s = (b["changed"] + b["watching"])[0]
    assert s["id"] == PW and s["followed"] and s["touches"] == ""
    b = api.post("/v2/brief", json={"profile": {**PROFILE, "mute": [PW]}, "as_of": "2023-09-04"}).json()
    assert PW not in [s["id"] for s in b["changed"] + b["watching"]]


def test_date_words():
    assert process.fuzzy(date(2023, 10, 13), date(2023, 9, 4)) == "mid-October"
    assert process.fuzzy(date(2024, 1, 3), date(2023, 9, 4)) == "early January 2024"
    assert process.date_span([date(2023, 1, 6), date(2023, 1, 25)], date(2023, 9, 4)) == "6 and 25 Jan"
    assert process.date_span([date(2023, 6, 5), date(2023, 6, 15), date(2023, 8, 3)], date(2023, 9, 4)) == "5 Jun to 3 Aug"
    assert monday_on_or_before(date(2023, 9, 10)) == date(2023, 9, 4)
    assert views.chance_words(0.26) == "About a 1 in 4 chance"


def test_gemini_draft_is_checked_against_the_text(api, monkeypatch):
    """Gemini's goods are merged with the followed cases' products; quotes not in the text are dropped."""
    from trade_risk_api.v2 import profile as prof_mod

    llm = prof_mod.LLMDraft(
        goods=[prof_mod.LLMDraft.Good(phrase="disposable food trays", label="food trays", hs4="4823"),
               prof_mod.LLMDraft.Good(phrase="paper plates", label="paper plates", hs4="4823"),
               prof_mod.LLMDraft.Good(phrase="x", label="bad code", hs4="99")],
        origins=[prof_mod.LLMDraft.Origin(phrase="Vietnam", code="VN"), prof_mod.LLMDraft.Origin(phrase="Siam", code="TH")],
        home="US", order_phrase="early March", order_date="2025-03-05")
    monkeypatch.setattr(prof_mod, "_gemini_draft", lambda text, as_of: llm)
    r = api.post("/v2/profile/parse", json={"text": "We buy disposable food trays and paper plates from Vietnam "
                                                     "and Thailand, next order early March", "as_of": "2024-12-30"}).json()
    assert r["method"] == "gemini"
    assert [(p["label"], p.get("match", "any"), p["from"]) for p in r["products"]] == [
        ("food trays", "any", "disposable food trays"), ("paper plates", "name", "paper plates")]
    assert [(o["code"], o["from"]) for o in r["origins"]] == [("VN", "Vietnam"), ("TH", None)]
    assert r["order"] == {"date": "2025-03-05"} and r["order_from"] == "early March"

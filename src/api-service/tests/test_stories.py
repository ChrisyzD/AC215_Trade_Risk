"""/v2/stories: GDELT stories for one user, judged by the fine-tuned relevance model (stubbed here; no network)."""

import json

import pytest
from fastapi.testclient import TestClient

from trade_risk_api import config
from trade_risk_api.api import create_app
from trade_risk_api.v2 import routes, stories

PROFILE = {"role": "importer", "home": "US", "origins": ["CN", "VN"],
           "products": [{"label": "steel pipes", "hs": ["7306"]}]}
TEXT = "We import steel pipes from China and Vietnam into the US."


@pytest.fixture(scope="module")
def api() -> TestClient:
    return TestClient(create_app())


@pytest.fixture
def tuned(monkeypatch):
    """The endpoint configured, and the model replaced by a stub that answers from a dict of story id -> answer."""
    monkeypatch.setattr(config, "RELEVANCE_ENDPOINT", "projects/p/locations/us/endpoints/1")
    monkeypatch.setattr(config, "GOOGLE_CLOUD_PROJECT", "p")
    answers: dict[str, stories.Judgment | None] = {}
    by_card = {s["card"]: s["id"] for s in routes.story_store().rows}

    def fake(system, msgs):
        assert system == routes.story_store().meta["student_system"]
        return [answers.get(by_card[m.split("\n\nEVENT\n", 1)[1]],
                            stories.Judgment(relevance="none", urgency="low")) for m in msgs]

    monkeypatch.setattr(stories, "judge", fake)
    return answers


def test_the_user_is_rendered_as_the_model_was_tuned_on():
    # trade_risk_tuning.prompts.render_profile's output for the same user: the format must not drift
    u = stories.User(role="importer", home="US", origins=["CN", "VN"], goods=[("steel pipes", "7306")], text=TEXT)
    assert u.render() == ("In their words: We import steel pipes from China and Vietnam into the US.\n"
                          "Read as: importer; imports into US; goods: steel pipes (HS 7306); partner countries: CN, VN")
    assert stories.user_message(u, "CARD") == f"USER\n{u.render()}\n\nEVENT\nCARD"


def test_the_export_carries_the_cards_and_the_instruction():
    s = routes.story_store()
    assert s.rows and s.meta["student_system"].startswith("Decide whether this trade event matters")
    assert all(r["card"].startswith("Title: ") for r in s.rows)


def test_without_the_endpoint_the_shortlist_is_returned(api, monkeypatch):
    monkeypatch.setattr(config, "RELEVANCE_ENDPOINT", None)
    d = api.post("/v2/stories", json={"profile": PROFILE, "text": TEXT}).json()
    assert d["method"] == "rules" and d["model"] is None
    assert d["items"] and all(i["relevance"] is None and i["match"]["reason"] for i in d["items"])
    assert d["checked"] <= config.RELEVANCE_SHORTLIST


def test_the_model_decides_and_none_is_hidden(api, tuned):
    rows = api.post("/v2/stories", json={"profile": PROFILE, "text": TEXT, "show_none": True}).json()["items"]
    first, second = rows[0]["id"], rows[1]["id"]
    tuned[second] = stories.Judgment(relevance="direct", urgency="high", touches="your steel pipes", why="Passed.")
    tuned[first] = stories.Judgment(relevance="indirect", urgency="low", touches="your pipes", why="A chain.")
    d = api.post("/v2/stories", json={"profile": PROFILE, "text": TEXT}).json()
    assert d["method"] == "tuned" and d["failed"] == 0
    assert [i["id"] for i in d["items"]] == [second, first]   # direct before indirect; none left out
    assert d["items"][0]["why"] == "Passed."


def test_a_failed_call_is_skipped_and_all_failed_falls_back(api, tuned, monkeypatch):
    rows = api.post("/v2/stories", json={"profile": PROFILE, "text": TEXT, "show_none": True}).json()["items"]
    # a storyline of three or more reports is judged through two of them, so one failed call need not lose it:
    # find a story whose own failure does
    failed = []
    for r in rows:
        tuned[r["id"]] = None
        failed.append(api.post("/v2/stories", json={"profile": PROFILE, "text": TEXT}).json()["failed"])
        del tuned[r["id"]]
    assert 1 in failed and set(failed) <= {0, 1}
    monkeypatch.setattr(stories, "judge", lambda system, msgs: [None] * len(msgs))
    d = api.post("/v2/stories", json={"profile": PROFILE, "text": TEXT}).json()
    assert d["method"] == "rules" and d["note"]


def test_one_item_per_storyline_with_the_other_reports_under_it(api, monkeypatch):
    monkeypatch.setattr(config, "RELEVANCE_ENDPOINT", None)
    d = api.post("/v2/stories", json={"profile": PROFILE, "text": TEXT, "limit": 50}).json()
    lines = [i["storyline"]["id"] for i in d["items"]]
    assert len(lines) == len(set(lines))
    assert all(i["storyline"]["reports"] == 1 + len(i["similar"]) or len(i["similar"]) == 30 for i in d["items"])


def test_storylines_link_stages_and_keep_the_event_ids_contract():
    from trade_risk_api.v2 import storylines

    def s(i, title, stage, t, **kw):
        return {"id": i, "title": title, "summary": "", "category": "policy", "implementers": ["US"],
                "affected": ["CN"], "instrument": "import_barrier", "stage": stage, "source": "x", "url": "u",
                "crawl_time": f"2026-09-2{t}T00:00:00+00:00", **kw}

    L = storylines.build([s("a", "US weighs duties on Chinese plywood imports", "proposal", 1),
                          s("b", "US weighs new duties on Chinese plywood", "proposal", 2),
                          s("c", "US imposes duties on Chinese plywood imports", "passed", 3),
                          s("d", "Brazil cuts coffee export tax", "passed", 3, implementers=["BR"], affected=["ALL"],
                            instrument="export_barrier")])
    assert len(L.events) == 3 and len(L.lines) == 2 and len(L.relations()) == 1
    rows = L.assignments("run-1")
    assert {r["model_mention_id"] for r in rows} == {"a:m00", "b:m00", "c:m00", "d:m00"}
    ab = {r["canonical_event_id"] for r in rows if r["article_id"] in "ab"}
    assert len(ab) == 1 and next(iter(ab)).startswith("ev-") and len(next(iter(ab))) == 15
    assert [e["stage"] for e in L.summary(L.of_story["a"])["events"]] == ["proposal", "passed"]


def _story(i, title, hour, **kw):
    day, h = divmod(hour, 24)
    return {"id": i, "title": title, "summary": "", "source": "x", "url": "u", "stage": "ongoing",
            "crawl_time": f"2026-09-{20 + day:02d}T{h:02d}:00:00+00:00", **kw}


def test_a_storyline_follows_a_chokepoint_through_reports_that_share_no_words():
    """Three reports of one crisis in different words are three events and one storyline; a report on the same strait
    after the thread has gone quiet starts another; another strait is never joined."""
    from trade_risk_api.v2 import storylines

    def d(i, title, hour, cp="hormuz"):
        return _story(i, title, hour, category="disruption", chokepoint=cp, disruption_countries=["IR"])

    L = storylines.build([d("a", "Tanker struck by three projectiles off Khasab", 0),
                          d("b", "Trump vows retaliation against Tehran", 1),
                          d("c", "Brent crude jumps as Gulf escalation rattles markets", 2),
                          d("r", "Houthi missile lands near container ship", 2, cp="red_sea_bab_el_mandeb"),
                          d("z", "Insurers reprice Gulf cover months into standoff", 2 + 24 * 4)])
    assert len(L.events) == 5
    assert L.of_story["a"] == L.of_story["b"] == L.of_story["c"]
    assert len({L.of_story[k] for k in "arz"}) == 3
    assert all(r["relation"] == "RELATED_EVENT" for r in L.relations()) and len(L.relations()) >= 2


def test_a_report_without_layer_3_fields_joins_on_the_one_chokepoint_it_names():
    """Layer 3 extracts no fields from a borderline story. One that names the strait joins its storyline; one that
    names two straits joins neither, or it would make the two crises one."""
    from trade_risk_api.v2 import storylines

    def d(i, title, hour, cp=None, summary=""):
        return _story(i, title, hour, category="disruption", chokepoint=cp, disruption_countries=[], summary=summary)

    L = storylines.build([d("a", "Tanker struck by three projectiles off Khasab", 0, cp="hormuz"),
                          d("r", "Houthi missile lands near container ship", 0, cp="red_sea_bab_el_mandeb"),
                          d("b", "Envoy: proposal on the Strait of Hormuz rejected", 1),
                          d("c", "Minister calls situation very challenging", 2, summary="He spoke about Hormuz transits."),
                          d("two", "PM tells UN Hormuz and Bab al-Mandeb must stay open", 3),
                          d("no", "Port congestion eases in Rotterdam", 3)])
    assert L.of_story["a"] == L.of_story["b"] == L.of_story["c"]
    assert len({L.of_story[k] for k in ("a", "r", "two", "no")}) == 4


def test_a_storyline_follows_one_pair_of_countries_under_one_instrument_when_the_goods_agree():
    from trade_risk_api.v2 import storylines

    def p(i, title, hour, imp, aff, instrument="import_barrier", sectors=()):
        return _story(i, title, hour, category="policy", implementers=imp, affected=aff, instrument=instrument,
                      sectors=list(sectors))

    L = storylines.build([
        p("a", "Washington readies import bans on Canadian whey", 0, ["US"], ["CA"]),
        p("b", "Ottawa answers with levies on American bourbon", 1, ["CA"], ["US"]),           # the retaliation: same pair
        p("c", "Border towns brace as neighbours trade blows", 2, ["US"], ["CA"]),
        p("g", "Softwood lumber duty review opens", 3, ["US"], ["CA"], sectors=["wood_paper"]),   # names goods; they do not
        p("s", "Sanctions waiver for Canadian uranium buyers", 3, ["US"], ["CA"], instrument="sanctions"),
        p("m", "Summit communique lists farm, steel and chip pledges", 4, ["US"], ["CA", "MX"]),    # several pairs
        p("x", "Mexico talks widen to ninety chapters", 5, ["US"], ["MX"]),
    ])
    assert L.of_story["a"] == L.of_story["b"] == L.of_story["c"]
    assert len({L.of_story[k] for k in "agsmx"}) == 5      # goods, instrument and the round-up each keep their own


def test_feedback_keeps_the_input_the_model_saw(api, tmp_path, monkeypatch):
    path = tmp_path / "fb.jsonl"
    monkeypatch.setattr(config, "FEEDBACK_PATH", path)
    sid = routes.story_store().rows[0]["id"]
    r = api.post("/v2/stories/feedback", json={"story_id": sid, "verdict": "not_relevant", "profile": PROFILE,
                                               "text": TEXT, "shown": {"relevance": "indirect"}})
    assert r.status_code == 204
    row = json.loads(path.read_text())
    assert row["verdict"] == "not_relevant" and row["input"].startswith("USER\nIn their words: We import steel")
    assert api.post("/v2/stories/feedback", json={"story_id": "nope", "verdict": "useful",
                                                  "profile": PROFILE}).status_code == 404


def test_the_matching_profile_decides_the_lanes(api, monkeypatch):
    # an exporter of steel pipes from China to the US: a US duty on Chinese pipes is market access, not landed cost
    monkeypatch.setattr(config, "RELEVANCE_ENDPOINT", None)
    m = {"home": "CN", "role": "exporter", "raw_text": "We export steel pipes to the US.", "buys": [],
         "sells": [{"label": "steel pipes", "hs": ["7306"], "to": ["US"]}]}
    d = api.post("/v2/stories", json={"profile": PROFILE, "matching": m, "show_none": True}).json()
    lanes = {i["match"]["lane"]["side"] for i in d["items"]}
    assert lanes <= {"sell"} and all(i["match"]["channel"] != "landed_cost" for i in d["items"])


def test_explain_reads_lanes_from_the_words(api, monkeypatch):
    monkeypatch.setattr(config, "RELEVANCE_ENDPOINT", None)
    monkeypatch.setattr(config, "gemini_backend", lambda: None)
    d = api.post("/v2/explain", json={"text": TEXT}).json()
    assert d["parsed"]["role"] == "importer" and {x["origin"] for x in d["trace"]["lanes"]} == {"CN", "VN"}
    assert d["trace"]["matched"] >= d["trace"]["shortlisted"] and d["user_card"].startswith("In their words:")


def test_a_storyline_is_judged_through_a_second_report_when_the_first_misses(api, tuned):
    rows = api.post("/v2/stories", json={"profile": PROFILE, "text": TEXT, "show_none": True, "limit": 50}).json()["items"]
    big = next(i for i in rows if i["storyline"]["reports"] >= 3)
    st = routes.story_store()
    second = stories._second(st, st.lines.of_story[big["id"]], big["id"])
    tuned[second["id"]] = stories.Judgment(relevance="direct", urgency="high", touches="t", why="Through the second.")
    d = api.post("/v2/stories", json={"profile": PROFILE, "text": TEXT, "limit": 50}).json()
    hit = next(i for i in d["items"] if i["storyline"]["id"] == big["storyline"]["id"])
    assert hit["id"] == second["id"] and hit["why"] == "Through the second."


def test_route_news_takes_a_few_shortlist_places_not_most():
    from trade_risk_api.v2 import matching

    p = matching.Profile.from_parts("both", "US", ["CN", "VN", "CA"],
                                    [("plywood", ["4412"]), ("sofas", ["9401"])], "")
    s = routes.story_store()
    capped = stories.shortlist(p, s, 24)
    per = {}
    for _, h, _ in capped:
        per[h.channel] = per.get(h.channel, 0) + 1
    for ch, cap in stories.CHANNEL_CAP.items():
        assert per.get(ch, 0) <= cap
    assert len({li for *_, li in capped}) == len(capped)


def test_the_checks_follow_the_storylines_highest_stage(monkeypatch):
    from trade_risk_api.v2 import matching

    s = routes.story_store()
    p = matching.Profile.from_parts("importer", "US", ["CN"], [("plywood", ["4412"])], "")
    for st, h, li in stories.shortlist(p, s, 24):
        ev = [e["stage"] for e in s.lines.summary(li)["events"]]
        if "in_force" in ev or "passed" in ev:
            assert not any("Early stage" in c for c in stories._line(s, li, st["id"], 56, h)["consider"])

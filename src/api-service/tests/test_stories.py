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
    tuned[rows[0]["id"]] = None
    assert api.post("/v2/stories", json={"profile": PROFILE, "text": TEXT}).json()["failed"] == 1
    monkeypatch.setattr(stories, "judge", lambda system, msgs: [None] * len(msgs))
    d = api.post("/v2/stories", json={"profile": PROFILE, "text": TEXT}).json()
    assert d["method"] == "rules" and d["note"]


def test_reports_of_one_story_are_folded():
    base = {"category": "policy", "countries": ["CN", "US"], "stage": "passed", "relevance": "direct",
            "urgency": "high", "title": "t", "source": "s", "url": "u"}
    out = stories.fold([{**base, "id": "a"}, {**base, "id": "b"}, {**base, "id": "c", "stage": "proposed"}])
    assert [x["id"] for x in out] == ["a", "c"] and [x["id"] for x in out[0]["similar"]] == ["b"]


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
